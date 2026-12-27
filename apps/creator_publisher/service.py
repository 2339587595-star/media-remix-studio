import hashlib
import json
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from platforms import Channels, Douyin, PlatformError
from security import Vault
from sau_backend import SauManager, BrowserPublisher, BeforeSubmitError

HERE = Path(__file__).resolve().parent


def digest(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def manifest_hash(manifest):
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Service:
    def __init__(self, root=None):
        self.root = Path(root or HERE / '.local')
        self.root.mkdir(parents=True, exist_ok=True)
        self.vault = Vault(self.root / 'credentials.bin')
        self.sau = SauManager(self.vault)
        self.lock = threading.RLock()
        self.oauth = {}
        self.stop = threading.Event()
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, state TEXT, message TEXT, manifest TEXT, approved TEXT, run_at REAL, account TEXT, updated REAL)')
            # Never resume an ambiguous final publish after a crash.
            db.execute("UPDATE jobs SET state='uncertain',message='服务中断，提交结果待核实，禁止自动重发' WHERE state='publishing'")
            db.execute("UPDATE jobs SET state='failed',message='上传中断，尚未发表，可重新上传' WHERE state='preparing'")

    @contextmanager
    def db(self):
        connection = sqlite3.connect(self.root / 'queue.sqlite3', timeout=10)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def jobs(self):
        with self.db() as db:
            rows = db.execute('SELECT id,state,message,manifest,run_at,account FROM jobs ORDER BY updated DESC').fetchall()
        return [dict(id=r[0], state=r[1], message=r[2], manifest=json.loads(r[3]), run_at=r[4], account=r[5]) for r in rows]

    def job(self, job_id):
        for job in self.jobs():
            if job['id'] == job_id:
                return job
        raise PlatformError('找不到任务')

    def update(self, job_id, state, message):
        with self.db() as db:
            db.execute('UPDATE jobs SET state=?,message=?,updated=? WHERE id=?', (state, message, time.time(), job_id))

    def connections(self):
        return {platform: self.sau.status(platform) for platform in ('wx', 'dy')}

    def connect_wx(self, cookie):
        if not cookie or '\r' in cookie or '\n' in cookie:
            raise PlatformError('请粘贴完整 Cookie 请求头的值，不能包含换行')
        # Validate with a temporary vault, retaining the old working credential on failure.
        owner = self
        class Temporary:
            def get(self, key):
                return {'cookie': cookie, 'fingerprint': uuid.uuid4().hex} if key == 'wx' else owner.vault.get(key)
        temp = Temporary()
        client = Channels(temp)
        data = client.connect()
        self.vault.set('wx', {**client.config, **data})
        return data

    def configure_dy(self, data):
        uri = urlparse(data.get('redirect_uri', ''))
        if uri.scheme != 'https' or not uri.hostname or uri.query or uri.fragment or uri.username:
            raise PlatformError('抖音要求已登记的 HTTPS 回调地址，不能使用 localhost 的 HTTP 地址')
        if not data.get('client_key') or not data.get('client_secret'):
            raise PlatformError('请填写应用 Client Key 和 Client Secret')
        # Changing app invalidates old authorization.
        self.vault.set('dy', {k: data[k].strip() for k in ('client_key', 'client_secret', 'redirect_uri')})
        self.oauth.clear()

    def oauth_start(self):
        config = self.vault.get('dy')
        if not config.get('client_key'):
            raise PlatformError('先创建抖音网站应用并填写本机连接表单')
        state = secrets.token_urlsafe(32)
        self.oauth = {state: time.time() + 600}
        return 'https://open.douyin.com/platform/oauth/connect/?' + urlencode({
            'client_key': config['client_key'], 'response_type': 'code', 'scope': 'video.create.bind',
            'redirect_uri': config['redirect_uri'], 'state': state})

    def oauth_finish(self, redirect_url):
        actual = urlparse(redirect_url)
        config = self.vault.get('dy')
        expected = urlparse(config.get('redirect_uri', ''))
        if (actual.scheme, actual.netloc, actual.path) != (expected.scheme, expected.netloc, expected.path):
            raise PlatformError('授权返回地址与应用回调地址不一致')
        values = parse_qs(actual.query)
        state = values.get('state', [''])[0]
        deadline = self.oauth.pop(state, 0)
        if deadline < time.time() or not values.get('code'):
            raise PlatformError('授权状态无效或已使用，请重新生成授权链接')
        token = Douyin(self.vault).call('/oauth/access_token/', data={
            'client_key': config['client_key'], 'client_secret': config['client_secret'],
            'code': values['code'][0], 'grant_type': 'authorization_code'})
        if not token.get('access_token') or not token.get('open_id'):
            raise PlatformError('授权接口未返回账号或令牌')
        if 'video.create.bind' not in token.get('scope', '').split(','):
            raise PlatformError('尚未取得 video.create.bind 发布权限')
        token['expires_at'] = time.time() + int(token['expires_in'])
        config['token'] = token
        self.vault.set('dy', config)

    def create(self, data):
        platform = data.get('platform')
        if platform not in ('dy', 'wx'):
            raise PlatformError('请选择抖音或视频号')
        manifest = {k: str(data.get(k, '')).strip() for k in ('platform', 'video', 'cover', 'title', 'description', 'collection')}
        if not manifest['title'] or not manifest['description']:
            raise PlatformError('标题和说明不能为空')
        if platform == 'dy' and len(manifest['title'] + '\n' + manifest['description']) > 1000:
            raise PlatformError('抖音标题与说明合计不能超过 1000 字')
        if platform == 'wx' and len(manifest['title']) > 16:
            raise PlatformError('视频号短标题不能超过 16 字')
        for key, suffixes in [('video', ('.mp4',)), ('cover', ('.png', '.jpg', '.jpeg'))]:
            path = Path(manifest[key]).resolve(strict=True)
            if not path.is_file() or path.suffix.lower() not in suffixes:
                raise PlatformError('请指定本机 MP4 视频和 PNG/JPG 封面')
            manifest[key] = str(path)
            manifest[key + '_sha256'] = digest(path)
        manifest['activity'] = None
        manifest['original_declaration'] = data.get('original_declaration', True) is True
        manifest['reference_only'] = bool(data.get('reference_only'))
        job_id = uuid.uuid4().hex
        with self.db() as db:
            db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?)',
                       (job_id, 'reference' if manifest['reference_only'] else 'draft', '仅供参考，不会重复发表' if manifest['reference_only'] else '待上传',
                        json.dumps(manifest, ensure_ascii=False), '', 0, '', time.time()))
        return job_id

    def check_files(self, manifest):
        for key in ('video', 'cover'):
            if digest(manifest[key]) != manifest[key + '_sha256']:
                raise PlatformError('视频或封面已变化，请重新建立任务后审核')

    def adapter(self, platform):
        return BrowserPublisher(self.sau, platform)

    def prepare(self, job_id):
        with self.lock:
            job = self.job(job_id)
            if job['state'] not in ('draft', 'failed') or job['manifest']['reference_only']:
                raise PlatformError('该任务不能上传；已发表参考作品不会重复测试')
            client = self.adapter(job['manifest']['platform'])
            if not client.account:
                raise PlatformError('请先连接对应平台账号')
            self.check_files(job['manifest'])
            self.update(job_id, 'preparing', '正在检查本机视频、封面和登录状态')
        threading.Thread(target=self._prepare, args=(job, client), daemon=True).start()

    def _prepare(self, job, client):
        try:
            prepared = client.prepare(job['manifest'], lambda msg: self.update(job['id'], 'preparing', msg))
            self.vault.set('prepared_' + job['id'], prepared)
            with self.db() as db:
                db.execute('UPDATE jobs SET account=? WHERE id=?', (client.account, job['id']))
            self.update(job['id'], 'ready', '发布包已就绪；审核后到时自动上传和提交，目前未发表')
        except Exception as exc:
            self.update(job['id'], 'failed', safe_error(exc))

    def approve(self, job_id, when=0):
        with self.lock:
            job = self.job(job_id)
            if job['state'] != 'ready' or job['manifest']['reference_only']:
                raise PlatformError('请先准备发布包，再审核该任务')
            self.check_files(job['manifest'])
            run_at = float(when or time.time())
            with self.db() as db:
                db.execute("UPDATE jobs SET state='scheduled',approved=?,run_at=?,message='已审核，等待计划时间' WHERE id=?",
                           (manifest_hash(job['manifest']), run_at, job_id))

    def cancel(self, job_id):
        with self.lock:
            job = self.job(job_id)
            if job['state'] not in ('ready', 'scheduled', 'draft', 'failed'):
                raise PlatformError('该状态无法取消')
            self.update(job_id, 'cancelled', '已取消，不会发表')

    def publish_due(self, job_id):
        with self.lock:
            job = self.job(job_id)
            with self.db() as db:
                row = db.execute('SELECT approved,run_at FROM jobs WHERE id=?', (job_id,)).fetchone()
                if job['state'] != 'scheduled' or row[1] > time.time():
                    return
                if row[0] != manifest_hash(job['manifest']):
                    self.update(job_id, 'blocked', '审核后内容变化，请重新审核')
                    return
                # The entire claim is serialized; uncertain submissions also block duplicate jobs.
                for other in self.jobs():
                    if other['id'] != job_id and other['state'] in ('publishing', 'submitted', 'uncertain', 'reference'):
                        if other['manifest']['platform'] == job['manifest']['platform'] and other['manifest']['video_sha256'] == job['manifest']['video_sha256']:
                            self.update(job_id, 'blocked', '检测到相同平台已有该作品，禁止重复发表')
                            return
                try:
                    self.check_files(job['manifest'])
                    client = self.adapter(job['manifest']['platform'])
                    if client.account != job['account']:
                        raise PlatformError('当前账号与上传账号不同，请重新上传审核')
                    prepared = self.vault.get('prepared_' + job_id)
                    if not prepared:
                        raise PlatformError('上传凭据已丢失，请重新上传')
                except Exception as exc:
                    self.update(job_id, 'blocked', safe_error(exc))
                    return
                db.execute("UPDATE jobs SET state='publishing',message='正在提交；断网时不会自动重发' WHERE id=?", (job_id,))
        try:
            if hasattr(client, 'progress'):
                client.progress = lambda msg: self.update(job_id, 'publishing', msg)
            receipt = client.publish(job['manifest'], prepared)
            self.vault.set('receipt_' + job_id, receipt)
            originality = receipt.get('original_declaration', '')
            self.update(job_id, 'submitted', '平台已接收提交，审核和公开状态尚待核实' + ('；' + originality if originality else ''))
        except BeforeSubmitError as exc:
            self.update(job_id, 'failed', '已停止，尚未点击发表。' + safe_error(exc))
        except Exception as exc:
            # Even an HTTP error may happen after acceptance. Never replay the final mutation.
            self.update(job_id, 'uncertain', '提交结果待核实，已停止自动重发。' + safe_error(exc))

    def worker(self):
        while not self.stop.wait(2):
            for job in self.jobs():
                if job['state'] == 'scheduled' and job['run_at'] <= time.time():
                    self.publish_due(job['id'])


def safe_error(exc):
    if isinstance(exc, PlatformError):
        return str(exc)
    # Never serialize Requests exceptions/URLs, upstream response bodies or credentials.
    if isinstance(exc, (TimeoutError, ConnectionError)) or exc.__class__.__module__.startswith('requests'):
        return '网络或登录请求失败，请确认连接；不会重复提交作品'
    if isinstance(exc, FileNotFoundError):
        return '素材文件不存在，请重新指定路径'
    return '接口暂未完成（' + type(exc).__name__ + '），凭证及原始响应不会显示在日志中'
