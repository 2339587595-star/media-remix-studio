"""HTTP adapters. No browser control, credential extraction or automatic POST retries."""
import importlib.util
import logging
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import requests

HERE = Path(__file__).resolve().parent


class PlatformError(Exception):
    pass


class GuardedSession(requests.Session):
    def __init__(self, platform):
        super().__init__()
        self.platform = platform

    def send(self, request, **kwargs):
        host = urlparse(request.url).hostname or ''
        allowed = host == 'open.douyin.com' if self.platform == 'dy' else (host == 'qq.com' or host.endswith('.qq.com'))
        if not allowed or urlparse(request.url).scheme != 'https':
            raise PlatformError('接口返回了不允许的服务器地址')
        # Validate redirects before Requests can forward sensitive headers.
        kwargs['allow_redirects'] = False
        response = super().send(request, **kwargs)
        if response.is_redirect:
            raise PlatformError('接口重定向已停止，请重新连接账号')
        return response


class Douyin:
    def __init__(self, vault):
        self.vault = vault
        self.config = vault.get('dy')
        self.session = GuardedSession('dy')
        self.account = self.config.get('token', {}).get('open_id', '')

    def call(self, path, **kwargs):
        response = self.session.post('https://open.douyin.com' + path, timeout=180, **kwargs)
        response.raise_for_status()
        data = response.json().get('data', {})
        if str(data.get('error_code', 'missing')) != '0':
            raise PlatformError('抖音接口错误码 ' + str(data.get('error_code')))
        return data

    def token(self):
        token = self.config.get('token', {})
        if not token.get('access_token') or not self.account:
            raise PlatformError('抖音尚未授权，请先创建应用并申请 video.create.bind 权限')
        if token.get('expires_at', 0) < time.time() + 300:
            data = self.call('/oauth/refresh_token/', data={
                'client_key': self.config['client_key'], 'grant_type': 'refresh_token',
                'refresh_token': token['refresh_token']})
            token.update(data)
            token['expires_at'] = time.time() + int(data['expires_in'])
            self.config['token'] = token
            self.vault.set('dy', self.config)
        return token['access_token']

    def prepare(self, manifest, progress):
        if Path(manifest['video']).stat().st_size > 300 * 1024 * 1024:
            raise PlatformError('当前版本支持 300MB 内直传，大文件分片尚未启用')
        headers = {'access-token': self.token()}
        params = {'open_id': self.account}
        result = {}
        for key, path, field in [('video', 'upload_video', 'video'), ('cover', 'upload_image', 'image')]:
            progress('正在上传视频' if key == 'video' else '正在上传指定封面')
            with open(manifest[key], 'rb') as media:
                data = self.call('/api/douyin/v1/video/' + path + '/', headers=headers,
                                 params=params, files={field: (Path(manifest[key]).name, media)})
            item = data.get(field, {})
            result[key + '_id'] = item.get(field + '_id')
            if not result[key + '_id']:
                raise PlatformError('抖音未返回素材编号')
        return result

    def publish(self, manifest, prepared):
        return self.call('/api/douyin/v1/video/create_video/',
                         headers={'access-token': self.token()}, params={'open_id': self.account},
                         json={'video_id': prepared['video_id'],
                               'custom_cover_image_url': prepared['cover_id'],
                               'text': manifest['title'] + '\n' + manifest['description']})


def load_channels():
    root = HERE / '.local' / 'vendor'
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location('channels_core', root / 'channels_publisher.py')
    if not spec or not spec.loader:
        raise PlatformError('视频号本地依赖未准备好')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    logging.getLogger('channels_publisher').disabled = True
    return mod


class Channels:
    def __init__(self, vault):
        self.mod = load_channels()
        self.config = vault.get('wx')
        if not self.config.get('cookie'):
            raise PlatformError('视频号尚未连接，请在本机连接页填写登录凭证')
        self.account = self.config.get('account', '')
        owner = self

        class Client(self.mod.ChannelsPublisher):
            def _post_json(client, url, body, **kwargs):
                if url == '/post/post_create':
                    collection = getattr(owner, 'collection', None)
                    if collection:
                        body['objectDesc']['topic'].update(collectionId=collection['id'], collectionName=collection['name'])
                    body['objectDesc']['event'] = {}
                    body['clientid'] = owner.client_id
                return super()._post_json(url, body, **kwargs)

        self.client = Client(self.config['cookie'], fingerprint=self.config.get('fingerprint'))
        self.client.session = GuardedSession('wx')
        self.client.finder_id = self.account
        self.client_id = str(uuid.uuid4())

    def connect(self):
        auth = self.client.auth_data()
        self.client.load_env_from_auth(auth)
        if not self.client.finder_id:
            raise PlatformError('此微信尚未创建或授权视频号')
        self.account = self.client.finder_id
        finder = auth.get('finderUser') or auth.get('userAttr') or {}
        return {'account': self.account, 'nickname': finder.get('nickname', '视频号已连接')}

    def collections(self):
        output = []
        for page in range(1, 11):
            data = self.client._post_json('/collection/get_collection_list', self.client._common_body(
                {'pageNum': page, 'pageSize': 50, 'collectionBusinessType': 0}),
                referer=self.mod.CREATE_PAGE, use_micro=True).get('data', {})
            items = data.get('collectionList', [])
            output.extend(items)
            if len(items) < 50:
                return output
        raise PlatformError('合集超过查询上限，请缩小列表后再试')

    def prepare(self, manifest, progress):
        self.connect()
        collection = None
        if manifest.get('collection'):
            collection = next((c for c in self.collections() if c.get('name') == manifest['collection']), None)
            if not collection:
                raise PlatformError('未找到合集“' + manifest['collection'] + '”，请先在视频号创建；未上传作品')
        self.client.helper_upload_params()
        trace = self.client.get_trace_key()
        start = int(time.time() * 1000)
        progress('正在分片上传视频')
        video = self.client.upload_file(manifest['video'])
        end = int(time.time() * 1000)
        progress('正在上传指定封面')
        cover = self.client.upload_file(manifest['cover'], file_type_key='pictureFileType')
        width, height, duration = self.mod.parse_mp4_meta(manifest['video'])
        ticket = self.client.clip_video(video['url'], width, height, duration, video['fileSize'], trace, start, end)
        progress('等待平台处理视频')
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            clip = self.client.clip_video_result(ticket)
            flag = clip.get('flag')
            if flag in (-1, 4, 5, 'fail', 'timeout', 'Fail', 'Timeout'):
                raise PlatformError('平台处理视频失败，未发表')
            if clip.get('url') and flag in (1, 2, 3, 'success', 'Success', None):
                return {'video_url': clip['url'], 'cover_url': cover['url'], 'thumb_url': cover['url'],
                        'width': width, 'height': height, 'duration': duration, 'file_size': video['fileSize'],
                        'trace_key': trace, 'upload_start': start, 'upload_end': end,
                        'clip_ticket': ticket, 'md5sum': video['md5sum'], 'collection': collection,
                        'client_id': self.client_id}
            time.sleep(5)
        raise PlatformError('平台处理超时，未发表；不会跳过处理继续发布')

    def publish(self, manifest, prepared):
        self.connect()
        self.client.helper_upload_params()
        self.collection = prepared.get('collection')
        self.client_id = prepared['client_id']
        payload = {k: v for k, v in prepared.items() if k not in ('collection', 'client_id')}
        return self.client.post_create(**payload, description=manifest['description'], short_title=manifest['title'])
