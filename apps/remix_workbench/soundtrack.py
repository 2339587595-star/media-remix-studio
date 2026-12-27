"""Independent music and actor audio; no speech synthesis or baked-mix reuse."""
import json,wave,hashlib
from pathlib import Path
import numpy as np
from config import DATA,FFMPEG,allowed_file
from media import run
import storage as db

RATE=48000
def pcm(path,start=0,duration=None,rate=RATE,channels=2):
    args=[str(FFMPEG),'-v','error','-ss',str(start),'-i',str(allowed_file(path))]
    if duration is not None:args+=['-t',str(duration)]
    args+=['-vn','-ac',str(channels),'-ar',str(rate),'-f','f32le','pipe:1']
    return np.frombuffer(run(args,timeout=120),dtype='<f4').reshape(-1,channels).copy()

def write_wav(path,data):
    with wave.open(str(path),'wb') as f:
        f.setnchannels(2);f.setsampwidth(2);f.setframerate(RATE)
        f.writeframes((np.clip(data,-.999,.999)*32767).astype('<i2').tobytes())

def music_onsets(path):
    key=hashlib.sha256((str(path)+str(Path(path).stat().st_mtime_ns)).encode()).hexdigest()[:16]
    target=DATA/'music_accents'/f'{key}.json';target.parent.mkdir(exist_ok=True)
    if target.exists():return json.loads(target.read_text(encoding='utf8'))
    signal=pcm(path,duration=180,rate=8000,channels=1).ravel()
    if len(signal)<512:return {'times':[],'method':'spectral flux candidate accents, not a listening claim'}
    frames=np.lib.stride_tricks.sliding_window_view(signal,512)[::160]
    spectrum=np.abs(np.fft.rfft(frames*np.hanning(512),axis=1));flux=np.maximum(0,np.diff(spectrum,axis=0)).sum(axis=1)
    threshold=np.percentile(flux,65);peaks=[]
    for i in range(2,len(flux)-2):
        if flux[i]>=threshold and flux[i]==max(flux[max(0,i-6):i+7]):
            t=(i*160+256)/8000
            if not peaks or t-peaks[-1]['time']>=.22:peaks.append({'time':round(t,3),'strength':round(float(flux[i]),3)})
    data={'times':peaks,'method':'spectral flux candidate accents; Codex chooses meaningful action/beat matches'}
    target.write_text(json.dumps(data),encoding='utf8');return data

def prepare(state,task_id):
    out=DATA/'codex_edits'/task_id/'audio';out.mkdir(parents=True,exist_ok=True)
    length=round(state['duration']*RATE);bgm=np.zeros((length,2),np.float32)
    path=db.asset(state['bgm']['asset_id'])['payload']['path']
    for seg in state['bgm']['segments']:
        data=pcm(path,seg['source_in'],seg['source_out']-seg['source_in']);data*=10**(seg['gain_db']/20)
        for seconds,reverse in [(seg['fade_in'],False),(seg['fade_out'],True)]:
            n=min(len(data),round(seconds*RATE))
            if n:
                ramp=np.linspace(0,1,n)[:,None]
                if reverse:data[-n:]*=ramp[::-1]
                else:data[:n]*=ramp
        start=round(seg['at']*RATE);n=min(len(data),length-start)
        if n>0:bgm[start:start+n]+=data[:n]
    voices=[];envelope=np.ones(length,np.float32)
    for index,v in enumerate(state.get('voices',[])):
        origin=db.asset(v['asset_id']);data=pcm(origin['payload']['path'],v['source_in'],v['source_out']-v['source_in'])
        target=out/f'voice_{index+1:02}.wav';write_wav(target,data)
        ident=db.register('dialogue',origin['name']+' · Codex本轮短源',{'path':str(target),'duration':len(data)/RATE,'source_asset':origin['id'],'source_range':[v['source_in'],v['source_out']],'speech_isolation':bool(v.get('isolate'))})
        voices.append({**v,'render_asset':ident,'duration':len(data)/RATE})
        a=max(0,round(v['at']*RATE));b=min(length,a+len(data));duck=10**(state['bgm'].get('duck_db',-5)/20)
        if b>a:
            envelope[a:b]=np.minimum(envelope[a:b],duck)
            n=min(a,round(.12*RATE))
            if n:envelope[a-n:a]=np.minimum(envelope[a-n:a],np.linspace(1,duck,n))
            n=min(length-b,round(.25*RATE))
            if n:envelope[b:b+n]=np.minimum(envelope[b:b+n],np.linspace(duck,1,n))
    bgm*=envelope[:,None];target=out/'BGM_重新编排_独立轨.wav';write_wav(target,bgm)
    aid=db.register('audio','Codex · 重新编排独立BGM',{'path':str(target),'duration':state['duration'],'music':True,'source_asset':state['bgm']['asset_id'],'segments':state['bgm']['segments']})
    return {'bgm_asset':aid,'voices':voices}
