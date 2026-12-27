"""每0.25秒取一帧，每页10×8格；可传入其他视频目录。只读取视频。"""
import argparse,concurrent.futures,datetime,html,json,math,os,pathlib,subprocess,sys,threading
import cv2,imageio_ffmpeg,numpy as np
from PIL import Image,ImageDraw,ImageFont

HERE=pathlib.Path(__file__).resolve().parent
DEFAULT_INPUT=HERE.parent/'视频'
FF=imageio_ffmpeg.get_ffmpeg_exe()
FONT=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',14)
HEAD=ImageFont.truetype(r'C:\Windows\Fonts\msyhbd.ttc',20)
COLS,PER=10,80
lock=threading.Lock()
CREATE=getattr(subprocess,'CREATE_NO_WINDOW',0)

def load_sources(folder):
    if folder.is_file():
        return [{'id':'001','author':'','title':folder.stem,'source':str(folder),'source_url':''}]
    manifest=folder.parent/'数据'/'逐条详情采集.json'
    if manifest.is_file() and folder.resolve()==DEFAULT_INPUT.resolve():
        rows=json.loads(manifest.read_text(encoding='utf8'))
        return [{'id':f"{int(x['sample_no']):03d}",'author':x.get('author',''),'title':x.get('title',''),'source':x.get('local_video_path',''),'source_url':x.get('source_url','')} for x in rows]
    files=sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in ('.mp4','.mov','.mkv','.m4v','.webm','.avi'))
    return [{'id':f'{i:03d}','author':'','title':p.stem,'source':str(p),'source_url':''} for i,p in enumerate(files,1)]

