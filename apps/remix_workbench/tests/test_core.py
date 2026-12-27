import copy
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from domain import normalize,differences
from config import WORKSPACE
from media import digest
import storage as db

class DomainTests(unittest.TestCase):
    def setUp(self):
        self.base=db.version('lanxiang_r06_baseline')['snapshot']

    def test_baselines_match_real_frame_counts(self):
        for ident,frames in [('lanxiang_r06_baseline',1550),('qiu_bu_de_v13_baseline',1976)]:
            state=normalize(db.version(ident)['snapshot'])
            self.assertEqual(state['total_frames'],frames)
            self.assertEqual(sum(c['duration_frames'] for c in state['clips']),frames)

    def test_multiple_speed_segments_ripple_in_frames(self):
        s=copy.deepcopy(self.base);c=s['clips'][1];c['speeds']=[{'start':0,'end':1,'rate':1},{'start':1,'end':c['source_out']-c['source_in'],'rate':.75}]
        result=normalize(s)
        self.assertEqual(result['clips'][1]['duration_frames'],77)
        self.assertEqual(result['clips'][2]['start_frame'],124)
        self.assertEqual(result['total_frames'],1562)
        self.assertEqual(result['mix_asset'],self.base['mix_asset'])
        self.assertEqual(result['bgm'],self.base['bgm'])

    def test_overlap_gap_and_out_of_range_are_rejected(self):
        for speeds in [[{'start':0,'end':1.2,'rate':1},{'start':1,'end':2.2,'rate':1}],[{'start':0,'end':1,'rate':1},{'start':1.2,'end':2.2,'rate':1}],[{'start':0,'end':2.4,'rate':1}],[{'start':0,'end':2.2,'rate':0}]]:
            s=copy.deepcopy(self.base);s['clips'][1]['speeds']=speeds
            with self.assertRaises(ValueError):normalize(s)

    def test_snapshot_does_not_mutate_parent(self):
        serialized=json.dumps(self.base,sort_keys=True)
        result=normalize(self.base);result['clips'].reverse()
        self.assertEqual(json.dumps(self.base,sort_keys=True),serialized)

    def test_original_movie_hashes_are_unchanged(self):
        for row in db.query('SELECT payload FROM projects'):
            p=json.loads(row['payload'])
            self.assertEqual(digest(p['source_movie']),p['baseline_hash'])

    def test_mapped_dialogue_time_not_official_unmapped_time(self):
        rows=db.query("SELECT * FROM source_dialogue_fts WHERE episode=1 AND text='他们林家是江南的名门望族' LIMIT 1")
        self.assertTrue(rows)
        self.assertAlmostEqual(float(rows[0]['start']),230.301,places=3)

if __name__=='__main__':unittest.main(verbosity=2)
