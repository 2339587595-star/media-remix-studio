import json
import math
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from bridge import chatcut, codex, codex_model_params, model_selection
from config import ROOT, DATA, WORKSPACE, CHATCUT, CODEX_MODEL, CODEX_EFFORT, PLANNING_CONCURRENCY
from media import probe
from effects import preview_state, import_processor, PROCESSORS
import storage as db

WRITER=ThreadPoolExecutor(max_workers=1,thread_name_prefix='chatcut-single-writer')
PLANNERS=ThreadPoolExecutor(max_workers=PLANNING_CONCURRENCY,thread_name_prefix='codex-independent-thread')
CANCELLED=set()
ACTIVE={}
ACTIVE_LOCK=threading.Lock()

def create_task(project_id, version_id, role, prompt='', payload=None, resume_thread=None):
    task_id=db.uid('task')
    ts=db.now()
    details=dict(payload or {})
    names=db.query('SELECT name FROM projects WHERE id=?',(project_id,))
    if names:details.setdefault('project_name',names[0]['name'])
    if role not in ('ChatCut 导出','局部特效','镜头预览'):
        details.update(model_selection(details))
    db.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(task_id,project_id,version_id,role,'queued','等待执行',ts,ts,prompt,None,resume_thread,None,db.dumps(details)))
    return task_id

def enqueue_render(project_id, version_id, effects_preview=False):
    task_id=create_task(project_id,version_id,'局部特效' if effects_preview else 'ChatCut 导出',payload={'preview_only':effects_preview})
    WRITER.submit(render_worker,task_id,version_id,effects_preview)
    return task_id

def enqueue_codex(project_id, version_id, role, prompt, payload=None, thread_id=None):
    task_id=create_task(project_id,version_id,role,prompt,payload,thread_id)
    PLANNERS.submit(codex_worker,task_id)
    return task_id

def check_cancel(task_id):
    if task_id in CANCELLED:
        raise InterruptedError('任务已取消；原版本保留')

def promote_output(task_id,version_id):
    """Publish a generated result only while its submitted input is still current."""
    rows=db.query('SELECT project_id,version_id,role FROM tasks WHERE id=?',(task_id,))
    if rows and rows[0]['role'] in ('Codex 主题粗剪','Codex 完整视频'):
        task=rows[0]
        output=db.version(version_id)
        if output['project_id']!=task['project_id'] or output['parent_id']!=task['version_id']:
            raise ValueError('输出版本与任务的作品或输入版本不匹配，禁止关联')
        db.execute('UPDATE projects SET current_version=? WHERE id=? AND current_version=?',
                   (version_id,task['project_id'],task['version_id']))

