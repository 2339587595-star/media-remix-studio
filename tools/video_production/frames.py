# 大图核对：python frames.py 输出 EP:秒 EP:秒 ...（每格 640x360，2 列）
import sys,subprocess,numpy as np
from PIL import Image,ImageDraw,ImageFont
FF=(lambda _p: _p if __import__("os").path.exists(_p) else __import__("imageio_ffmpeg").get_ffmpeg_exe())("C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe")
SRC="E:/自媒体原剧素材/兰香如故/全47集_小体积/EP{}_兰香如故.mp4"
out=sys.argv[1]; its=sys.argv[2:]; w,h=640,360; cols=2; rows=(len(its)+1)//2
S=Image.new("RGB",(cols*w,rows*(h+22)),(20,20,20)); d=ImageDraw.Draw(S); f=ImageFont.truetype("C:/Windows/Fonts/msyh.ttc",16)
for i,it in enumerate(its):
    ep,t=it.split(":")
    raw=subprocess.run([FF,"-v","error","-ss",t,"-i",SRC.format(ep),"-vf",f"scale={w}:{h}","-frames:v","1","-f","rawvideo","-pix_fmt","rgb24","-"],capture_output=True).stdout
    X,Y=(i%cols)*w,(i//cols)*(h+22)
    if len(raw)>=w*h*3: S.paste(Image.fromarray(np.frombuffer(raw[:w*h*3],np.uint8).reshape(h,w,3)),(X,Y+22))
    d.text((X+4,Y+2),f"EP{ep} {t}",fill=(255,220,120),font=f)
S.save(out,quality=88); print(out)
