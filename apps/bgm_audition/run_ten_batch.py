import json,subprocess,sys,datetime,urllib.request
from pathlib import Path
B=Path(__file__).resolve().parent;W=B.parents[1]
O=W/'outputs/2026-10-23/配乐查找/本地试听'
server=Path('C:/Users/39516/.codex/plugins/cache/bgm-audition-local/bgm-audition/0.1.0/server.py')
chart='https://www.kugou.com/yy/rank/home/1-59900.html'
cgtn='https://www.bilibili.com/video/BV18MYx6zExy/'
items=[
 ('Human Legacy','BV1a14y1u7oa','2026-10-22纯音乐榜第73；史诗电子方向',[chart]),
 ('Victory (Instrumental)','BV1g9dRYDEHD','2026-10-22纯音乐榜第55；9月CGTN称为常用混剪BGM',[chart,cgtn]),
 ('Star Sky (Instrumental)','BV1Su7HzqEYy','9月CGTN介绍为常用混剪BGM；另有9月视频使用。纯音乐版本单独核对，不将原版热度等同版本使用量',[cgtn,'https://www.bilibili.com/video/BV1rHYx6fEbV/']),
 ('Heart of Courage','BV1GSdRYWE8x','9月CGTN介绍为常用混剪BGM；史诗管弦方向，可能包含无歌词合唱',[cgtn]),
 ('Cornfield Chase','BV15bpSe2EWS','2026-10-06百万播放级视频标注使用；电影配乐、管风琴递进方向',['https://www.bilibili.com/video/BV16Epc6bEUM/']),
 ('境','BV18a4y117Zv','2026-10-22纯音乐榜第29；国风电子方向',[chart]),
 ('Memory Reboot','BV1is4y1H74h','2026-09-03与09-16均有20万播放以上视频标注使用；电子合成器递进方向',['https://www.bilibili.com/video/BV1h5td6EEnf/','https://www.bilibili.com/video/BV1w4ew6AEbE/']),
 ('反击 (Counter Attack)','BV17CaN6cE1c','2026-10-22纯音乐榜第68；9月24日音乐视频32万播放、4.8万收藏；电子高燃方向',[chart,'https://www.bilibili.com/video/BV17CaN6cE1c/']),
 ("无人之地 (no man's land)",'BV1MH4y1c7mm','2026-10-22纯音乐榜第60；近期受欢迎的情绪递进候选，宏大匹配度待用户听音',[chart]),
 ('在痛苦彻底撕裂之前Pt.2','BV154HL64E5G','2026-10-23短视频收藏人气榜第39；情绪递进候选，宏大匹配度待用户听音',['https://www.kugou.com/yy/rank/home/1-52767.html'])]
results=[];errors=[]
with subprocess.Popen([sys.executable,str(server)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=sys.stderr,text=True,encoding='utf-8') as p:
 def call(method,params={}):
  q={'jsonrpc':'2.0','id':len(results)+100,'method':method,'params':params}
  p.stdin.write(json.dumps(q)+'\n');p.stdin.flush()
  line=p.stdout.readline()
  if not line:raise RuntimeError('MCP exited')
  return json.loads(line)['result']
 init=call('initialize',{'protocolVersion':'2024-11-05'});listed=call('tools/list');health=call('tools/call',{'name':'status','arguments':{}})
 assert len(listed['tools'])==4 and not health.get('isError')
 for num,(name,bvid,why,sources) in enumerate(items,1):
  url='https://www.bilibili.com/video/'+bvid+'/'
  r=call('tools/call',{'name':'download_audio','arguments':{'url':url}})
  if r.get('isError'):
   errors.append({'name':name,'error':r});print('FAILED '+name,flush=True);continue
  media=json.loads(r['content'][0]['text'])
  results.append({'number':num,'name':name,'recent_evidence':why,'evidence_urls':sources,'media':media})
  (O/'十首试听清单.json').write_text(json.dumps({'scope':'2026-08-23至2026-10-23；近期上榜/实际使用/近期报道，非官方使用量排名。热度和音源版本分开。','items':results,'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
  print(json.dumps({'number':num,'name':name,'audio':media['audio_path'],'duration':media['duration'],'cached':media.get('cached',False)},ensure_ascii=False),flush=True)
 p.stdin.close();p.wait(timeout=10)
doc=['# 十首本地试听','', '按宏大、递进方向优先排序；近期依据是本周榜单、近两个月实际使用视频及同期报道，不冒称平台使用量前十。前八首优先，末两首为近期流行情绪配乐候选。AI已检查文件和解码，实际听感由用户确认。','']
for x in results:
 m=x['media'];doc += [f"## {x['number']:02}. {x['name']}",'',f"![{x['name']}]({Path(m['audio_path']).as_posix()})",'',x['recent_evidence'],'',f"[音源]({m['source_url']}) | "+' · '.join(f'[近期依据{i+1}]({u})' for i,u in enumerate(x['evidence_urls'])),'']
(O/'十首直接听.md').write_text('\n'.join(doc),encoding='utf-8')
(B/'installed_mcp_check.json').write_text(json.dumps({'initialize':init,'tools':[t['name'] for t in listed['tools']],'status':health,'downloaded_count':len(results),'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
print('COMPLETE '+str(len(results)),flush=True)
