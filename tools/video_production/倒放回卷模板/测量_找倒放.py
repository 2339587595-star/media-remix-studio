# 找倒放：后面的帧按“倒序”匹配前面出现过的帧 → 倒放回卷。只打印文字结论。
# python 测量_找倒放.py 视频 [窗口秒=6] [最短帧=6]
import sys,subprocess,numpy as np
FF="C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"
v=sys.argv[1]; win=float(sys.argv[2]) if len(sys.argv)>2 else 6; minlen=int(sys.argv[3]) if len(sys.argv)>3 else 6
w,h=64,36; FPS=30; TH=float(sys.argv[4]) if len(sys.argv)>4 else 0.8
raw=subprocess.run([FF,"-v","error","-i",v,"-vf",f"fps={FPS},scale={w}:{h},format=gray","-f","rawvideo","-"],capture_output=True).stdout
F=np.frombuffer(raw,np.uint8)[:(len(raw)//(w*h))*w*h].reshape(-1,w*h).astype(np.float32)
F=F-F.mean(1,keepdims=True)  # 去亮度整体变化(白闪/调色)
n=len(F); W=int(win*FPS)
mot=np.r_[0,np.abs(np.diff(F,axis=0)).mean(1)]  # 帧间运动量
med=np.median(mot[mot>0])
m=np.full(n,-1); dbest=np.full(n,1e9)
for j in range(4,n):
    a=max(0,j-W); cand=F[a:j-3]
    if len(cand)==0: continue
    d=np.abs(cand-F[j]).mean(1); k=d.argmin()
    m[j]=a+k; dbest[j]=d[k]
ok=(dbest<TH*med)&(mot>0.3*med)  # 匹配得近，且这帧确实在动(排除静止镜头)
runs=[];j=0
while j<n:
    if not ok[j]: j+=1; continue
    s=j; seq=[j]
    while j+1<n and ok[j+1] and m[j+1]<=m[seq[-1]] and m[seq[-1]]-m[j+1]<=4: j+=1; seq.append(j)
    span=m[seq[0]]-m[seq[-1]]
    if len(seq)>=minlen and span>=minlen-1: runs.append((seq[0],seq[-1],m[seq[0]],m[seq[-1]]))
    j+=1
print(f"{v.split('/')[-1][:24]} 帧数{n} 中位运动{med:.1f} 倒放段{len(runs)}")
for a,b,ma,mb in runs: print(f"  输出 {a/FPS:6.2f}-{b/FPS:6.2f}s (帧{a}-{b},{b-a+1}帧) 倒回到源 {ma/FPS:.2f}→{mb/FPS:.2f}s  倍速≈{(ma-mb)/max(1,b-a):.2f}x")
