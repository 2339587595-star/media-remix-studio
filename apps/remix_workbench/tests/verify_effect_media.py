import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import DATA,FFMPEG
from media import run,probe,digest
import storage as db

def frame(path,n,size=(320,180)):
    return np.frombuffer(run([str(FFMPEG),'-v','error','-ss',str(n/30),'-i',str(path),'-frames:v','1','-vf',f'scale={size[0]}:{size[1]}','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(size[1],size[0],3)

def audio(path):
    return np.frombuffer(run([str(FFMPEG),'-v','error','-ss','10','-t','1','-i',str(path),'-vn','-ac','1','-ar','8000','-f','f32le','pipe:1']),dtype='<f4')

receipt=json.loads((DATA/'effect_integration_receipt.json').read_text(encoding='utf8'))
result={'checks':[],'actual_listening':False,'aesthetic_acceptance':False}
sheet=Image.new('RGB',(1280,920),'#12161d');font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18)
for index,p in enumerate(receipt['projects']):
    state=db.version(p['version'])['snapshot'];clip=next(c for c in state['clips'] if c['id']==p['effect_clip'])
    tasks=receipt['tasks'][index*4:index*4+4];color,water,cropped,full=tasks
    gray=frame(color['output'],0).astype(float)
    assert float(np.mean(gray.max(axis=2)-gray.min(axis=2)))<1.5,'Color reveal failed to start grayscale'
    comparison=[]
    for n in (0,7,14,15,22,29):
        cropped_frame=frame(cropped['output'],n).astype(float)
        errors=[float(np.abs(cropped_frame-frame(full['output'],clip['start_frame']+45+n+d).astype(float)).mean()) for d in (-1,0,1)]
        comparison.append(min(errors))
    assert max(comparison)<8,('crop/full effect clock mismatch',comparison)
    source=db.asset(state['mix_asset'])['payload']['path'];a=audio(source);b=audio(full['output']);count=min(len(a),len(b));cor=float(np.corrcoef(a[:count],b[:count])[0,1]);assert cor>.98
    effects={e['clip_id'] for e in state['effects']}
    unaffected=next(c for c in state['clips'][1:] if c['id'] not in effects)
    n=unaffected['duration_frames']//2
    expected=frame(db.asset(unaffected['asset_id'])['payload']['path'],round(unaffected['source_in']*30)+n).astype(float)
    actual=frame(full['output'],unaffected['start_frame']+n).astype(float)
    mae=float(np.abs(expected-actual).mean());assert mae<8
    for col,t in enumerate([color,water,cropped,full]):
        if col<3: image=frame(t['output'],min(t['frames']-1,t['frames']//2),(640,360))
        else:image=frame(t['output'],state['clips'][-1]['start_frame']+15,(640,360))
        im=Image.fromarray(image);im.thumbnail((630,360));x=(col%2)*640;y=index*460+(col//2)*230
        im.thumbnail((640,205));sheet.paste(im,(x,y+25));ImageDraw.Draw(sheet).text((x+8,y+3),f'{p["id"][-6:]} · {t["payload"].get("effect_id","整片尾镜倒影")}',font=font,fill='#e8c18b')
    result['checks'].append({'project':p['id'],'grayscale_first_frame':True,'crop_vs_full_mean_errors':comparison,'mix_audio_correlation':cor,'unaffected_clip_pixel_error':mae})
sheet.save(DATA/'effect-native-contact-sheet.jpg',quality=92)
result['originals']=[{'project':p['id'],'hash_unchanged':digest(json.loads(p['payload'])['source_movie'])==json.loads(p['payload'])['baseline_hash']} for p in db.query('SELECT id,payload FROM projects WHERE id IN (?,?)',('qiu_bu_de_v13','lanxiang_r06'))]
assert all(p['hash_unchanged'] for p in result['originals'])
result['passed']=True
(DATA/'effect_media_receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=False))
