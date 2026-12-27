import copy
import math
from effects import normalize_effects

def normalize(state):
    state = copy.deepcopy(state)
    fps = state.get('fps', 30)
    if fps not in (24, 25, 30, 50, 60):
        raise ValueError('不支持的帧率')
    clips = state.get('clips', [])
    if not clips or len(clips) > 300:
        raise ValueError('时间线需要 1 至 300 个镜头')
    seen = set()
    cursor = 0
    for clip in clips:
        if clip['id'] in seen:
            raise ValueError('镜头 ID 重复')
        seen.add(clip['id'])
        a, b = float(clip['source_in']), float(clip['source_out'])
        if not all(math.isfinite(v) for v in (a, b)) or a < 0 or b <= a:
            raise ValueError('源出点必须大于源入点')
        if b > float(clip.get('source_duration', b)) + 0.001:
            raise ValueError('裁取范围超出源文件')
        length = b - a
        segments = sorted(clip.get('speeds') or [{'start': 0, 'end': length, 'rate': 1}], key=lambda s: s['start'])
        last = 0.0
        parts = []
        for seg in segments:
            start, end, rate = float(seg['start']), float(seg['end']), float(seg['rate'])
            if not all(math.isfinite(v) for v in (start, end, rate)) or rate < 0.1 or rate > 8:
                raise ValueError('速度必须为 0.1 至 8 倍')
            if abs(start - last) > 0.001 or end <= start or end > length + 0.001:
                raise ValueError('变速区间应连续、不重叠，并覆盖当前镜头源范围')
            frames = max(1, round((end-start)/rate*fps))
            parts.append({'source_in': a+start, 'source_out': a+end, 'rate': rate, 'frames': frames, 'timeline_frame': cursor})
            cursor += frames
            last = end
        if abs(last - length) > 0.001:
            raise ValueError('变速区间必须覆盖整个镜头；未变速的部分设置为 1 倍')
        clip.update(speeds=segments, parts=parts, start_frame=parts[0]['timeline_frame'], duration_frames=sum(p['frames'] for p in parts))
        if clip.get('render_fragments'):
            total=sum(round((p['source_out']-p['source_in'])/p['rate']*fps) for p in clip['render_fragments'])
            if total!=clip['duration_frames']:
                if clip.get('composition_frames')!=total:
                    raise ValueError('蒙太奇片段时长与用户镜头时长不一致，请重新交给Codex编排')
                cursor+=total-clip['duration_frames']
                clip['duration_frames']=total
        else:
            clip.pop('composition_frames',None)
    by_id={c['id']:c for c in clips}
    for voice in state.get('voices',[]):
        if voice.get('clip_id'):
            if voice['clip_id'] not in by_id:raise ValueError('对白锚定镜头已删除，需重新编排声音')
            voice['at']=by_id[voice['clip_id']]['start_frame']/fps+float(voice['offset'])
            if not math.isfinite(voice['at']) or voice['at']<0:raise ValueError('对白位置超出视频范围')
    for marker in state.get('markers',[]):
        if marker.get('clip_id') and marker['clip_id'] in by_id:
            marker['at']=by_id[marker['clip_id']]['start_frame']/fps+float(marker['offset'])
    for field in ('instruction_notes','clip_instructions'):
        if field in state and (not isinstance(state[field],dict) or any(not isinstance(v,str) or len(v)>40000 for v in state[field].values())):
            raise ValueError('返修文字格式或长度无效')
    state['total_frames'] = cursor
    state['duration'] = cursor / fps
    state.setdefault('markers', [])
    state.setdefault('effects', [])
    state['effects'] = normalize_effects(state['effects'], clips)
    state.setdefault('audio_mode', 'locked_mix')
    return state

def differences(old, new):
    before = {c['id']: c for c in old['clips']}
    after = {c['id']: c for c in new['clips']}
    changes = []
    if list(before) != list(after):
        changes.append('镜头顺序或数量改变')
    for key in set(before) & set(after):
        for field, label in [('asset_id','源素材'),('source_in','源入点'),('source_out','源出点'),('speeds','局部速度'),('render_fragments','蒙太奇源片段')]:
            if before[key].get(field) != after[key].get(field):
                changes.append(f'{after[key]["name"]}：{label}改变')
    for field, label in [('markers','音乐卡点'),('bgm','背景音乐'),('voices','独立对白与位置'),('effects','局部特效'),('audio_mode','声音跟随方式'),('requirements','创作需求'),('instruction_notes','完整返修要求'),('clip_instructions','各镜头返修要求')]:
        if old.get(field) != new.get(field):
            changes.append(label+'改变')
    delta = new['duration']-old['duration']
    if abs(delta) > 0.001:
        changes.append(f'总时长 {delta:+.3f} 秒；后续镜头顺延，锁定音乐的卡点关系可能改变')
    return changes or ['保存当前状态']
