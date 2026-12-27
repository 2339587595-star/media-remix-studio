"""Local rough-cut export from the saved frame clock; no planning or generated media."""
import concurrent.futures as futures
import json
import hashlib
import math
from pathlib import Path

import numpy as np

from config import DATA, FFMPEG, FFPROBE, CHATCUT, ROOT
from media import run
from soundtrack import RATE, pcm, write_wav
import storage as db


def supported(state):
    return all(e.get('effect_id','fade')=='fade' for e in state.get('effects',[])) and state['audio_mode'] in ('silent','rebuild','locked_mix','replace_bgm')


def prepare_speech(prepared,task_id):
    if not prepared:return {}
    folder=DATA/'renders'/(task_id+'_speech');folder.mkdir(parents=True,exist_ok=True)
    resources=FFPROBE.parents[3];runtime=resources/'flux-runtime'
    model=CHATCUT.parent/'models/mossformer2-se-48k/1.0.0/model.onnx'
    cached=[db.load(r,'payload') for r in db.query("SELECT * FROM assets WHERE kind='dialogue'")]
    cleaned={};jobs=[];pending=[]
    for index,voice in enumerate(prepared['voices']):
        if not voice.get('isolate'):continue
        source=db.asset(voice['render_asset'])['payload']['path']
        digest=hashlib.sha256(Path(source).read_bytes()).hexdigest()
        found=next((a for a in cached if a['payload'].get('speech_source_sha256')==digest
                    and a['payload'].get('speech_model')=='mossformer2-se-48k/1.0.0'
                    and all(Path(p).is_file() for p in a['payload'].get('speech_files',[]))
                    and a['payload'].get('speech_files')),None)
        if found:
            cleaned[index]={'files':found['payload']['speech_files'],'model':'MossFormer2 SE 48k','reused':True}
            continue
        files=[]
        for chunk in range(math.ceil(voice['duration']/8)):
            output=folder/f'voice_{index+1:02}_{chunk:02}.wav';files.append(str(output))
            jobs.append({'source':source,'output':str(output),'start':chunk*384000,'end':(chunk+1)*384000})
        cleaned[index]={'files':files,'model':'MossFormer2 SE 48k','reused':False}
        pending.append((index,voice,digest,files))
    if jobs:
        spec={'sdk':str(runtime/'node_modules/@chatcut/flux/dist/native.js'),
              'artifacts':str(runtime/'node_modules/@chatcut/flux-win32-x64/bin'),
              'storage':str(folder),'model':str(model),'jobs':jobs}
        config=folder/'speech_jobs.json';config.write_text(json.dumps(spec,ensure_ascii=False),encoding='utf8')
        run([str(runtime/'node.exe'),str(ROOT/'speech_local.mjs'),str(config)],timeout=210*len(jobs))
        for index,voice,digest,files in pending:
            if not all(Path(p).is_file() and Path(p).stat().st_size==44+384000*2 for p in files):
                raise ValueError('本地净化结果缺少完整音频，不能使用原混音代替')
            db.register('dialogue','演员短原声 · 已净化',{'path':files[0],'duration':voice['duration'],
                        'speech_files':files,'speech_source_sha256':digest,
                        'speech_model':'mossformer2-se-48k/1.0.0','source_asset':voice['asset_id'],
                        'source_range':[voice['source_in'],voice['source_out']]})
    return cleaned


