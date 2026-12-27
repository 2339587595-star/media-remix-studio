import copy
import hashlib
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import storage as db
from domain import normalize
from effects import MANIFEST, properties, preview_state, library

class EffectTests(unittest.TestCase):
    def test_only_implemented_processors_are_callable(self):
        data=library()
        self.assertEqual(len(data['tutorials']),12)
        self.assertEqual({p['id'] for p in data['processors']},{'fade','color-reveal','water-reflection'})
        with self.assertRaises(ValueError): properties('petal-disappear',{})
        for value in [21,-1,float('nan'),'4',True]:
            with self.assertRaises(ValueError): properties('water-reflection',{'ripplePixels':value})
        with self.assertRaises(ValueError): properties('color-reveal',{'edgeLine':'false'})
        with self.assertRaises(ValueError): properties('color-reveal',{'path':'arbitrary-file'})

    def test_study_sources_remain_unchanged(self):
        for effect in MANIFEST['processors']:
            text=Path(effect['original_source']).read_text(encoding='utf8')
            self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),effect['original_sha256'])

    def test_preview_follows_playback_time_across_speed_split(self):
        state=copy.deepcopy(db.version('lanxiang_r06_baseline')['snapshot'])
        c=state['clips'][2];length=c['source_out']-c['source_in'];original_in=c['source_in']
        c['speeds']=[{'start':0,'end':1,'rate':.5},{'start':1,'end':length,'rate':1}]
        state=normalize(state);before=copy.deepcopy(state)
        preview,context=preview_state(state,c['id'],1.5,2.5,'color-reveal',{'edgeLine':False})
        self.assertEqual(preview['total_frames'],30)
        self.assertEqual(len(preview['clips'][0]['parts']),2)
        self.assertAlmostEqual(preview['clips'][0]['source_in'],original_in+.75)
        self.assertAlmostEqual(preview['clips'][0]['source_out'],original_in+1.5)
        self.assertEqual(context['offset_frames'],45)
        self.assertEqual(context['original_frames'],before['clips'][2]['duration_frames'])
        self.assertEqual(state,before)

    def test_saved_effect_survives_speed_change_and_cleans_up_deleted_clip(self):
        state=copy.deepcopy(db.version('lanxiang_r06_baseline')['snapshot']);c=state['clips'][2]
        state['effects']=[{'clip_id':c['id'],'effect_id':'water-reflection','properties':{'ripplePixels':7}}]
        c['speeds'][0]['rate']=.75
        result=normalize(state)
        self.assertEqual(result['effects'][0]['properties']['ripplePixels'],7)
        self.assertGreater(result['clips'][2]['duration_frames'],119)
        result['clips']=[p for p in result['clips'] if p['id']!=c['id']]
        self.assertEqual(normalize(result)['effects'],[])

if __name__=='__main__': unittest.main(verbosity=2)
