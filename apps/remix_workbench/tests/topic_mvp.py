"""One final, real end-to-end confirmation of the new-theme MVP."""
import sys,json,time,hashlib
from pathlib import Path
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import DATA
from media import probe
import storage as db

def api(path,body=None):
    with urlopen(Request('http://127.0.0.1:13214'+path,data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,headers={'Content-Type':'application/json','X-Workbench':'1'}),timeout=45) as r:return json.load(r)

original=api('/api/project?id=lanxiang_r06');source=original['current_version'];before=db.version(source)
result=api('/api/create-topic',{'source_version':source,'requirements':{'character':'兰香','theme':'功能联调：仅从原剧选几段兰香动态人物镜头，按画面气场由弱到强顺序形成8秒粗剪；这不是原视频返修。','duration':8,'style':'最简动态人物混剪','character_mode':'single'},'instruction_notes':{'dialogue':'本次功能联调不加台词，不生成旁白。','music':'使用所选独立BGM铺满8秒，不变速，结尾淡出；不要反复检查和打磨。'},'bgm_asset_id':before['snapshot']['bgm']['asset_id']})
db.execute('UPDATE projects SET name=? WHERE id=?',('联调 · 人物主题自动粗剪（非用户新成片）',result['project_id']))
initial=db.version(result['version_id']);assert initial['snapshot']['clips']==[] and initial['preview'] is None
deadline=time.monotonic()+1260
while time.monotonic()<deadline:
    task=next(t for t in api('/api/tasks')['tasks'] if t['id']==result['task_id'])
    if task['status'] in ('completed','failed','cancelled'):break
    time.sleep(2)
preserved=db.version(source)==before
receipt={'task':task,'source_version':source,'source_preserved':preserved,'project':result['project_id']}
(DATA/'topic_mvp_receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'role':task['role'],'status':task['status'],'error':task['error'],'source_preserved':preserved},ensure_ascii=False),flush=True)
assert task['status']=='completed',task['error']
output=json.loads(task['result']);state=db.version(output['version_id'])['snapshot'];info=probe(output['file'])
assert state['clips'] and state['audio_mode']=='rebuild' and not state.get('mix_asset')
assert all(db.asset(c['asset_id'])['payload'].get('original') for c in state['clips'])
assert info['frames']==state['total_frames'] and preserved
print(json.dumps({'passed':True,'clips':len(state['clips']),'duration':state['duration'],'file':output['file']},ensure_ascii=False),flush=True)
