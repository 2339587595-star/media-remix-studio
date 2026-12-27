import copy
import json
import sys
import time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import DATA
from media import probe

BASE='http://127.0.0.1:13214'
def api(path,body=None):
    request=Request(BASE+path,data=json.dumps(body,ensure_ascii=False).encode('utf-8') if body is not None else None,headers={'Content-Type':'application/json','X-Workbench':'1'})
    with urlopen(request,timeout=45) as response:
        return json.load(response)

result={'started':time.time(),'tests':[],'render_tasks':[],'codex_tasks':[]}
for project_id in ['qiu_bu_de_v13','lanxiang_r06']:
    baseline=api('/api/version?id='+project_id+'_baseline')
    api('/api/select-version',{'version_id':baseline['id']})
    state=copy.deepcopy(baseline['snapshot'])
    state['clips'][1],state['clips'][2]=state['clips'][2],state['clips'][1]
    c=state['clips'][2]
    length=c['source_out']-c['source_in']
    c['speeds']=[{'start':0,'end':1,'rate':1},{'start':1,'end':length,'rate':.75}]
    modified=api('/api/versions',{'base_version':baseline['id'],'state':state,'label':'联调样本 · 重排与分段0.75倍（非成片返修）'})
    assert modified['snapshot']['bgm']==baseline['snapshot']['bgm']
    assert modified['preview'] is None and modified['status']=='pending'
    try:
        urlopen(BASE+'/api/preview?id='+modified['id'])
        raise AssertionError('Pending version incorrectly returned an old movie')
    except HTTPError as ex:
        assert ex.code==409
    result['tests'].append({'project':project_id,'case':'pending preview and inherited audio','passed':True})
    render=api('/api/render',{'version_id':modified['id']})
    result['render_tasks'].append({'task_id':render['task_id'],'version':modified['id'],'project':project_id,'expected_frames':modified['snapshot']['total_frames'],'kind':'modified'})
    task=api('/api/tasks',{'version_id':baseline['id'],'role':'编导' if project_id=='qiu_bu_de_v13' else '音乐','prompt':'这是工作台真实联调。根据给出的实际项目数据，用不超过100字说明：基准版是什么、完整混音是否可以当作单独BGM调整、旧任务应否覆盖新版。不要运行命令，不要重做视频。'})
    result['codex_tasks'].append(task['task_id'])
    # Confirm stale submissions cannot overwrite the current version.
    try:
        api('/api/versions',{'base_version':baseline['id'],'state':state,'label':'must fail'})
        raise AssertionError('Stale version accepted without explicit branch')
    except HTTPError as ex:
        assert ex.code==400
    api('/api/select-version',{'version_id':baseline['id']})
    restored=api('/api/versions',{'base_version':baseline['id'],'state':baseline['snapshot'],'label':'联调样本 · 原版参数重建（非成片返修）'})
    render=api('/api/render',{'version_id':restored['id']})
    result['render_tasks'].append({'task_id':render['task_id'],'version':restored['id'],'project':project_id,'expected_frames':baseline['snapshot']['total_frames'],'kind':'rebuild'})
    api('/api/select-version',{'version_id':baseline['id']})
    print(json.dumps({'submitted':project_id,'renders':2,'codex':1},ensure_ascii=False),flush=True)

required={t['task_id'] for t in result['render_tasks']}|set(result['codex_tasks'])
last={}
deadline=time.monotonic()+900
while time.monotonic()<deadline:
    rows=api('/api/tasks')['tasks'];current={t['id']:t for t in rows if t['id'] in required}
    for ident,t in current.items():
        key=(t['status'],t['phase'])
        if last.get(ident)!=key:
            print(json.dumps({'task':ident,'role':t['role'],'status':t['status'],'phase':t['phase'],'error':t.get('error')},ensure_ascii=False),flush=True)
            last[ident]=key
    if len(current)==len(required) and all(t['status'] in ('completed','failed','cancelled') for t in current.values()):
        break
    time.sleep(2)
result['tasks']=[{k:t[k] for k in ('id','role','status','phase','error','result','thread_id','version_id')} for t in current.values()]
result['all_completed']=all(t['status']=='completed' for t in current.values()) and len(current)==len(required)
result['finished']=time.time()
DATA.joinpath('integration_receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'all_completed':result['all_completed'],'seconds':result['finished']-result['started'],'receipt':str(DATA/'integration_receipt.json')},ensure_ascii=False),flush=True)
if not result['all_completed']:
    sys.exit(1)
