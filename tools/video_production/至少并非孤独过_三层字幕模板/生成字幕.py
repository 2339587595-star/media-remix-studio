import argparse,csv,math,shutil,subprocess,tempfile
from pathlib import Path

head=r"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes
WrapStyle: 2
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Head,Source Han Serif SC Heavy,126,&H00FEFEFD,&H000000FF,&HA5181A22,&HBB1C2128,0,0,0,0,100,100,0,0,1,0.35,.25,7,0,0,0,1
Style: Thin,Microsoft YaHei Light,43,&H00F3F3EF,&H000000FF,&HA2152026,&H9A232731,0,0,0,0,100,100,1,0,1,.55,.6,7,0,0,0,1
Style: Foot,Microsoft YaHei,12,&H00ECEEEC,&H000000FF,&HB02D3033,&HBA192128,0,0,0,0,100,100,.3,0,1,.25,.2,7,0,0,0,1
Style: Latin,Baskerville Old Face,13,&H00F7F7F0,&H000000FF,&HB015181D,&HBA192128,0,0,0,0,100,100,1.2,0,1,.28,.3,7,0,0,0,1
Style: Line,SimSun,63,&H00FFFFFF,&H000000FF,&H942C2526,&H77242325,-1,0,0,0,100,100,6,0,1,1.25,1.3,5,0,0,0,1
Style: Figure,Arial,24,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
blue='&H773C14&'
navy='&H613619&'
silver='&HEAEFEE&'
white='&HFCFDFD&'

def stamp(s):
 cs=round(s*100)
 return f'{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}'
events=[]
def event(layer,a,b,style,tags,body):
 a=max(0,a)
 if b-a<.025 or not body:
  return
 events.append(f'Dialogue: {layer},{stamp(a)},{stamp(b)},{style},,0,0,0,,{{{tags}}}{body}')
def pos(x,y):
 return rf'\pos({x},{y})'
def fade(i,o):
 return rf'\fad({i},{o})'
def tf(a,b,tags,acc=1):
 return rf'\t({a},{b},{acc},{tags})'
def decal(a,b,x,y,path,color,enter=145,leave=210):
 event(1,a,b,'Figure',pos(x,y)+rf'\1c{color}\p1'+fade(enter,leave),path)
def rect(h):
 return f'm 2 0 l 8 0 b 9 0 10 1 10 3 l 10 {h-3} b 10 {h-1} 9 {h} 8 {h} l 2 {h} b 1 {h} 0 {h-1} 0 {h-3} l 0 3 b 0 1 1 0 2 0'
dot='m 15 0 b 23 0 30 7 30 15 b 30 23 23 30 15 30 b 7 30 0 23 0 15 b 0 7 7 0 15 0'
swallow='m 2 0 b 10 16 18 36 27 45 b 37 43 53 39 72 36 b 68 40 49 43 40 47 b 34 48 30 51 27 54 b 32 55 38 57 42 59 b 33 62 26 61 22 58 b 17 57 16 54 19 51 b 13 42 6 30 1 22 b -3 10 -3 3 2 0'
rightwing='m 0 31 b 13 29 25 36 37 34 b 43 26 49 9 55 0 b 58 9 53 21 49 32 b 44 39 40 41 33 39 b 25 36 13 33 0 34'
def micro(l,r,x,y,letters,feature,credit):
 # Keep the readable Roman credit from the reference and its adjoining microcaption grid.
 event(1,l,r,'Latin',pos(x,y)+fade(225,290),letters)
 event(1,l+.10,r,'Foot',pos(x+43,y+1)+rf'\1a&H36&'+fade(150,290),feature)
 event(1,l+.18,r,'Foot',pos(x,y+17)+rf'\1a&H4A&'+fade(170,310),credit)
def word(l,r,x,y,text,sz=43,space=0,tin=280,tout=350,color=white):
 event(2,l,r,'Thin',pos(x,y)+rf'\fs{sz}\fsp{space}\1c{color}'+fade(tin,tout),text)
