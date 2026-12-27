import sys,json,copy,hashlib,sqlite3,time
from pathlib import Path
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import DATA
from requests_bundle import compile_request,context_catalog
from domain import normalize
import storage as db

def api(path,body=None):
    with urlopen(Request('http://127.0.0.1:13214'+path,data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,headers={'Content-Type':'application/json','X-Workbench':'1'}),timeout=45) as r:return json.load(r)

original=api('/api/project?id=lanxiang_r06');signature=hashlib.sha256(db.dumps(original['version']['snapshot']).encode()).hexdigest()
state=copy.deepcopy(original['version']['snapshot'])
state['instruction_notes']={'revision':'只保留当前镜头方案，不改变顺序、源范围或速度；关闭旧完整混音，按照现有演员短原声重排对白；音乐仅用所选35秒音源循环覆盖全片，并以真实音乐重音对齐婚礼巴掌。','music':'BGM保持原速，覆盖新增镜头；台词保持原速、跟随所属镜头，不要求本轮去噪。'}
state['clip_instructions']={}
p=api('/api/projects',{'source_project':'lanxiang_r06','source_version':original['current_version'],'state':state,'name':'联调 · 整片Codex一次执行（保留用户版本）'})
bundle=api('/api/compile-request',{'version_id':p['current_version']})
assert '关闭旧完整混音' in bundle['prompt'] and len(bundle['requirements'])>=4
catalog=context_catalog(state,'三妹妹');assert any('三妹妹' in r['text'] for r in catalog['subtitle_context'])
jobs=[api('/api/shot-preview',{'version_id':p['current_version']})['task_id'],api('/api/codex-edit',{'version_id':p['current_version']})['task_id']]
out={'project':p['id'],'tasks':[],'user_version':original['current_version']};deadline=time.monotonic()+1200
while time.monotonic()<deadline:
    rows={t['id']:t for t in api('/api/tasks')['tasks'] if t['id'] in jobs}
    if len(rows)==2 and all(t['status'] in ('completed','failed','cancelled') for t in rows.values()):break
    time.sleep(1)
for ident in jobs:
    t=rows[ident];print(json.dumps({'role':t['role'],'status':t['status'],'error':t['error'],'id':ident},ensure_ascii=False),flush=True)
    out['tasks'].append(t)
out['source_preserved']=api('/api/project?id=lanxiang_r06')['current_version']==original['current_version'] and hashlib.sha256(db.dumps(db.version(original['current_version'])['snapshot']).encode()).hexdigest()==signature
assert out['source_preserved']
(DATA/'request_flow_receipt.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
assert all(t['status']=='completed' for t in out['tasks']),out['tasks'][-1].get('error')
result=json.loads(out['tasks'][-1]['result']);updated=db.version(result['version_id'])['snapshot']
assert updated['audio_mode']=='rebuild' and len(updated['voices'])>=3 and updated['markers']
assert [(c['id'],c['source_in'],c['source_out'],c['speeds']) for c in updated['clips']]==[(c['id'],c['source_in'],c['source_out'],c['speeds']) for c in state['clips']]
print('ONE REAL CODEX TURN -> REBUILT AUDIO -> NATIVE EXPORT PASSED',flush=True)
