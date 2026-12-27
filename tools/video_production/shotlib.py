"""视觉检索共用：库配置、模型加载、图像质量指标。兰香如故/莲花楼按库配置接入。"""
import json,os,sys
from pathlib import Path
WS=Path('D:/Users/Lenovo/Documents/ChatGPT/自媒体')
VR=WS/'work/视觉检索'
LIBS={
 'beizheshanzaipao':{'name':'背着善宰跑','jsonl':VR/'lib/beizheshanzaipao/shots.jsonl','root':Path('E:/自媒体原剧素材/背着善宰跑/2024_韩语原声暴风1080p_简中硬字幕/素材预览_v01')},
 'shanshuodexigua':{'name':'闪烁的西瓜','jsonl':VR/'lib/shanshuodexigua/shots.jsonl','root':Path('E:/自媒体原剧素材/闪烁的西瓜/2023_MX韩语原声1080p/素材预览_v01')},
 'yijiaren':{'name':'以家人之名','jsonl':VR/'lib/yijiaren/shots.jsonl','root':Path('E:/自媒体原剧素材/以家人之名/2020_普通话DVD版/素材预览_v01')},
 'yanleinvwang':{'name':'眼泪女王','jsonl':VR/'lib/yanleinvwang/shots.jsonl','root':Path('E:/自媒体原剧素材/眼泪女王/2024_韩语原声魔都1080p_简中硬字幕/素材预览_v01')},
 'lanxiang':{'name':'兰香如故','jsonl':WS/'work/_agents/codex-shot-index-manual-01a18c71/shot_index/v04/全剧精选.jsonl',
             'root':WS/'work/_agents/codex-shot-index-manual-01a18c71/shot_index/v04'},
 # 莲花楼：由莲花楼窗口补 jsonl/root（字段需含 shot_id,ep,t_in,t_out,thumbnail[相对root]，其余可选）
 'lianhualou':{'name':'莲花楼','jsonl':VR/'莲花楼/lhl_lib.jsonl','root':Path('E:/自媒体原剧素材/莲花楼/素材预览_v01')},
 'xiaoyao':{'name':'逍遥','jsonl':Path('E:/自媒体原剧素材/逍遥/2025_普通话剧版/素材预览_v01/镜头索引.jsonl'),
            'root':Path('E:/自媒体原剧素材/逍遥/2025_普通话剧版/素材预览_v01')},
 'taiyangyu':{'name':'今天是太阳雨',
              'jsonl':Path('E:/自媒体原剧素材/今天是太阳雨/2026_普通话剧版/素材预览_v01/镜头索引.jsonl'),
              'root':Path('E:/自媒体原剧素材/今天是太阳雨/2026_普通话剧版/素材预览_v01')},
}
def DEV():
    import torch
    return 'cuda' if torch.cuda.is_available() else 'cpu'
MODEL=('ViT-B-32','laion2b_s34b_b79k')
def libdir(lib):
    d=VR/'lib'/lib;d.mkdir(parents=True,exist_ok=True);return d
def load_rows(lib):
    c=LIBS[lib]
    if not c['jsonl']:sys.exit(f'库 {lib} 尚未配置 jsonl（见 shotlib.LIBS）')
    return [json.loads(l) for l in open(c['jsonl'],encoding='utf-8') if l.strip()]
def load_model(device=None):
    os.environ.setdefault('HF_ENDPOINT','https://hf-mirror.com')
    import open_clip,torch
    device=device or DEV()
    m,_,pre=open_clip.create_model_and_transforms(MODEL[0],pretrained=MODEL[1],device=device)
    m=m.half().eval() if device=='cuda' else m.eval()
    return m,pre,open_clip.get_tokenizer(MODEL[0])
def imread(p):
    import numpy as np,cv2
    return cv2.imdecode(np.fromfile(str(p),np.uint8),1)
def metrics(img):
    """img: BGR。返回 清晰度(拉普拉斯方差)、亮度、对比度、字幕条得分(底部白色高密度边缘占比)。"""
    import cv2,numpy as np
    g=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY);h,w=g.shape
    lap=float(cv2.Laplacian(g,cv2.CV_64F).var())
    band=g[int(h*.74):int(h*.95),int(w*.15):int(w*.85)]
    white=(band>225).astype(np.uint8)
    edges=cv2.Canny(band,100,200)>0
    sub=float(((white>0)&cv2.dilate(edges.astype(np.uint8),np.ones((3,3)))>0).mean())
    return dict(sharp=lap,bright=float(g.mean()),contrast=float(g.std()),sub=sub)

def DT():
    import torch
    return torch.float16 if DEV()=='cuda' else torch.float32
