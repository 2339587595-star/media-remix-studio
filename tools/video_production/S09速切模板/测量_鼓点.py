import librosa,numpy as np
y,sr=librosa.load("C:/Users/39516/AppData/Local/Temp/claude/D--Users-Lenovo-Documents-ChatGPT----/ca8b8842-e456-43d9-8398-8f5a554faf84/scratchpad/aud/s09.wav",sr=22050)
h,p=librosa.effects.hpss(y); env=librosa.onset.onset_strength(y=p,sr=sr,hop_length=256)
tempo,bt=librosa.beat.beat_track(onset_envelope=env,sr=sr,hop_length=256); bt=librosa.frames_to_time(bt,sr=sr,hop_length=256)
on=librosa.onset.onset_detect(onset_envelope=env,sr=sr,hop_length=256,units="time")
print("tempo",tempo); print("beats",np.round(bt,3).tolist())
full=[107,121,134,148,162,175,189,203,216,230,243,257,271,284,298,311,324,339,353,366,380,394,406,421,435,448]
start=[f-2 for f in full]
for s,f in zip(start,full):
    t=f/30; b=bt[np.argmin(abs(bt-t))]; o=on[np.argmin(abs(on-t))]
    print(f"首露帧{s}({s/30:.3f}) 盖满帧{f}({t:.3f}) 最近拍{b:.3f} 差{(t-b)*30:+.1f}帧 最近起音{o:.3f} 差{(t-o)*30:+.1f}帧")
