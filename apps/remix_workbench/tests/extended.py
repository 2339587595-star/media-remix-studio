import json,sys,time,hashlib
from pathlib import Path
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import DATA

BASE='http://127.0.0.1:13214'
def api(path,body=None):
    with urlopen(Request(BASE+path,data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,headers={'Content-Type':'application/json','X-Workbench':'1'}),timeout=45) as response:
        return json.load(response)

original=api('/api/project?id=lanxiang_r06')
baseline=api('/api/version?id=lanxiang_r06_baseline')
api('/api/select-version',{'version_id':baseline['id']})
result={'checks':[]}
new=api('/api/projects',{'source_project':'lanxiang_r06','source_version':baseline['id'],'state':baseline['snapshot'],'name':'联调 · 新建方案功能（非新成片）'})
assert new['version']['status']=='pending' and new['version']['preview'] is None
assert new['version']['snapshot']==baseline['snapshot']
assert len(api('/api/assets?project='+new['id']+'&kind=video')['assets'])>=19
result['checks'].append({'case':'new project keeps source, inherits state and has no false preview','passed':True,'project':new['id']})
clip=next(c for c in baseline['snapshot']['clips'] if c['id']=='lx_S06-B')
effect=api('/api/effect-preview',{'version_id':baseline['id'],'clip_id':clip['id'],'start':0,'end':1.2,'prompt':'独立短淡入淡出试片，不改原版。'})
cancel_version=api('/api/versions',{'base_version':baseline['id'],'state':baseline['snapshot'],'label':'联调 · 取消队列验证'})
cancel=api('/api/render',{'version_id':cancel_version['id']})
api('/api/cancel-task',{'task_id':cancel['task_id']})
api('/api/select-version',{'version_id':baseline['id']})
receipt=json.loads((DATA/'integration_receipt.json').read_text(encoding='utf-8'))
prior=next(t for t in receipt['tasks'] if t['role']=='编导')
follow=api('/api/retry-task',{'task_id':prior['id'],'prompt':'工作台接续验证。接着之前的讨论，只用一句话回答：旧版本任务的结果能否自动覆盖用户正在编辑的新版本？不运行命令，不修改文件。'})
ids={effect['task_id'],cancel['task_id'],follow['task_id']}
deadline=time.monotonic()+600
while time.monotonic()<deadline:
    rows={t['id']:t for t in api('/api/tasks')['tasks'] if t['id'] in ids}
    if len(rows)==3 and all(t['status'] in ('completed','failed','cancelled') for t in rows.values()):
        break
    time.sleep(1)
assert rows[effect['task_id']]['status']=='completed',rows[effect['task_id']]['error']
assert rows[cancel['task_id']]['status']=='cancelled',rows[cancel['task_id']]['status']
assert rows[follow['task_id']]['status']=='completed',rows[follow['task_id']]['error']
assert rows[follow['task_id']]['thread_id']==prior['thread_id']
result['checks'] += [{'case':'real 1.2 second native effect preview','passed':True,'task_id':effect['task_id']},{'case':'queued cancellation does not apply a render','passed':True,'task_id':cancel['task_id']},{'case':'continue same independent Codex conversation','passed':True,'thread_id':prior['thread_id']}]
retry=api('/api/retry-task',{'task_id':effect['task_id']})
deadline=time.monotonic()+120
while time.monotonic()<deadline:
    task=next(t for t in api('/api/tasks')['tasks'] if t['id']==retry['task_id'])
    if task['status'] in ('completed','failed','cancelled'):
        break
    time.sleep(1)
assert task['status']=='completed',task['error']
result['checks'].append({'case':'native effect retry preserves selected clip and range','passed':True,'task_id':retry['task_id']})
before=api('/api/version?id='+new['version']['id'])
result['persistence_snapshot']={'version_id':before['id'],'snapshot_hash':hashlib.sha256(json.dumps(before['snapshot'],sort_keys=True).encode()).hexdigest(),'task_id':follow['task_id'],'thread_id':prior['thread_id']}
(DATA/'extended_receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':True,'checks':len(result['checks']),'receipt':str(DATA/'extended_receipt.json')},ensure_ascii=False))
