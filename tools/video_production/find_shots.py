"""全剧镜头视觉检索（文字/图搜 + 元数据过滤）。必须用独立 venv 运行：
 D:/Users/Lenovo/Documents/ChatGPT/自媒体/work/视觉检索/venv/Scripts/python.exe find_shots.py --lib lanxiang --text "a man in robes walking away, back view" --persons 林锦岐
详见 AI协作交接/视觉检索/使用说明.md"""
import sys,json,argparse,re,time,numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from shotlib import *
import cv2

def parse_excl(s):
    out=[]
    for part in s or []:
        for x in part.split(','):
            mm=re.match(r'EP?(\d+)(?::(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?))?',x.strip(),re.I)
            if mm:out.append((int(mm[1]),float(mm[2]) if mm[2] else None,float(mm[3]) if mm[3] else None))
    return out
def load_img(spec):
    """路径 或 视频路径@秒"""
    if '@' in spec:
        p,t=spec.rsplit('@',1);cap=cv2.VideoCapture(p);cap.set(cv2.CAP_PROP_POS_MSEC,float(t)*1000);ok,f=cap.read();cap.release()
        if not ok:sys.exit('读不到帧 '+spec)
        return f
    return imread(spec)
def main():
    a=argparse.ArgumentParser()
    a.add_argument('--lib',default='lanxiang');a.add_argument('--text',action='append',default=[])
    a.add_argument('--like',action='append',default=[],help='图片路径，或 视频路径@秒')
    a.add_argument('--dialogue',help='按镜头覆盖时段的台词文字查找，可与文字或图片查询叠加')
    a.add_argument('--mode',choices=['union','mean'],default='union',help='多条查询：union各自取最高；mean向量平均')
    a.add_argument('--ep',help='集数，支持逗号与区间，如 3-10 或 1,3-5,11');a.add_argument('--exclude',action='append');a.add_argument('--persons',nargs='+',default=[])
    a.add_argument('--period',help='时期筛选，如 童年 / 高中 / 成年')
    a.add_argument('--action',nargs='+',default=[]);a.add_argument('--expression',nargs='+',default=[]);a.add_argument('--shot-size')
    a.add_argument('--used-max',type=int);a.add_argument('--verified',action='store_true',help='只要身份已核实')
    a.add_argument('--all',action='store_true',help='搜全部镜头（默认只搜优选层）')
    a.add_argument('--no-sub',action='store_true',help='排除疑似带烧录字幕的镜头')
    a.add_argument('--no-dialogue',action='store_true',help='严格排除覆盖任何对白/字幕文字的镜头')
    a.add_argument('--rank',choices=['sim','mix'],default='sim',help='mix=相似度+好看分')
    a.add_argument('--top',type=int,default=24);a.add_argument('--min-gap',type=float,default=4)
    a.add_argument('--cols',type=int,default=6);a.add_argument('--out',default='');a.add_argument('--json',action='store_true')
    o=a.parse_args()
    rows=load_rows(o.lib);root=LIBS[o.lib]['root'];d=libdir(o.lib)
    V=np.load(d/'vec.npy').astype(np.float32);Q=json.load(open(d/'quality.json',encoding='utf-8')) if (d/'quality.json').exists() else {}
    qs=[]
    if o.text or o.like:
        import torch
        from PIL import Image
        m,pre,tok=load_model()
    for t in o.text:
        with torch.no_grad():f=m.encode_text(tok([t]).to(DEV()))
        qs.append((f/f.norm(dim=-1,keepdim=True)).float().cpu().numpy()[0])
    for s in o.like:
        im=Image.fromarray(cv2.cvtColor(load_img(s),cv2.COLOR_BGR2RGB))
        with torch.no_grad():f=m.encode_image(pre(im)[None].to(DEV()).to(DT()))
        qs.append((f/f.norm(dim=-1,keepdim=True)).float().cpu().numpy()[0])
    if qs:
        S=np.stack([V@q for q in qs],1)
        if o.mode=='union':sim=S.max(1)
        else:
            mq=np.mean(qs,0);sim=V@(mq/np.linalg.norm(mq))
        which=S.argmax(1)
    elif o.dialogue or o.persons or o.period or o.action or o.expression or o.shot_size:
        sim=np.zeros(len(rows),dtype=np.float32)
        which=np.zeros(len(rows),dtype=int)
    else:sys.exit('需要 --text、--like、--dialogue 或人物、时期、动作、表情、景别筛选')
    def compact(value):
        return re.sub(r'[^\w]+', '', value.casefold())
    def parse_eps(spec):
        if not spec:return None
        s=set()
        for part in str(spec).split(','):
            part=part.strip()
            if not part:continue
            if '-' in part:
                a1,b1=part.split('-',1);s.update(range(int(a1),int(b1)+1))
            else:
                s.add(int(part))
        return s
    dialogue=compact(o.dialogue) if o.dialogue else ''
    if o.dialogue is not None and not dialogue:
        a.error('--dialogue 需要可搜索的文字')
    eps=parse_eps(o.ep);ex=parse_excl(o.exclude)
    ok=np.ones(len(rows),bool)
    for i,r in enumerate(rows):
        q=Q.get(r['shot_id'],{})
        if r.get('exclude_from_search'):ok[i]=False;continue
        if Q and not o.all and not q.get('pref',False):ok[i]=False;continue
        if eps and r['ep'] not in eps:ok[i]=False;continue
        if o.period and r.get('period')!=o.period:ok[i]=False;continue
        if any(r['ep']==e and (s is None or (r['t_in']<e2 and r['t_out']>s)) for e,s,e2 in ex):ok[i]=False;continue
        if o.persons and not all(p in r['persons'] for p in o.persons):ok[i]=False;continue
        if o.action and not set(o.action)<=set(r['action']):ok[i]=False;continue
        if o.expression and not set(o.expression)<=set(r['expression']):ok[i]=False;continue
        if o.shot_size and r['shot_size']!=o.shot_size:ok[i]=False;continue
        if dialogue and dialogue not in compact(r.get('dialogue_text','')):ok[i]=False;continue
        if o.used_max is not None and r['used_count']>o.used_max:ok[i]=False;continue
        if o.verified and r['persons_verified']=='unverified':ok[i]=False;continue
        if o.no_sub and (q.get('sub',0)>0.04 or r.get('clean',{}).get('subtitle_burned') is True):ok[i]=False;continue
        if o.no_dialogue and (r.get('dialogue_text','') or '').strip():ok[i]=False;continue
    rank=sim+(0.05*np.array([Q.get(r['shot_id'],{}).get('score',0) for r in rows]) if o.rank=='mix' else 0)
    order=[i for i in np.argsort(-rank, kind='stable') if ok[i]]
    pick=[]
    for i in order:
        r=rows[i]
        if any(rows[j]['ep']==r['ep'] and abs(rows[j]['t_in']-r['t_in'])<o.min_gap for j in pick):continue
        pick.append(i)
        if len(pick)>=o.top:break
    res=[]
    for rk,i in enumerate(pick,1):
        r=rows[i];q=Q.get(r['shot_id'],{})
        res.append(dict(rank=rk,shot_id=r['shot_id'],ep=r['ep'],t_in=round(r['t_in'],2),t_out=round(r['t_out'],2),sim=round(float(sim[i]),4),query_idx=int(which[i]),
            persons=r['persons'],persons_verified=r['persons_verified'],shot_size=r['shot_size'],action=r['action'],expression=r['expression'],
            score=q.get('score'),pref=q.get('pref'),sharp=q.get('sharp'),bright=q.get('bright'),sub=q.get('sub'),used_count=r['used_count'],
            source_asset=r['source_asset'],thumbnail=str(root/r['thumbnail'])))
        if r.get('thumbnail_mid_hd'):
            res[-1].update(thumbnail=str(root/r['thumbnail_mid_hd']),
                           thumbnail_start=str(root/r['thumbnail_start_hd']))
        if 'dialogue_text' in r:
            res[-1]['dialogue_text']=r['dialogue_text']
        if 'scene_pick' in r:
            res[-1]['scene_pick']=r['scene_pick']
            res[-1]['thumbnail']=r['scene_pick']['representative']
    tag=o.out or str(VR/'out'/('find_'+time.strftime('%H%M%S')));Path(tag).parent.mkdir(parents=True,exist_ok=True)
    has_hd=any('thumbnail_start' in r or 'scene_pick' in r for r in res)
    W,H=(480,270) if has_hd else (320,180)
    cells=[]
    for r in res:
        frame=imread(r['thumbnail'])
        if 'thumbnail_start' in r or 'scene_pick' in r:
            h,w=frame.shape[:2]
            shown=cv2.resize(frame,(W,round(W*h/w)))
            im=np.zeros((H,W,3),dtype=np.uint8)
            y=(H-shown.shape[0])//2
            im[y:y+shown.shape[0]]=shown
        else:
            im=cv2.resize(frame,(W,H))
        lab=f"#{r['rank']} EP{r['ep']:02d} {r['t_in']:.0f}s s={r['sim']:.2f} u{r['used_count']}"
        cv2.rectangle(im,(0,0),(W,18),(0,0,0),-1);cv2.putText(im,lab,(3,13),0,0.45,(0,255,255),1)
        cells.append(im)
    while cells and len(cells)%o.cols:cells.append(np.zeros((H,W,3),np.uint8))
    if cells:
        sheet=np.vstack([np.hstack(cells[i:i+o.cols]) for i in range(0,len(cells),o.cols)])
        cv2.imencode('.jpg',sheet,[cv2.IMWRITE_JPEG_QUALITY,85])[1].tofile(tag+'.jpg')
    json.dump(dict(args=vars(o),candidates=res),open(tag+'.json','w',encoding='utf-8'),ensure_ascii=False,indent=1)
    print('sheet',tag+'.jpg','json',tag+'.json','n',len(res))
    if o.json:print(json.dumps(res,ensure_ascii=False))
    else:
        for r in res:print(f"#{r['rank']} EP{r['ep']:02d} {r['t_in']}-{r['t_out']}s sim={r['sim']} {'/'.join(r['persons']) or '人物未核'} {r['shot_size']} {'/'.join(r['action'])} 用{r['used_count']}")
main()
