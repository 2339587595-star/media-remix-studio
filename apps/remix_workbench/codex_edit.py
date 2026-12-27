"""One Codex turn determines a complete edit; only validated operations are executed."""
import copy,json,math,time,queue
from pathlib import Path
from config import ROOT,DATA,allowed_file
from bridge import codex, codex_model_params
from domain import normalize,differences
from requests_bundle import compile_request,context_catalog,default_audio
from media import probe
import storage as db
from execution_policy import NeedsDecision, check_delivery, PLANNING_CONTRACT
from request_context import scoped_catalog, packed, once_contract
from planning_progress import wait_for_turn, continuation_prompt, open_execution_thread

def obj(properties):return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}
S={'type':'string'};N={'type':'number'};B={'type':'boolean'}
def arr(item):return {'type':'array','items':item}
SEG=obj({'asset_id':S,'source_in':N,'source_out':N,'rate':N})
SCHEMA=obj({'summary':S,'visual_edits':arr(obj({'clip_id':S,'segments':arr(SEG),'allow_duration_change':B,'reason':S})),
    'insert_shots':arr(obj({'clip_id':S,'after_clip_id':S,'name':S,'asset_id':S,'source_in':N,'source_out':N,'rate':N,'reason':S})),
    'audio':obj({'mode':{'type':'string','enum':['rebuild','locked_mix']},'bgm_asset_id':S,
        'bgm_segments':arr(obj({'at':N,'source_in':N,'source_out':N,'gain_db':N,'fade_in':N,'fade_out':N})),
        'voices':arr(obj({'asset_id':S,'clip_id':S,'offset':N,'source_in':N,'source_out':N,'gain_db':N,'isolate':B})),
        'markers':arr(obj({'clip_id':S,'offset':N,'source_time':N,'segment_index':{'type':'integer'},'note':S})),
        'duck_db':N}),
    'requirement_results':arr(obj({'id':S,'status':{'type':'string','enum':['applied','unchanged','unresolved']},'detail':S})),
    'unresolved':arr(S),'blocking_issues':arr(S)})

def finite(*values):
    if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in values):raise ValueError('执行方案含无效数字')

