# 硬切检测：python cuts.py EP 起 止  → 打印镜头边界（源秒）
import sys,subprocess,numpy as np
FF=(lambda _p: _p if __import__("os").path.exists(_p) else __import__("imageio_ffmpeg").get_ffmpeg_exe())("C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe")
SRC="E:/自媒体原剧素材/兰香如故/全47集_小体积/EP{}_兰香如故.mp4"
for spec in sys.argv[1:]:
    ep,a,b=spec.split(":"); a=float(a); b=float(b); w,h=160,90
    raw=subprocess.run([FF,"-v","error","-ss",f"{a:.3f}","-i",SRC.format(ep),"-t",f"{b-a:.3f}","-vf",f"scale={w}:{h}","-f","rawvideo","-pix_fmt","gray","-"],capture_output=True).stdout
    fr=np.frombuffer(raw,np.uint8).reshape(-1,h,w).astype(np.float32); fps=29.97
    hs=[np.histogram(f,32,(0,256))[0]/f.size for f in fr]
    d=[0]+[np.abs(hs[i]-hs[i-1]).sum()+np.abs(fr[i]-fr[i-1]).mean()/40 for i in range(1,len(fr))]
    cuts=[round(a+i/fps,2) for i in range(1,len(d)) if d[i]>0.45]
    print(f"EP{ep} {a}-{b}:",cuts)
