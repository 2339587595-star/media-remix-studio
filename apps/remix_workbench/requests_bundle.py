"""Capture the final human edit as one visible, immutable Codex request."""
import copy,json,re,hashlib
from pathlib import Path
from config import WORKSPACE,allowed_file
from domain import normalize
from sources import original_source
from media import probe
import storage as db
from request_context import packed

NOTE_NAMES={'revision':'本次完整返修','assets':'素材与选镜','dialogue':'台词与对白','music':'BGM与音乐卡点','references':'叙事参考','effects':'特效','cover':'封面'}

def reference_context(state):
    """Resolve selected IDs to the actual examples, for every full-film entry point."""
    result={'examples':[],'effect_images':[]}
    for field,kind,key in [('references','reference','examples'),('effect_references','image','effect_images')]:
        ids=state.get(field,[])
        if not isinstance(ids,list) or any(not isinstance(aid,str) for aid in ids):
            raise ValueError('参考选择格式无效')
        for aid in dict.fromkeys(ids):
            asset=db.asset(aid)
            if asset['kind']!=kind:raise ValueError('参考素材类型无效')
            payload=dict(asset['payload'])
            payload['path']=str(allowed_file(payload['path']))
            result[key].append({'asset_id':aid,'name':asset['name'],**payload})
    return result

def reference_prompt(state):
    refs=reference_context(state)
    if not any(refs.values()):return ''
    from effects import library
    return ('\n已设为参考的优秀二创与特效参考图（属于本次完整要求）：\n'+db.dumps(refs)
        +'\n参考规则：读取实际案例或参考图，只针对本次主题查看必要片段；不能只根据素材名声称已学习。'
        '借鉴叙事、镜头衔接、卡点、变速、转场和视觉设计，具体取舍写入requirement_results；'
        '不把案例画面或声音当成原剧素材，不照搬全部特效。用户明确指定的参考片段或效果优先。'
        '当前执行器仅执行输出schema支持的操作；不能用文字描述冒充已经添加特效，无法直接执行的效果须说明。'
        '\n工作台特效库的实际能力（教程不等于已实现）：\n'+db.dumps(library()['processors']))

def requirements(state):
    rows=[]
    for key,text in state.get('instruction_notes',{}).items():
        for index,line in enumerate(re.split(r'[\n；;]+',text)):
            if line.strip():rows.append({'id':key+'_'+str(index),'scope':NOTE_NAMES.get(key,key),'text':line.strip()})
    for clip_id,text in state.get('clip_instructions',{}).items():
        if any(c['id']==clip_id for c in state['clips']) and text.strip():
            rows.append({'id':'clip_'+clip_id,'scope':'镜头 '+clip_id,'text':text.strip()})
    for aid in dict.fromkeys(state.get('references',[])):
        rows.append({'id':'reference_'+aid,'scope':'优秀二创参考','text':'结合本次主题借鉴已选案例 '+db.asset(aid)['name']+'，说明采用哪些手法及取舍'})
    for aid in dict.fromkeys(state.get('effect_references',[])):
        rows.append({'id':'effect_reference_'+aid,'scope':'特效参考图','text':'结合已上传特效参考图 '+db.asset(aid)['name']+' 设计；只报告实际可执行的处理'})
    return rows

def context_catalog(state,prompt=''):
    clips=[];candidates=[];subtitle_rows=[]
    for c in state['clips']:
        try:
            mapped=original_source(c);original=mapped['clip'];a=original['source_in'];b=original['source_out']
            refs=db.query('SELECT episode,start,end,text,speaker,status,source FROM source_dialogue_fts WHERE episode=? AND end>? AND start<? LIMIT 40',(original.get('episode'),a-4,b+4))
            clips.append({'clip_id':c['id'],'name':c['name'],'original_asset':mapped['asset']['id'],'source_in':a,'source_out':b,'duration':c['duration_frames']/state['fps'],'subtitles':refs})
            candidates.append(mapped['asset']);subtitle_rows.extend(refs)
        except (ValueError,KeyError):pass
    terms=[]
    for phrase in re.findall(r'[\u4e00-\u9fff]{2,20}',prompt):
        terms.append(phrase)
        if len(phrase)>5:terms.extend(phrase[i:i+4] for i in range(len(phrase)-3))
    for term in list(dict.fromkeys(terms))[:40]:
        found=db.query('SELECT episode,start,end,text,speaker,status,source FROM source_dialogue_fts WHERE text LIKE ? LIMIT 30',('%'+term+'%',))
        subtitle_rows.extend(found)
        for hit in found[:12]:
            subtitle_rows.extend(db.query('SELECT episode,start,end,text,speaker,status,source FROM source_dialogue_fts WHERE episode=? AND end>? AND start<? LIMIT 16',(hit['episode'],float(hit['start'])-8,float(hit['end'])+8)))
    unique={json.dumps(r,ensure_ascii=False,sort_keys=True):r for r in subtitle_rows}
    for row in unique.values():
        path=Path(row['source'])
        if path.is_file():
            ident='episode_'+str(row['episode'])
            db.register('video',f'EP{int(row["episode"]):02} 原剧完整素材',{'path':str(allowed_file(path)),'episode':int(row['episode']),'original':True,'source':'已有原片映射字幕索引'},ident)
            row['asset_id']=ident
    all_assets=[db.load(r,'payload') for r in db.query("SELECT * FROM assets WHERE kind IN ('audio','dialogue','video')")]
    paths=[WORKSPACE/'work/全47集台词索引_20261013/WorkBuddy_台词整理/已核实人物参照.json',WORKSPACE/'outputs/全47集台词索引_20261013/官方字幕采集_20261014']
    return {'clips':clips,'subtitle_context':list(unique.values()),
        'assets':all_assets,'role_reference_paths':[str(p) for p in paths if p.exists()],
        'database':str(db.DB),'search_instruction':'称谓和素材名可以不同。搜索全剧字幕与人物关系记录，判断说话人与被称呼者；不可仅因素材标签没有称谓而拒绝。字幕出现称谓不证明画面中的人就是被称呼者。'}

