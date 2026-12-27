"""Learned effects: provenance, strict public parameters and native attachments."""
import copy
import json
import math
from config import ROOT, allowed_file
import storage as db

FADE = {'id': 'fade', 'name': '短淡入 / 淡出', 'use': '按需收尾与过渡。', 'limit': '改变画面透明度；不改变声音。',
        'status': '工作台已有实现', 'properties': [
            {'key': 'fade_in', 'label': '淡入 / 秒', 'type': 'number', 'defaultValue': .18, 'min': 0, 'max': 3, 'step': .01},
            {'key': 'fade_out', 'label': '淡出 / 秒', 'type': 'number', 'defaultValue': .18, 'min': 0, 'max': 3, 'step': .01}]}
MANIFEST = json.loads((ROOT / 'fixtures/effect_study.json').read_text(encoding='utf-8'))
PROCESSORS = {e['id']: e for e in [FADE] + MANIFEST['processors']}
SYSTEM_PROPERTIES = [
    {'key': 'clipProgressStart', 'label': '分段起始进度', 'type': 'number', 'defaultValue': 0, 'min': 0, 'max': 1, 'step': .000001},
    {'key': 'clipProgressSpan', 'label': '分段进度长度', 'type': 'number', 'defaultValue': 1, 'min': 0, 'max': 1, 'step': .000001},
    {'key': 'clipTimeOffset', 'label': '片段局部时间偏移', 'type': 'number', 'defaultValue': 0, 'min': 0, 'max': 86400, 'step': .000001},
]

def properties(effect_id, values=None):
    if effect_id not in PROCESSORS:
        raise ValueError('此效果尚未接入；教程不能直接当作可用特效')
    schema = PROCESSORS[effect_id]['properties']
    values = values or {}
    if not isinstance(values, dict) or set(values) - {p['key'] for p in schema}:
        raise ValueError('特效参数无效')
    result = {}
    for p in schema:
        value = values.get(p['key'], p['defaultValue'])
        if p['type'] == 'boolean':
            if type(value) is not bool:
                raise ValueError(p['label'] + '必须为开关值')
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < p['min'] or value > p['max']:
                raise ValueError(p['label'] + '超出允许范围')
        result[p['key']] = value
    return result

def normalize_effects(entries, clips):
    ids = {c['id'] for c in clips}; used = set(); result = []
    for entry in entries:
        if entry.get('clip_id') not in ids:
            continue  # Deleted clips do not retain orphan attachments.
        if entry['clip_id'] in used:
            raise ValueError('每个镜头目前支持一个效果，先移除或替换')
        used.add(entry['clip_id'])
        if not entry.get('effect_id'):
            p = properties('fade', {k: entry[k] for k in ('fade_in', 'fade_out') if k in entry})
            result.append({'clip_id': entry['clip_id'], **p})  # Preserve legacy snapshots.
        else:
            result.append({'clip_id': entry['clip_id'], 'effect_id': entry['effect_id'],
                           'properties': properties(entry['effect_id'], entry.get('properties'))})
    return result

def register_library():
    for row in MANIFEST['tutorials']:
        db.register('effect-tutorial', row['effect'], {'path': row['path'], 'still': row['still'], 'source': row['source']}, 'study_tutorial_' + row['id'])
    db.register('effect-sample', '特效学习 · 两种基础样片', {'path': MANIFEST['sample']}, 'study_sample')
    for index, guide in enumerate(MANIFEST['guides']):
        db.register('effect-guide', guide['name'], {'path': guide['path']}, 'study_guide_' + str(index))

def library():
    processors = []
    for effect in PROCESSORS.values():
        processors.append({k: v for k, v in effect.items() if k not in ('path', 'original_source')})
    return {'processors': processors, 'guidance': MANIFEST['guidance'], 'study_thread': MANIFEST['study_thread'],
        'sample_asset': 'study_sample', 'guides': [{**g, 'asset_id': 'study_guide_' + str(i)} for i, g in enumerate(MANIFEST['guides'])],
        'tutorials': [{**r, 'asset_id': 'study_tutorial_' + r['id'],
                       'processor_id': next((e['id'] for e in MANIFEST['processors'] if e['tutorial'] == r['id']), None)} for r in MANIFEST['tutorials']]}

def preview_state(state, clip_id, start, end, effect_id, values):
    """Trim by PLAYBACK time, retaining source speed and original effect progress."""
    state = copy.deepcopy(state)
    clip = next(c for c in state['clips'] if c['id'] == clip_id)
    fps = state['fps']; duration = clip['duration_frames'] / fps
    if not all(math.isfinite(x) for x in (start, end)) or start < 0 or end <= start or end - start > 5 or end > duration + .001:
        raise ValueError('请选择镜头播放时间内不超过 5 秒的连续范围')
    a = round(start * fps); b = min(clip['duration_frames'], round(end * fps))
    if b <= a:
        raise ValueError('范围短于一帧')
    parts = []
    for part in clip['parts']:
        local = part['timeline_frame'] - clip['start_frame']
        x = max(a, local); y = min(b, local + part['frames'])
        if y > x:
            source_in = part['source_in'] + (x - local) * part['rate'] / fps
            source_out = min(part['source_out'], source_in + (y - x) * part['rate'] / fps)
            parts.append((source_in, source_out, part['rate']))
    clip['source_in'] = parts[0][0]; clip['source_out'] = parts[-1][1]
    clip['speeds'] = [{'start': x - clip['source_in'], 'end': y - clip['source_in'], 'rate': r} for x, y, r in parts]
    state['clips'] = [clip]
    state['effects'] = [{'clip_id': clip_id, 'effect_id': effect_id, 'properties': properties(effect_id, values)}]
    state['voices'] = []
    state['audio_mode'] = 'follow_picture'
    from domain import normalize
    return normalize(state), {'offset_frames': a, 'full_frames': b if effect_id == 'fade' else clip['duration_frames'], 'original_frames': clip['duration_frames']}

def import_processor(rpc, effect_id):
    effect = PROCESSORS[effect_id]
    result = rpc.tool('push_asset', {'filePath': str(allowed_file(effect['path'])), 'type': 'pixel-effect',
                                    'name': '工作台 · ' + effect['name'], 'properties': effect['properties'] + SYSTEM_PROPERTIES})
    if result.get('failed') or not result.get('results'):
        raise RuntimeError('特效原生导入失败：' + effect['name'])
    return result['results'][0]['assetId']
