# 模板版与原片逐帧对比：python 自测_对比.py 模板版.mp4 偏移帧 输出前缀
import sys,subprocess,numpy as np,cv2
FF="C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"
v,off,pre=sys.argv[1],int(sys.argv[2]),sys.argv[3]; w,h=320,180
raw=subprocess.run([FF,"-v","error","-i",v,"-vf",f"scale={w}:{h}","-f","rawvideo","-pix_fmt","rgb24","-"],capture_output=True).stdout
T=np.frombuffer(raw,np.uint8).reshape(-1,h,w,3).astype(np.float32); O=np.load("证据/frames320.npy").astype(np.float32)
n=min(len(T),len(O)-off)
mad=[float(np.abs(T[f]-O[f+off]).mean()) for f in range(n)]
def cuts(X): g=X.mean(3); d=[np.abs(g[i]-g[i-1]).mean() for i in range(1,len(g))]; return [i for i in range(1,len(g)) if d[i-1]>30]
ct=[c+off for c in cuts(T[:60])]; co=[c for c in cuts(O[off:off+60])]; co=[c+off for c in co]
print("连闪硬切 模板(换算原片帧):",ct); print("连闪硬切 原片:",co)
lt=[float(T[f].mean()) for f in range(n)]; lo=[float(O[f+off].mean()) for f in range(n)]
print("白闪/渐暗亮度 原片:",[round(lo[f-off]) for f in range(80,106)]); print("白闪/渐暗亮度 模板:",[round(lt[f-off]) for f in range(80,106)])
print("星芒亮度 原片:",[round(lo[f-off]) for f in range(487,min(505,n+off))]); print("星芒亮度 模板:",[round(lt[f-off]) for f in range(487,min(505,n+off))])
np.save(pre+"_mad.npy",np.array(mad))
# 转场网格：每次转场原片一行、模板一行（落定帧-4 … +2）
land=[108,122,135,149,163,176,190,204,217,231,244,258,272,285,299,312,325,340,354,367,381,395,407,422,436,449,462,476]
sel=[int(x) for x in sys.argv[4].split(",")] if len(sys.argv)>4 else land[:6]
rows=[]
for L in sel:
    for src,lab in ((O,"原"),(None,"模")):
        tiles=[]
        for k in range(L-4,L+3):
            im=O[k] if src is not None else T[k-off]
            im=cv2.cvtColor(cv2.resize(im.astype(np.uint8),(192,108)),cv2.COLOR_RGB2BGR)
            cv2.putText(im,f"{'O' if src is not None else 'T'}{k}",(3,12),cv2.FONT_HERSHEY_SIMPLEX,.4,(0,0,255) if src is not None else (0,255,0),1); tiles.append(im)
        rows.append(np.hstack(tiles))
    rows.append(np.zeros((4,rows[-1].shape[1],3),np.uint8))
cv2.imencode(".jpg",np.vstack(rows))[1].tofile(pre+"_转场.jpg")
tr=[]
for L in land:
    for k in range(L-3,L+1):
        if 0<=k-off<n: tr.append(mad[k-off])
st=[mad[f] for f in range(n) if all(abs(f+off-L)>4 for L in land) and 108<=f+off<476]
print(f"转场帧平均差 {np.mean(tr):.1f}；稳定帧平均差 {np.mean(st):.1f}（0–255，越小越像）")
