"""Subject + theme -> one Codex turn -> ordered real sources + separate audio."""
import copy,hashlib,json,queue,time
from pathlib import Path
from config import ROOT,DATA,WORKSPACE,FFMPEG,allowed_file
from bridge import codex, codex_model_params
from codex_edit import SCHEMA,obj,arr,S,N,apply_plan
from domain import normalize
from media import probe,run
from requests_bundle import requirements,context_catalog,reference_context,reference_prompt
import storage as db
from execution_policy import NeedsDecision, PLANNING_CONTRACT

TOPIC_SCHEMA=obj({
    'summary':S,
    'identity':obj({'name':S,'status':{'type':'string','enum':['confirmed','ambiguous']},
        'evidence':arr(obj({'episode':{'type':'integer'},'source_time':N,'frame_file':S,'reason':S}))}),
    'shots':arr(obj({'id':S,'name':S,'asset_id':S,'source_in':N,'source_out':N,'rate':N,'reason':S})),
    'audio':SCHEMA['properties']['audio'],
    'effects':arr(obj({'clip_id':S,'effect_id':{'type':'string','enum':['fade']},'fade_in':N,'fade_out':N,'reason':S})),
    'cover':obj({'enabled':{'type':'boolean'},'clip_id':S,'source_time':N}),
    'ending':obj({'fade_out_seconds':N}),
    'requirement_results':SCHEMA['properties']['requirement_results'],
    'unresolved':arr(S),'blocking_issues':arr(S),
})

def validate_brief(brief):
    if not isinstance(brief,dict):raise ValueError('请填写人物和主题')
    character=str(brief.get('character','')).strip();theme=str(brief.get('theme','')).strip()
    if not character or not theme:raise ValueError('请先填写主体人物和这条视频的主题')
    if len(character)>80 or len(theme)>10000:raise ValueError('人物或主题文字过长')
    duration=float(brief.get('duration',35))
    if not 5<=duration<=600:raise ValueError('目标时长应为5至600秒')
    return {'character':character,'theme':theme,'duration':duration,'style':str(brief.get('style','')),
        'character_mode':brief.get('character_mode','single')}

def create(body):
    from jobs import create_task,PLANNERS
    source=db.version(body['source_version']);brief=validate_brief(body['requirements'])
    notes=body.get('instruction_notes',{})
    if not isinstance(notes,dict) or any(not isinstance(v,str) or len(v)>40000 for v in notes.values()):raise ValueError('补充要求格式无效')
    allowed_notes={'assets','dialogue','music','references','effects','cover','revision'}
    if set(notes)-allowed_notes:raise ValueError('未知要求类型')
    music=body.get('bgm_asset_id') or source['snapshot'].get('bgm',{}).get('asset_id')
    if not music or db.asset(music)['kind']!='audio':raise ValueError('请在BGM区选择可用的独立配乐')
    allowed_file(db.asset(music)['payload']['path'])
    p=db.load(db.query('SELECT * FROM projects WHERE id=?',(source['project_id'],))[0],'payload')
    ident=db.uid('project');version_id=ident+'_baseline'
    # Empty means empty. Original Lanxiang clips and its baked mix never enter a new theme.
    state={'fps':source['snapshot']['fps'],'resolution':source['snapshot']['resolution'],'clips':[],
        'total_frames':0,'duration':0,'requirements':brief,'instruction_notes':notes,'clip_instructions':{},
        'audio_mode':'rebuild','bgm':{'asset_id':music,'enabled':True},'voices':[],'markers':[],'effects':[],
        'references':body.get('references',[]),'effect_references':body.get('effect_references',[]),
        'script':brief['theme'],'request_scope':'topic_creation'}
    reference_context(state)  # Resolve before creating a project, so a stale selection cannot leave an empty one.
    payload={**p['payload'],'topic_creation':True,'source_project':source['project_id'],'source_version':source['id'],
        'source_template':p['payload'].get('source_template') or source['project_id'],'native_project':None,
        'import_note':'按新人物与主题创作；当前需求没有沿用旧片的镜头或混音。'}
    with db.LOCK:
        db.execute('INSERT INTO projects VALUES(?,?,?,?)',(ident,__import__('workspace_management').suggested_name(brief['character'],brief['theme']),version_id,db.dumps(payload)))
        db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?)',(version_id,ident,None,'主题需求 · 等待AI选镜',db.now(),'pending',None,db.dumps(state),db.dumps(['新主题另建方案，原版本与镜头保留']),None))
        task=create_task(ident,version_id,'Codex 主题粗剪',prompt=brief['theme'],payload={'creation_state':state,**{k:body[k] for k in ('model','effort') if k in body}})
    PLANNERS.submit(worker,task,version_id)
    return {'project_id':ident,'version_id':version_id,'task_id':task}

