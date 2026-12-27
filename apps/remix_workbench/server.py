import base64
import json
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
from config import ROOT, DATA, PORT, CODEX_MODEL, CODEX_EFFORT, CODEX_LOCKED, CODEX_POLICY_VERSION, PLANNING_CONCURRENCY, allowed_file
from domain import normalize, differences
from media import probe, thumbnail, waveform
from seed import seed
from effects import library as effect_library, register_library, properties as effect_properties, preview_state
from jobs import enqueue_render, enqueue_codex, create_task, WRITER, PLANNERS, render_worker, CANCELLED
from requests_bundle import compile_request
import storage as db

def project(ident):
    rows=db.query('SELECT * FROM projects WHERE id=?',(ident,))
    if not rows:
        raise ValueError('项目不存在')
    row=db.load(rows[0],'payload')
    row['version']=db.version(row['current_version'])
    labels=[];ancestor=row['version']
    if not ancestor['snapshot'].get('instruction_notes'):
        for _ in range(50):
            label=ancestor['label'].rsplit(' · ',1)[0]
            if re.search('字幕|原声|台词|BGM|音乐',label) and label not in labels:labels.insert(0,label)
            if not ancestor['parent_id']:break
            ancestor=db.version(ancestor['parent_id'])
    row['legacy_request']='\n'.join(labels) or None
    row['versions']=db.query('SELECT id,parent_id,label,created,status,changes FROM versions WHERE project_id=? ORDER BY created DESC',(ident,))
    for version in row['versions']:
        version['changes']=json.loads(version['changes'])
    return row

def new_version(body):
    with db.LOCK:
        return _new_version(body)

def _new_version(body):
    parent=db.version(body['base_version'])
    p=project(parent['project_id'])
    if p['current_version']!=parent['id'] and not body.get('branch'):
        raise ValueError('当前版本已改变，请刷新或明确从旧版本创建分支')
    state=normalize(body['state'])
    for clip in state['clips']:
        info=db.asset(clip['asset_id'])
        if info['kind']!='video':
            raise ValueError('镜头必须使用已登记视频')
        limit=info['payload'].get('duration')
        if limit is not None and clip['source_out']>limit+.001:
            raise ValueError('裁取范围超出源素材时长')
        allowed_file(info['payload']['path'])
    ident=db.uid('v')
    db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,parent['project_id'],parent['id'],body.get('label') or '局部返修 '+db.now()[11:19],db.now(),'pending',None,db.dumps(state),db.dumps(differences(parent['snapshot'],state)),None))
    db.execute('UPDATE projects SET current_version=? WHERE id=?',(ident,parent['project_id']))
    return db.version(ident)

