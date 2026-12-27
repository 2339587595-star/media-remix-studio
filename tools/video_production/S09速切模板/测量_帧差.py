# 读 S09 全部帧(30fps,320x180)，打印每帧与前帧差异、亮度，标出切点/转场
import subprocess,numpy as np,json
FF="C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"
w,h=320,180
raw=subprocess.run([FF,"-v","error","-i","证据/S09.mp4","-vf",f"scale={w}:{h}","-f","rawvideo","-pix_fmt","rgb24","-"],capture_output=True).stdout
fr=np.frombuffer(raw,np.uint8).reshape(-1,h,w,3).astype(np.float32); np.save("证据/frames320.npy",fr.astype(np.uint8))
g=fr.mean(3); d=[0]+[float(np.abs(g[i]-g[i-1]).mean()) for i in range(1,len(g))]
L=[float(x.mean()) for x in g]
for i in range(len(g)):
    print(f"{i:3d} {i/30:6.3f} diff{d[i]:6.1f} lum{L[i]:6.1f}" + ("  <<" if d[i]>12 else ""))
