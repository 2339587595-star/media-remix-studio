# 全剧找“适合倒放”的动作镜头：同一镜头内有明显的动作高峰，且动作前后相对静（=动作完整，有起有收）。
# python 找动作镜头.py 输出.json EP文件...   每集约半分钟，可开几个进程并行
import sys,subprocess,json,numpy as np,os
FF="C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"
FPS=8; w,h=96,54; out=sys.argv[1]; res=[]
for v in sys.argv[2:]:
    raw=subprocess.run([FF,"-v","error","-i",v,"-vf",f"fps=30000/1001,fps={FPS},scale={w}:{h},format=gray","-f","rawvideo","-"],capture_output=True).stdout
    F=np.frombuffer(raw,np.uint8)[:(len(raw)//(w*h))*w*h].reshape(-1,h,w).astype(np.int16)
    F=F[:, :int(h*0.82)]  # 去掉底部硬字幕
    d=np.abs(np.diff(F,axis=0)).mean((1,2)); n=len(d)
    cut=np.where(d>max(28,np.percentile(d,99.3)))[0]
    bounds=[0]+list(cut+1)+[n]
    for a,b in zip(bounds[:-1],bounds[1:]):
        if b-a<int(1.2*FPS) or b-a>12*FPS: continue
        m=d[a:b-1] if b-1>a else d[a:b]
        if len(m)<4: continue
        pk=int(m.argmax()); peak=float(m[pk])
        before=float(np.median(m[:max(1,pk-1)])); after=float(np.median(m[pk+2:])) if pk+2<len(m) else peak
        bright=float(F[a:b].mean())
        if bright<35 or peak<9: continue
        score=peak-0.5*(before+after)  # 有起有收的高峰
        ep=os.path.basename(v)[:4]
        res.append(dict(ep=ep,src=v,start=round(a/FPS,2),end=round(b/FPS,2),peak_t=round((a+pk)/FPS,2),peak=round(peak,1),score=round(score,1)))
    print(os.path.basename(v),len(res),flush=True)
res.sort(key=lambda r:-r["score"]); json.dump(res,open(out,"w",encoding="utf-8"),ensure_ascii=False,indent=0)
