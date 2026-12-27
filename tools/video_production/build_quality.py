"""给某库每个镜头算粗评分并标出优选层。用法: venv python build_quality.py lanxiang [目标数=1250]
评分=清晰度+曝光+CLIP零样本(好看 vs 模糊昏暗)+字幕惩罚+身份已核实加分；优选层按集配额，保证各集分布。"""
import sys,json,numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from shotlib import *
import torch
lib=sys.argv[1];N=int(sys.argv[2]) if len(sys.argv)>2 else 1250
rows=load_rows(lib);d=libdir(lib)
V=np.load(d/'vec.npy').astype(np.float32);M=json.load(open(d/'metrics.json'))
m,pre,tok=load_model()
def tv(ts):
    with torch.no_grad():
        f=m.encode_text(tok(ts).to(DEV()));f=f/f.norm(dim=-1,keepdim=True)
    return f.cpu().numpy().astype(np.float32)
good=tv(["a beautiful cinematic film still, well composed, soft lighting","a close-up portrait of an elegant person in a period drama, face clearly visible, shallow depth of field"])
bad=tv(["a blurry out of focus dark low quality frame","an ugly overexposed or underexposed frame, motion blur, transition fade"])
def pct(x):return np.argsort(np.argsort(x))/(len(x)-1)
clip=pct((V@good.T).max(1)-(V@bad.T).max(1))
sharp=np.minimum(pct(np.array([x['sharp'] for x in M])),0.8)/0.8   # 封顶，避免窗棂等高纹理场景占便宜
br=np.array([x['bright'] for x in M]);ct=np.array([x['contrast'] for x in M])
expo=np.clip(1-np.maximum(0,(55-br)/55)-np.maximum(0,(br-190)/65),0,1)*np.clip(ct/40,0.3,1)
ver=np.array([0.0 if r['persons_verified']=='unverified' or not r['persons'] else 1.0 for r in rows])
size=np.array([{'特写':1,'近':1,'中':.7,'全':.3}.get(r['shot_size'],.5) for r in rows])
subflag=np.array([1.0 if r['clean'].get('subtitle_burned') is True else 0.0 for r in rows])
sub=subflag
score=0.15*sharp+0.15*expo+0.3*clip+0.15*ver+0.15*size+0.1*(sharp>0)-0.3*subflag
eps=np.array([r['ep'] for r in rows]);pref=np.zeros(len(rows),bool)
quota={e:max(12,int(N*(eps==e).sum()/len(rows))) for e in np.unique(eps)}
for e,q in quota.items():
    idx=np.where(eps==e)[0];idx=idx[np.argsort(-score[idx])]
    pref[idx[:q]]=True
out={r['shot_id']:dict(score=round(float(s),4),pref=bool(p),sharp=round(x['sharp'],1),bright=round(x['bright'],1),contrast=round(x['contrast'],1),sub=float(sb),clip=round(float(c),3))
     for r,s,p,x,c,sb in zip(rows,score,pref,M,clip,subflag)}
json.dump(out,open(d/'quality.json','w'),ensure_ascii=False)
print('pref',int(pref.sum()),'of',len(rows))
