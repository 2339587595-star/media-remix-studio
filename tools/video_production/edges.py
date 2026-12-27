# 每个片段首/中/尾帧（按build取帧），检查是否夹到邻镜
import sys,cv2,numpy as np; sys.path.insert(0,'.'); import importlib; b=importlib.import_module(sys.argv[1])
tiles=[]
for sg in b.SEG:
    if sg["style"]=="card": continue
    for t in (sg["o0"]+1e-3,(sg["o0"]+sg["o1"])/2,sg["o1"]-1e-3):
        im=cv2.resize(np.clip(b.frame_at(sg,t),0,255).astype(np.uint8),(320,180)); cv2.putText(im,sg["id"][:3]+f" {t:.2f}",(4,16),cv2.FONT_HERSHEY_SIMPLEX,.45,(80,220,255),1); tiles.append(im)
    b.CACHE.clear()
rows=[np.hstack(tiles[i:i+9]) for i in range(0,len(tiles),9)]
if rows[-1].shape!=rows[0].shape: rows[-1]=np.hstack([rows[-1],np.zeros((180,rows[0].shape[1]-rows[-1].shape[1],3),np.uint8)])
cv2.imencode('.jpg',np.vstack(rows))[1].tofile(sys.argv[2]); print(sys.argv[2])