def render_worker(task_id,version_id,preview_only=False):
    native={}
    try:
        check_cancel(task_id)
        db.task_update(task_id,status='running',phase='连接 ChatCut')
        version=db.version(version_id)
        state=version['snapshot']
        preview_context=None
        request_payload=json.loads(db.query('SELECT payload FROM tasks WHERE id=?',(task_id,))[0]['payload'] or '{}')
        shots_only=request_payload.get('shots_only',False)
        if shots_only:
            state=json.loads(db.dumps(state));state['audio_mode']='silent';state['voices']=[]
        if preview_only:
            details=request_payload
            selected=next(c for c in state['clips'] if c['id']==details['clip_id'])
            a=float(details.get('start',0));b=float(details.get('end',min(3,selected['duration_frames']/state['fps'])))
            state,preview_context=preview_state(state,selected['id'],a,b,details.get('effect_id','fade'),details.get('properties'))
        from local_render import supported as local_supported, render as local_render, prepare_speech
        if local_supported(state):
            target=DATA/'renders'/f'{task_id}.mp4';target.parent.mkdir(exist_ok=True)
            prepared=None
            if state['audio_mode']=='rebuild':
                from soundtrack import prepare
                db.task_update(task_id,phase='按新镜头重排独立配乐与演员短原声')
                prepared=prepare(state,task_id)
            db.task_update(task_id,phase='处理演员原声并按保存镜头合成')
            cleaned=prepare_speech(prepared,task_id)
            native=local_render(state,target,task_id,prepared,cleaned,lambda:check_cancel(task_id))
            info=probe(target)
            if info['frames']!=state['total_frames'] or abs(info['duration']-state['duration'])>max(.15,2/state['fps']):raise RuntimeError('导出帧数与时间线不一致')
            native['actual_media']=info
            if not preview_only and not shots_only:
                db.execute('UPDATE versions SET status=?,preview=?,native=? WHERE id=?',('ready',str(target),db.dumps(native),version_id))
                promote_output(task_id,version_id)
            (DATA/'renders'/f'{task_id}.json').write_text(db.dumps(native),encoding='utf8')
            pending=(request_payload.get('execution_report') or {}).get('unresolved',[])
            db.task_update(task_id,status='completed',phase='镜头无声预览已保存' if shots_only else ('粗剪已保存，有待补项' if pending else '真实视频已保存'),result=db.dumps({'file':str(target),'project_id':version['project_id'],'source_version':request_payload.get('bundle',{}).get('source_version'),'version_id':version_id,'unresolved':pending,'preview_only':preview_only,'shots_only':shots_only,'media':info,'native':native,'execution_report':request_payload.get('execution_report'),'request_files':request_payload.get('request_files')}))
            return
        with chatcut() as rpc:
            rpc.tool('get_active_project')
            check_cancel(task_id)
            project=rpc.tool('create_project',{'name':('局部实验_' if preview_only else '工作台_')+version['label']+'_'+version_id[-6:],'compositionWidth':state['resolution'][0],'compositionHeight':state['resolution'][1],'fps':state['fps']})
            native={'project_id':project['projectId'],'timeline_id':project['timelineId'],'writer':'ChatCut Desktop native flux','created':db.now()}
            db.task_update(task_id,phase='登记真实媒体',payload={**request_payload,'native':native})
            assets={}
            needed={c['asset_id'] for c in state['clips']}
            for c in state['clips']:
                needed.update(f['asset_id'] for f in c.get('render_fragments',[]))
            prepared=None
            if state['audio_mode']=='rebuild':
                from soundtrack import prepare
                db.task_update(task_id,phase='按Codex方案重排BGM与演员短原声')
                prepared=prepare(state,task_id);needed.add(prepared['bgm_asset']);needed.update(v['render_asset'] for v in prepared['voices'])
            if state['audio_mode']=='locked_mix':
                needed.add(state['mix_asset'])
            if state['audio_mode']=='replace_bgm' and state.get('bgm',{}).get('asset_id'):
                needed.add(state['bgm']['asset_id'])
            for voice in state.get('voices',[]):
                needed.add(voice['asset_id'])
            for asset_id in needed:
                check_cancel(task_id)
                asset=db.asset(asset_id)
                imported=rpc.tool('push_asset',{'filePath':asset['payload']['path']})
                if imported.get('failed') or not imported.get('results'):
                    raise RuntimeError('媒体导入失败：'+asset['name'])
                assets[asset_id]=imported['results'][0]['assetId']
            rpc.tool('edit_track',{'action':'create','json':json.dumps({'trackType':'audio','name':'工作台声音','count':1})})
            tracks=rpc.tool('edit_track',{'action':'list'})['tracks']
            audio_track=next(t['id'] for t in tracks if t['trackType']=='audio')
            adds=[]
            visual_bindings=[]
            for clip in state['clips']:
                effects=next((e for e in state.get('effects',[]) if e['clip_id']==clip['id']),{})
                fades=effects.get('properties',{}) if effects.get('effect_id')=='fade' else effects
                parts=clip['parts']
                if clip.get('render_fragments'):
                    parts=[];cursor=clip['start_frame']
                    for fragment in clip['render_fragments']:
                        frames=round((fragment['source_out']-fragment['source_in'])/fragment['rate']*state['fps'])
                        parts.append({'asset_id':fragment['asset_id'],'source_in':fragment['source_in'],'rate':fragment['rate'],'frames':frames,'timeline_frame':cursor});cursor+=frames
                for index,part in enumerate(parts):
                    visual_bindings.append((len(adds),clip,part,effects))
                    adds.append({'type':'video','assetId':assets[part.get('asset_id',clip['asset_id'])],'trackId':project['trackId'],'startFrame':part['timeline_frame'],'durationFrames':part['frames'],'sourceIn':math.floor(part['source_in']*1000000),'playbackRate':part['rate'],'muted':state['audio_mode']!='follow_picture','fit':'contain','fadeInDurationFrames':round(float(fades.get('fade_in',0))*state['fps']) if index==0 else 0,'fadeOutDurationFrames':round(float(fades.get('fade_out',0))*state['fps']) if index==len(parts)-1 else 0})
            if prepared:
                adds.append({'type':'audio','assetId':assets[prepared['bgm_asset']],'trackId':audio_track,'startFrame':0,'durationFrames':state['total_frames'],'sourceIn':0,'decibelAdjustment':0})
            voice_bindings=[]
            if state['audio_mode']=='locked_mix':
                mix_duration=probe(db.asset(state['mix_asset'])['payload']['path'])['duration']
                mix_frames=min(state['total_frames'],math.floor(mix_duration*state['fps']+1e-5))
                adds.append({'type':'audio','assetId':assets[state['mix_asset']],'trackId':audio_track,'startFrame':0,'durationFrames':mix_frames,'sourceIn':0,'decibelAdjustment':0})
            if state['audio_mode']=='replace_bgm' and state.get('bgm',{}).get('asset_id'):
                bgm=state['bgm']; aid=bgm['asset_id'];duration=db.asset(aid)['payload']['duration'];frames=max(1,round(duration*state['fps']))
                for cursor in range(0,state['total_frames'],frames):
                    adds.append({'type':'audio','assetId':assets[aid],'trackId':audio_track,'startFrame':cursor,'durationFrames':min(frames,state['total_frames']-cursor),'sourceIn':0,'decibelAdjustment':float(bgm.get('gain_db',-5))})
            if state.get('voices'):
                rpc.tool('edit_track',{'action':'create','json':json.dumps({'trackType':'audio','name':'演员原声','count':1})})
                voice_track=[t for t in rpc.tool('edit_track',{'action':'list'})['tracks'] if t['trackType']=='audio'][-1]['id']
                for v in (prepared['voices'] if prepared else state['voices']):
                    aid=v.get('render_asset',v['asset_id']);dur=v.get('duration') or db.asset(aid)['payload'].get('duration') or probe(db.asset(aid)['payload']['path'])['duration']
                    at=round(v['at']*state['fps']);n=min(math.floor(dur*state['fps']+1e-5),state['total_frames']-at)
                    if n<=0:raise ValueError('对白超出片尾，Codex需重新安排')
                    voice_bindings.append((len(adds),v,assets[aid]))
                    adds.append({'type':'audio','assetId':assets[aid],'trackId':voice_track,'startFrame':at,'durationFrames':n,'sourceIn':0,'decibelAdjustment':float(v.get('gain_db',-3))})
            db.task_update(task_id,phase='写入镜头与声音')
            rpc.tool('edit_item',{'adds':adds,'validateOnly':True})
            check_cancel(task_id)
            written=rpc.tool('edit_item',{'adds':adds})
            native['item_ids']=[i['id'] for i in written['adds']]
            native['audio_plan']={'mode':state['audio_mode'],'bgm':state.get('bgm'),'voices':state.get('voices',[]),'markers':state.get('markers',[])}
            cleaned={}
            for voice_index,(item_index,voice,source_id) in enumerate(voice_bindings):
                if voice.get('isolate'):
                    db.task_update(task_id,phase='对演员短原声运行AI人声净化')
                    isolated=rpc.tool('isolate_voice',{'action':'apply','itemId':written['adds'][item_index]['id'],'sourceAssetId':source_id,'strength':100},timeout=300)
                    native.setdefault('voice_isolation',[]).append(isolated)
                    if local_supported(state):
                        meta=rpc.tool('inspect_asset',{'assetId':source_id})['asset']
                        content=meta['contentSha256']
                        cache=CHATCUT.parent/'asset'/content/'speech-enhance/v1/37a8eec1ce19687d'
                        source_duration=voice.get('duration') or (voice['source_out']-voice['source_in'] if 'source_out' in voice else db.asset(voice['asset_id'])['payload']['duration'])
                        count=math.ceil(source_duration/8)
                        sources=[cache/f'{i*384000}-{(i+1)*384000}.wav' for i in range(count)]
                        deadline=time.monotonic()+180
                        while not all(p.is_file() and p.stat().st_size==44+384000*2 for p in sources):
                            check_cancel(task_id)
                            if time.monotonic()>deadline:raise TimeoutError('演员原声净化尚未完成，保留原方案，不使用原剧混音代替')
                            time.sleep(.25)
                        folder=DATA/'renders'/(task_id+'_speech');folder.mkdir(exist_ok=True)
                        files=[]
                        for index,path in enumerate(sources):
                            dest=folder/f'voice_{voice_index+1:02}_{index:02}.wav';shutil.copy2(path,dest);files.append(str(dest))
                        cleaned[voice_index]={'content_sha256':content,'files':files,'model':'MossFormer2 SE 48k','reused_or_completed_cache':True}
            # Attach processors to each media part with one continuous clip-local clock.
            # The adapter preserves progress across speed splits and cropped previews.
            processor_assets={}; attachments=[]
            for item_index,clip,part,effect in visual_bindings:
                effect_id=effect.get('effect_id')
                if not effect_id or effect_id=='fade':
                    continue
                check_cancel(task_id)
                if effect_id not in processor_assets:
                    db.task_update(task_id,phase='加载学习库特效 · '+PROCESSORS[effect_id]['name'])
                    processor_assets[effect_id]=import_processor(rpc,effect_id)
                full_frames=preview_context['original_frames'] if preview_context else clip['duration_frames']
                offset=(preview_context['offset_frames'] if preview_context else 0)+part['timeline_frame']-clip['start_frame']
                overrides={**effect['properties'],'clipProgressStart':offset/full_frames,
                    'clipProgressSpan':part['frames']/full_frames,'clipTimeOffset':offset/state['fps']}
                attachments.append({'type':'pixel-effect','assetId':processor_assets[effect_id],
                    'targetItemId':written['adds'][item_index]['id'],'durationFrames':part['frames'],
                    'propertyOverrides':overrides})
            if attachments:
                attached=rpc.tool('edit_item',{'adds':attachments})
                native['effects']={'items':attached['adds'],'processors':processor_assets,
                    'settings':state['effects'],'preview_context':preview_context}
            target=DATA/'renders'/f'{task_id}.mp4'
            target.parent.mkdir(exist_ok=True)
            if local_supported(state):
                db.task_update(task_id,phase='合成动态镜头、独立配乐与已净化演员原声')
                native['writer']='ChatCut Desktop editable timeline + FFmpeg rough export'
                native['local_export']=local_render(state,target,task_id,prepared,cleaned,lambda:check_cancel(task_id))
                native['output_path']=str(target)
            else:
                db.task_update(task_id,phase='ChatCut 原生导出')
                exported=rpc.tool('export',{'format':'video','resolution':'720p','fps':state['fps'],'timelineId':project['timelineId'],'outputPath':str(target)})
                native.update(export_task=exported['taskId'],output_path=exported['outputPath'])
                db.task_update(task_id,payload={**request_payload,'native':native})
                deadline=time.monotonic()+600
                while time.monotonic()<deadline:
                    # This is a product status stream, not a listening or aesthetic claim.
                    progress=rpc.tool('track_progress',{'target':'export','action':'status','exportTaskIds':exported['taskId']})
                    native['export_status']=progress
                    entries=progress.get('entries',[])
                    flat=json.dumps(progress,ensure_ascii=False).lower()
                    if any(e.get('status') in ('failed','error','cancelled') or e.get('error') for e in entries):
                        raise RuntimeError('ChatCut 导出失败：'+json.dumps(progress,ensure_ascii=False)[:1000])
                    if target.exists() and target.stat().st_size>1000 and ('"done"' in flat or '"completed"' in flat or '"succeeded"' in flat):
                        break
                    time.sleep(1)
                else:
                    raise TimeoutError('ChatCut 导出超时')
            info=probe(target)
            if abs(info['duration']-state['duration'])>max(.15,2/state['fps']):
                raise RuntimeError(f'实际导出 {info["duration"]:.3f} 秒，与时间线 {state["duration"]:.3f} 秒不一致')
            native['actual_media']=info
            (DATA/'renders'/f'{task_id}.json').write_text(db.dumps(native),encoding='utf-8')
            check_cancel(task_id)
            if not preview_only and not shots_only:
                db.execute('UPDATE versions SET status=?,preview=?,native=? WHERE id=?',('ready',str(target),db.dumps(native),version_id))
                promote_output(task_id,version_id)
            db.task_update(task_id,status='completed',phase='镜头无声预览已保存' if shots_only else '真实视频已保存',result=db.dumps({'file':str(target),'version_id':version_id,'preview_only':preview_only,'shots_only':shots_only,'execution_report':request_payload.get('execution_report'),'request_files':request_payload.get('request_files'),'media':info,'native':native}))
    except InterruptedError as ex:
        if not preview_only and not locals().get('shots_only'):
            db.execute('UPDATE versions SET status=? WHERE id=?',('cancelled',version_id))
        db.task_update(task_id,status='cancelled',phase='已取消',error=str(ex))
    except Exception as ex:
        if not preview_only and not locals().get('shots_only'):
            db.execute('UPDATE versions SET status=? WHERE id=?',('failed',version_id))
        db.task_update(task_id,status='failed',phase='执行失败，原版保留',error=str(ex)[:1800],payload={**locals().get('request_payload',{}),'native':native})