class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'

    def log_message(self,*_):
        pass

    def json(self,value,status=200):
        data=db.dumps(value).encode('utf-8')
        self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)

    def file(self,path):
        path=Path(path)
        size=path.stat().st_size
        start,end=0,size-1
        code=200
        if self.headers.get('Range'):
            match=re.fullmatch(r'bytes=(\d*)-(\d*)',self.headers['Range'])
            if not match or not any(match.groups()):
                return self.range_error(size)
            if not match[1]:
                start=max(0,size-int(match[2]))
            else:
                start=int(match[1]);end=min(size-1,int(match[2])) if match[2] else size-1
            if start>=size or end<start:
                return self.range_error(size)
            code=206
        self.send_response(code)
        self.send_header('Content-Type',mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1));self.send_header('Cache-Control','no-cache')
        if code==206:
            self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        if self.command=='HEAD':
            return
        try:
            with path.open('rb') as stream:
                stream.seek(start);left=end-start+1
                while left:
                    chunk=stream.read(min(left,256*1024))
                    if not chunk:
                        break
                    self.wfile.write(chunk);left-=len(chunk)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            pass

    def range_error(self,size):
        self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.send_header('Content-Length','0');self.end_headers()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            url=urlparse(self.path);route=url.path;q={k:v[0] for k,v in parse_qs(url.query).items()}
            if route=='/api/bootstrap':
                return self.json({'projects':db.query('SELECT id,name,current_version FROM projects'),'consensus':db.query("SELECT value FROM settings WHERE key='consensus'")[0]['value'],'connected':{'codex':True,'chatcut':'已配置本地 MCP'},'codex_policy':{'model':CODEX_MODEL,'effort':CODEX_EFFORT,'locked':CODEX_LOCKED,'fallback':False,'policy_version':CODEX_POLICY_VERSION},'planning_concurrency':PLANNING_CONCURRENCY,'counts':db.query('SELECT kind,count(*) AS count FROM assets GROUP BY kind')})
            if route=='/api/models':
                from bridge import model_catalog
                return self.json({'models':model_catalog(),'locked':CODEX_LOCKED})
            if route=='/api/project':
                return self.json(project(q['id']))
            if route=='/api/version':
                return self.json(db.version(q['id']))
            if route=='/api/assets':
                assets=[db.load(r,'payload') for r in db.query('SELECT * FROM assets')]
                kind=q.get('kind');keyword=q.get('q','').lower();pid=q.get('project')
                template=project(pid)['payload'].get('source_template') if pid else None
                assets=[a for a in assets if (not kind or a['kind']==kind) and (not keyword or keyword in db.dumps(a).lower()) and (not pid or not a['payload'].get('project_id') or a['payload']['project_id'] in (pid,template))]
                return self.json({'assets':assets})
            if route=='/api/effect-library':
                return self.json(effect_library())
            if route=='/api/dialogues':
                keyword=q.get('q','').strip()
                if not keyword:
                    return self.json({'rows':[]})
                return self.json({'rows':db.query('SELECT episode,start,end,text,source,speaker,status FROM source_dialogue_fts WHERE text LIKE ? LIMIT 60',('%'+keyword+'%',)),'note':'使用已有原片映射；保留定位与角色待核状态'})
            if route=='/api/tasks':
                rows=db.query('SELECT * FROM tasks ORDER BY created DESC LIMIT 100')
                for row in rows:
                    row['payload']=json.loads(row['payload'] or '{}')
                return self.json({'tasks':rows})
            if route=='/api/media':
                return self.file(allowed_file(db.asset(q['id'])['payload']['path']))
            if route=='/api/preview':
                version=db.version(q['id'])
                if version['status']!='ready' or not version.get('preview'):
                    return self.json({'error':'此版本尚未生成真实视频'},409)
                return self.file(allowed_file(version['preview']))
            if route=='/api/task-video':
                task=db.query('SELECT result,status FROM tasks WHERE id=?',(q['id'],))[0]
                if task['status']!='completed':
                    return self.json({'error':'样片尚未完成'},409)
                value=json.loads(task['result'])
                return self.file(allowed_file(value['file']))
            if route=='/api/thumbnail':
                asset=db.asset(q['id']);seconds=float(q.get('t',asset['payload'].get('source_in',0)))
                return self.file(thumbnail(asset['payload']['path'] if 't' in q else (asset['payload'].get('still') or asset['payload']['path']),seconds if 't' in q or not asset['payload'].get('still') else 0))
            if route=='/api/waveform':
                return self.json(waveform(db.asset(q['id'])['payload']['path']))
            if route=='/api/health':
                return self.json({'status':'running','persistent_database':True,'native_write_concurrency':1,'codex_concurrency':PLANNING_CONCURRENCY})
            path=(ROOT/'static'/unquote(route.lstrip('/') or 'index.html')).resolve()
            if not path.is_relative_to((ROOT/'static').resolve()) or not path.is_file():
                return self.json({'error':'找不到页面'},404)
            return self.file(path)
        except Exception as ex:
            self.json({'error':str(ex)},400)

    def do_POST(self):
        try:
            origin=self.headers.get('Origin','')
            if self.headers.get('X-Workbench')!='1' or (origin and origin not in (f'http://127.0.0.1:{PORT}',f'http://localhost:{PORT}')):
                return self.json({'error':'仅接受本地工作台提交'},403)
            size=int(self.headers.get('Content-Length','0'))
            if size>30*1024*1024:
                return self.json({'error':'单次上传最多 30 MB'},413)
            body=json.loads(self.rfile.read(size) or b'{}');route=urlparse(self.path).path
            if route=='/api/projects':
                source=project(body['source_project'])
                source_version=db.version(body.get('source_version') or source['current_version'])
                if source_version['project_id']!=source['id']:
                    raise ValueError('来源版本与项目不匹配')
                state=normalize(body.get('state') or source_version['snapshot'])
                name=body.get('name','').strip()[:80]
                if not name:
                    raise ValueError('请输入方案名称')
                with db.LOCK:
                    ident=db.uid('project');baseline_id=ident+'_baseline';current=db.uid('v')
                    payload={**source['payload'],'source_template':source['payload'].get('source_template') or source['id'],'native_project':None}
                    # The reference movie remains explicitly labeled as a reference baseline.
                    origin=db.version(source['id']+'_baseline')
                    db.execute('INSERT INTO projects VALUES(?,?,?,?)',(ident,name,current,db.dumps(payload)))
                    db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?)',(baseline_id,ident,None,'参考基准 · '+source['name'],db.now(),'ready',origin['preview'],db.dumps(origin['snapshot']),db.dumps(['引用已有作品作为方案起点，原作品保留']),None))
                    db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?)',(current,ident,baseline_id,'新方案 · 待生成',db.now(),'pending',None,db.dumps(state),db.dumps(['新主题与编辑参数已保存，尚未生成成片']),None))
                return self.json(project(ident))
            if route=='/api/versions':
                return self.json(new_version(body))
            if route=='/api/select-version':
                version=db.version(body['version_id'])
                if body.get('expected_current') and project(version['project_id'])['current_version']!=body['expected_current']:
                    raise ValueError('用户已切换版本，结果保留为独立版本')
                db.execute('UPDATE projects SET current_version=? WHERE id=?',(version['id'],version['project_id']))
                return self.json(project(version['project_id']))
            if route=='/api/normalize':
                return self.json(normalize(body['state']))
            if route=='/api/original-source':
                from sources import original_source
                return self.json(original_source(body['clip']))
            if route=='/api/render':
                version=db.version(body['version_id'])
                if version['parent_id'] is None:
                    raise ValueError('基准原版保持固定，请先保存为新版本再导出')
                existing=db.query("SELECT id FROM tasks WHERE version_id=? AND role='ChatCut 导出' AND status IN ('queued','running')",(version['id'],))
                return self.json({'task_id':existing[0]['id'] if existing else enqueue_render(version['project_id'],version['id'])})
            if route=='/api/compile-request':
                return self.json(compile_request(body['version_id'],body.get('state')))
            if route=='/api/shot-preview':
                version=db.version(body['version_id'])
                ident=create_task(version['project_id'],version['id'],'镜头预览',payload={'shots_only':True})
                WRITER.submit(render_worker,ident,version['id'])
                return self.json({'task_id':ident})
            if route=='/api/codex-edit':
                from codex_edit import worker
                bundle=compile_request(body['version_id'])
                ident=create_task(bundle['project_id'],body['version_id'],'Codex 完整视频',bundle['prompt'],{'bundle':bundle,**{k:body[k] for k in ('model','effort') if k in body}})
                PLANNERS.submit(worker,ident,body['version_id'])
                return self.json({'task_id':ident,'request_sha256':bundle['sha256']})
            if route=='/api/create-topic':
                from topic_creation import create
                return self.json(create(body))
            if route=='/api/effect-preview':
                version=db.version(body['version_id'])
                clip=next(c for c in version['snapshot']['clips'] if c['id']==body['clip_id'])
                a=float(body.get('start',0));b=float(body.get('end',min(3,clip['duration_frames']/version['snapshot']['fps'])))
                effect_id=body.get('effect_id','fade');values=effect_properties(effect_id,body.get('properties'))
                preview_state(version['snapshot'],clip['id'],a,b,effect_id,values)
                task_id=create_task(version['project_id'],version['id'],'局部特效',body.get('prompt',''),{'preview_only':True,'clip_id':clip['id'],'start':a,'end':b,'effect_id':effect_id,'properties':values,'references':body.get('references',[])})
                WRITER.submit(render_worker,task_id,version['id'],True)
                return self.json({'task_id':task_id,'effect_id':effect_id})
            if route=='/api/tasks':
                version=db.version(body['version_id'])
                role=body.get('role','编导')
                if role not in ('编导','选镜','素材助理','台词','音乐','声音与音乐','特效方案','封面方案'):
                    raise ValueError('未知任务角色')
                return self.json({'task_id':enqueue_codex(version['project_id'],version['id'],role,body.get('prompt',''),body.get('context',{}),body.get('thread_id'))})
            if route=='/api/dialogue-asset':
                row=body['row'];path=allowed_file(row['source']);info=probe(path)
                a=max(0,float(row['start'])-.3);b=min(info['duration'],float(row['end'])+.3)
                if b<=a:
                    raise ValueError('原片映射范围无效')
                ident=db.register('video',row['text'],{'path':str(path),'duration':info['duration'],'source_in':a,'source_out':b,'episode':row['episode'],'original':True,'status':row.get('status'),'source':'原片映射字幕索引'})
                return self.json(db.asset(ident))
            if route=='/api/candidate-asset':
                try:source=db.asset(body['asset_id'])
                except ValueError:
                    match=re.fullmatch(r'episode_(\d+)',body['asset_id'])
                    mapped=db.query('SELECT source FROM source_dialogue_fts WHERE episode=? LIMIT 1',(int(match[1]),)) if match else []
                    if not mapped:raise ValueError('AI候选没有真实原剧映射')
                    path=allowed_file(mapped[0]['source']);info=probe(path)
                    db.register('video','EP'+match[1]+' 完整原剧',{'path':str(path),'duration':info['duration'],'episode':int(match[1]),'original':True},body['asset_id'])
                    source=db.asset(body['asset_id'])
                path=allowed_file(source['payload']['path']);info=probe(path)
                a=float(body['source_in']);b=float(body['source_out'])
                if source['kind']!='video' or a<0 or b<=a or b>info['duration']:
                    raise ValueError('AI候选源范围无效')
                ident=db.register('video',body.get('name') or source['name'],{'path':str(path),'duration':info['duration'],'source_in':a,'source_out':b,'episode':source['payload'].get('episode'),'original':True,'intent':body.get('reason'),'status':'AI候选，画面与身份待用户确认','source':'AI语义素材助理'})
                return self.json(db.asset(ident))
            if route=='/api/cancel-task':
                task=db.query('SELECT * FROM tasks WHERE id=?',(body['task_id'],))
                if not task:
                    raise ValueError('任务不存在')
                if task[0]['status'] in ('queued','running'):
                    CANCELLED.add(body['task_id'])
                return self.json({'cancel_requested':True})
            if route=='/api/retry-task':
                task=db.query('SELECT * FROM tasks WHERE id=?',(body['task_id'],))[0]
                if task['status'] not in ('failed','cancelled','completed','needs_input'):
                    raise ValueError('正在运行的任务不能重复提交')
                if task['role']=='ChatCut 导出':
                    ident=enqueue_render(task['project_id'],task['version_id'])
                elif task['role']=='局部特效':
                    ident=create_task(task['project_id'],task['version_id'],'局部特效',body.get('prompt') or task['prompt'],json.loads(task['payload']))
                    WRITER.submit(render_worker,ident,task['version_id'],True)
                elif task['role']=='镜头预览':
                    ident=create_task(task['project_id'],task['version_id'],'镜头预览',payload={'shots_only':True});WRITER.submit(render_worker,ident,task['version_id'])
                elif task['role']=='Codex 完整视频':
                    from codex_edit import worker
                    details=json.loads(task['payload']);previous=details['bundle']
                    # Same saved human edit; refresh only request packaging and shared guidance.
                    bundle=compile_request(task['version_id'],previous['state'])
                    retry_notes=list(details.get('retry_notes',[]))
                    if body.get('prompt'):
                        bundle['prompt']+='\n本轮补充：\n'+body['prompt']
                        retry_notes.append(body['prompt'])
                    from execution_policy import allows_partial
                    bundle['allow_partial_rough']=bool(bundle.get('allow_partial_rough') or allows_partial(bundle['state']) or body.get('allow_partial_rough') is True)
                    ident=create_task(task['project_id'],task['version_id'],'Codex 完整视频',bundle['prompt'],{'bundle':bundle,'retry_of':task['id'],'resume_thread_id':task['thread_id'] or details.get('resume_thread_id'),'retry_notes':retry_notes,**{k:body.get(k,details.get(k)) for k in ('model','effort')}})
                    PLANNERS.submit(worker,ident,task['version_id'])
                elif task['role']=='Codex 主题粗剪':
                    from topic_creation import worker
                    details=json.loads(task['payload']);creation=details['creation_state']
                    if body.get('requirements'):
                        from topic_creation import validate_brief
                        creation['requirements']=validate_brief({**creation['requirements'],**body['requirements']})
                    if body.get('instruction_notes') is not None:
                        notes=body['instruction_notes']
                        if not isinstance(notes,dict) or any(not isinstance(v,str) or len(v)>40000 for v in notes.values()):raise ValueError('补充要求格式无效')
                        creation['inherited_instruction_notes']=creation.get('instruction_notes',{})
                        creation['instruction_notes']=notes
                    if body.get('prompt'):
                        creation.setdefault('instruction_notes',{})['revision']=body['prompt']
                    # Continue from the saved new-theme input, without consulting old-film edits.
                    parent=db.version(task['version_id']);input_id=db.uid('v')
                    db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?)',(input_id,task['project_id'],parent['id'],'主题需求 · 补充后重试',db.now(),'pending',None,db.dumps(creation),db.dumps(['保留新主题要求并补充说明']),None))
                    db.execute('UPDATE projects SET current_version=? WHERE id=? AND current_version=?',(input_id,task['project_id'],parent['id']))
                    ident=create_task(task['project_id'],input_id,'Codex 主题粗剪',body.get('prompt') or task['prompt'],{'creation_state':creation,'resume_thread_id':task['thread_id'],**{k:body.get(k,details.get(k)) for k in ('model','effort')}})
                    PLANNERS.submit(worker,ident,input_id)
                else:
                    details=json.loads(task['payload']);details.update({k:body[k] for k in ('model','effort') if k in body})
                    ident=enqueue_codex(task['project_id'],task['version_id'],task['role'],body.get('prompt') or task['prompt'],details,task['thread_id'])
                return self.json({'task_id':ident})
            if route=='/api/consensus':
                db.execute('UPDATE settings SET value=? WHERE key=?',(body['text'],'consensus'))
                return self.json({'saved':True})
            if route=='/api/import':
                kind=body.get('kind','reference')
                if kind not in ('reference','audio','video','image'):
                    raise ValueError('不支持的素材类型')
                if body.get('data'):
                    suffix=Path(body['name']).suffix.lower()
                    allowed={'.mp4','.mov','.mkv','.wav','.mp3','.m4a','.jpg','.jpeg','.png','.webp'}
                    if suffix not in allowed:
                        raise ValueError('不支持此文件扩展名')
                    path=DATA/'imports'/(db.uid('import')+suffix);path.parent.mkdir(exist_ok=True)
                    path.write_bytes(base64.b64decode(body['data'].split(',')[-1],validate=True))
                else:
                    path=allowed_file(body['path'])
                info=probe(path) if kind!='image' else {'duration':0}
                asset_id=db.register(kind,body.get('name') or path.stem,{'path':str(path),'duration':info['duration'],'source':'用户导入'})
                return self.json(db.asset(asset_id))
            return self.json({'error':'未知操作'},404)
        except Exception as ex:
            self.json({'error':str(ex)},400)

