"""保留作品各版本的文本记录。视频、音频和抽帧不进入留档。"""
import hashlib
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

WS = Path(__file__).resolve().parents[3]
ARCHIVE = Path('AI协作交接/飞轮/文本留档')
PRODUCTION_ROOTS = (Path('work/_agents'), Path('outputs'), Path('AI协作交接/待总管审'))
RECORD_NAMES = {
    'OWNER.json', '模型工作状态.json', '_归属.json', '规格卡.md', '小样筛选.md',
    '选镜编排板.md', '节奏对照表.md', '自查记录.md', '迭代记录.md', '交付检查.md',
}


def save_record(path, content):
    """用内容指纹保留旧记录，并让重复执行得到同一结果。"""
    signature = hashlib.sha256(content).hexdigest()
    path = path.with_name(f'{path.stem}.{signature[:16]}{path.suffix}')
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f'留档文件内容不一致：{path}')
        return path
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix='.tmp', delete=False) as f:
        pending = Path(f.name)
        try:
            f.write(content)
            f.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
    return path


def preserve_before_recycle(target, workspace=WS):
    if not target.is_relative_to(workspace):
        return []
    relative = target.relative_to(workspace)
    if not any(relative.is_relative_to(root) for root in PRODUCTION_ROOTS):
        return []
    selected = []
    if target.is_dir():
        for top, dirs, names in os.walk(target):
            top = Path(top)
            dirs[:] = [n for n in dirs if n not in {'.git', 'node_modules', '.venv', 'venv', '__pycache__'}
                       and not (top / n).is_symlink() and not (top / n).is_junction()]
            selected.extend(top / name for name in RECORD_NAMES.intersection(names))
    elif target.name in RECORD_NAMES:
        selected.append(target)
    return [save_record(workspace / ARCHIVE / '回收前' / p.relative_to(workspace), p.read_bytes())
            for p in selected if not p.is_symlink()]


def record_delivery(state_path, state, when, workspace=WS):
    """实际交片后，按这次成片版本留存可统计的记录。"""
    g = state['production_checks']
    d = g['deliver']
    pre = g['prepare']
    video = Path(d['file']).resolve(strict=True)
    if not video.is_relative_to(workspace):
        raise ValueError('成片必须位于工作区')
    key = state.get('version_path') or state['version']
    package = Path(d.get('package') or state['delivery_package'])
    stages = g['sop_stages'][key]
    opening = next(record for record in stages if record['stage'] == 0)
    start = opening.get('started_at')
    record = {
        'owner': state.get('owner_id') or state_path.parent.name, 'version': key, 'started_at': start,
        'stage_0_at': opening['time'],
        'minutes_to_delivery': round((datetime.fromisoformat(when) - datetime.fromisoformat(start)).total_seconds() / 60, 1) if start else None,
        'delivered_at': when, 'final_video': str(video), 'sha256': d['sha256'],
        'light': bool(state.get('light') or pre.get('light') or d.get('light')),
        'repair': g.get('repair'), 'references': pre.get('required_reference_ids', []), 'stages': stages,
        'has_board': any(p.stat().st_size for p in package.rglob('选镜编排板.md')),
        'has_rhythm': any(p.stat().st_size for p in package.rglob('节奏对照表.md')),
    }
    destination = workspace / ARCHIVE / '交付' / video.relative_to(workspace).parent
    existing = destination.glob('交付记录.*.json')
    for path in existing:
        prior = json.loads(path.read_text(encoding='utf-8'))
        if prior.get('sha256') == record['sha256'] and prior.get('final_video') == record['final_video']:
            return path
    return save_record(destination / '交付记录.json', (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