def apply_plan(bundle,plan):
    fields=set(SCHEMA['properties'])
    if set(plan)-fields or fields-{'insert_shots','blocking_issues'}-set(plan):raise ValueError('Codex执行方案缺少完整字段')
    state=copy.deepcopy(bundle['state']);old=copy.deepcopy(state);clip_ids={c['id'] for c in state['clips']}
    check_delivery(bundle,plan)
    expected={r['id'] for r in bundle['requirements']}
    results=plan['requirement_results']
    if {r['id'] for r in results}!=expected or len(results)!=len(expected):raise ValueError('Codex未逐条回应全部要求')
    for edit in plan['visual_edits']:
        clip=next((c for c in state['clips'] if c['id']==edit['clip_id']),None)
        if clip is None:raise ValueError('未知镜头')
        # Multiple source fragments preserve one logical clip and its human position.
        fragments=[]
        for seg in edit['segments']:
            finite(seg['source_in'],seg['source_out'],seg['rate']);asset=db.asset(seg['asset_id'])
            if asset['kind']!='video':raise ValueError('蒙太奇片段必须是真实视频')
            allowed_file(asset['payload']['path']);limit=asset['payload'].get('duration') or probe(asset['payload']['path'])['duration']
            if seg['source_in']<0 or seg['source_out']<=seg['source_in'] or seg['source_out']>limit+.001 or not .1<=seg['rate']<=8:raise ValueError('片段范围或速度无效')
            fragments.append(dict(seg))
        frames=sum(round((f['source_out']-f['source_in'])/f['rate']*state['fps']) for f in fragments)
        if not fragments or (not edit['allow_duration_change'] and frames!=clip['duration_frames']):raise ValueError('蒙太奇须保持当前镜头时长，或明确说明允许改时长')
        clip['render_fragments']=fragments
        if edit['allow_duration_change']:
            clip['composition_frames']=frames
    for shot in plan.get('insert_shots',[]):
        if not shot['clip_id'] or shot['clip_id'] in clip_ids:raise ValueError('新增镜头ID重复或为空')
        after=next((i for i,c in enumerate(state['clips']) if c['id']==shot['after_clip_id']),None)
        if after is None:raise ValueError('新增镜头缺少有效插入位置')
        finite(shot['source_in'],shot['source_out'],shot['rate'])
        asset=db.asset(shot['asset_id']);path=allowed_file(asset['payload']['path'])
        limit=asset['payload'].get('duration') or probe(path)['duration']
        if asset['kind']!='video' or shot['source_in']<0 or shot['source_out']<=shot['source_in'] or shot['source_out']>limit+.001 or not .1<=shot['rate']<=8:raise ValueError('新增镜头源范围或速度无效')
        length=shot['source_out']-shot['source_in']
        state['clips'].insert(after+1,{'id':shot['clip_id'],'name':shot['name'],'asset_id':asset['id'],
            'source_in':shot['source_in'],'source_out':shot['source_out'],'source_duration':limit,
            'initial_source_range':[shot['source_in'],shot['source_out']],
            'source_mode':'original' if asset['payload'].get('original') else 'registered',
            'episode':asset['payload'].get('episode'),
            'speeds':[{'start':0,'end':length,'rate':shot['rate']}],'note':shot['reason']})
        clip_ids.add(shot['clip_id'])
    # Rebuild the picture clock before checking BGM coverage and anchored audio.
    state=normalize(state)
    audio=plan['audio']
    if audio['mode']=='rebuild':
        aid=audio['bgm_asset_id'];asset=db.asset(aid)
        if asset['kind']!='audio':raise ValueError('BGM必须是音频素材')
        duration=asset['payload'].get('duration') or probe(asset['payload']['path'])['duration']
        coverage=[]
        for seg in audio['bgm_segments']:
            finite(*[seg[k] for k in ('at','source_in','source_out','gain_db','fade_in','fade_out')])
            if seg['at']<0 or seg['source_in']<0 or seg['source_out']<=seg['source_in'] or seg['source_out']>duration+.001 or not -60<=seg['gain_db']<=12 or min(seg['fade_in'],seg['fade_out'])<0:raise ValueError('音乐片段超界')
            coverage.append((seg['at'],seg['at']+seg['source_out']-seg['source_in']))
        cursor=0
        for start,end in sorted(coverage):
            if start>cursor+1/state['fps']:raise ValueError('BGM未连续覆盖视频')
            cursor=max(cursor,end)
        if cursor<state['duration']-1/state['fps']:raise ValueError('BGM没有覆盖新片尾')
        finite(audio['duck_db'])
        if not -30<=audio['duck_db']<=0:raise ValueError('对白退让量无效')
        state['audio_mode']='rebuild';state['bgm']={'asset_id':aid,'segments':audio['bgm_segments'],'duck_db':audio['duck_db'],'enabled':True,'locked':False}
        state['voices']=audio['voices'];state['markers']=audio['markers']
        for voice in state['voices']:
            if voice['clip_id'] not in clip_ids:raise ValueError('对白没有对应镜头')
            finite(voice['offset'],voice['source_in'],voice['source_out'],voice['gain_db'])
            source=db.asset(voice['asset_id']);limit=source['payload'].get('duration') or probe(source['payload']['path'])['duration']
            if source['kind'] not in ('dialogue','audio','video') or voice['source_in']<0 or voice['source_out']<=voice['source_in'] or voice['source_out']>limit+.001 or not -60<=voice['gain_db']<=12:raise ValueError('对白原声范围无效')
            anchor=next(c for c in state['clips'] if c['id']==voice['clip_id'])
            if not 0<=voice['offset']<anchor['duration_frames']/state['fps']:raise ValueError('对白起点须在锚定镜头内')
            if anchor['start_frame']/state['fps']+voice['offset']+voice['source_out']-voice['source_in']>state['duration']+1/state['fps']:raise ValueError('完整对白超出片尾，请延长动态画面或调整原声位置')
            if voice.get('isolate') and ('FX01' in source['id'] or '巴掌' in source['name']):raise ValueError('巴掌等音效不能使用人声隔离')
        for marker in state['markers']:
            if marker['clip_id'] not in clip_ids or not 0<=marker['segment_index']<len(audio['bgm_segments']):raise ValueError('卡点缺少对应镜头或音乐段')
            clip=next(c for c in state['clips'] if c['id']==marker['clip_id']);finite(marker['offset'],marker['source_time'])
            seg=audio['bgm_segments'][marker['segment_index']]
            target=clip['start_frame']/state['fps']+marker['offset'];music_at=seg['at']+marker['source_time']-seg['source_in']
            if not 0<=marker['offset']<=clip['duration_frames']/state['fps'] or not seg['source_in']<=marker['source_time']<=seg['source_out'] or abs(target-music_at)>1/state['fps']+.001:raise ValueError('音乐重音尚未对齐动作，不能宣称卡点完成')
    elif state['total_frames']!=db.version(bundle['project_id']+'_baseline')['snapshot']['total_frames']:
        raise ValueError('镜头时序已改变，不能把旧完整混音套回去')
    from picture_binding import materialize
    state=normalize(materialize(state));state['execution_report']={'summary':plan['summary'],'requirements':results,'unresolved':plan['unresolved'],'source_version':bundle['source_version'],'prompt_sha256':bundle['sha256']}
    return state,differences(old,state)

