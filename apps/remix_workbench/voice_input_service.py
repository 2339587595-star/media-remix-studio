"""Local microphone transcription. No recordings or transcripts are retained."""
import json,sys,threading,subprocess,tempfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import urlopen
from config import DATA,PORT,WORKSPACE,FFMPEG,ROOT

VOICE_PORT=PORT+3
PACKAGES=DATA/'speech_packages'
MAX_BYTES=8*1024*1024
MAX_SECONDS=120
MODEL=None
MODEL_LOCK=threading.Lock()

def model_path():
    candidates=(WORKSPACE/'work/models/models--Systran--faster-whisper-base/snapshots').glob('*/model.bin')
    return next((p.parent for p in candidates if p.stat().st_size>1000000),None)

def transcribe(data):
    global MODEL
    if not MODEL_LOCK.acquire(blocking=False):raise RuntimeError('上一段语音还在转写，请稍后再试')
    try:
        sys.path.insert(0,str(PACKAGES)) if str(PACKAGES) not in sys.path else None
        import numpy as np
        from faster_whisper import WhisperModel
        with tempfile.TemporaryDirectory(prefix='remix-dictation-') as folder:
            source=Path(folder)/'recording.audio';source.write_bytes(data)
            decoded=subprocess.run([str(FFMPEG),'-hide_banner','-loglevel','error','-nostdin','-i',str(source),'-t',str(MAX_SECONDS+1),'-vn','-ac','1','-ar','16000','-f','f32le','pipe:1'],capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
            if decoded.returncode:raise ValueError('录音无法读取，请重新录一段')
            samples=np.frombuffer(decoded.stdout,dtype=np.float32).copy()
        if len(samples)>16000*(MAX_SECONDS+.1):raise ValueError('单次语音最多2分钟，请分段输入')
        if len(samples)<4000 or np.max(np.abs(samples))<.003:raise ValueError('没有听到清楚的声音，请靠近麦克风再试')
        if MODEL is None:
            path=model_path()
            if path is None:raise RuntimeError('本机语音模型未就绪')
            MODEL=WhisperModel(str(path),device='cpu',compute_type='int8',cpu_threads=4,num_workers=1,local_files_only=True)
        segments,_=MODEL.transcribe(samples,language='zh',beam_size=3,temperature=0,
            condition_on_previous_text=False,vad_filter=True,vad_parameters={'min_silence_duration_ms':400},
            initial_prompt='以下是简体中文口述剪辑要求。兰香，林大爷，赵星棠，三妹妹，二妹妹，镜头，台词，背景音乐，卡点，蒙太奇。')
        text=''.join(s.text.strip() for s in segments if s.no_speech_prob<.7).strip()
        if not text:raise ValueError('没有识别到清楚的语音，请重新录制')
        return {'text':text,'duration':round(len(samples)/16000,2),'engine':'local-whisper-base'}
    finally:MODEL_LOCK.release()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def allowed(self):return self.headers.get('Origin','') in ('',f'http://127.0.0.1:{PORT}',f'http://localhost:{PORT}')
    def reply(self,value,status=200):
        data=json.dumps(value,ensure_ascii=False).encode('utf8');self.send_response(status)
        if self.allowed() and self.headers.get('Origin'):self.send_header('Access-Control-Allow-Origin',self.headers['Origin'])
        self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
    def do_OPTIONS(self):
        if not self.allowed():return self.reply({'error':'仅接受本地工作台录音'},403)
        self.send_response(204);self.send_header('Access-Control-Allow-Origin',self.headers.get('Origin',''));self.send_header('Access-Control-Allow-Headers','Content-Type,X-Workbench');self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS');self.end_headers()
    def do_GET(self):
        if not self.allowed():return self.reply({'error':'仅接受本地工作台录音'},403)
        if self.path!='/health':return self.reply({'error':'未知操作'},404)
        self.reply({'service':'remix-voice-input','ready':model_path() is not None and (PACKAGES/'faster_whisper').is_dir(),'max_seconds':MAX_SECONDS})
    def do_POST(self):
        if not self.allowed() or self.headers.get('X-Workbench')!='1':return self.reply({'error':'仅接受本地工作台录音'},403)
        if self.path!='/transcribe':return self.reply({'error':'未知操作'},404)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=MAX_BYTES:raise ValueError('录音为空或过大，请分段输入')
            data=self.rfile.read(length)
            if len(data)!=length:raise ValueError('录音没有接收完整，请重试')
            self.reply(transcribe(data))
        except (ValueError,RuntimeError) as ex:self.reply({'error':str(ex)},400)
        except Exception:self.reply({'error':'本地转写暂时失败，请重试；录音不会提交给剪辑任务'},500)

def ensure_service():
    try:
        with urlopen(f'http://127.0.0.1:{VOICE_PORT}/health',timeout=2) as response:
            if json.load(response).get('service')=='remix-voice-input':return
    except Exception:pass
    subprocess.Popen([sys.executable,'-X','utf8',str(ROOT/'voice_input_service.py')],cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

if __name__=='__main__':
    ThreadingHTTPServer(('127.0.0.1',VOICE_PORT),Handler).serve_forever()
