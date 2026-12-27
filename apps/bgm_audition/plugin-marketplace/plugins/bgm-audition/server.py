"""Local yt-dlp MCP adapter. Protocol stdout; yt-dlp messages on stderr."""
import sys,json,os,hashlib,subprocess,datetime
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent
C=json.loads((ROOT/'runtime.json').read_text(encoding='utf-8'))
sys.path.insert(0,C['yt_dlp_path'])
import yt_dlp
OUT=Path(C['output_dir'])
class Log:
 def debug(self,msg): pass
 def warning(self,msg): print(msg,file=sys.stderr)
 def error(self,msg): print(msg,file=sys.stderr)
def validate_url(url):
 p=urlsplit(url)
 if p.scheme!='https' or p.username or p.port or p.hostname not in ['www.bilibili.com','bilibili.com','www.youtube.com','youtube.com','youtu.be','m.youtube.com']:
  raise ValueError('Only HTTPS Bilibili/YouTube video URLs are supported')
 if p.hostname.endswith('bilibili.com') and not p.path.startswith('/video/BV'):
  raise ValueError('Use a single Bilibili BV video URL')
 return url
def compact(j):
 return {k:j.get(k) for k in ['id','title','uploader','duration','upload_date','webpage_url','extractor_key']}
def options():
 return {'quiet':True,'no_warnings':True,'logger':Log(),'noplaylist':True,'socket_timeout':25,'retries':1,'fragment_retries':1,'ffmpeg_location':C['ffmpeg_dir']}
def inspect(url):
 with yt_dlp.YoutubeDL(options()) as y:j=y.extract_info(validate_url(url),download=False)
 return compact(j)
def search(query,platform='bilibili',limit=3):
 if platform not in ['bilibili','youtube'] or not isinstance(limit,int) or not 1<=limit<=5:raise ValueError('platform/limit invalid')
 if not query.strip() or len(query)>200:raise ValueError('query invalid')
 prefix='bilisearch' if platform=='bilibili' else 'ytsearch'
 with yt_dlp.YoutubeDL({**options(),'extract_flat':True}) as y:j=y.extract_info(f'{prefix}{limit}:{query}',download=False)
 return {'items':[compact(e) for e in j.get('entries',[]) if e],'listening_verified':False}
def verify(path):
 j=json.loads(subprocess.check_output([str(Path(C['ffmpeg_dir'])/'ffprobe.exe'),'-v','error','-show_entries','format=duration,size:stream=codec_type,codec_name,sample_rate,channels','-of','json',str(path)]))
 subprocess.run([str(Path(C['ffmpeg_dir'])/'ffmpeg.exe'),'-v','error','-xerror','-i',str(path),'-f','null','-'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
 if not any(s.get('codec_type')=='audio' for s in j['streams']):raise ValueError('No audio stream')
 return j
def download_audio(url):
 url=validate_url(url); OUT.mkdir(parents=True,exist_ok=True)
 key=hashlib.sha256(url.encode()).hexdigest()[:16];receipt=OUT/(key+'.json')
 if receipt.exists():
  old=json.loads(receipt.read_text(encoding='utf-8'));p=Path(old['audio_path'])
  if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest()==old['sha256']:return {**old,'cached':True}
 opts={**options(),'format':'bestaudio/best','outtmpl':str(OUT/(key+'.%(ext)s')),'postprocessors':[{'key':'FFmpegExtractAudio','preferredcodec':'mp3','preferredquality':'192'}]}
 with yt_dlp.YoutubeDL(opts) as y:j=y.extract_info(url,download=True)
 path=OUT/(key+'.mp3');probe=verify(path)
 duration=float(probe['format']['duration'])
 if j.get('duration') and abs(duration-j['duration'])>3:raise ValueError('Duration differs from source; not accepted as complete')
 result={**compact(j),'source_url':url,'audio_path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'probe':probe,'technical_decode_verified':True,'listening_verified':False,'downloaded_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
 temp=receipt.with_suffix('.tmp');temp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(receipt)
 return result
def status():
 return {'yt_dlp_version':yt_dlp.version.__version__,'output_dir':str(OUT),'ffmpeg_available':(Path(C['ffmpeg_dir'])/'ffmpeg.exe').exists(),'platforms':['bilibili','youtube'],'note':'Public extraction only; verification/login errors are reported, never bypassed.'}
def schema(props,required=[]):return {'type':'object','properties':props,'required':required,'additionalProperties':False}
TOOLS=[
 {'name':'status','description':'Check local yt-dlp and audio runtime.','inputSchema':schema({})},
 {'name':'inspect','description':'Read single Bilibili or YouTube video metadata without downloading.','inputSchema':schema({'url':{'type':'string'}},['url'])},
 {'name':'search','description':'Search 1-5 candidates via yt-dlp. Bilibili may return HTTP412; report this and use approved search tools, never fabricate matches.','inputSchema':schema({'query':{'type':'string'},'platform':{'type':'string','enum':['bilibili','youtube']},'limit':{'type':'integer','minimum':1,'maximum':5}},['query'])},
 {'name':'download_audio','description':'Download one user-authorized candidate audio as complete MP3, preserve source receipt and verify full decode. Returns local path for inline playback.','inputSchema':schema({'url':{'type':'string'}},['url'])}]
def serve():
 for line in sys.stdin:
  try:
   q=json.loads(line);mid=q.get('id');method=q.get('method');p=q.get('params',{})
   if mid is None:continue
   if method=='initialize':r={'protocolVersion':p.get('protocolVersion','2024-11-05'),'capabilities':{'tools':{}},'serverInfo':{'name':'bgm-audition','version':'0.1.0'}}
   elif method=='ping':r={}
   elif method=='tools/list':r={'tools':TOOLS}
   elif method=='tools/call':
    try:
     fn={'status':status,'inspect':inspect,'search':search,'download_audio':download_audio}[p['name']]
     v=fn(**p.get('arguments',{}));r={'content':[{'type':'text','text':json.dumps(v,ensure_ascii=False)}],'isError':False}
    except Exception as e:r={'content':[{'type':'text','text':str(e)[:1600]}],'isError':True}
   else:
    print(json.dumps({'jsonrpc':'2.0','id':mid,'error':{'code':-32601,'message':'Method not found'}}),flush=True);continue
   print(json.dumps({'jsonrpc':'2.0','id':mid,'result':r},ensure_ascii=False),flush=True)
  except Exception as e:print(str(e),file=sys.stderr)
if __name__=='__main__':serve()
