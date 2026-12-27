"""Local MCP bridge. Preparation never submits; confirmation binds exact content/time."""
import base64
import contextlib
import hashlib
import json
import math
import os
import re
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener

ROOT = Path(os.environ.get('CREATOR_PUBLISHER_ROOT', r'D:\Users\Lenovo\Documents\ChatGPT\自媒体\apps\creator_publisher'))
BASE = 'http://127.0.0.1:13228'
NAMES = {'wx': '视频号', 'dy': '抖音'}
VERSION = '0.1.0'


class UserError(Exception):
    pass


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def file_hash(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def schedule(value):
    if not value or value == 'immediate':
        return 0
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.utcoffset() is None:
            raise ValueError()
        result = parsed.timestamp()
        if not math.isfinite(result) or result <= time.time():
            raise ValueError()
        return result
    except (ValueError, TypeError, OverflowError):
        raise UserError('预约时间需为未来时间，并含时区偏移，例如 2026-10-20T19:00:00+08:00；不能省略时区') from None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class LocalAPI:
    def __init__(self):
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def get(self):
        try:
            with self.opener.open(BASE + '/api/state', timeout=5) as response:
                data = json.load(response)
            if not isinstance(data.get('csrf'), str) or not isinstance(data.get('jobs'), list) or set(data.get('connections', {})) != {'wx', 'dy'}:
                raise UserError('13228 端口不是预期的发片台，已停止')
            return data
        except (URLError, TimeoutError, OSError):
            raise UserError('本机发片服务未响应，请运行 apps/creator_publisher/启动发片台.cmd') from None

    def post(self, path, payload):
        state = self.get()
        request = Request(BASE + path, data=json.dumps(payload, ensure_ascii=False).encode(),
                          headers={'Origin': BASE, 'X-CSRF': state['csrf'], 'Content-Type': 'application/json'})
        try:
            with self.opener.open(request, timeout=20) as response:
                return json.load(response)
        except HTTPError as exc:
            try:
                message = json.load(exc).get('error', '本机请求失败')
            except Exception:
                message = '本机请求失败'
            raise UserError(message) from None
        except (URLError, TimeoutError, OSError):
            # Never replay a mutation after a missing acknowledgement.
            raise UserError('本机请求回执不明，已停止；先查看任务状态，不要重复创建或提交') from None


class Publisher:
    def __init__(self, api=None, root=ROOT):
        self.api = api or LocalAPI()
        self.root = Path(root)
        self.reviews = self.root / '.local' / 'plugin-reviews'

    @contextlib.contextmanager
    def locked(self):
        self.reviews.mkdir(parents=True, exist_ok=True)
        with (self.reviews / '.lock').open('a+b') as stream:
            if stream.tell() == 0:
                stream.write(b'0'); stream.flush()
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                stream.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def save(self, review):
        target = self.reviews / (review['review_id'] + '.json')
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(target)

    def load(self, review_id):
        if not isinstance(review_id, str) or not re.fullmatch('[a-f0-9]{32}', review_id):
            raise UserError('发布单编号无效')
        try:
            return json.loads((self.reviews / (review_id + '.json')).read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise UserError('找不到发布单，请先准备作品') from None

    def status(self):
        data = self.api.get()
        return {'workbench': BASE, 'connections': {
            p: {k: c[k] for k in ('connected', 'nickname', 'login', 'message', 'runtime_ready') if k in c}
            for p, c in data['connections'].items()},
            'jobs': [{'id': j['id'], 'platform': j['manifest']['platform'], 'title': j['manifest']['title'],
                      'state': j['state'], 'message': j['message'], 'run_at': j['run_at']} for j in data['jobs']],
            'schedule_mode': '本机到时开始上传提交；不保证审核后的公开时间',
            'requires_user_confirmation': True}

    def find_assets(self, directory='', query='', limit=25):
        folder = Path(directory or self.root.parents[1] / 'outputs').resolve(strict=True)
        if not folder.is_dir() or not 1 <= limit <= 50:
            raise UserError('请选择素材文件夹，limit 为 1–50')
        found, scanned, truncated = [], 0, False
        for current, dirs, files in os.walk(folder, followlinks=False):
            dirs[:] = [d for d in dirs if d not in ('.local', '.git', '__pycache__', 'node_modules')
                       and not Path(current, d).is_symlink()]
            for name in files:
                scanned += 1
                path = Path(current, name)
                if path.suffix.lower() in ('.mp4', '.png', '.jpg', '.jpeg', '.txt', '.md') and query.casefold() in str(path.relative_to(folder)).casefold():
                    stat = path.stat()
                    found.append({'path': str(path.resolve()), 'bytes': stat.st_size, 'modified': stat.st_mtime})
                if scanned >= 20000:
                    truncated = True; break
            if truncated:
                break
        found.sort(key=lambda item: item['modified'], reverse=True)
        return {'files': found[:limit], 'truncated': truncated or len(found) > limit,
                'note': '仅列出候选文件；时间较新不代表用户认可，保留原文件'}

    def normalise(self, items):
        if not isinstance(items, list) or not 1 <= len(items) <= 2:
            raise UserError('一次提供 1–2 个平台的发布内容')
        result, seen = [], set()
        for item in items:
            p = item.get('platform')
            if p not in NAMES or p in seen:
                raise UserError('仅支持视频号 wx、抖音 dy，每个平台一次一条')
            seen.add(p)
            m = {key: str(item.get(key, '')).strip() for key in ('platform', 'title', 'description', 'collection')}
            if item.get('description_file'):
                if m['description']:
                    raise UserError('文案和文案文件二选一')
                text_file = Path(item['description_file']).resolve(strict=True)
                if text_file.suffix.lower() not in ('.txt', '.md') or text_file.stat().st_size > 32768:
                    raise UserError('文案文件需为不超过 32KB 的 TXT/MD')
                m['description'] = text_file.read_text(encoding='utf-8-sig').strip()
            if not m['title'] or not m['description']:
                raise UserError('每个平台都需要标题和作品说明')
            if p == 'wx' and len(m['title']) > 16:
                raise UserError('视频号短标题最多 16 字，请缩短后重新准备')
            if p == 'dy' and len(m['title'] + '\n' + m['description']) > 1000:
                raise UserError('抖音标题与说明合计最多 1000 字')
            for key, suffixes in [('video', ('.mp4',)), ('cover', ('.png', '.jpg', '.jpeg'))]:
                path = Path(item.get(key, ''))
                if not path.is_absolute() or not path.is_file() or path.suffix.lower() not in suffixes:
                    raise UserError('请指定完整的本机 MP4 和 PNG/JPG 封面路径')
                m[key] = str(path.resolve())
                m[key + '_sha256'] = file_hash(path)
            m.update(original_declaration=True, activity=None, reference_only=False)
            result.append(m)
        return result

    def prepare(self, items, schedule_at='immediate'):
        run_at = schedule(schedule_at)
        manifests = self.normalise(items)
        key = fingerprint({'items': manifests, 'schedule_at': schedule_at})
        review_id = key[:32]
        with self.locked():
            path = self.reviews / (review_id + '.json')
            if path.exists():
                review = self.load(review_id)
            else:
                current = self.api.get()
                for m in manifests:
                    for j in current['jobs']:
                        if j['manifest']['platform'] == m['platform'] and j['manifest'].get('video_sha256') == m['video_sha256'] and j['state'] not in ('cancelled', 'failed', 'blocked'):
                            raise UserError(f'{NAMES[m["platform"]]}已存在相同视频任务（{j["state"]}），不会重复创建或发表')
                review = {'review_id': review_id, 'review_token': uuid.uuid4().hex, 'created_at': time.time(),
                          'schedule_at': schedule_at, 'run_at': run_at, 'items': manifests, 'jobs': [],
                          'stage': 'preparing', 'attempted': [], 'approved': []}
                self.save(review)
                for m in manifests:
                    review['creating_platform'] = m['platform']; self.save(review)
                    result = self.api.post('/api/jobs', m)
                    review['jobs'].append(result['id'])
                    review.pop('creating_platform', None); self.save(review)
            if review.get('creating_platform') or len(review['jobs']) != len(review['items']):
                raise UserError('创建任务时回执中断，先查看本机队列；禁止自动重复创建')
            if review['stage'] == 'preparing':
                data = self.api.get(); jobs = {j['id']: j for j in data['jobs']}
                for job_id in review['jobs']:
                    job = jobs[job_id]
                    if job['state'] == 'draft' and data['connections'][job['manifest']['platform']]['connected']:
                        self.api.post('/api/jobs/prepare', {'id': job_id})
            return self.review(review_id, wait=True)

    def review(self, review_id, wait=False):
        r = self.load(review_id)
        deadline = time.monotonic() + (6 if wait else 0)
        while True:
            state = self.api.get(); jobs = {j['id']: j for j in state['jobs']}
            selected = [jobs[job_id] for job_id in r['jobs'] if job_id in jobs]
            if time.monotonic() >= deadline or not any(j['state'] == 'preparing' for j in selected):
                break
            time.sleep(.2)
        items = []
        for j in selected:
            m = j['manifest']
            items.append({'job_id': j['id'], 'platform': NAMES[m['platform']], 'state': j['state'],
                          'message': j['message'], 'account_connected': state['connections'][m['platform']]['connected'],
                          **{k: m.get(k) for k in ('video', 'cover', 'title', 'description', 'collection', 'original_declaration')},
                          'activity': '不参加', 'video_preview': BASE + '/preview/' + j['id'] + '/video',
                          'cover_preview': BASE + '/preview/' + j['id'] + '/cover'})
        return {'review_id': r['review_id'], 'review_token': r['review_token'], 'stage': r['stage'],
                'items': items, 'schedule_at': r['schedule_at'], 'schedule_mode': '本机到时开始上传与提交，平台审核后的公开时间不保证',
                'confirmation_required': r['stage'] != 'confirmed',
                'next_action': '向用户展示平台、视频、封面、完整文案、合集、原创声明和含时区的时间；等本次用户确认后才能调用 publisher_confirm'}

    def confirm(self, review_id, review_token, user_confirmed=False):
        if user_confirmed is not True:
            raise UserError('尚未取得用户对本条发布单的明确确认，不会提交')
        with self.locked():
            r = self.load(review_id)
            if not isinstance(review_token, str) or not __import__('secrets').compare_digest(review_token, r['review_token']):
                raise UserError('发布单已变化，请重新预览并请用户确认')
            if r.get('creating_platform') or len(r['jobs']) != len(r['items']):
                raise UserError('发布单不完整，禁止提交')
            if r['stage'] == 'confirmed':
                return self.review(review_id)
            if r['run_at'] and r['run_at'] <= time.time():
                raise UserError('预约时间已过，请重新准备时间并确认；不会改为立即发布')
            data = self.api.get(); jobs = {j['id']: j for j in data['jobs']}
            # Validate ALL platform items before scheduling the first one.
            for job_id, expected in zip(r['jobs'], r['items']):
                j = jobs.get(job_id)
                if not j or fingerprint(j['manifest']) != fingerprint(expected):
                    raise UserError('平台任务内容与已确认发布单不一致，请重新准备')
                for k in ('video', 'cover'):
                    if file_hash(expected[k]) != expected[k + '_sha256']:
                        raise UserError('视频或封面变化，原确认失效，请重新准备')
                if job_id in r['attempted']:
                    if j['state'] in ('scheduled', 'publishing', 'submitted'):
                        continue
                    raise UserError('该任务提交授权回执不明，先核实状态，不会自动重试')
                if j['state'] != 'ready' or not data['connections'][expected['platform']]['connected']:
                    raise UserError('请先连接全部账号并完成准备；失败任务需处理原因后再确认')
            for job_id in r['jobs']:
                if job_id in r['attempted']:
                    continue
                r['attempted'].append(job_id); self.save(r)
                self.api.post('/api/jobs/approve', {'id': job_id, 'run_at': r['run_at']})
                r['approved'].append(job_id); self.save(r)
            r['stage'] = 'confirmed'; r['confirmed_at'] = time.time(); self.save(r)
            return self.review(review_id)

    def cancel(self, review_id):
        with self.locked():
            r = self.load(review_id)
            data = self.api.get(); jobs = {j['id']: j for j in data['jobs']}
            for job_id in r['jobs']:
                if jobs[job_id]['state'] in ('draft', 'ready', 'scheduled', 'failed'):
                    self.api.post('/api/jobs/cancel', {'id': job_id})
            r['stage'] = 'cancelled'; self.save(r)
            return self.review(review_id)

    def connect(self, platform):
        if platform not in NAMES:
            raise UserError('仅支持 wx 和 dy')
        c = self.api.get()['connections'][platform]
        if not c['connected'] and c.get('login') not in ('starting', 'waiting'):
            self.api.post('/api/login', {'platform': platform})
        return {'platform': NAMES[platform], 'workbench': BASE, 'message': '已连接' if c['connected'] else '登录已启动；调用 publisher_login_qr 显示二维码，由用户本人扫码确认'}

    def login_qr(self, platform):
        if platform not in NAMES:
            raise UserError('仅支持 wx 和 dy')
        c = self.api.get()['connections'][platform]
        result = {'platform': NAMES[platform], 'connected': c['connected'], 'message': c.get('message', ''), 'workbench': BASE}
        content = [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}]
        qr = c.get('qrcode', '')
        if qr.startswith('data:image/') and ';base64,' in qr and not c['connected']:
            mime, body = qr.split(';base64,', 1)
            base64.b64decode(body, validate=True)
            content.append({'type': 'image', 'mimeType': mime[5:], 'data': body})
        return {'content': content, 'isError': False}


def schema(properties, required=()):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


STRING = {'type': 'string'}
PLATFORM = {'type': 'string', 'enum': ['wx', 'dy']}
ITEM = schema({'platform': PLATFORM, 'video': STRING, 'cover': STRING, 'title': STRING, 'description': STRING,
               'description_file': STRING, 'collection': STRING}, ('platform', 'video', 'cover', 'title'))


def tool(name, description, input_schema, readonly=False, destructive=False):
    return {'name': name, 'description': description, 'inputSchema': input_schema,
            'annotations': {'readOnlyHint': readonly, 'destructiveHint': destructive,
                            'idempotentHint': readonly, 'openWorldHint': not readonly}}


TOOLS = [
    tool('publisher_status', '查看视频号/抖音连接与队列，不返回凭证，不发表作品。', schema({}), True),
    tool('publisher_find_assets', '在本机素材目录找 MP4、封面、文案；只读，保留母版，不把较新文件视为已认可版本。',
         schema({'directory': STRING, 'query': STRING, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50}}), True),
    tool('publisher_prepare', '准备视频号/抖音发布单：读取文件、文案、封面和预约时间，尚不上传发表。默认有入口时声明原创、不参加活动。重复相同请求复用发布单。时间必须含时区；结果需展示给用户确认。',
         schema({'items': {'type': 'array', 'items': ITEM, 'minItems': 1, 'maxItems': 2}, 'schedule_at': STRING}, ('items',))),
    tool('publisher_review', '读取发布单和预览，展示完整文案、封面、账号、原创设置、含时区的时间，再等待用户明确确认。', schema({'review_id': STRING}, ('review_id',)), True),
    tool('publisher_confirm', '仅在用户看过本发布单并明确确认后调用！将精确内容和预约时间授权到队列，立即或到时自动上传、填文案和提交。不得因用户调用插件、准备作品、确认登录就调用此工具。',
         schema({'review_id': STRING, 'review_token': STRING, 'user_confirmed': {'type': 'boolean', 'const': True}}, ('review_id', 'review_token', 'user_confirmed')), destructive=True),
    tool('publisher_cancel', '取消尚未提交的发布单。已开始提交或已发表的任务无法撤回。', schema({'review_id': STRING}, ('review_id',))),
    tool('publisher_connect', '为未连接的平台启动独立扫码登录；不接管现有浏览器、不发表作品。', schema({'platform': PLATFORM}, ('platform',))),
    tool('publisher_login_qr', '显示当前平台登录二维码，立刻交给用户扫码；二维码会过期，不要重复展示旧图片。', schema({'platform': PLATFORM}, ('platform',)), True),
]