if __name__=='__main__':
    from voice_input_service import ensure_service as ensure_voice_service
    ensure_voice_service()
    from workspace_management import ensure_service
    ensure_service()
    seed()
    register_library()
    db.execute("UPDATE tasks SET status='failed',phase='服务重启，任务已中断',error='可单独重试；未自动重跑' WHERE status IN ('queued','running')")
    # A controlled update may defer only jobs that never started. Keep their
    # IDs, saved inputs and UI links; never automatically rerun an active turn.
    import sys
    if len(sys.argv)==3 and sys.argv[1]=='--resume-recovery':
        receipt=Path(sys.argv[2]).resolve()
        if not receipt.is_relative_to(DATA.resolve()):raise ValueError('恢复回执必须位于工作台数据目录')
        saved=json.loads(receipt.read_text(encoding='utf8'))
        if saved.get('stage')!='drained':raise ValueError('尚未完成安全更新')
        from codex_edit import worker as edit_worker
        resumed=[]
        for ident in saved.get('task_ids',[]):
            rows=db.query('SELECT * FROM tasks WHERE id=?',(ident,))
            if not rows:continue
            task=rows[0];details=json.loads(task['payload'])
            if task['role']!='Codex 完整视频' or task['thread_id'] or task['result'] or not details.get('deferred_recovery'):continue
            details.pop('deferred_recovery',None)
            db.task_update(ident,status='queued',phase='已恢复执行，按本次确认方案处理',error=None,payload=details)
            PLANNERS.submit(edit_worker,ident,task['version_id']);resumed.append(ident)
        saved.update(stage='resumed',resumed=resumed)
        receipt.write_text(db.dumps(saved),encoding='utf8')
    if len(sys.argv)==3 and sys.argv[1]=='--resume-deferred':
        receipt=Path(sys.argv[2]).resolve()
        if receipt.parent!=DATA.resolve():raise ValueError('更新回执必须在工作台数据目录')
        saved=json.loads(receipt.read_text(encoding='utf8'))
        if saved.get('stage')!='drained':raise ValueError('尚未安全停止旧服务')
        from topic_creation import worker as topic_worker
        resumed=[]
        for ident in saved.get('task_ids',[]):
            rows=db.query('SELECT * FROM tasks WHERE id=?',(ident,))
            if not rows:continue
            task=rows[0]
            if task['role']!='Codex 主题粗剪' or task['status'] not in ('failed','cancelled'):continue
            if task['thread_id'] or task['result']:continue
            db.task_update(ident,status='queued',phase='服务已更新，继续原主题要求',error=None)
            PLANNERS.submit(topic_worker,ident,task['version_id']);resumed.append(ident)
        saved.update(stage='resumed',resumed=resumed)
        receipt.write_text(db.dumps(saved),encoding='utf8')
    print(f'影视二创工作台 http://127.0.0.1:{PORT}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()
