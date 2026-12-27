import json
import subprocess
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import WORKSPACE,FFMPEG,DATA

plan=json.loads((WORKSPACE/'outputs/兰香主母之路_卡点剧本_20261014/R06/卡点分镜_R06.json').read_text(encoding='utf-8'))
def count(row):
    n=row['duration_frames'];rate=row['playback_rate']
    cmd=[str(FFMPEG),'-v','error','-threads','1','-ss',str(row['source_in_seconds']),'-t',str(row['source_out_seconds']-row['source_in_seconds']),'-i',row['original_file'],'-an','-vf',f'setpts=(PTS-STARTPTS)/{rate},fps=30:round=up,trim=end_frame={n},setpts=N/(30*TB)','-r','30','-fps_mode','cfr','-f','null','-','-progress','pipe:1']
    r=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8',timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
    frames=[int(x.split('=')[1]) for x in r.stdout.splitlines() if x.startswith('frame=')]
    if r.returncode or not frames:
        raise RuntimeError(r.stderr)
    return {'shot_id':row['shot_id'],'planned':n,'actual':frames[-1]}
with ThreadPoolExecutor(max_workers=3) as executor:
    rows=list(executor.map(count,plan['rows']))
result={'rows':rows,'total':sum(r['actual'] for r in rows),'expected_movie_frames':1550}
(DATA/'r06_actual_segments.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))
