# 每行一次转场：起点前1帧到后6帧，叠 25/50/75% 网格，便于读入场卡片位置/倾角
import numpy as np,cv2,sys
fr=np.load("证据/frames320.npy"); starts=[int(x) for x in sys.argv[2].split(",")]; W=200;H=112
rows=[]
for s in starts:
    tiles=[]
    for k in range(s-1,s+7):
        im=cv2.cvtColor(cv2.resize(fr[k],(W,H)),cv2.COLOR_RGB2BGR)
        for q in (0.25,0.5,0.75):
            cv2.line(im,(int(W*q),0),(int(W*q),H),(0,255,255),1); cv2.line(im,(0,int(H*q)),(W,int(H*q)),(0,255,255),1)
        cv2.putText(im,f"{k}",(3,12),cv2.FONT_HERSHEY_SIMPLEX,.4,(0,0,255),1); tiles.append(im)
    rows.append(np.hstack(tiles))
cv2.imencode(".jpg",np.vstack(rows))[1].tofile(sys.argv[1]); print(sys.argv[1])