def dispatch(method, params, publisher):
    if method == 'initialize':
        return {'protocolVersion': params.get('protocolVersion', '2024-11-05'),
                'capabilities': {'tools': {}}, 'serverInfo': {'name': 'xiaoya-publisher', 'version': VERSION},
                'instructions': '视频号/抖音本机发片。prepare 后展示发布单，必须取得用户对本条内容与时间的明确确认才可 confirm；调用插件或扫码不是发布授权。'}
    if method == 'ping':
        return {}
    if method == 'tools/list':
        return {'tools': TOOLS}
    if method == 'tools/call':
        name = params.get('name', '')
        entry = next((t for t in TOOLS if t['name'] == name), None)
        args = params.get('arguments', {})
        try:
            if not entry or not isinstance(args, dict) or set(args) - set(entry['inputSchema']['properties']):
                raise UserError('工具或参数无效')
            if set(entry['inputSchema']['required']) - set(args):
                raise UserError('缺少必填参数')
            function = getattr(publisher, name.removeprefix('publisher_'))
            value = function(**args)
            if name == 'publisher_login_qr':
                return value
            return {'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False)}],
                    'structuredContent': value, 'isError': False}
        except Exception as exc:
            message = str(exc) if isinstance(exc, UserError) else '本机操作未完成（' + type(exc).__name__ + '），未自动重试，请查看队列'
            return {'content': [{'type': 'text', 'text': message}], 'isError': True}
    raise UserError('不支持的方法')


def main():
    if hasattr(sys.stdin, 'reconfigure'):
        sys.stdin.reconfigure(encoding='utf-8'); sys.stdout.reconfigure(encoding='utf-8')
    publisher = Publisher()
    for line in sys.stdin:
        request = None
        try:
            if len(line) > 131072:
                raise ValueError()
            request = json.loads(line)
            if 'id' not in request:
                continue
            result = dispatch(request['method'], request.get('params', {}), publisher)
            response = {'jsonrpc': '2.0', 'id': request['id'], 'result': result}
        except Exception:
            response = {'jsonrpc': '2.0', 'id': request.get('id') if isinstance(request, dict) else None,
                        'error': {'code': -32600, 'message': '无效 MCP 请求'}}
        sys.stdout.write(json.dumps(response, ensure_ascii=False) + '\n'); sys.stdout.flush()


if __name__ == '__main__':
    main()
