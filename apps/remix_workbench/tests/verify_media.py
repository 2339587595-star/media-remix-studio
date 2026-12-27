import json,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import DATA,FFMPEG
from media import run,probe,digest
import storage as db

def image(path,time):
    return np.frombuffer(run([str(FFMPEG),'-v','error','-ss',str(max(0,time)),'-i',str(path),'-frames:v','1','-vf','scale=256:144','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(144,256,3).astype(float)

def audio(path,start):
    return np.frombuffer(run([str(FFMPEG),'-v','error','-ss',str(start),'-t','1','-i',str(path),'-vn','-ac','1','-ar','8000','-f','f32le','pipe:1']),dtype='<f4')

receipt=json.loads((DATA/'integration_receipt.json').read_text(encoding='utf-8'))
result={'renders':[],'originals':[],'actual_listening':False,'aesthetic_acceptance':False}
for row in receipt['render_tasks']:
    task=db.query('SELECT result FROM tasks WHERE id=?',(row['task_id'],))[0]
    output=json.loads(task['result'])['file'];info=probe(output)
    assert info['frames']==row['expected_frames'],(info,row)
    state=db.version(row['version'])['snapshot'];samples=[]
    candidates=[state['clips'][1],state['clips'][2],state['clips'][-2]]
    for c in candidates:
        part=c['parts'][-1]
        offset=part['frames']//2
        t=(part['timeline_frame']+offset)/state['fps']
        source=db.asset(c['asset_id'])['payload']['path']
        expected=part['source_in']+offset/state['fps']*part['rate']
        rendered=image(output,t)
        errors=[float(np.mean(np.abs(rendered-image(source,expected+delta/state['fps'])))) for delta in [-1,0,1]]
        mae=min(errors)
        assert mae<12,('visual mapping',row,c['id'],mae)
        samples.append({'clip':c['id'],'output_time':t,'expected_source_time':expected,'mean_pixel_error_0_255':round(mae,4),'frame_tolerance':1})
    original=db.asset(state['mix_asset'])['payload']['path'];a=audio(original,10);b=audio(output,10);length=min(len(a),len(b));correlation=float(np.corrcoef(a[:length],b[:length])[0,1])
    assert correlation>.98,('mixed audio preservation',correlation)
    result['renders'].append({'project':row['project'],'kind':row['kind'],'frames':info['frames'],'samples':samples,'audio_correlation':round(correlation,6),'file':output})
for p in db.query('SELECT id,payload FROM projects'):
    value=json.loads(p['payload']);unchanged=digest(value['source_movie'])==value['baseline_hash'];assert unchanged
    result['originals'].append({'project':p['id'],'sha256_unchanged':unchanged})
assert len(set(t['thread_id'] for t in receipt['tasks'] if t['thread_id']))==2
result['independent_codex_threads']=2
(DATA/'media_verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':True,'exports':len(result['renders']),'originals_unchanged':True,'independent_codex_threads':2,'receipt':str(DATA/'media_verification.json')},ensure_ascii=False))
