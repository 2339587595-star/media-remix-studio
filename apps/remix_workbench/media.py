import array
import hashlib
import json
import subprocess
from pathlib import Path
from config import DATA, FFMPEG, FFPROBE, allowed_file

def run(args, timeout=90):
    result = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8','replace')[-1400:])
    return result.stdout

def probe(path):
    data=json.loads(run([str(FFPROBE),'-v','error','-show_format','-show_streams','-of','json',str(path)]))
    video=next((s for s in data['streams'] if s['codec_type']=='video'),None)
    return {'duration':float(data['format']['duration']), 'width':video.get('width') if video else None, 'height':video.get('height') if video else None, 'frames':int(video.get('nb_frames',0)) if video else None, 'audio':any(s['codec_type']=='audio' for s in data['streams'])}

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()

def thumbnail(path, seconds=0):
    path=allowed_file(path)
    key=hashlib.sha256((str(path)+str(seconds)+str(path.stat().st_mtime_ns)).encode()).hexdigest()[:24]
    out=DATA/'thumbs'/f'{key}.jpg'
    out.parent.mkdir(exist_ok=True)
    if not out.exists():
        if path.suffix.lower() in ('.jpg','.jpeg','.png','.webp'):
            run([str(FFMPEG),'-v','error','-i',str(path),'-frames:v','1','-vf','scale=480:-2',str(out)])
        else:
            run([str(FFMPEG),'-v','error','-ss',str(seconds),'-i',str(path),'-frames:v','1','-vf','scale=480:-2','-threads','1',str(out)])
    return out

def waveform(path):
    raw=run([str(FFMPEG),'-v','error','-i',str(allowed_file(path)),'-vn','-ac','1','-ar','800','-t','600','-f','s16le','-'],timeout=90)
    values=array.array('h',raw)
    count=180
    step=max(1,len(values)//count)
    peaks=[max((abs(v) for v in values[i:i+step]),default=0)/32768 for i in range(0,len(values),step)][:count]
    return {'peaks':peaks,'duration':len(values)/800}
