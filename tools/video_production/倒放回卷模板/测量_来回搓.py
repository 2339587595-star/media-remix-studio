# 找“快速来回搓”（每个方向 2–6 帧的正放/倒放交替）。每个镜头内取画面主成分作为“动作位置”曲线，打印折返点。
# python 测量_来回搓.py 视频 [起帧 止帧]
import sys,subprocess,numpy as np,cv2
FF="C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"
w,h=64,36
raw=subprocess.run([FF,"-v","error","-i",sys.argv[1],"-vf",f"fps=30,scale={w}:{h},format=gray","-f","rawvideo","-"],capture_output=True).stdout
F=np.frombuffer(raw,np.uint8).reshape(-1,h,w).astype(np.float32)
a0=int(sys.argv[2]) if len(sys.argv)>2 else 0; b0=int(sys.argv[3]) if len(sys.argv)>3 else len(F)-1
hist=[cv2.calcHist([x.astype(np.uint8)],[0],None,[32],[0,256]) for x in F]
cut=[0]+[i for i in range(1,len(F)) if cv2.compareHist(hist[i-1],hist[i],cv2.HISTCMP_CORREL)<0.7 or np.abs(F[i]-F[i-1]).mean()>35]+[len(F)]
tot=0
for a,b in zip(cut[:-1],cut[1:]):
    if b-a<8 or b<a0 or a>b0: continue
    X=F[a:b].reshape(b-a,-1); X=X-X.mean(0); u,s,vt=np.linalg.svd(X,full_matrices=False); pc=u[:,0]*s[0]
    pc=np.convolve(pc,[0.25,0.5,0.25],"same"); d=np.diff(pc); amp=np.ptp(pc)
    turns=[a+1+i for i in range(1,len(d)-1) if d[i-1]*d[i]<0 and abs(d[i-1])+abs(d[i])>0.08*amp]
    if len(turns)>=2:
        gaps=np.diff(turns); tot+=1
        print(f"镜 帧{a}-{b-1}({a/30:.2f}-{(b-1)/30:.2f}s) 折返{len(turns)}次 于 {turns} 间隔(帧) {list(gaps)}")
print("有来回的镜头数",tot)
