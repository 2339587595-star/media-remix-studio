"""对某库全部缩略图算 CLIP 向量+质量指标，存 work/视觉检索/lib/<lib>/。用法: venv python embed_lib.py lanxiang"""
import sys,numpy as np,json,time
sys.path.insert(0,str(__import__('pathlib').Path(__file__).parent))
from shotlib import *
import torch
from PIL import Image
lib=sys.argv[1];rows=load_rows(lib);root=LIBS[lib]['root'];d=libdir(lib)
m,pre,tok=load_model()
vecs=[];mets=[];B=128;t0=time.time()
import cv2
for i in range(0,len(rows),B):
    ims=[];
    for r in rows[i:i+B]:
        bgr=imread(root/r['thumbnail']);mets.append(metrics(bgr))
        ims.append(pre(Image.fromarray(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB))))
    with torch.no_grad():
        f=m.encode_image(torch.stack(ims).to(DEV()).to(DT()));f=f/f.norm(dim=-1,keepdim=True)
    vecs.append(f.cpu().numpy().astype(np.float16));print(i,time.time()-t0,flush=True)
np.save(d/'vec.npy',np.concatenate(vecs))
json.dump([r['shot_id'] for r in rows],open(d/'ids.json','w'))
json.dump(mets,open(d/'metrics.json','w'))
print('done',len(rows))
