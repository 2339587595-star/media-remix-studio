import copy
import json
import sys
import time
from pathlib import Path
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import DATA
from media import probe,digest

BASE='http://127.0.0.1:13214'
def api(path,body=None):
    with urlopen(Request(BASE+path,data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,headers={'Content-Type':'application/json','X-Workbench':'1'}),timeout=45) as response:
        return json.load(response)

def wait(ident):
    deadline=time.monotonic()+600
    while time.monotonic()<deadline:
        row=next(t for t in api('/api/tasks')['tasks'] if t['id']==ident)
        if row['status'] in ('completed','failed','cancelled'):
            assert row['status']=='completed',(row['id'],row['error'])
            return row
        time.sleep(1)
    raise TimeoutError(ident)

def run():
    result={'tasks':[],'projects':[],'checks':[],'actual_listening':False,'aesthetic_acceptance':False}
    data=api('/api/effect-library');assert len(data['tutorials'])==12 and len(data['processors'])==3
    for project_id in ('qiu_bu_de_v13','lanxiang_r06'):
        project=api('/api/project?id='+project_id)
        base=api('/api/version?id='+project_id+'_baseline')
        source=project['payload']['source_movie'];original_hash=digest(source)
        clip=next(c for c in base['snapshot']['clips'][2:] if c['duration_frames']>=75)
        tasks=[]
        for effect_id,properties in [('color-reveal',{'edgeLine':False}),('water-reflection',{'ripplePixels':8})]:
            task=api('/api/effect-preview',{'version_id':base['id'],'clip_id':clip['id'],'start':0,'end':min(2.4,clip['duration_frames']/30),'effect_id':effect_id,'properties':properties})
            tasks.append(task['task_id'])
        state=copy.deepcopy(base['snapshot'])
        c=next(c for c in state['clips'] if c['id']==clip['id']);length=c['source_out']-c['source_in']
        c['speeds']=[{'start':0,'end':1,'rate':.5},{'start':1,'end':length,'rate':1}]
        state['effects']=[{'clip_id':clip['id'],'effect_id':'color-reveal','properties':{'edgeLine':False}},
            {'clip_id':state['clips'][-1]['id'],'effect_id':'water-reflection','properties':{'ripplePixels':5}}]
        new=api('/api/projects',{'source_project':project_id,'source_version':base['id'],'state':state,'name':'联调 · 学习库特效 '+project_id+'（非成片返修）'})
        result['projects'].append({'id':new['id'],'version':new['version']['id'],'effect_clip':clip['id']})
        tasks.append(api('/api/effect-preview',{'version_id':new['version']['id'],'clip_id':clip['id'],'start':1.5,'end':2.5,'effect_id':'color-reveal','properties':{'edgeLine':False}})['task_id'])
        tasks.append(api('/api/render',{'version_id':new['version']['id']})['task_id'])
        for ident in tasks:
            row=wait(ident);details=json.loads(row['result']);path=Path(details['file']);info=probe(path)
            assert path.is_file() and path.stat().st_size>1000
            if row['role']=='局部特效':
                expected=round((row['payload']['end']-row['payload']['start'])*30)
            else:expected=new['version']['snapshot']['total_frames']
            assert info['frames']==expected,(info,expected)
            assert details['native']['effects']['items']
            result['tasks'].append({'id':ident,'role':row['role'],'payload':row['payload'],'output':str(path),'frames':info['frames'],'native':details['native']})
            print(json.dumps({'task':ident,'status':row['status'],'frames':info['frames']},ensure_ascii=False),flush=True)
        assert digest(source)==original_hash
        assert api('/api/project?id='+project_id)['current_version']==project['current_version']
        result['checks'].append({'case':project_id+' original movie and selected version preserved','passed':True,'hash':original_hash})
    result['passed']=True
    (DATA/'effect_integration_receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return result

if __name__=='__main__':
    print(json.dumps({'passed':run()['passed']},ensure_ascii=False))
