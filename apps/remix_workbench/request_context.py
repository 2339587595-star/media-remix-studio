"""Scope model input without deleting sources or narrowing the search space."""
import copy
import json
import re
from pathlib import Path


def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from strings(item)


def source_documents(assets):
    """Preserve local provenance for imports whose effects are baked into pixels."""
    documents = []
    seen = set()
    for asset in assets:
        path = asset.get('payload', {}).get('path')
        if not isinstance(path, str):
            continue
        for name in ('全图层来源账本.json', '叙事时间线.json', '音频安排.json'):
            document = Path(path).parent / name
            key = str(document).replace('\\', '/').casefold()
            if key in seen or not document.is_file():
                continue
            seen.add(key)
            try:
                data = json.loads(document.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError) as error:
                documents.append({'path': str(document), 'read_error': str(error)})
            else:
                documents.append({'path': str(document), 'data': data})
    return documents


def scoped_catalog(catalog, state, prompt, project_id, index_path, extra=None):
    """Write a lossless per-task fallback; return related, deduplicated input.

    No hard character/token limit: all current clips and linked assets survive.
    Asset IDs are identities; different IDs sharing a file are never merged.
    """
    original = copy.deepcopy(catalog)
    index_path = Path(index_path).resolve()
    index_path.write_text(packed(original), encoding='utf8')
    result = copy.deepcopy(catalog)
    assets = {a['id']: a for a in catalog.get('assets', [])}
    # Exact references can occur inside nested montage, voice and effect data.
    selected = set(strings(state)) & assets.keys()
    selected.update(set(strings(extra or {})) & assets.keys())
    selected.update(set(strings(catalog.get('clips', []))) & assets.keys())
    selected.update(set(strings(catalog.get('subtitle_context', []))) & assets.keys())
    for aid, asset in assets.items():
        payload = asset.get('payload', {})
        if project_id and payload.get('project_id') == project_id:
            selected.add(aid)
        # Only explicit IDs/names/titles, not generic two-character word matches.
        names = (asset.get('name'), payload.get('song_title'))
        if re.search(r'(?<![\w])' + re.escape(aid) + r'(?![\w])', prompt):
            selected.add(aid)
        if any(isinstance(n, str) and n != aid and len(n.strip()) >= 3 and n in prompt for n in names):
            selected.add(aid)

    documents = source_documents([assets[aid] for aid in sorted(selected)])
    if documents:
        result['source_documents'] = documents
        result['source_documents_note'] = ('这些文件说明导入成片的原剧时间窗、图层与音频来源，'
            '不是当前保存版本的替代品；镜头顺序、用户改动和本次要求以当前快照为准。'
            '按当前镜头在导入成片中的source_in/source_out关联账本时间，不按S编号猜原剧位置。'
            '资料里的已核实/待核状态原样保留，仍须核对本轮改变的声画。')
        values = set(strings(documents))
        selected.update(values & assets.keys())
        paths = {v.replace('\\', '/').casefold() for v in values}
        for aid, asset in assets.items():
            path = asset.get('payload', {}).get('path')
            if isinstance(path, str) and path.replace('\\', '/').casefold() in paths:
                selected.add(aid)

    # Keep source/processed dependencies, plus full episodes for selected windows.
    while True:
        before = selected.copy()
        episodes = {str(assets[aid].get('payload', {}).get('episode')) for aid in selected}
        episodes.discard('None')
        for aid in tuple(selected):
            selected.update(set(strings(assets[aid].get('payload', {}))) & assets.keys())
        for aid, asset in assets.items():
            p = asset.get('payload', {})
            if isinstance(p.get('source_asset'), str) and p['source_asset'] in selected:
                selected.add(aid)
            if p.get('original') and str(p.get('episode')) in episodes and 'source_in' not in p and 'source_out' not in p:
                selected.add(aid)
        if selected == before:
            break
    result['assets'] = [asset for aid, asset in assets.items() if aid in selected]

    # Store exact subtitle records once. Differing speaker/status/source survives.
    subtitles = []
    subtitle_ids = {}

    def intern(row):
        key = json.dumps(row, ensure_ascii=False, sort_keys=True)
        if key not in subtitle_ids:
            subtitle_ids[key] = 'sub_' + str(len(subtitles) + 1)
            subtitles.append({'id': subtitle_ids[key], **row})
        return subtitle_ids[key]

    for clip in result.get('clips', []):
        clip['subtitle_ids'] = list(dict.fromkeys(intern(row) for row in clip.pop('subtitles', [])))
    for row in result.pop('subtitle_context', []):
        intern(row)
    result['subtitle_records'] = subtitles
    result['on_demand_sources'] = {
        'path': str(index_path),
        'asset_count': len(assets),
        'included_asset_count': len(result['assets']),
        'instruction': '此处只是首批相关资料，不是素材白名单。完整索引保留全部assets及字幕记录。'
            '需要新增镜头、换歌、找独立人声、核对烧录成片来源或现有资料不足时，'
            '用Python按id/name/payload中的episode、project_id、song_title、source_asset、path筛选索引，'
            '只输出命中的记录；不要整份打印。也可用下方database查询全剧source_dialogue_fts与assets。'
            '不能因首批未包含某素材就认定不存在。来源不明时须读取来源账本或查原片，不能猜时间。',
    }
    return result


def once_contract(prompt, contract):
    """Collapse only an exact duplicated system contract, never user notes."""
    return prompt if contract in prompt else prompt + contract
