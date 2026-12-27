import json
import re
from pathlib import Path
from config import ROOT, WORKSPACE, DATA, CONSENSUS_FILE
from media import probe, digest
from domain import normalize
import storage as db

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def insert_project(ident, name, movie, timeline, clips, mix, music, source_data):
    if db.query('SELECT id FROM projects WHERE id=?',(ident,)):
        return
    info=probe(movie)
    movie_id=db.register('video',name+' · 固定基准成片',{'path':str(movie),'duration':info['duration'],'sha256':digest(movie),'project_id':ident,'baseline':True},ident+'_movie')
    mix_id=db.register('audio',name+' · 已认可完整混音',{'path':str(mix),'duration':probe(mix)['duration'],'project_id':ident},ident+'_mix')
    music_id=None
    if music and Path(music).is_file():
        music_id=db.register('audio',Path(music).stem,{'path':str(music),'duration':probe(music)['duration'],'project_id':ident,'music':True})
    state=normalize({'fps':30,'resolution':[1280,720],'clips':clips,'mix_asset':mix_id,'audio_mode':'locked_mix','bgm':{'asset_id':music_id,'enabled':False,'gain_db':-5,'locked':True},'markers':[],'effects':[],'script':'沿用已认可的原片人物成长、台词和声画关系；测试修改只进入独立版本。','references':[]})
    version_id=ident+'_baseline'
    payload={'movie_asset':movie_id,'source_movie':str(movie),'baseline_hash':digest(movie),'source_data':str(source_data),'baseline_label':timeline,'import_note':'已认可成片按原时间线分段，保留原艺术字与完整混音；原剧素材作为单独可回查的候选。','native_project':None}
    db.execute('INSERT INTO projects VALUES(?,?,?,?)',(ident,name,version_id,db.dumps(payload)))
    db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?)',(version_id,ident,None,timeline,db.now(),'ready',str(movie),db.dumps(state),db.dumps(['原版导入，固定基准']),None))