def source_catalog(state):
    prompt=state['requirements']['character']+'\n'+state['requirements']['theme']+'\n'+'\n'.join(state['instruction_notes'].values())
    catalog=context_catalog(state,prompt)
    episodes=[]
    for row in db.query('SELECT episode,source,count(*) AS subtitle_count FROM source_dialogue_fts GROUP BY episode,source ORDER BY CAST(episode AS INTEGER)'):
        path=Path(row['source'])
        if not path.is_file():continue
        aid='episode_'+str(row['episode']);db.register('video','EP'+str(row['episode'])+' 完整原剧',{'path':str(allowed_file(path)),'episode':int(row['episode']),'original':True,'source':'已有全剧原片映射'},aid)
        episodes.append({'asset_id':aid,**row})
    catalog['episodes']=episodes
    # Provide original windows as search references, never as the new film's fixed sequence.
    catalog['registered_sources']=[db.load(r,'payload') for r in db.query("SELECT * FROM assets WHERE kind IN ('video','dialogue')") if not json.loads(r['payload']).get('baseline')]
    catalog['assets']=[a for a in catalog['assets'] if a['payload'].get('original') or a['kind'] in ('audio','dialogue')]
    return catalog

def request_rows(state):
    brief=state['requirements']
    return [{'id':'brief_character','scope':'新主题人物','text':'以'+brief['character']+'为主体，先确认称谓对应的人物'},
        {'id':'brief_theme','scope':'叙事主题','text':brief['theme']},
        {'id':'brief_duration','scope':'时长','text':'粗剪约'+str(brief['duration'])+'秒'},
        {'id':'brief_style','scope':'风格','text':brief['style'] or '用真实动态镜头先出最简粗剪'}]+requirements(state)

def compile_topic(state):
    consensus=db.query("SELECT value FROM settings WHERE key='consensus'")[0]['value']
    return '新主题创作任务：在一个Codex回合中找真实素材、选择短台词、排序镜头、编排BGM并形成可执行粗剪。\n'+db.dumps(state['requirements'])+'\n全部要求：\n'+db.dumps(request_rows(state))+'\n当前选用BGM：\n'+db.dumps(db.asset(state['bgm']['asset_id']))+reference_prompt(state)+'\n共识准则：\n'+consensus+'\n旧兰香版本保留，新主题不继承兰香的镜头顺序、对白锚点或完整混音。先出MVP，避免反复检查、反复听审和细节打磨。'

