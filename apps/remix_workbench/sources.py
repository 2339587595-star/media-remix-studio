"""Resolve an editable clip onto its registered, full original episode.

Conversion is returned as a draft; saved versions and original movies stay intact.
"""
import copy
from functools import lru_cache
from pathlib import Path

import storage as db
from config import allowed_file
from media import probe


@lru_cache(maxsize=64)
def source_duration(path, modified):
    return probe(path)['duration']


def baseline_clip(clip, current, original):
    """Locate the fixed imported clip, independent of the active saved version."""
    project_id = original['payload'].get('project_id') or current['payload'].get('project_id')
    if not project_id:
        return None
    try:
        baseline = db.version(project_id + '_baseline')['snapshot']
    except ValueError:
        return None
    return next((c for c in baseline['clips'] if c['id'] == clip['id']), None) or next(
        (c for c in baseline['clips'] if c.get('original_asset') == original['id']), None)


def map_clip(clip, anchor, original):
    result = copy.deepcopy(clip)
    a, b = float(original['payload']['source_in']), float(original['payload']['source_out'])
    scale = (b-a) / (anchor['source_out']-anchor['source_in'])
    result.update(
        asset_id=original['id'],
        source_in=a+(clip['source_in']-anchor['source_in'])*scale,
        source_out=a+(clip['source_out']-anchor['source_in'])*scale,
        speeds=[{'start':s['start']*scale, 'end':s['end']*scale, 'rate':s['rate']*scale} for s in clip['speeds']],
        source_mapping={'movie_asset':anchor['asset_id'], 'movie_range':[anchor['source_in'],anchor['source_out']],
                        'original_range':[a,b], 'scale':scale},
    )
    return result


def original_source(clip):
    result = copy.deepcopy(clip)
    current = db.asset(clip['asset_id'])
    original_id = clip.get('original_asset')
    original = db.asset(original_id) if original_id else current
    is_original = bool(original['payload'].get('original'))
    path = allowed_file(original['payload']['path'])
    duration = source_duration(str(path), path.stat().st_mtime_ns)
    anchor = baseline_clip(clip, current, original)
    if original_id and current['id'] != original_id:
        project_id = current['payload'].get('project_id')
        if not current['payload'].get('baseline') or not project_id:
            raise ValueError('该片段缺少完整的原剧时间映射，暂不能自动换源')
        if anchor is None:
            raise ValueError('找不到该镜头在原版中的源时间映射')
        result = map_clip(clip, anchor, original)
    result['source_duration'] = duration
    if is_original:
        result['source_mode'] = 'original'
        result['episode'] = original['payload'].get('episode') or clip.get('episode')
    if is_original and anchor and anchor['asset_id'] != original['id']:
        initial = map_clip(anchor, anchor, original)
    elif anchor:
        initial = copy.deepcopy(anchor)
    else:
        # Registered source candidates carry their initial selection independently
        # of the edited clip. Remember it in the draft for newly imported sources.
        initial = copy.deepcopy(result)
        a = float(original['payload'].get('source_in', clip.get('initial_source_range',[clip['source_in'],clip['source_out']])[0]))
        b = float(original['payload'].get('source_out', clip.get('initial_source_range',[clip['source_in'],clip['source_out']])[1]))
        initial.update(source_in=a, source_out=b, speeds=[{'start':0,'end':b-a,'rate':1}])
        result.setdefault('initial_source_range', [a,b])
    initial['id'] = clip['id']
    initial['source_duration'] = duration
    if is_original:
        initial['source_mode'] = 'original'
        initial['episode'] = result['episode']
    return {'clip':result, 'asset':original, 'is_original':is_original,
            'original_clip':initial,
            'original_range':[initial['source_in'],initial['source_out']],
            'anchor_seconds':initial['source_in'],
            'duration':duration}
