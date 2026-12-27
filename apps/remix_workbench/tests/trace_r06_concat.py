import json,sys,subprocess,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import DATA,WORKSPACE
root=WORKSPACE/'outputs/兰香主母之路_卡点剧本_20261014/R06'
cmd=json.loads((root/'render_command_R06.json').read_text(encoding='utf-8'))
plan=json.loads((root/'卡点分镜_R06.json').read_text(encoding='utf-8'))
stop=cmd.index('-filter_complex');inputs=cmd[:stop]
filters=cmd[stop+1]
for i in range(len(plan['rows'])):
    color=f'{40+i*9:02x}'*3
    filters=filters.replace(f'format=yuv420p[v{i}]',f'format=yuv420p,drawbox=x=0:y=0:w=8:h=8:color=0x{color}:t=fill[v{i}]')
filters=filters.replace('[outv]','[full]')+';[full]crop=8:8:0:0,format=rgb24[trace]'
args=inputs+['-filter_complex',filters,'-map','[trace]','-an','-frames:v','1556','-r','30','-fps_mode','cfr','-t',str(1556/30),'-pix_fmt','rgb24','-f','rawvideo','pipe:1']
r=subprocess.run(args,capture_output=True,timeout=90,creationflags=subprocess.CREATE_NO_WINDOW)
if r.returncode:
    raise RuntimeError(r.stderr.decode('utf-8','replace')[-1000:])
counts=[0]*len(plan['rows'])
for offset in range(0,len(r.stdout),8*8*3):
    gray=r.stdout[offset]
    i=min(len(counts)-1,max(0,round((gray-40)/9)))
    counts[i]+=1
result={'total':sum(counts),'rows':[{'shot_id':row['shot_id'],'planned':row['duration_frames'],'actual':n} for row,n in zip(plan['rows'],counts)],'method':'原导出命令相同输入与完整滤镜；以灰色标记逐段统计原合成链输出，不修改原视频'}
(DATA/'r06_concat_trace.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))
