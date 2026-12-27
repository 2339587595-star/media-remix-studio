# 找倒放（第二法）：同一镜头内运动方向突然反过来。倒放前没正放过、或倒放时加了缩放抖动也能找到。
# python 测量_运动翻转.py 视频 [起秒 止秒]   输出：每帧 运动dx,dy、是否切镜，和疑似翻转点
import sys,subprocess,numpy as np,cv2
FF="C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"
v=sys.argv[1]; a=float(sys.argv[2]) if len(sys.argv)>2 else 0; b=float(sys.argv[3]) if len(sys.argv)>3 else 999
w,h=160,90
raw=subprocess.run([FF,"-v","error","-ss",str(a),"-t",str(b-a),"-i",v,"-vf",f"fps=30,scale={w}:{h},format=gray","-f","rawvideo","-"],capture_output=True).stdout
F=np.frombuffer(raw,np.uint8)[:(len(raw)//(w*h))*w*h].reshape(-1,h,w)
V=[(0,0,0,0)]
for i in range(1,len(F)):
    fl=cv2.calcOpticalFlowFarneback(F[i-1],F[i],None,0.5,3,15,3,5,1.2,0)
    mag=np.linalg.norm(fl,axis=2); m=mag>np.percentile(mag,70)  # 只看动得最多的30%像素(主体动作)
    dx,dy=(fl[m].mean(0) if m.any() else (0,0))
    cut=np.abs(F[i].astype(int)-F[i-1]).mean()
    V.append((dx,dy,mag.mean(),cut))
V=np.array(V); vec=V[:,:2]; sp=np.linalg.norm(vec,axis=1); cutth=max(25,np.percentile(V[:,3],95))
print("帧  秒    dx    dy  速度 切")
for i,(dx,dy,mm,c) in enumerate(V): print(f"{i:3d} {a+i/30:5.2f} {dx:5.1f} {dy:5.1f} {mm:4.1f} {'|' if c>cutth else ''}")
print("疑似翻转（前后3帧平均方向夹角>120°、两边都在动、中间没切镜）：")
for i in range(3,len(V)-3):
    p=vec[i-3:i].mean(0); q=vec[i:i+3].mean(0)
    if np.linalg.norm(p)>1.5 and np.linalg.norm(q)>1.5 and not (V[i-2:i+3,3]>cutth).any():
        cos=p@q/np.linalg.norm(p)/np.linalg.norm(q)
        if cos<-0.5: print(f"  帧{i} {a+i/30:.2f}s  前{p.round(1)} 后{q.round(1)}")