def worker(task_id,version_id):
    from jobs import CANCELLED,ACTIVE,ACTIVE_LOCK,check_cancel,render_worker,WRITER
    rpc=None
    try:
        check_cancel(task_id);task=db.query('SELECT * FROM tasks WHERE id=?',(task_id,))[0];payload=json.loads(task['payload']);bundle=payload['bundle']
        out=DATA/'codex_edits'/task_id;out.mkdir(parents=True,exist_ok=True)
        (out/'执行提示词.txt').write_text(bundle['prompt'],encoding='utf8');(out/'输入快照.json').write_text(db.dumps(bundle),encoding='utf8')
        db.task_update(task_id,status='running',phase='Codex 一次性处理完整镜头、对白与音乐')
        catalog=context_catalog(bundle['state'],'\n'.join(r['text'] for r in bundle['requirements']))
        from soundtrack import music_onsets
        audio_reference=default_audio(bundle['state'],bundle['project_id'])
        aid=bundle['state'].get('bgm',{}).get('asset_id')
        if aid:audio_reference['detected_music_accents']=music_onsets(db.asset(aid)['payload']['path'])
        catalog=scoped_catalog(catalog,bundle['state'],bundle['prompt'],bundle['project_id'],out/'完整素材索引_按需读取.json',audio_reference)
        (out/'素材与原声参照.json').write_text(db.dumps({'catalog':catalog,'audio':audio_reference}),encoding='utf8')
        prompt=once_contract(bundle['prompt'],PLANNING_CONTRACT)+'\n真实素材与原声参照：\n'+packed({'catalog':catalog,'audio':audio_reference})+'\n执行协议：输出受schema约束的完整方案，后台会原样执行。visual_edits只写本轮要求改变的镜头，不改用户已经调整的镜头顺序；多个segments是蒙太奇。原字幕烧在图像中，不能靠改标签删除。保持镜头时长时，各段帧数之和必须等于当前帧数。audio.rebuild要把旧混音关闭，单独重排演员原声和音乐，所有voices以clip_id与offset绑定；原声保持原速，可以跨画面。BGM片段保持原速，连续覆盖全片，可循环现有乐段，短交叉淡化。markers必须给出音乐source_time、segment_index和动作clip_id/offset，两个时间应相等；无必要不强行每刀踩点，但有关键动作须给真实对齐方案。语义身份不明、音频分离或构图无法可靠完成等写unresolved，不得声称完成。逐条requirement_results使用输入的id。读取资料，不改文件、工程、网站或发送消息；本轮全部结果由工作台在独立工程执行。'
        prompt += '\n本次允许先出有待补项的粗剪：' + str(bool(bundle.get('allow_partial_rough')))
        (out/'本轮完整执行提示词.txt').write_text(prompt,encoding='utf8')
        rpc=codex(payload)
        # Continue the actual execution chat when retrying, keeping the new input explicit.
        resume=payload.get('resume_thread_id')
        if resume:
            consensus=db.query("SELECT value FROM settings WHERE key='consensus'")[0]['value']
            prompt=continuation_prompt(bundle,out,consensus,payload.get('retry_notes',[]))
        (out/'实际发送提示词.txt').write_text(prompt,encoding='utf8')
        params={'cwd':str(ROOT),'approvalPolicy':'never','sandbox':'read-only',**codex_model_params(payload)}
        if resume:params['threadId']=resume
        thread,forked=open_execution_thread(rpc,params,resume);thread_id=thread['thread']['id']
        if forked:
            payload['history_forked_from']=resume
            db.task_update(task_id,payload=payload)
        db.task_update(task_id,thread_id=thread_id)
        final=[]
        def event(e):
            if e.get('method')=='item/completed' and e.get('params',{}).get('item',{}).get('type')=='agentMessage':
                item=e['params']['item'];final.append(item.get('text',''))
                if item.get('phase')=='final_answer':
                    (out/'模型最后输出.txt').write_text(item.get('text',''),encoding='utf8')
        turn=rpc.request('turn/start',{'threadId':thread_id,'input':[{'type':'text','text':prompt}],'outputSchema':SCHEMA},timeout=90,on_event=event)['turn']['id']
        with ACTIVE_LOCK:ACTIVE[task_id]=(rpc,thread_id,turn)
        def progress(value):
            value.update(thread_id=thread_id,turn_id=turn,updated=db.now(),idle_timeout_seconds=1200,max_runtime_seconds=7200)
            (out/'执行进度.json').write_text(db.dumps(value),encoding='utf8')
        try:
            wait_for_turn(rpc,turn,lambda:check_cancel(task_id),event,progress)
        except (TimeoutError,InterruptedError):
            try:rpc.request('turn/interrupt',{'threadId':thread_id,'turnId':turn},timeout=10)
            except Exception:pass
            raise
        plan=json.loads(final[-1]);(out/'Codex执行方案.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf8')
        state,changes=apply_plan(bundle,plan);check_cancel(task_id)
        parent=db.version(version_id);ident=db.uid('v')
        with db.LOCK:
            name=db.query('SELECT name FROM projects WHERE id=?',(parent['project_id'],))[0]['name']
            label=name+' · 返修 '+ident[-6:]+('（有待补项）' if plan['unresolved'] else '')
            db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,parent['project_id'],version_id,label,db.now(),'pending',None,db.dumps(state),db.dumps(changes),None))
        # A completed old job does not move the user's current-version pointer.
        payload.update(execution_report=state['execution_report'],output_version=ident,request_files=str(out))
        db.task_update(task_id,status='queued',phase='编排完成，等待合成独立音轨并导出',payload=payload)
        WRITER.submit(render_worker,task_id,ident)
    except InterruptedError as ex:db.task_update(task_id,status='cancelled',phase='已取消，用户镜头保留',error=str(ex))
    except NeedsDecision as ex:
        result={'unresolved':locals().get('plan',{}).get('unresolved',[]),'blocking_issues':locals().get('plan',{}).get('blocking_issues',[]),'plan':locals().get('plan'),'request_files':str(locals().get('out',''))}
        db.task_update(task_id,status='needs_input',phase='方案已保留，等待具体取舍',error=str(ex)[:1800],result=db.dumps(result))
    except Exception as ex:
        result={'unresolved':locals().get('plan',{}).get('unresolved',[]),'plan':locals().get('plan'),'request_files':str(locals().get('out',''))}
        db.task_update(task_id,status='failed',phase='完整视频未完成；镜头方案与要求已保留',error=str(ex)[:1800],result=db.dumps(result))
    finally:
        with ACTIVE_LOCK:ACTIVE.pop(task_id,None)
        if rpc:rpc.close()