def render(state, target, task_id, prepared=None, cleaned=None, check=None):
    """Retain real source windows, frame counts, rates and separately anchored actor audio."""
    if not supported(state):
        raise ValueError('该时间线须由原生特效渲染器导出')
    target=Path(target)
    if target.exists():
        raise FileExistsError('已有输出保留，请使用新任务导出')
    work=DATA/'renders'/(task_id+'_parts');work.mkdir(parents=True,exist_ok=True)
    fps=state['fps'];width,height=state['resolution'];parts=[]
    for clip in state['clips']:
        if clip.get('render_fragments'):
            for fragment in clip['render_fragments']:
                parts.append({**fragment,'frames':round((fragment['source_out']-fragment['source_in'])/fragment['rate']*fps)})
        else:
            parts.extend({'asset_id':clip['asset_id'],**part} for part in clip['parts'])
    if sum(p['frames'] for p in parts)!=state['total_frames']:
        raise ValueError('动态片段总帧数与已保存时间线不一致')

    def one(job):
        if check:check()
        index,part=job
        path=work/f'part_{index:03}.mp4'
        source=db.asset(part['asset_id'])['payload']['path']
        # Establish frame cadence before scale/pad: their EOF timestamp can lose
        # the final frame of an exact-length source when fps runs afterward.
        filters=(f"setpts=(PTS-STARTPTS)/{part['rate']},fps={fps}:eof_action=pass,"
                 f'scale={width}:{height}:force_original_aspect_ratio=decrease,'
                 f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1')
        if index==len(parts):
            fade=min(part['frames'],int(state.get('ending',{}).get('fade_out_frames',0)))
            if fade>1:filters+=f",fade=t=out:s={part['frames']-fade}:n={fade-1}"
        run([str(FFMPEG),'-hide_banner','-v','error','-nostdin','-ss',str(part['source_in']),'-i',source,
             '-map','0:v:0','-an','-vf',filters,'-frames:v',str(part['frames']),'-c:v','libx264',
             '-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-threads','2',
             '-video_track_timescale','90000',str(path)],timeout=180)
        return path

    with futures.ThreadPoolExecutor(max_workers=3) as pool:
        videos=list(pool.map(one,enumerate(parts,1)))
    listing=work/'picture.ffconcat'
    listing.write_text('ffconcat version 1.0\n'+''.join(f"file '{p.name}'\n" for p in videos),encoding='utf8')
    audio_args=[];receipt={'writer':'FFmpeg saved-frame rough export','parts':len(parts),'voice_cache':cleaned or {}}
    if state['audio_mode']!='silent':
        length=round(state['duration']*RATE);mixed=np.zeros((length,2),np.float32)
        mode=state['audio_mode']
        if prepared:
            data=pcm(db.asset(prepared['bgm_asset'])['payload']['path'],duration=state['duration'])
            mixed[:min(length,len(data))]+=data[:length]
        elif mode=='locked_mix':
            data=pcm(db.asset(state['mix_asset'])['payload']['path'],duration=state['duration'])
            mixed[:min(length,len(data))]+=data[:length]
        elif mode=='replace_bgm' and state.get('bgm',{}).get('asset_id'):
            bgm=state['bgm'];data=pcm(db.asset(bgm['asset_id'])['payload']['path'])
            if not len(data):raise ValueError('配乐为空')
            data*=10**(float(bgm.get('gain_db',-5))/20)
            for start in range(0,length,len(data)):
                n=min(len(data),length-start);mixed[start:start+n]+=data[:n]
        voices=prepared['voices'] if prepared else state.get('voices',[])
        for index,voice in enumerate(voices):
            if check:check()
            aid=voice.get('render_asset',voice['asset_id']);payload=db.asset(aid)['payload']
            duration=voice.get('duration') or (voice['source_out']-voice['source_in'] if 'source_out' in voice else payload['duration'])
            frames=math.floor(duration*fps+1e-5);duration=frames/fps
            cache=(cleaned or {}).get(index)
            if voice.get('isolate'):
                if not cache:raise ValueError('缺少已净化演员原声，不以原混音代替')
                data=np.concatenate([pcm(path) for path in cache['files']])[:round(duration*RATE)]
            else:
                data=pcm(payload['path'],0 if 'render_asset' in voice else voice.get('source_in',0),duration)
            data*=10**(float(voice.get('gain_db',-3))/20)
            start=round(round(voice['at']*fps)/fps*RATE)
            n=min(len(data),length-start)
            if start<0 or n<len(data):raise ValueError('演员原声越过片尾，不能截断台词')
            mixed[start:start+n]+=data[:n]
        master=min(1,.98/max(.000001,float(np.abs(mixed).max())))
        mixed*=master;mix=work/'independent_mix.wav';write_wav(mix,mixed)
        receipt['master_gain']=master;receipt['audio_mix']=str(mix)
        audio_args=['-i',str(mix),'-map','0:v:0','-map','1:a:0','-c:a','aac','-b:a','192k']
    if check:check()
    effects=[]
    for effect in state.get('effects',[]):
        clip=next(c for c in state['clips'] if c['id']==effect['clip_id'])
        values=effect.get('properties',effect);start=clip['start_frame']/fps;end=start+clip['duration_frames']/fps
        for kind,at,duration in [('in',start,min(values.get('fade_in',0),end-start)),('out',end-min(values.get('fade_out',0),end-start),min(values.get('fade_out',0),end-start))]:
            if duration>0:effects.append(f"fade=t={kind}:st={at}:d={duration}:enable='between(t,{start},{end-1/fps/2})'")
    picture_args=['-vf',','.join(effects),'-c:v','libx264','-preset','veryfast','-crf','20','-threads','2'] if effects else ['-c:v','copy']
    run([str(FFMPEG),'-hide_banner','-v','error','-nostdin','-f','concat','-safe','0','-i',str(listing),
         *audio_args,*picture_args,'-t',str(state['duration']),'-movflags','+faststart',str(target)],timeout=180)
    receipt['effects']=state.get('effects',[])
    (work/'render_receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
    return receipt
