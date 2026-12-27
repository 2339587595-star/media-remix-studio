"""Confirmation/scheduling tests against a temporary real service DB, no platform calls."""
import copy
import importlib.util
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from service import Service

ENTRY = Path(__file__).parent / 'plugin-marketplace/plugins/xiaoya-publisher/server/mcp_server.py'
spec = importlib.util.spec_from_file_location('publisher_plugin', ENTRY)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class TestAPI:
    def __init__(self, service):
        self.svc = service
        self.calls = []
        self.connections = {p: {'connected': True, 'nickname': '测试账号'} for p in ('wx', 'dy')}

    def get(self):
        return {'csrf': 'fixture', 'jobs': self.svc.jobs(), 'connections': self.connections}

    def post(self, path, payload):
        self.calls.append((path, payload))
        if path == '/api/jobs':
            return {'id': self.svc.create(payload)}
        if path == '/api/jobs/prepare':
            # Deliberately do not launch a platform uploader.
            self.svc.update(payload['id'], 'ready', '本地测试准备就绪')
        elif path == '/api/jobs/approve':
            self.svc.approve(payload['id'], payload['run_at'])
        elif path == '/api/jobs/cancel':
            self.svc.cancel(payload['id'])
        return {'ok': True}


class PluginConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.svc = Service(self.root / 'service')
        self.api = TestAPI(self.svc)
        self.publisher = plugin.Publisher(self.api, self.root / 'plugin')
        self.video = self.root / 'test.mp4'; self.video.write_bytes(b'test video, never uploaded')
        self.cover = self.root / 'test.png'; self.cover.write_bytes(b'test cover, never uploaded')
        self.items = [{'platform': p, 'video': str(self.video), 'cover': str(self.cover),
                       'title': '测试作品', 'description': '完整说明 #测试', 'collection': ''} for p in ('wx', 'dy')]

    def tearDown(self):
        self.tmp.cleanup()

    def confirm(self, review, **overrides):
        args = dict(review_id=review['review_id'], review_token=review['review_token'], user_confirmed=True)
        args.update(overrides)
        return self.publisher.confirm(**args)

    def test_prepare_does_not_schedule_and_exact_retry_reuses_jobs(self):
        review = self.publisher.prepare(self.items)
        self.assertEqual([j['state'] for j in self.svc.jobs()], ['ready', 'ready'])
        self.assertFalse(any(path.endswith('/approve') for path, _ in self.api.calls))
        again = self.publisher.prepare(self.items)
        self.assertEqual(again['review_id'], review['review_id'])
        self.assertEqual(len(self.svc.jobs()), 2)
        self.assertTrue(all(j['manifest']['original_declaration'] for j in self.svc.jobs()))

    def test_missing_confirmation_or_wrong_review_token_cannot_schedule(self):
        review = self.publisher.prepare(self.items)
        for args in ({'user_confirmed': False}, {'user_confirmed': 'true'}, {'review_token': 'wrong'}):
            with self.assertRaises(plugin.UserError):
                self.confirm(review, **args)
        self.assertTrue(all(j['state'] == 'ready' for j in self.svc.jobs()))

    def test_time_is_bound_and_confirmation_is_idempotent(self):
        target = datetime.fromtimestamp(time.time() + 3600, timezone.utc).isoformat()
        review = self.publisher.prepare(self.items, target)
        self.confirm(review); self.confirm(review)
        self.assertEqual(sum(path.endswith('/approve') for path, _ in self.api.calls), 2)
        for job in self.svc.jobs():
            self.assertEqual(job['state'], 'scheduled')
            self.assertAlmostEqual(job['run_at'], datetime.fromisoformat(target).timestamp(), places=3)

    def test_changed_file_blocks_both_platforms(self):
        review = self.publisher.prepare(self.items)
        self.cover.write_bytes(b'changed')
        with self.assertRaises(plugin.UserError):
            self.confirm(review)
        self.assertTrue(all(j['state'] == 'ready' for j in self.svc.jobs()))

    def test_changed_manifest_blocks_both_platforms(self):
        review = self.publisher.prepare(self.items)
        job_id = review['items'][1]['job_id']
        import json
        m = self.svc.job(job_id)['manifest']; m['description'] = '未经确认的文案'
        with self.svc.db() as db:
            db.execute('UPDATE jobs SET manifest=? WHERE id=?', (json.dumps(m), job_id))
        with self.assertRaises(plugin.UserError):
            self.confirm(review)
        self.assertFalse(any(path.endswith('/approve') for path, _ in self.api.calls))

    def test_one_disconnected_platform_does_not_partially_publish(self):
        self.api.connections['dy']['connected'] = False
        review = self.publisher.prepare(self.items)
        with self.assertRaises(plugin.UserError):
            self.confirm(review)
        self.assertFalse(any(path.endswith('/approve') for path, _ in self.api.calls))

    def test_naive_or_expired_schedule_is_rejected(self):
        for value in ('2027-01-01T20:00:00', '2020-01-01T20:00:00+08:00', '明晚八点'):
            with self.assertRaises(plugin.UserError):
                self.publisher.prepare(self.items, value)
        self.assertEqual(self.svc.jobs(), [])

    def test_ambiguous_authorization_is_never_replayed(self):
        review = self.publisher.prepare(self.items)
        original = self.api.post
        def lost_ack(path, data):
            if path.endswith('/approve'):
                raise plugin.UserError('回执不明')
            return original(path, data)
        self.api.post = lost_ack
        with self.assertRaises(plugin.UserError):
            self.confirm(review)
        self.api.post = original
        with self.assertRaises(plugin.UserError):
            self.confirm(review)
        self.assertFalse(any(path.endswith('/approve') for path, _ in self.api.calls))

    def test_cancel_does_not_delete_sources(self):
        review = self.publisher.prepare(self.items)
        self.publisher.cancel(review['review_id'])
        self.assertTrue(all(j['state'] == 'cancelled' for j in self.svc.jobs()))
        self.assertTrue(self.video.is_file()); self.assertTrue(self.cover.is_file())


if __name__ == '__main__':
    unittest.main()
