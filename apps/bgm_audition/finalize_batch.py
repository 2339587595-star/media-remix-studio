import json,datetime,runpy
from pathlib import Path
B=Path(__file__).resolve().parent;W=B.parents[1]
O=W/'outputs/2026-10-23/配乐查找/本地试听'
batch=json.loads((O/'十首试听清单.json').read_text(encoding='utf-8'))
assert len(batch['items'])==10 and not batch['errors']
assert all(Path(x['media']['audio_path']).exists() and x['media']['technical_decode_verified'] for x in batch['items'])
catalog=W/'outputs/2026-10-23/配乐查找/近两个月纯音乐与剪辑BGM'
bp=catalog/'B站候选核对.json';rows=json.loads(bp.read_text(encoding='utf-8'))
x=next(x for x in batch['items'] if x['name']=='反击 (Counter Attack)');m=x['media']
entry={'曲名':x['name'],'bvid':m['id'],'url':m['source_url'],'title':m['title'],'uploader':m['uploader'],'duration':m['duration'],'upload_date':m['upload_date'],'说明':'曲名及BUTON署名对应；近期上榜与9月音乐视频交叉核对；搬运试听','metadata_verified':True,'listening_verified':False,'local_audio':m['audio_path']}
rows=[r for r in rows if r['bvid']!=entry['bvid']]+[entry]
bp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
runpy.run_path(str(W/'work/_agents/codex-window-seasons-01a167d7/music_search/build_bgm_catalog.py'))
(catalog/'近期补充4首.json').write_text(json.dumps([x for x in batch['items'] if x['name'] in ['Star Sky (Instrumental)','Heart of Courage','Cornfield Chase','Memory Reboot']],ensure_ascii=False,indent=2),encoding='utf-8')
sp=W/'work/_agents/codex-window-seasons-01a167d7/模型工作状态.json';s=json.loads(sp.read_text(encoding='utf-8-sig'))
s.setdefault('user_feedback',[]).append({'version':'配乐寻找','request':'用户要求把yt-dlp装成插件；不打开网站听歌；本次下载10首，优先最近两个月常用、宏大递进候选，不随意凑数。'})
s['music_identification'].update(status='10首本地MP3已交付待用户听音；宏大方向优先，后两首为近期情绪递进候选；未确认目标曲',local_audition_catalog=str(O/'十首直接听.md'),local_audition_manifest=str(O/'十首试听清单.json'),local_audition_count=10,plugin_id='bgm-audition@bgm-audition-local',plugin_installed=True,plugin_enabled=True,plugin_native_tools_visible_in_this_turn=False,plugin_mcp_verified=True,bilibili_matched_count=len([r for r in rows if r.get('metadata_verified') and not r['说明'].startswith('待核')]))
s['next_step']='用户直接听10首本地音频并指出最接近者；据反馈收敛目标曲，再给v05黑底完整横构图配乐。'
sp.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'count':10,'all_decoded':True,'catalog':str(O/'十首直接听.md'),'tracks':[{ 'number':x['number'],'name':x['name'],'path':x['media']['audio_path'],'duration':x['media']['duration']} for x in batch['items']]},ensure_ascii=False))
