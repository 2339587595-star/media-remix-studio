import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from platforms import GuardedSession, PlatformError, Channels
from security import Vault
from service import Service, safe_error


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.svc = Service(self.root)
        self.video = self.root / 'film.mp4'
        self.cover = self.root / 'cover.png'
        self.video.write_bytes(b'video')
        self.cover.write_bytes(b'cover')

    def tearDown(self):
        self.tmp.cleanup()

    def job(self, reference=False):
        return self.svc.create({'platform': 'wx', 'video': str(self.video), 'cover': str(self.cover),
                                'title': '戏文说', 'description': '真实文案 #兰香如故', 'collection': '兰香如故',
                                'reference_only': reference})

    def ready(self, job_id):
        self.svc.vault.set('prepared_' + job_id, {'video_id': 'sample'})
        with self.svc.db() as db:
            db.execute("UPDATE jobs SET state='ready',account='account' WHERE id=?", (job_id,))
        self.svc.approve(job_id)

    def test_vault_is_encrypted_round_trip(self):
        vault = Vault(self.root / 'secret.bin')
        vault.set('wx', {'cookie': 'sessionid=private-example'})
        self.assertEqual(vault.get('wx')['cookie'], 'sessionid=private-example')
        self.assertNotIn(b'private-example', vault.path.read_bytes())

    def test_timeout_does_not_retry_final_publish_even_after_restart(self):
        job_id = self.job()
        self.ready(job_id)
        class Adapter:
            account = 'account'
            calls = 0
            def publish(self, *args):
                self.calls += 1
                raise TimeoutError('secret-must-not-leak')
        adapter = Adapter()
        with patch.object(self.svc, 'adapter', return_value=adapter):
            self.svc.publish_due(job_id)
            self.svc.publish_due(job_id)
        self.assertEqual(adapter.calls, 1)
        self.assertEqual(Service(self.root).job(job_id)['state'], 'uncertain')
        self.assertNotIn('secret-must-not-leak', self.svc.job(job_id)['message'])

    def test_changed_cover_blocks_publish(self):
        job_id = self.job()
        self.ready(job_id)
        self.cover.write_bytes(b'changed')
        with patch.object(self.svc, 'adapter') as adapter:
            self.svc.publish_due(job_id)
            adapter.assert_not_called()
        self.assertEqual(self.svc.job(job_id)['state'], 'blocked')

    def test_reference_blocks_duplicate_publication(self):
        self.job(reference=True)
        job_id = self.job()
        self.ready(job_id)
        self.svc.publish_due(job_id)
        self.assertEqual(self.svc.job(job_id)['state'], 'blocked')

    def test_oauth_state_one_use(self):
        self.svc.vault.set('dy', {'client_key': 'k', 'client_secret': 's', 'redirect_uri': 'https://example.org/callback'})
        from urllib.parse import parse_qs, urlparse
        state = parse_qs(urlparse(self.svc.oauth_start()).query)['state'][0]
        redirect = 'https://example.org/callback?code=fake&state=' + state
        token = {'access_token': 'a', 'open_id': 'id', 'refresh_token': 'r', 'expires_in': 10, 'scope': 'video.create.bind'}
        with patch('service.Douyin.call', return_value=token) as call:
            self.svc.oauth_finish(redirect)
            with self.assertRaises(PlatformError):
                self.svc.oauth_finish(redirect)
            self.assertEqual(call.call_count, 1)

    def test_arbitrary_credential_destinations_rejected(self):
        import requests
        for host in ['https://evil.example/upload', 'https://qq.com.evil.example/upload', 'http://channels.weixin.qq.com/test']:
            request = requests.Request('POST', host, headers={'Cookie': 'private'}).prepare()
            with self.assertRaises(PlatformError):
                GuardedSession('wx').send(request)

    def test_cover_collection_and_no_activity_in_actual_payload(self):
        class VaultFake:
            def get(self, key):
                return {'cookie': 'test=value', 'account': 'id'}
        adapter = Channels(VaultFake())
        actual = []
        class Response:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return {'errCode': 0, 'data': {}}
        def capture(url, **kwargs):
            actual.append(kwargs['json'])
            return Response()
        prepared = {'video_url':'https://finder.video.qq.com/video', 'thumb_url':'https://finder.video.qq.com/explicit-cover',
                    'cover_url':'https://finder.video.qq.com/explicit-cover','width':1080,'height':1920,
                    'duration':38.5,'file_size':1000,'trace_key':'trace','upload_start':1,'upload_end':2,
                    'clip_ticket':{'draftId':'draft'},'md5sum':'upload-task',
                    'collection':{'id':'collection-id','name':'兰香如故'},'client_id':'stable-client'}
        with patch.object(adapter, 'connect'), patch.object(adapter.client, 'helper_upload_params'), patch.object(adapter.client.session, 'post', side_effect=capture):
            adapter.publish({'description':'说明','title':'标题'}, prepared)
        body = actual[0]
        self.assertEqual(body['objectDesc']['media'][0]['coverUrl'], prepared['cover_url'])
        self.assertEqual(body['objectDesc']['topic']['collectionId'], 'collection-id')
        self.assertEqual(body['objectDesc']['event'], {})
        self.assertEqual(body['clientid'], 'stable-client')

    def test_raw_response_errors_redacted(self):
        self.assertNotIn('sessionid', safe_error(RuntimeError('sessionid=example')))


if __name__ == '__main__':
    unittest.main()