def default_audio(state,project_id):
    template=db.query('SELECT payload FROM projects WHERE id=?',(project_id,))
    template=json.loads(template[0]['payload']).get('source_template',project_id) if template else project_id
    if template!='lanxiang_r06':return {'note':'优先保持已独立登记的演员原声；按最终镜头重新安排，不得冒充对白已从完整混音分离。','voices':state.get('voices',[])}
    source=WORKSPACE/'outputs/兰香主母之路_卡点剧本_20261014/R06/卡点分镜_R06.json'
    rows=json.loads(source.read_text(encoding='utf8'))['dialogue'];anchors={'D01':'lx_S01','D02':'lx_S03','D03':'lx_S10-A','FX01':'lx_S06-B'};voices=[]
    for row in rows:
        clip=next((c for c in state['clips'] if c['id']==anchors[row['id']]),None)
        if clip is None:continue
        original=original_source(clip)['clip'];offset=.43 if row['id']=='D01' else row['source_in_seconds']-original['source_in']
        aid='lx_voice_'+row['id'];asset=db.asset(aid);duration=probe(asset['payload']['path'])['duration']
        voices.append({'asset_id':aid,'clip_id':clip['id'],'offset':offset,'source_in':0,'source_out':duration,'gain_db':row['gain_db'],'text':row['text'],'note':row['use']})
    return {'voices':voices,'bgm_asset_id':state['bgm']['asset_id'],'music_reference':json.loads(source.read_text(encoding='utf8'))['music'],
        'note':'这里是重新编排的参照，最终位置由Codex按当前镜头判断。原声短源不等于已去除剧集背景音乐。'}

def compile_request(version_id,state=None):
    from execution_policy import allows_partial, PLANNING_CONTRACT
    version=db.version(version_id);state=normalize(state or version['snapshot'])
    reqs=requirements(state)
    consensus=db.query("SELECT value FROM settings WHERE key='consensus'")[0]['value']
    short=[{'order':i+1,'id':c['id'],'name':c['name'],'asset_id':c['asset_id'],'source_in':c['source_in'],'source_out':c['source_out'],'speeds':c['speeds'],'timeline_start':c['start_frame']/state['fps'],'duration':c['duration_frames']/state['fps']} for i,c in enumerate(state['clips'])]
    brief=state.get('requirements',{})
    header='你是本次整片返修的Codex剪辑执行者。用户已在工作台完成镜头调整，以下是最终状态；本轮一次性处理所有要求。\n镜头修改优先保留，只按明确返修需求再修改。演员对白单独定位；音乐保持自身节奏并重新对齐关键动作，不得把旧完整混音从0秒直接套到变长的画面。禁止AI配音、编造原片时间、覆盖旧版本或发布网站。\n'
    header+='本次完整返修及单镜明确要求优先于继承的旧默认。例如本轮要求50秒，覆盖旧的35秒；“优先”台词是选句偏好，不是每句必须保留。要求恢复某镜原声时，应在原有句数上限内优先保留本轮指定句，替换较弱的旧句并说明选择，不因可协调的旧默认停止。真正无法兼容的新明确要求才需要澄清。新增场景用insert_shots，已有镜头需要变长时使用allow_duration_change=true；执行器会重建总时长与声画锚点。\n'
    header+='当前BGM选择是最终编辑数据。继承文字要求“沿用当前选中”但残留旧歌名时，以实际bgm.asset_id为准；本次完整返修明确要求换成另一首歌时才覆盖当前选择。不要无视用户已经选用的新配乐。\n'
    current_audio={k:state[k] for k in ('audio_mode','mix_asset','bgm','voices','markers') if k in state}
    text=header+PLANNING_CONTRACT+'\n主题与约束：\n'+packed(brief)+'\n最终镜头方案：\n'+packed(short)+'\n当前声音与卡点设置：\n'+packed(current_audio)+'\n逐条要求：\n'+packed(reqs)+reference_prompt(state)+'\n置顶共识：\n'+consensus
    if not reqs:text+='\n无新增文字要求；按最终镜头重建对白与连续音乐，并列出实际卡点和沿用项。'
    return {'source_version':version_id,'state':state,'requirements':reqs,'prompt':text,'allow_partial_rough':allows_partial(state),
        'sha256':hashlib.sha256(db.dumps(state).encode()).hexdigest(),'project_id':version['project_id']}