def heads(l,fill,start,flair,r,hi,tail,low,words):
 # Reference shapes are staggered in width and rise together as the slim highlight sweeps across.
 # One first oversize glyph, the following glyphs step down and overlap by a few pixels.
 x=203
 widths=[91,79,78]
 step=min(1,3/len(hi))
 for i,ch in enumerate(hi):
  j=min(i,2)
  a=l+([.135,.055,.105][j] if i<=2 else .105+(i-2)*.05)
  size=round([163,119,116][j]*step)
  u=798 if i==0 else 809+i*2
  rot=[7,8,5][j]
  for j,(top,bottom,col) in enumerate([(666,762,white),(762,801,silver),(801,863,'&HC5CACB&')]):
   anim=rf'\an4\fs{size}\fax-.32\frz{rot+8}\fscx72\fscy84\blur2.6\bord0\shad0\alpha&HFF&\1c{col}'
   anim+=rf'\move({x+24},{u+16},{x},{u},0,375)\clip({x-8},{top},{x+33},{bottom})'
   anim+=tf(0,480,rf'\clip({x-85},{top},{x+225},{bottom})\frz{rot}\fscx100\fscy100\blur0.35\alpha&H00&',1.62)
   ms=round((r-a)*1000)
   anim+=tf(max(0,ms-505),ms,r'\alpha&HFF&\blur2.0')
   event(4+j,a,r,'Head',anim,ch)
  x+=round(widths[min(i,2)]*step)
 event(3,fill,r,'Thin',pos(x+7,794)+r'\fs34\fsp1'+fade(320,340),tail)
 spacing=5 if len(low)==4 else 13
 lower_size=min(47,max(26,480//max(1,len(low)+len(words))))
 word(start,r,186,844,low,lower_size,spacing,350,350)
 x=186+len(low)*(lower_size+spacing)+7
 for i,ch in enumerate(words):
  a=flair+i*.09
  rot=(-12,15)[i%2]
  tags=rf'\move({x+50*i},{864+7*i},{x+48*i},{832+7*i},0,380)\fs49\fax-.06\frz{rot+21}\fscx42\fscy44\alpha&HFF&\1c{(blue,white)[i%2]}\blur2.7'
  tags+=tf(0,430,rf'\frz{rot}\fscx100\fscy100\alpha&H00&\blur0.5',.7)
  ms=round((r-a)*1000)
  tags+=tf(max(0,ms-360),ms,r'\alpha&HFF&')
  event(3,a,r,'Thin',tags,ch)
def speech(a,b,t):
 # Each character occupies a fixed position. The reference lightens and sharpens left to right,
 # then sweeps out in the same direction. The spacing is derived from the Chinese em.
 s='“'+t+'”'
 spacing=min(71,1600/max(1,len(s)-1))
 positions=[(i-(len(s)-1)/2)*spacing+964 for i in range(len(s))]
 size=rf'\fs{round(63*spacing/71)}' if spacing<71 else ''
 total=round((b-a)*1000)
 squeeze=round(min(268,total*.29))
 out_start=round(total-min(270,total*.31))
 for i,(ch,x) in enumerate(zip(s,positions)):
  frac=i/(len(s)-1)
  in_at=round(frac*squeeze)
  in_width=round(min(168,total*.18))
  out_at=out_start+round(frac*max(25,(total-out_start)*.54))
  tint='&H16&' if i in (0,len(s)-1) else '&H00&'
  tags=pos(f'{x:.1f}',969)+size+r'\fax-.18\frz1.6\blur6.3\alpha&HFF&'
  tags+=tf(in_at,in_at+in_width,rf'\alpha{tint}\blur0.45',.74)
  tags+=tf(out_at,min(total,out_at+round(total*.15)),r'\alpha&HFF&\blur3.4')
  event(8,a,b,'Line',tags,ch)

def packaging(style, start, switch, end, letters, small, credit, first_width, second_width, dot_x, dot_start):
 if style=='大字':
  decal(start+.08,min(start+.35,end),211,743,'m 0 24 l 12 6 20 0 12 15 4 28','&HBEBCBB&',75,140)
  decal(start+.34,end,165,800,'m 0 53 b 23 40 51 9 72 0 b 64 12 48 30 23 45 b 13 50 6 52 0 53','&HD2D6D9&',230,340)
  decal(start-.02,min(switch+.085,end),142,767,dot,blue,210,90)
  decal(switch-.045,end,153,766,rect(133),blue,180,300)
  if dot_x:
   event(3,dot_start,end,'Thin',pos(dot_x,861)+r'\fs28\1c'+navy+fade(160,310),'。')
  micro(switch+.04,end,173,926,letters,small,credit)
 else:
  span=(46+line_spacing(first_width))*first_width
  micro(start+.29,end,180+span+17,806,letters,small,credit)
  decal(start+.07,end,143,839,swallow,white,360,300)
  decal(switch+.17,end,229,850,rect(43),blue,240,280)
  decal(switch+.50,end,254+second_width*45-4,872,rightwing,blue,225,275)

def line_spacing(length):
 return 13 if length==3 else 6 if length==4 else -1

def couple(start, second, end, first, lower):
 word(start,end,178,792,first,min(48,920//len(first)),line_spacing(len(first)),340,335)
 word(second,end,260,851,lower,min(48,920//len(lower)),0,430,300)

def timestamp(row, column):
 value=row[column].strip()
 parts=value.split(':')
 seconds=float(parts[-1])
 if len(parts)==2:
  seconds+=int(parts[0])*60
 elif len(parts)==3:
  seconds+=int(parts[0])*3600+int(parts[1])*60
 elif len(parts)!=1:
  raise ValueError(f'{column}的时间格式无效')
 if not math.isfinite(seconds) or seconds<0:
  raise ValueError(f'{column}须为非负时间')
 return seconds

def content(row,column,required=False):
 value=row[column].strip()
 if any(ch in value for ch in '{}\\'):
  raise ValueError(f'{column}请填写普通文字，去掉花括号或反斜杠')
 if required and not value:
  raise ValueError(f'{column}需要填写文字')
 return value

def ordered(start, *times, end):
 if end<=start or any(not start<=t<end for t in times) or tuple(sorted(times))!=times:
  raise ValueError('检查起止与中间时间，开始和各进场点须在结束之前，进场点按先后填写')

def read_pack(row):
 style=row['样式'].strip()
 start,switch,end=(timestamp(row,k) for k in ('开始','切换','结束'))
 ordered(start,switch,end=end)
 if style not in ('大字','双行'):
  raise ValueError('样式须为大字或双行')
 first,second=(int(row[k].strip() or 0) for k in ('首行字数','次行字数'))
 dot_x=int(row['点号横坐标'].strip() or 0)
 dot_start=timestamp(row,'点号进') if row['点号进'].strip() else switch+.34
 packaging(style,start,switch,end,*(content(row,k) for k in ('字母','小字','署名')),first,second,dot_x,dot_start)

def read_lyrics(row):
 style=row['样式'].strip()
 start,lower,end=(timestamp(row,k) for k in ('开始','下行进','结束'))
 first=content(row,'主字或首行',True)
 second=content(row,'下行',True)
 if style=='大字':
  fill=timestamp(row,'辅字进') if row['辅字进'].strip() else start
  accent=timestamp(row,'强调进') if row['强调进'].strip() else lower
  ordered(start,fill,lower,accent,end=end)
  heads(start,fill,lower,accent,end,first,content(row,'辅字'),second,content(row,'强调字'))
 elif style=='双行':
  ordered(start,lower,end=end)
  couple(start,lower,end,first,second)
 else:
  raise ValueError('样式须为大字或双行')

def read_speech(row):
 start,end=(timestamp(row,k) for k in ('开始','结束'))
 ordered(start,end=end)
 speech(start,end,content(row,'台词',True))

def compile_track(path, handler):
 events.clear()
 with path.open(encoding='utf-8-sig',newline='') as f:
  reader=csv.DictReader(f)
  for row in reader:
   if all(isinstance(v,str) and not v.strip() for v in row.values()):
    continue
   try:
    if None in row or None in row.values():
     raise ValueError('列数与表头不一致。文字内有英文逗号时请用表格软件保存为 CSV')
    handler(row)
   except (ValueError,KeyError,IndexError) as error:
    raise ValueError(f'{path.name} 第 {reader.line_num} 行：{error}') from error
 return events.copy()

def find_ffmpeg(explicit):
 if explicit:
  return shutil.which(explicit) or str(Path(explicit).resolve(strict=True))
 installed=shutil.which('ffmpeg')
 if installed:
  return installed
 fallback=Path('E:/ffmpeg/ffmpeg-8.1-essentials_build/bin/ffmpeg.exe')
 if fallback.is_file():
  return str(fallback)
 raise FileNotFoundError('请把 FFmpeg 加入 PATH，或用 --ffmpeg 指定 ffmpeg.exe')

def render(ffmpeg, video, destination, merged):
 if video.resolve()==destination.resolve() or destination.exists():
  raise ValueError(f'输出文件已存在，请先换一个名称：{destination}')
 if not video.is_file():
  raise FileNotFoundError(f'找不到输入视频：{video}')
 destination.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='subtitle_',dir=destination.parent.resolve()) as tmp:
  tmp=Path(tmp)
  shutil.copyfile(merged,tmp/'subtitles.ass')
  partial=tmp/'render.mp4'
  subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-stats','-n','-i',str(video.resolve()),
                  '-vf','ass=subtitles.ass','-map','0:v:0','-map','0:a?','-c:v','libx264','-preset','fast',
                  '-crf','17','-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',str(partial.resolve())],
                 cwd=tmp,check=True)
  partial.rename(destination.resolve())

def main():
 parser=argparse.ArgumentParser(description='根据三张 CSV 生成独立字幕轨和合并字幕，或叠到无字幕视频')
 parser.add_argument('video',type=Path,nargs='?',help='可选，无字幕视频')
 parser.add_argument('--tables',type=Path,default=Path(__file__).resolve().parent,help='三张 CSV 所在文件夹')
 parser.add_argument('--ass-dir',type=Path,help='字幕输出目录，默认在表格目录下')
 parser.add_argument('--output',type=Path,help='带字幕的输出 MP4')
 parser.add_argument('--ffmpeg',help='ffmpeg.exe 路径')
 args=parser.parse_args()
 output_dir=args.ass_dir or args.tables/'生成字幕'
 tracks=[('01_左下字母小字',read_pack),('02_歌词',read_lyrics),('03_台词',read_speech)]
 try:
  blocks=[(name,compile_track(args.tables/f'{name}.csv',handler)) for name,handler in tracks]
  output_dir.mkdir(parents=True,exist_ok=True)
  for name,lines in blocks:
   (output_dir/f'{name}.ass').write_text(head+'\n'.join(lines)+'\n',encoding='utf-8-sig')
  merged=output_dir/'三层合并.ass'
  merged.write_text(head+'\n'.join(line for _,lines in blocks for line in lines)+'\n',encoding='utf-8-sig')
  print(f'已生成字幕：{output_dir.resolve()}')
  if args.video:
   destination=args.output or args.video.with_name(args.video.stem+'_三层字幕.mp4')
   render(find_ffmpeg(args.ffmpeg),args.video,destination,merged)
   print(f'成片：{destination.resolve()}')
 except (OSError,ValueError,subprocess.CalledProcessError) as error:
  parser.exit(1,f'{error}\n')

if __name__=='__main__':
 main()