def codex_worker(task_id):
    rpc=None
    try:
        task=db.query('SELECT * FROM tasks WHERE id=?',(task_id,))[0]
        check_cancel(task_id)
        db.task_update(task_id,status='running',phase='启动独立 Codex 对话')
        version=db.version(task['version_id'])
        consensus=db.query("SELECT value FROM settings WHERE key='consensus'")[0]['value']
        assets=[db.load(r,'payload') for r in db.query('SELECT * FROM assets WHERE kind IN (?,?)',('video','dialogue'))]
        selected_context=json.loads(task['payload'])
        from effects import library
        context={'version_id':version['id'],'state':selected_context.get('draft_state') or version['snapshot'],'selected_assets':selected_context,'candidates':assets,'workspace':str(WORKSPACE),
            'effect_library':library() if task['role']=='特效方案' else None}
        research=''
        analysis_workspace=ROOT
        if task['role'] in ('选镜','素材助理','音乐','声音与音乐'):
            from requests_bundle import context_catalog,default_audio
            context['research']=context_catalog(context['state'],task['prompt'])
            context['audio_reference']=default_audio(context['state'],version['project_id'])
            analysis_workspace=DATA/'research'/task_id;analysis_workspace.mkdir(parents=True,exist_ok=True)
            from config import FFMPEG
            import sys
            context['analysis_tools']={'python':sys.executable,'ffmpeg':str(FFMPEG),'write_samples_only_here':str(analysis_workspace)}
            research='\n你必须继续研究已有全剧字幕和角色资料，而不是只匹配素材标签。三妹妹、夫人、大爷等是关系称谓，须先辨别说话人及被称呼者。先给现有上下文证据及候选，再说明歧义；没有素材标签不能成为停止理由。可用只读SQLite查询和原片映射文件继续查。身份未核实不能伪称已确认。若返回选镜候选，在末尾给JSON {"identities":[{"name":"候选身份","evidence":"依据","certainty":"待画面核实"}],"candidates":[{"asset_id":"实际登记ID","source_in":0,"source_out":1,"name":"场景","reason":"依据与待核状态"}]}。声音任务要区分原片混音、独立台词和新BGM；0-7秒杂音等是实际声音问题，不是节奏问题。不宣称已经听过文件；说明可执行处理办法与真实限制。'
        prompt='你正在本地影视二创工作台中执行独立任务。角色：'+task['role']+'。只读研究，不修改任何文件或工程，不发布、不发送消息。只返回给用户可见的结果，不暴露隐藏推理。\n置顶共识：\n'+consensus+'\n真实项目数据：\n'+db.dumps(context)+'\n用户补充：'+task['prompt']+research+'\n输出：给出简短具体的建议；如建议镜头顺序，使用现有 clip id 并在结果末尾给 JSON {"clip_order":[...]}，不要发明素材时间码。素材、台词、音乐、特效或封面任务均引用实际已有数据，无法完成的部分明确说明。'
        rpc=codex(selected_context)
        if analysis_workspace!=ROOT:
            prompt=prompt.replace('只读研究，不修改任何文件或工程','研究素材，仅允许把少量抽帧或信号分析样本写到analysis_tools指定目录；不得修改原工程、原素材或数据库')
            prompt+='\n先使用称谓上下文找人物，再按需抽取少量真实图帧与已有角色参照比较；不要把字幕提到的人直接当作画中人物。'
        model_params=codex_model_params(selected_context)
        if task.get('thread_id'):
            thread=rpc.request('thread/resume',{'threadId':task['thread_id'],'excludeTurns':True,**model_params},timeout=90)
        else:
            thread=rpc.request('thread/start',{'cwd':str(analysis_workspace),'approvalPolicy':'never','sandbox':'workspace-write' if analysis_workspace!=ROOT else 'read-only',**model_params},timeout=90)
        thread_id=thread['thread']['id']
        db.task_update(task_id,thread_id=thread_id,phase='Codex 正在处理实际项目')
        output=[];turn_id=None
        def event_handler(event):
            nonlocal turn_id
            method=event.get('method','');params=event.get('params',{})
            if method=='turn/started':
                turn_id=params.get('turn',{}).get('id')
            if method=='item/agentMessage/delta':
                output.append(params.get('delta',''))
                db.task_update(task_id,result=''.join(output))
            if method=='item/started':
                typ=params.get('item',{}).get('type','')
                if typ=='commandExecution':
                    db.task_update(task_id,phase='Codex 正在读取与分析资料')
        reply=rpc.request('turn/start',{'threadId':thread_id,'input':[{'type':'text','text':prompt}]},timeout=90,on_event=event_handler)
        turn_id=reply.get('turn',{}).get('id') or turn_id
        with ACTIVE_LOCK:
            ACTIVE[task_id]=(rpc,thread_id,turn_id)
        deadline=time.monotonic()+600
        while time.monotonic()<deadline:
            if task_id in CANCELLED:
                rpc.send({'id':999999,'method':'turn/interrupt','params':{'threadId':thread_id,'turnId':turn_id}})
                raise InterruptedError('任务已取消')
            try:
                event=rpc.events.get(timeout=1)
            except Exception:
                continue
            if event.get('_closed'):
                raise RuntimeError('Codex 进程提前关闭')
            event_handler(event)
            if event.get('method')=='item/completed':
                item=event.get('params',{}).get('item',{})
                if item.get('type')=='agentMessage' and not output:
                    output.append(item.get('text',''))
            if event.get('method')=='turn/completed':
                turn=event['params']['turn']
                if turn.get('status')!='completed':
                    raise RuntimeError('Codex 未成功完成：'+str(turn.get('error') or turn.get('status')))
                result=''.join(output).strip()
                if not result:
                    raise RuntimeError('Codex 未返回可见结果')
                db.task_update(task_id,status='completed',phase='结果已保存，等待采用',result=result)
                return
        raise TimeoutError('Codex 任务超时')
    except InterruptedError as ex:
        db.task_update(task_id,status='cancelled',phase='已取消',error=str(ex))
    except Exception as ex:
        db.task_update(task_id,status='failed',phase='任务失败，可单独重试',error=str(ex)[:1600])
    finally:
        with ACTIVE_LOCK:
            ACTIVE.pop(task_id,None)
        if rpc:
            rpc.close()