def generate(row,step,out):
    source=pathlib.Path(row['source']);target=out/row['id'];target.mkdir(parents=True,exist_ok=True)
    done=target/'完成.json'
    if done.exists():
        old=json.loads(done.read_text(encoding='utf8'))
        if old.get('source')==str(source) and source.is_file() and old.get('source_size')==source.stat().st_size and old.get('source_mtime_ns')==source.stat().st_mtime_ns and old.get('step')==step and old.get('status')=='完成' and all((target/name).exists() for name in old.get('sheets',[])):
            return old
    result={**row,'source':str(source),'step':step,'status':'失败','sheets':[]}
    proc=None
    try:
        if not source.is_file():raise FileNotFoundError('原视频不存在')
        cap=cv2.VideoCapture(str(source));w=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH));h=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT));fps=cap.get(cv2.CAP_PROP_FPS);total=cap.get(cv2.CAP_PROP_FRAME_COUNT);cap.release()
        if min(w,h,fps,total)<=0:raise RuntimeError('无法读取视频尺寸或时长')
        duration=total/fps
        cw=192 if w>=h else int(192*.62);cw-=cw%2;ch=round(cw*h/w);ch-=ch%2
        cmd=[FF,'-hide_banner','-v','error','-i',str(source),'-an','-vf',f'fps={1/step:.8f}:start_time=0,scale={cw}:{ch}','-pix_fmt','rgb24','-f','rawvideo','pipe:1']
        proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=CREATE)
        sz=cw*ch*3;frames=[];prev=None;changes=[];n=0
        def savepage(part,page):
            r=(len(part)+COLS-1)//COLS
            im=Image.new('RGB',(COLS*(cw+4)+4,44+r*(ch+20)),'#111');d=ImageDraw.Draw(im)
            d.text((6,8),f"{row['id']} {row['author'][:14]}  {part[0][0]:.2f}–{part[-1][0]:.2f}s / {duration:.1f}s  {step:g}秒/格",font=HEAD,fill='#ffd84d')
            for j,(t,arr,changed) in enumerate(part):
                x=4+(j%COLS)*(cw+4);y=44+(j//COLS)*(ch+20)
                im.paste(Image.fromarray(arr),(x,y+18));d.text((x+2,y),f'{t:.2f}',font=FONT,fill='#ff5050' if changed else '#ddd')
                if changed:d.rectangle((x-2,y+16,x+cw+1,y+ch+19),outline='#ff3030',width=3)
            name=f"{row['id']}_{page:03d}.jpg";im.save(target/name,quality=82,optimize=True);result['sheets'].append(name)
        while True:
            raw=proc.stdout.read(sz)
            if not raw:break
            while len(raw)<sz:
                b=proc.stdout.read(sz-len(raw))
                if not b:break
                raw+=b
            if len(raw)!=sz:raise RuntimeError('抽帧数据不完整')
            a=np.frombuffer(raw,np.uint8).reshape(ch,cw,3)
            hsv=cv2.cvtColor(a,cv2.COLOR_RGB2HSV);hist=cv2.calcHist([hsv],[0,1],None,[32,16],[0,180,0,256]);cv2.normalize(hist,hist)
            changed=prev is not None and cv2.compareHist(prev,hist,cv2.HISTCMP_BHATTACHARYYA)>.38
            t=round(n*step,3)
            if changed:changes.append(t)
            prev=hist;frames.append((t,a.copy(),changed));n+=1
            if len(frames)==PER:savepage(frames,len(result['sheets'])+1);frames=[]
        rc=proc.wait(timeout=30)
        if frames:savepage(frames,len(result['sheets'])+1)
        if rc!=0 or not n:raise RuntimeError(f'抽帧失败，进程状态 {rc}，帧数 {n}')
        result.update(source_size=source.stat().st_size,source_mtime_ns=source.stat().st_mtime_ns,status='完成',duration=round(duration,3),size=[w,h],source_fps=round(fps,3),frame_count=n,change_candidates_seconds=changes,notes='红框表示相邻采样画面有明显变化，非逐帧硬切检测；标记时间为采样时刻。')
    except Exception as e:
        if proc and proc.poll() is None:proc.kill();proc.wait()
        result['error']=str(e)[:400]
    done.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    with lock:print(f"{row['id']} {result['status']} {len(result['sheets'])}张 / {result.get('frame_count',0)}格",flush=True)
    return result

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--input',type=pathlib.Path,required=True);ap.add_argument('--output',type=pathlib.Path);ap.add_argument('--step',type=float,default=.25);ap.add_argument('--workers',type=int,default=2);args=ap.parse_args()
    if not args.input.exists():raise SystemExit(f'视频文件或目录不存在：{args.input}')
    args.input=args.input.resolve()
    if args.output is None:
        args.output=(args.input.parent/(args.input.stem+'_低倍速预览')/'预览图') if args.input.is_file() else (args.input/'低倍速预览'/'预览图')
    args.output=args.output.resolve()
    result_root=args.output.parent
    if not 0.05<=args.step<=5:raise SystemExit('采样间隔需在0.05到5秒之间')
    rows=load_sources(args.input);args.output.mkdir(parents=True,exist_ok=True)
    print(f'视频 {len(rows)} 条，间隔 {args.step:g} 秒，每张最多80格。原视频不会修改。',flush=True)
    if not rows:raise SystemExit('没有找到视频')
    results=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1,min(args.workers,4))) as pool:
        for result in pool.map(lambda r:generate(r,args.step,args.output),rows):
            results.append(result)
            (result_root/'预览索引.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
    esc=lambda v:html.escape(str(v or ''),quote=True)
    blocks=[]
    for r in results:
        links=' '.join(f'<a href="{esc(args.output.name)}/{r["id"]}/{esc(s)}">第{i+1}张</a>' for i,s in enumerate(r['sheets']))
        video=pathlib.Path(r['source']);v=f'<a href="{esc(video.as_uri())}">原视频</a>' if video.is_absolute() else ''
        blocks.append(f'<article><h2>{r["id"]} · {esc(r["author"])}</h2><p>{esc(r["title"])}</p><p>{esc(r["status"])} · {r.get("frame_count",0)}格 · {v}</p><p>{links}</p></article>')
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>低倍速预览索引</title><style>body{font:16px/1.6 system-ui;background:#f4f2ec;color:#223;max-width:1100px;margin:30px auto;padding:0 20px}article{background:white;border-radius:10px;margin:12px 0;padding:14px}h2{font-size:19px;margin:0}a{color:#146b51;margin-right:8px}</style><h1>低倍速密集预览</h1><p>每 STEP 秒一格，每张最多80格，横向依次排列。红框为相邻采样画面变化候选，不等同准确切镜。快速转场可进一步按0.1秒细查，声音和连续动态仍需看原视频。</p>'+''.join(blocks)+'</html>'
    page=page.replace('STEP',f'{args.step:g}')
    (result_root/'低倍速预览索引.html').write_text(page,encoding='utf8')
    ok=sum(x['status']=='完成' for x in results);print(f'完成 {ok}/{len(results)}，失败 {len(results)-ok}，共 {sum(len(x["sheets"]) for x in results)} 张。',flush=True)
    return 0 if ok==len(results) else 1
if __name__=='__main__':sys.exit(main())
