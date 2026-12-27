# 任意视频接触表：python vsheet.py 视频 起 止 步长 输出
import sys,subprocess,numpy as np
from PIL import Image,ImageDraw,ImageFont
FF=(lambda _p: _p if __import__("os").path.exists(_p) else __import__("imageio_ffmpeg").get_ffmpeg_exe())("C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe")
v,a,b,st,out=sys.argv[1],float(sys.argv[2]),float(sys.argv[3]),float(sys.argv[4]),sys.argv[5]; w,h=320,180; n=int(round((b-a)/st))+1
raw=subprocess.run([FF,"-v","error","-ss",f"{a:.3f}","-i",v,"-vf",f"fps={1/st},scale={w}:{h}","-frames:v",str(n),"-f","rawvideo","-pix_fmt","rgb24","-"],capture_output=True).stdout
fr=np.frombuffer(raw,np.uint8)[:(len(raw)//(w*h*3))*w*h*3].reshape(-1,h,w,3); cols=8; rows=(len(fr)+cols-1)//cols
S=Image.new("RGB",(cols*w,rows*(h+18)),(20,20,20)); d=ImageDraw.Draw(S); f=ImageFont.truetype("C:/Windows/Fonts/msyh.ttc",14)
for i,x in enumerate(fr):
    X,Y=(i%cols)*w,(i//cols)*(h+18); S.paste(Image.fromarray(x),(X,Y+18)); d.text((X+3,Y+1),f"{a+i*st:.2f}",fill=(255,220,120),font=f)
S.save(out,quality=85); print(out,len(fr))
