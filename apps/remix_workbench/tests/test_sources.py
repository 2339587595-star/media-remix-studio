import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import storage as db
from domain import normalize
from sources import original_source


class OriginalSourceTests(unittest.TestCase):
    def setUp(self):
        self.base = db.version('lanxiang_r06_baseline')['snapshot']

    def test_conversion_preserves_order_duration_and_audio(self):
        for clip in self.base['clips']:
            source = original_source(clip)
            draft = copy.deepcopy(self.base)
            draft['clips'] = [source['clip'] if c['id']==clip['id'] else c for c in draft['clips']]
            updated = normalize(draft)
            self.assertEqual(updated['total_frames'], self.base['total_frames'])
            self.assertEqual([c['id'] for c in updated['clips']], [c['id'] for c in self.base['clips']])
            self.assertEqual(updated['mix_asset'], self.base['mix_asset'])
            self.assertTrue(source['is_original'])
            self.assertGreater(source['duration'], source['clip']['source_out'] + 1)

    def test_extend_current_source_not_neighbor(self):
        draft = copy.deepcopy(self.base)
        selected = original_source(draft['clips'][1])['clip']
        selected['source_out'] += .5
        selected['speeds'] = [{'start':0, 'end':selected['source_out']-selected['source_in'], 'rate':1}]
        draft['clips'][1] = selected
        updated = normalize(draft)
        self.assertAlmostEqual(updated['clips'][1]['source_in'], 487)
        self.assertAlmostEqual(updated['clips'][1]['source_out'], 489.7)
        self.assertEqual(updated['clips'][1]['asset_id'], 'lx_S02_original')
        self.assertEqual(updated['clips'][2]['asset_id'], self.base['clips'][2]['asset_id'])
        self.assertEqual(updated['clips'][2]['source_in'], self.base['clips'][2]['source_in'])
        self.assertEqual(updated['clips'][1]['duration_frames'], 81)

    def test_trimmed_baked_range_maps_to_same_episode_and_repeated_conversion_is_idempotent(self):
        selected = copy.deepcopy(self.base['clips'][1])
        selected['source_in'] += .5
        length = selected['source_out']-selected['source_in']
        selected['speeds'] = [{'start':0, 'end':length, 'rate':1}]
        converted = original_source(selected)['clip']
        expected = 487 + .5*2.2/(65/30)
        self.assertAlmostEqual(converted['source_in'], expected)
        self.assertEqual(original_source(converted)['clip'], converted)

    def test_saved_baseline_unchanged(self):
        before = json.dumps(self.base, sort_keys=True)
        source = original_source(self.base['clips'][1])
        source['clip']['source_in'] -= 1
        self.assertEqual(json.dumps(db.version('lanxiang_r06_baseline')['snapshot'],sort_keys=True), before)

    def test_initial_reference_survives_edits_and_restores_original_speed(self):
        for anchor in self.base['clips']:
            original = original_source(anchor)
            edited = copy.deepcopy(original['clip'])
            edited['source_in'] -= .5
            edited['source_out'] += 1
            edited['speeds'] = [{'start':0,'end':edited['source_out']-edited['source_in'],'rate':1}]
            result = original_source(edited)
            self.assertEqual(result['original_range'], original['original_range'])
            self.assertEqual(result['original_clip']['speeds'], original['original_clip']['speeds'])
            self.assertNotEqual(result['clip']['source_in'], result['original_clip']['source_in'])
            draft = copy.deepcopy(self.base)
            draft['clips'] = [result['original_clip'] if c['id']==anchor['id'] else c for c in draft['clips']]
            self.assertEqual(normalize(draft)['total_frames'], self.base['total_frames'])


if __name__=='__main__':
    unittest.main(verbosity=2)