def seed():
    db.initialize()
    if not db.query("SELECT key FROM settings WHERE key='consensus'"):
        text=CONSENSUS_FILE.read_text(encoding='utf-8') if CONSENSUS_FILE.exists() else '真实原剧素材与演员台词，先粗剪；只改本次需求，保留旧版。'
        # Latest user instruction takes precedence over archived stopping and QA boundaries.
        text+='\n\n工作台开发验证规则（2026-10-14）：本次用户明确要求反复验证；允许在独立测试版本中修改、导出和浏览器回归。已认可原成片保留为固定基准。旧文中不反复检查的规则仅属于当时成片交付阶段。'
        db.execute('INSERT INTO settings VALUES(?,?)',('consensus',text))
    rdir=WORKSPACE/'outputs/兰香主母之路_卡点剧本_20261014/R06'
    r=read(rdir/'卡点分镜_R06.json')
    movie=rdir/'粗剪_R06_横屏.mp4'
    movie_duration=probe(movie)['frames']/30
    actual=read(ROOT/'fixtures/lanxiang_r06_actual_cuts.json')['frames']
    if sum(actual.values())!=round(movie_duration*30):
        raise RuntimeError('R06 实际视频帧数已变化，需要重新定位成片切点')
    clips=[]
    cursor=0
    for row in r['rows']:
        ident='lx_'+row['shot_id']
        original=db.register('video',row['visual'],{'path':row['original_file'],'source_in':row['source_in_seconds'],'source_out':row['source_out_seconds'],'episode':row['episode'],'still':row.get('still'),'tags':[row['phase']],'intent':row['edit_intent'],'project_id':'lanxiang_r06','original':True},ident+'_original')
        n=actual[row['shot_id']]
        clips.append({'id':ident,'name':row['visual'],'asset_id':'lanxiang_r06_movie','source_in':cursor/30,'source_out':(cursor+n)/30,'source_duration':movie_duration,'speeds':[{'start':0,'end':n/30,'rate':1}],'original_asset':original,'original_range':[row['source_in_seconds'],row['source_out_seconds']],'episode':row['episode'],'note':row['edit_intent']})
        cursor+=n
    insert_project('lanxiang_r06','兰香 · 主母之路',movie,'R06 · 已有成片',clips,rdir/'R06_独立音乐与原声.wav',r['music']['source_file'],rdir/'卡点分镜_R06.json')
    old=db.version('lanxiang_r06_baseline')
    if old['snapshot']['total_frames']!=cursor:
        corrected=old['snapshot'];corrected['clips']=clips;corrected=normalize(corrected)
        db.execute('UPDATE versions SET snapshot=?,changes=? WHERE id=?',(db.dumps(corrected),db.dumps(['原版按真实成片 1550 帧导入；旧回执 1556 帧，相差 6 帧。原视频未修改。']),'lanxiang_r06_baseline'))
    for voice in r['dialogue']:
        db.register('dialogue',voice['text'],{'path':voice['existing_raw_audio'],'episode':voice['episode'],'source_in':voice['source_in_seconds'],'source_out':voice['source_out_seconds'],'speaker':voice['speaker'],'use':voice['use'],'project_id':'lanxiang_r06'},'lx_voice_'+voice['id'])
    qdir=WORKSPACE/'outputs/求不得横屏粗剪_20261013'
    t=read(qdir/'执行时间线_13.json')
    audio=read(qdir/'素材与音轨执行_13.json')
    restore=read(qdir/'素材源表.json')['source_restore']
    names={x.get('native_asset_id'):x for x in restore}
    ordered=sorted(t['imageItems']+t['videoItems'],key=lambda c:c['startFrame'])
    clips=[]
    for i,item in enumerate(ordered):
        evidence=names.get(item['assetId'],{})
        a=item['startFrame']/30
        b=(item['startFrame']+item['durationFrames'])/30
        title='书法封面' if item['type']=='image' else evidence.get('shot_id',f'原成片第{i+1}镜')
        clips.append({'id':'qbd_'+str(i+1),'name':title,'asset_id':'qiu_bu_de_v13_movie','source_in':a,'source_out':b,'source_duration':t['durationFrames']/30,'speeds':[{'start':0,'end':b-a,'rate':1}],'episode':None,'note':'保留最终版画面、艺术字与声音；本镜来源为已有成片分段。'})
        if evidence.get('source_path') and Path(evidence['source_path']).is_file():
            oid=db.register('video',title+' · 原剧来源',{'path':evidence['source_path'],'source_in':evidence['source_window'][0],'source_out':evidence['source_window'][1],'project_id':'qiu_bu_de_v13','original':True},'qbd_original_'+str(i+1))
            clips[-1]['original_asset']=oid
    music_candidates=list((WORKSPACE/'work/求不得粗剪_20261013').rglob('*爱殇*.wav'))
    music=next((p for p in music_candidates if '两处' not in p.name and '预混' not in p.name),None)
    insert_project('qiu_bu_de_v13','赵星棠 · 求不得',qdir/'粗剪_13_横屏.mp4','13 · 最终版',clips,Path(audio['audio']),music,qdir/'执行时间线_13.json')
    for i,voice in enumerate(audio['voices']):
        db.register('dialogue',voice['text']+f' · 第{i+1}处',{'path':voice['file'],'episode':36,'source_in':voice['source'][0],'source_out':voice['source'][1],'project_id':'qiu_bu_de_v13','use':'最终版保留的演员真实原声'},'qbd_voice_'+str(i+1))
    reference_root=Path(r'E:/自媒体公共素材/优秀二创参考')
    if not db.query("SELECT id FROM assets WHERE kind='reference'"):
        videos=sorted(reference_root.rglob('*.mp4')) if reference_root.exists() else []
        videos=[p for p in videos if not any(s in p.parts for s in ['重复镜头初筛','临时','原剧粗查'])]
        for p in videos[:100]:
            db.register('reference',p.stem,{'path':str(p),'source':'已有优秀二创本地库'})
    with db.connection() as con:
        con.execute('CREATE VIRTUAL TABLE IF NOT EXISTS source_dialogue_fts USING fts5(episode UNINDEXED, start UNINDEXED, end UNINDEXED, text, source UNINDEXED, speaker UNINDEXED, status UNINDEXED)')
        if con.execute('SELECT count(*) FROM source_dialogue_fts').fetchone()[0]==0:
            mapped_root=WORKSPACE/'outputs/全47集台词索引_20261013/官方字幕采集_20261014'
            for mapped in sorted(mapped_root.glob('*_原片映射.json')):
                for row in read(mapped):
                    a,b=row.get('原片开始秒'),row.get('原片结束秒')
                    if isinstance(a,(int,float)) and isinstance(b,(int,float)) and b>a and row.get('原片'):
                        con.execute('INSERT INTO source_dialogue_fts VALUES(?,?,?,?,?,?,?)',(row['集数'],a,b,row['台词'],row['原片'],row.get('真实角色名','待核'),row.get('时间状态','按已有映射定位，未听审')))
        con.execute('CREATE VIRTUAL TABLE IF NOT EXISTS dialogue_fts USING fts5(episode UNINDEXED, start UNINDEXED, end UNINDEXED, text, source UNINDEXED, tokenize="unicode61")')
        if con.execute('SELECT count(*) FROM dialogue_fts').fetchone()[0]==0:
            root=WORKSPACE/'outputs/全47集台词索引_20261013/官方字幕采集_20261014'
            for srt in sorted(root.glob('*_官方简体.srt')):
                m=re.search(r'EP(\d+)',srt.name)
                if not m:
                    continue
                episode=int(m[1]); source=Path(r'E:/自媒体原剧素材/兰香如故/全47集_小体积')/f'EP{episode:02}_兰香如故.mp4'
                for match in re.finditer(r'(\d\d):(\d\d):(\d\d)[,.](\d+)\s*-->\s*(\d\d):(\d\d):(\d\d)[,.](\d+)\s*\n([^\n]+(?:\n(?!\d+\s*\n|\n)[^\n]+)*)',srt.read_text(encoding='utf-8-sig')):
                    nums=list(map(int,match.groups()[:8]))
                    start=nums[0]*3600+nums[1]*60+nums[2]+nums[3]/1000
                    end=nums[4]*3600+nums[5]*60+nums[6]+nums[7]/1000
                    con.execute('INSERT INTO dialogue_fts VALUES(?,?,?,?,?)',(episode,start,end,match[9].strip(),str(source)))

if __name__=='__main__':
    seed()
    print(json.dumps({'projects':db.query('SELECT id,name FROM projects'),'assets':db.query('SELECT kind,count(*) AS count FROM assets GROUP BY kind'),'dialogues':db.query('SELECT count(*) AS count FROM dialogue_fts')},ensure_ascii=False))