def compose(state,plan,scratch):
    if plan['identity']['status']!='confirmed':raise NeedsDecision('人物称谓尚有歧义：'+plan['identity']['name']+'；请查看任务中的候选证据')
    if not plan['identity']['evidence']:raise ValueError('人物确认缺少真实图帧依据')
    for evidence in plan['identity']['evidence']:
        frame=(scratch/evidence['frame_file']).resolve()
        if not frame.is_relative_to(scratch.resolve()) or not frame.is_file():raise ValueError('人物证据帧必须是本轮目录内实际抽取的原片图帧')
        if not db.query('SELECT episode FROM source_dialogue_fts WHERE episode=? LIMIT 1',(evidence['episode'],)):raise ValueError('人物依据的原片集数不存在')
    clips=[];seen=set()
    if not 1<=len(plan['shots'])<=120:raise ValueError('请提供1至120个真实动态镜头')
    for shot in plan['shots']:
        if shot['id'] in seen:raise ValueError('镜头ID重复')
        seen.add(shot['id']);asset=db.asset(shot['asset_id'])
        if asset['kind']!='video' or not asset['payload'].get('original'):raise ValueError('新主题必须使用原剧动态素材')
        path=allowed_file(asset['payload']['path']);limit=asset['payload'].get('duration') or probe(path)['duration']
        a,b,r=shot['source_in'],shot['source_out'],shot['rate']
        from codex_edit import finite
        finite(a,b,r)
        if a<0 or b<=a or b>limit+.001 or not .1<=r<=8:raise ValueError('AI选镜源范围或速度无效')
        clips.append({'id':shot['id'],'name':shot['name'],'asset_id':asset['id'],'source_in':a,'source_out':b,
            'source_duration':limit,'initial_source_range':[a,b],'source_mode':'original','episode':asset['payload'].get('episode'),
            'speeds':[{'start':0,'end':b-a,'rate':r}],'note':shot['reason']})
    result=copy.deepcopy(state);result['clips']=clips;result=normalize(result)
    if abs(result['duration']-state['requirements']['duration'])>max(1.5,state['requirements']['duration']*.1):raise ValueError('所选镜头总时长与目标差距过大，方案保留供继续调整')
    if plan['audio']['mode']!='rebuild':raise ValueError('新主题需要独立重排对白和BGM，不能使用旧混音')
    result['topic_identity']=plan['identity']
    result['effects']=[]
    for effect in plan.get('effects',[]):
        if effect['clip_id'] not in seen:raise ValueError('特效缺少对应镜头')
        result['effects'].append({'clip_id':effect['clip_id'],'effect_id':effect['effect_id'],
            'properties':{'fade_in':effect['fade_in'],'fade_out':effect['fade_out']}})
    ending=plan.get('ending',{}).get('fade_out_seconds',.5)
    if not isinstance(ending,(int,float)) or not 0<=ending<=3:raise ValueError('尾声淡出时长无效')
    result['ending']={'fade_out_frames':round(ending*result['fps'])}
    cover=plan.get('cover',{})
    if cover.get('enabled'):
        shot=next((c for c in result['clips'] if c['id']==cover['clip_id']),None)
        if shot is None or not shot['source_in']<=cover['source_time']<shot['source_out']:raise ValueError('封面须来自本片已选真实镜头')
        source=allowed_file(db.asset(shot['asset_id'])['payload']['path']);image=scratch/'封面_真实剧照.jpg'
        run([str(FFMPEG),'-hide_banner','-v','error','-nostdin','-ss',str(cover['source_time']),'-i',str(source),'-frames:v','1','-q:v','2',str(image)],timeout=40)
        result['cover_asset']=db.register('image',state['requirements']['character']+' · 真实剧照封面',{'path':str(image),'source_asset':shot['asset_id'],'source_time':cover['source_time'],'source':'本轮原剧选镜'})
    result=normalize(result)
    return result

