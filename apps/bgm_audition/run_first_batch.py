import json,subprocess,sys
from pathlib import Path
B=Path(__file__).resolve().parent
server=B/'plugin-marketplace/plugins/bgm-audition/server.py'
requests=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2024-11-05'}},{'jsonrpc':'2.0','id':2,'method':'tools/list'},{'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'status','arguments':{}}}]
urls=['https://www.bilibili.com/video/BV1a14y1u7oa/','https://www.bilibili.com/video/BV1g9dRYDEHD/','https://www.bilibili.com/video/BV18a4y117Zv/']
requests += [{'jsonrpc':'2.0','id':4+i,'method':'tools/call','params':{'name':'download_audio','arguments':{'url':url}}} for i,url in enumerate(urls)]
results=[]
with subprocess.Popen([sys.executable,str(server)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=sys.stderr,text=True,encoding='utf-8') as p:
 for req in requests:
  p.stdin.write(json.dumps(req)+'\n');p.stdin.flush()
  line=p.stdout.readline()
  if not line:raise RuntimeError('MCP exited before reply')
  result=json.loads(line);results.append(result)
  print(json.dumps(result,ensure_ascii=False),flush=True)
 p.stdin.close();p.wait(timeout=10)
(B/'first_batch_mcp_receipt.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
