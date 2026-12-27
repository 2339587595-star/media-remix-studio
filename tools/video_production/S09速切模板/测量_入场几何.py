# 对每次转场：以入场前一帧为参照，量入场画面在每帧的覆盖率、外框、主边缘角度
import numpy as np,cv2,sys
fr=np.load("证据/frames320.npy").astype(np.float32); g=fr.mean(3); n=len(g); h,w=g.shape[1:]
runs=[105,118,132,145,158,173,186,201,213,227,240,254,269,282,296,308,321,336,349,363,376,391,402,419,433,446]
for r in runs:
    ref=None
    # 找起点：r-3..r 中第一个出现局部大差异的帧
    base=r-4; R=fr[base]
    out=[]
    for k in range(base+1,base+10):
        d=np.abs(fr[k]-R).mean(2); m=(cv2.GaussianBlur(d,(0,0),2)>28).astype(np.uint8)
        m=cv2.morphologyEx(m,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
        cov=m.mean()
        if cov<0.003: out.append(f"{k}:--"); continue
        ys,xs=np.nonzero(m); x0,x1,y0,y1=xs.min()/w,xs.max()/w,ys.min()/h,ys.max()/h
        cx=xs.mean()/w
        # 主边缘角：用minAreaRect
        cnts,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE); c=max(cnts,key=cv2.contourArea)
        ang=cv2.minAreaRect(c)[2]
        out.append(f"{k}:{cov:.2f}[x{x0:.2f}-{x1:.2f} y{y0:.2f}-{y1:.2f} a{ang:.0f}]")
        if cov>0.97: break
    print(f"run{r} t{r/30:.2f} | "+"  ".join(out))