def worker(task_id,version_id):
    from jobs import ACTIVE,ACTIVE_LOCK,check_cancel,render_worker,WRITER
    rpc=None
    try:
        check_cancel(task_id);v=db.version(version_id);state=v['snapshot'];scratch=DATA/'codex_edits'/task_id;scratch.mkdir(parents=True,exist_ok=True)
        selection=json.loads(db.query('SELECT payload FROM tasks WHERE id=?',(task_id,))[0]['payload'])
        text=compile_topic(state);rows=request_rows(state)
        (scratch/'新主题执行提示词.txt').write_text(text,encoding='utf8');(scratch/'新主题输入.json').write_text(db.dumps(state),encoding='utf8')
        db.task_update(task_id,status='running',phase='Codex确认人物、查找原片并自动编排镜头',prompt=text)
        catalog=source_catalog(state)
        from soundtrack import music_onsets
        accents=music_onsets(db.asset(state['bgm']['asset_id'])['payload']['path'])
        (scratch/'原片与音乐资料.json').write_text(db.dumps({'catalog':catalog,'music_accents':accents}),encoding='utf8')
        import sys
        prompt=text+'\n原剧资料：\n'+db.dumps(catalog)+'\n所选音乐的候选重音（信号检测，不是人工听审）：\n'+db.dumps(accents)+'\n执行规则：新片shots由你自主查找和排序，source_in/out是真实原片秒数，rate为画面速度。只用真实动态片段，通常单镜1至3秒；避免无用字幕、日常简陋造型和8至12秒无重组长原片。结合主题与人物成长安排有因果的顺序，按风格可速切，可让一条关键原声穿过多个镜头。不得把提到“三妹妹”的说话人直接当成三妹妹；利用全剧台词上下文、人物参照和必要少量原片抽帧确认身份，不强求全名，称谓明确指向同一角色即可。identity.evidence须引用本轮实际抽取并查看的原片帧，frame_file是当前目录下相对路径。身份仍有歧义则status=ambiguous，并说明需要哪一处确认，不猜人物。\n只在本轮目录'+str(scratch)+'内写少量研究样本；原剧、原工程、数据库和网站不修改。可用Python '+sys.executable+'、FFmpeg '+str(FFMPEG)+'；数据库只读查询。\naudio.voices可以引用实际episode_集数视频（以原剧秒数节选演员原声）或已登记独立原声，clip_id必须为新shots中的id，offset是镜头播放起点后几秒，原声保持原速；避免不相关或没有力量的台词。无需要时允许不加台词，不生成AI配音。语音净化isolate只用于明确演员说话的片段，不用于音乐和巴掌等音效。BGM乐段source_in/out都是所选音乐的源秒数，at是本片播放秒数；保持原速、连续覆盖新增镜头、循环时自然衔接，对白时退让，结尾温和淡出。markers给出重要动作的clip_id/offset以及对应音乐source_time和segment_index，两者时刻一致。不要求每刀强行卡点。requirement_results逐条使用全部要求中的id，尚无法落实的写unresolved，不声称完成。\n只做最简粗剪，选镜与人物必要确认一次即可，不循环校验、听审或打磨细节。返回受schema约束的完整方案，后台会直接执行。'
        prompt+='\n方案与验收边界：本回合只负责给出可执行参数，实际渲染和人声净化由后台随后执行。requirement_results.applied表示已落实到执行参数，不表示已渲染、去净或听审通过。没有渲染回执、尚未听审、需用户判断听感不是unresolved，也不能阻止导出。unresolved仅填写真正缺失的素材、身份仍有歧义或没有可执行参数的用户要求；不把用户未要求的去字、封面或其他加工列成未完成要求。'
        prompt+='\n本次粗剪执行器已接通effects、cover和ending字段：effects可按主题少量使用短淡入淡出（effect_id=fade，fade_in/out各0至3秒；不合适则空数组），会真实作用于对应镜头，不是只写说明。cover按要求选择本轮真实华丽/有气场的动态镜头中的一帧，source_time为该镜头范围内原剧秒数，后台实际导出剧照并作为预览封面；不需要时enabled=false、clip_id为空、source_time=0。ending.fade_out_seconds是画面尾声淡出，通常0.4至0.8秒；配乐在audio内安排较长温和渐弱，末镜须保留动态动作余韵。不要因为没有更复杂特效而阻止可行粗剪。明确人物身份、素材有效性和可执行时间线必须成立；个别尚未找到的指定场面可列在unresolved和逐条结果中，并先输出其余真实素材组成的粗剪，不编造剧情或假装全部完成。最后相忘于江湖等意境应优先按主题性收束理解，不必强行证明新增分手事件；若原剧没有相应剧情，不捏造分离事实，采用原剧真实末段相处/远景并清楚说明取舍。'
        prompt+=PLANNING_CONTRACT
        rpc=codex(selection)
        params={'cwd':str(scratch),'approvalPolicy':'never','sandbox':'workspace-write',**codex_model_params(selection)}
        if selection.get('resume_thread_id'):
            try:thread=rpc.request('thread/resume',{'threadId':selection['resume_thread_id'],**params},timeout=90)['thread']['id']
            except (RuntimeError,TimeoutError):thread=rpc.request('thread/start',params,timeout=90)['thread']['id']
        else:thread=rpc.request('thread/start',params,timeout=90)['thread']['id']
        db.task_update(task_id,thread_id=thread)
        final=[]
        def event(e):
            if e.get('method')=='item/completed' and e.get('params',{}).get('item',{}).get('type')=='agentMessage':
                final.append(e['params']['item'].get('text',''))
        turn=rpc.request('turn/start',{'threadId':thread,'input':[{'type':'text','text':prompt}],'outputSchema':TOPIC_SCHEMA},timeout=90,on_event=event)['turn']['id']
        with ACTIVE_LOCK:ACTIVE[task_id]=(rpc,thread,turn)
        deadline=time.monotonic()+1200
        while time.monotonic()<deadline:
            check_cancel(task_id)
            try:e=rpc.events.get(timeout=1)
            except queue.Empty:continue
            if e.get('_closed'):raise RuntimeError('Codex主题创作进程提前关闭')
            event(e)
            if e.get('method')=='turn/completed':
                if e['params']['turn'].get('status')!='completed':raise RuntimeError(str(e['params']['turn'].get('error')))
                break
        else:raise TimeoutError('主题创作超时，输入要求已保留')
        plan=json.loads(final[-1]);(scratch/'新主题选镜与执行方案.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf8')
        chosen=compose(state,plan,scratch)
        bundle={'state':chosen,'requirements':rows,'project_id':v['project_id'],'source_version':version_id,'sha256':hashlib.sha256(text.encode()).hexdigest(),'allow_partial_rough':True}
        edit={'summary':plan['summary'],'visual_edits':[],'audio':plan['audio'],'requirement_results':plan['requirement_results'],'unresolved':plan['unresolved'],'blocking_issues':plan.get('blocking_issues',[])}
        result,_=apply_plan(bundle,edit);result['topic_identity']=plan['identity'];check_cancel(task_id)
        ident=db.uid('v');db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,v['project_id'],version_id,'主题粗剪 · '+plan['summary'][:35],db.now(),'pending',None,db.dumps(result),db.dumps(['Codex按新人物与主题自主选镜、排序，并重排独立对白和BGM']),None))
        db.task_update(task_id,status='queued',phase='新主题编排已完成，等待导出',payload={**selection,'creation_state':state,'execution_report':result['execution_report'],'output_version':ident,'request_files':str(scratch),'topic_identity':plan['identity']})
        WRITER.submit(render_worker,task_id,ident)
    except InterruptedError as ex:db.task_update(task_id,status='cancelled',phase='新主题任务已取消，原作品保留',error=str(ex))
    except NeedsDecision as ex:
        plan=locals().get('plan',{})
        db.task_update(task_id,status='needs_input',phase='方案已保留，等待具体取舍',error=str(ex)[:1800],result=db.dumps({'blocking_issues':plan.get('blocking_issues',[]),'unresolved':plan.get('unresolved',[]),'plan':plan}))
    except Exception as ex:
        plan=locals().get('plan',{})
        db.task_update(task_id,status='failed',phase='主题粗剪未完成，要求与候选已保留',error=str(ex)[:1800],result=db.dumps({'unresolved':plan.get('unresolved',[]),'plan':plan,'request_files':str(locals().get('scratch',''))}))
    finally:
        with ACTIVE_LOCK:ACTIVE.pop(task_id,None)
        if rpc:rpc.close()
