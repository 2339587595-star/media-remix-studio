# 全分辨率取指定帧号（30fps），叠 10% 网格
import subprocess,numpy as np,cv2,sys
FF="C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"
out=sys.argv[1]; ks=[int(x) for x in sys.argv[2].split(",")]; W=int(sys.argv[3]) if len(sys.argv)>3 else 400; H=W*9//16
raw=subprocess.run([FF,"-v","error","-i","证据/S09.mp4","-f","rawvideo","-pix_fmt","bgr24","-"],capture_output=True).stdout
fr=np.frombuffer(raw,np.uint8).reshape(-1,720,1280,3)
tiles=[]
for k in ks:
    im=cv2.resize(fr[k],(W,H)).copy()
    for q in range(1,10):
        c=(0,255,255) if q==5 else (0,160,160)
        cv2.line(im,(int(W*q/10),0),(int(W*q/10),H),c,1); cv2.line(im,(0,int(H*q/10)),(W,int(H*q/10)),c,1)
    cv2.putText(im,str(k),(4,16),cv2.FONT_HERSHEY_SIMPLEX,.5,(0,0,255),2); tiles.append(im)
while len(tiles)%4: tiles.append(np.zeros_like(tiles[0]))
cv2.imencode(".jpg",np.vstack([np.hstack(tiles[i:i+4]) for i in range(0,len(tiles),4)]))[1].tofile(out); print(out)
