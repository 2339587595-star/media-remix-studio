"""Offline tests: no live database writes, model calls, rendering or restarts."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from request_context import scoped_catalog, once_contract


def asset(aid, **payload):
    return {'id': aid, 'name': aid, 'kind': 'video', 'payload': payload}


class ContextTests(unittest.TestCase):
    def scope(self, catalog, state, prompt='', extra=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'all.json'
            scoped = scoped_catalog(catalog, state, prompt, 'current', path, extra)
            full = json.loads(path.read_text(encoding='utf8'))
        return scoped, full

    def test_current_media_dependencies_and_named_music_survive(self):
        catalog = {'assets': [
            asset('movie', project_id='current'), asset('mix', project_id='current'),
            asset('voice', source_asset='source', episode=3),
            asset('source', episode=3, source_in=10),
            asset('ep3', episode=3, original=True),
            asset('processed', source_asset='voice'), asset('bgm'),
            asset('wanted_song', song_title='爱殇演唱版'),
            asset('unrelated', project_id='another'), asset('ep4', episode=4, original=True),
            asset('legacy_audio'),
        ], 'clips': [{'clip_id': 'S01', 'original_asset': 'source', 'subtitles': []}]}
        state = {'clips': [{'asset_id': 'movie'}], 'bgm': {'asset_id': 'bgm'},
                 'voices': [{'asset_id': 'voice'}]}
        previous = copy.deepcopy((catalog, state))
        scoped, full = self.scope(catalog, state, '换成爱殇演唱版', {'voices': [{'asset_id': 'legacy_audio'}]})
        ids = {a['id'] for a in scoped['assets']}
        self.assertEqual(ids, {'movie', 'mix', 'voice', 'source', 'ep3', 'processed', 'bgm', 'wanted_song', 'legacy_audio'})
        self.assertEqual((catalog, state), previous)
        self.assertEqual(full, catalog)  # Omitted assets remain fully retrievable.

    def test_same_file_different_windows_and_adjacent_clips_are_kept(self):
        assets = [asset('a', path='ep.mp4', source_in=0, source_out=2),
                  asset('b', path='ep.mp4', source_in=8, source_out=12)]
        clips = [{'clip_id': 'S01', 'original_asset': 'a', 'subtitles': []},
                 {'clip_id': 'S02', 'original_asset': 'b', 'subtitles': []}]
        scoped, _ = self.scope({'assets': assets, 'clips': clips}, {})
        self.assertEqual(scoped['assets'], assets)
        self.assertEqual([c['clip_id'] for c in scoped['clips']], ['S01', 'S02'])

    def test_subtitles_dedup_only_exact_records_without_truncation(self):
        row = {'episode': 3, 'start': 1, 'end': 2, 'text': '大爷', 'speaker': '待核', 'status': '待核'}
        other = {**row, 'speaker': '兰香', 'status': 'confirmed'}
        many = [{**row, 'start': i + 10} for i in range(500)]
        catalog = {'assets': [], 'clips': [
            {'clip_id': 'S01', 'subtitles': [row, row, other]},
            {'clip_id': 'S02', 'subtitles': [row]}],
            'subtitle_context': [row, other, *many]}
        scoped, full = self.scope(catalog, {})
        self.assertEqual(len(scoped['subtitle_records']), 502)
        self.assertEqual(scoped['clips'][0]['subtitle_ids'], ['sub_1', 'sub_2'])
        self.assertEqual(scoped['clips'][1]['subtitle_ids'], ['sub_1'])
        self.assertEqual(full, catalog)

    def test_unmapped_clip_still_keeps_its_current_asset_and_fallback(self):
        catalog = {'assets': [asset('baked'), asset('other')], 'clips': []}
        scoped, full = self.scope(catalog, {'clips': [{'asset_id': 'baked'}]})
        self.assertEqual([a['id'] for a in scoped['assets']], ['baked'])
        self.assertEqual(len(full['assets']), 2)
        self.assertIn('不是素材白名单', scoped['on_demand_sources']['instruction'])

    def test_explicit_asset_id_uses_boundaries(self):
        catalog = {'assets': [asset('voice_a'), asset('voice_a2')]}
        scoped, _ = self.scope(catalog, {}, '使用 voice_a2。')
        # IDs and names must not match an identifier prefix.
        self.assertEqual({'voice_a2'}, {a['id'] for a in scoped['assets']})

    def test_contract_present_once_for_new_and_saved_requests(self):
        contract = '\n固定执行协议\n'
        self.assertEqual(once_contract('返修意见' + contract, contract), '返修意见' + contract)
        self.assertEqual(once_contract('旧请求', contract), '旧请求' + contract)

    def test_baked_movie_brings_source_ledger_and_registered_original(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            ledger = {'segments': [{'asset': str(root/'ep38.mp4'), 'source_in': 807.4, 'source_out': 814.4}]}
            (root/'全图层来源账本.json').write_text(json.dumps(ledger), encoding='utf8')
            catalog = {'assets': [asset('movie', path=str(root/'cut.mp4')),
                                  asset('original', path=str(root/'ep38.mp4'))]}
            result = scoped_catalog(catalog, {'clips': [{'asset_id': 'movie'}]}, '', 'current', root/'full.json')
            self.assertEqual({a['id'] for a in result['assets']}, {'movie', 'original'})
            self.assertEqual(result['source_documents'][0]['data'], ledger)


if __name__ == '__main__':
    unittest.main()
