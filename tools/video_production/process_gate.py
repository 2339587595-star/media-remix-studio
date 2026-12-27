"""开工、阶段回执与交付检查。prepare 和 deliver 只读，stage 写状态文件。
用法：
  python process_gate.py core                         打印 4 份必读文档当前 sha256（可直接抄进状态文件 reads）
  python process_gate.py prepare <模型工作状态.json>   开剪前
  python process_gate.py stage <模型工作状态.json> <0-5> <实际结果> <证据路径...>
  python process_gate.py deliver <模型工作状态.json>   交付前
  python process_gate.py delivered <模型工作状态.json> 三视频实际发出之后
原则：只检查事实性证据，不逼写形式文字，不要求 AI 做不到的事（AI 听不见，不要求 listening 为 true）。
状态文件字段（production_checks 下）：
  prepare: reads[{path, sha256}]（4 份必读：00、共识、禁用清单、必查坑点）、required_reference_ids[...]、
           story{opening, progression, ending}、source_ledger（源镜账本 json 路径，可选）、intentional_repeats[{segments:[id,id], reason}]（可选）
  deliver: file（最终成片绝对路径）、sha256、package（交付包目录；也可写在顶层 delivery_package）、
           light（仅单项返修，需要 repair{item, baseline}；也可写在顶层 light）、ai_viewed_frames{count, evidence}（AI 抽帧看过的数量与证据路径）、
           viewing、listening（pending_user 或 user_confirmed）、open_issues[...]
  顶层：final_video（与 deliver.file 必须是同一文件）。
  炫技新片：prepare.technical_showcase=true、version_started_at（实际开工时间），
           deliver.active_work_minutes（首交累计实做分钟，扣除等待和暂停）。
深度检查（逐段对照、候选、自查记录内容）由 check_delivery.py 负责，本脚本在 deliver 时调用它。
"""
import hashlib, json, os, re, subprocess, sys, tempfile
from datetime import datetime
from pathlib import Path
from check_delivery import REPAIR_ITEMS, key_slot_names, table_rows
from version_records import record_delivery

REPO = Path(__file__).resolve().parents[2]
WS = Path(os.environ.get('MEDIA_REMIX_WORKSPACE', str(REPO)))
DOCS_ROOT = Path(os.environ.get('MEDIA_REMIX_DOCS', str(REPO / 'docs')))
KB_ROOT = Path(os.environ.get('MEDIA_REMIX_KB', str(DOCS_ROOT / 'methods')))
CORE = [
    DOCS_ROOT / '00_从这里开始.md',
    KB_ROOT / '剪辑偏好与实际反馈.md',
    DOCS_ROOT / '禁用清单.md',
    KB_ROOT / '必查坑点.md',
]
CHECK = Path(__file__).resolve().parent / 'check_delivery.py'
BOILER = ('已学习', '已阅读', '已检查', '参考了', '检查通过', '没有问题', '全部通过')
STAGES = ('00_接单', '01_拆参考', '02_小样', '03_成片', '04_自查交付', '05_验收收尾')
STAGE_DOCS = DOCS_ROOT / 'SOP分阶段'


def digest(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()


def meaningful(v):
    return isinstance(v, str) and len(v.strip()) >= 6 and v.strip() not in BOILER


def is_file(v):
    return isinstance(v, str) and Path(v).is_absolute() and Path(v).is_file()


def version_key(state):
    version = state.get('version_path') or state.get('version')
    if not isinstance(version, str) or not version.strip():
        raise ValueError('缺 version_path 或 version，先登记本次版本')
    return version.strip()


def stage_records(state):
    return state.get('production_checks', {}).get('sop_stages', {}).get(version_key(state), [])


def is_light(state):
    g = state.get('production_checks', {})
    return bool(state.get('light') or g.get('prepare', {}).get('light') or g.get('deliver', {}).get('light'))


def _video_duration_sec(state):
    """Best-effort read of final video duration in seconds (for short-clip <=15s threshold)."""
    d = state.get('production_checks', {}).get('deliver', {})
    for k in ('duration_sec', 'duration', 'video_duration'):
        v = d.get(k)
        if isinstance(v, (int, float)) and v > 0:
            return float(v)
    fpath = state.get('final_video') or d.get('file')
    if fpath and Path(str(fpath)).is_file():
        try:
            import cv2
            cap = cv2.VideoCapture(str(fpath))
            fps = cap.get(cv2.CAP_PROP_FPS) or 0
            nfr = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            cap.release()
            if fps > 0 and nfr > 0:
                return float(nfr / fps)
        except Exception:
            pass
    return None


def showcase_duration_errors(state, records, checked_at=None):
    checks = state.get('production_checks', {})
    if checks.get('prepare', {}).get('technical_showcase') is not True or is_light(state):
        return []
    start_text = records[0].get('started_at') if records else None
    try:
        started = datetime.fromisoformat(start_text) if start_text else None
        if checked_at is None:
            checked_at = datetime.fromisoformat(records[4]['time'])
    except (IndexError, KeyError, TypeError, ValueError):
        return ['炫技新片须保留有效的开工和复核时间']
    if started is None or started.tzinfo is None:
        return ['炫技新片须在阶段 0 回执记录实际开工时间（version_started_at，含时区）']
    if checked_at.tzinfo is None:
        return ['炫技新片复核时间缺时区']
    elapsed = (checked_at - started).total_seconds() / 60
    active = checks.get('deliver', {}).get('active_work_minutes')
    dur_sec = _video_duration_sec(state)
    min_minutes = 30 if (dur_sec is not None and dur_sec <= 15.0) else 45
    if type(active) not in (int, float) or not active >= min_minutes:
        return [f'炫技新片首次交付至少实做 {min_minutes} 分钟（deliver.active_work_minutes，扣除等待和暂停；≤15秒短片为30分钟，>15秒维持45分钟）']
    if active > elapsed:
        return ['炫技新片记录的实做分钟数超过了实际开工至复核的时长']
    return []


def candidate_comparisons(evidence):
    """读取阶段 2 记录。每个关键位须绑定一张可读的候选拼图。"""
    paths = {Path(p).resolve() for p in evidence}
    notes = [p for p in paths if p.name == '小样筛选.md']
    if len(notes) != 1:
        raise ValueError('阶段 2 证据需包含一份小样筛选.md')
    body = notes[0].read_text(encoding='utf-8-sig')
    section = re.search(r'^## 关键位候选比选[^\S\n]*\n(.*?)(?=^##\s|\Z)', body, re.M | re.S)
    rows = table_rows(section[1]) if section else []
    if not rows:
        raise ValueError('小样筛选.md 缺「关键位候选比选」表')
    slots, images = set(), set()
    for row in rows:
        if len(row) != 5:
            raise ValueError('比选表须写关键位、3–4 个候选、选用、理由、帧图')
        slot, choices, chosen, reason, picture = row
        distinct = {c.strip() for c in choices.split('、') if c.strip()}
        if not slot or slot in slots or len(distinct) not in (3, 4) or chosen not in distinct or not meaningful(reason):
            raise ValueError(f'关键位 {slot} 须列 3–4 个不同候选、选中一项并写取舍理由')
        image = Path(picture.strip('`'))
        if not image.is_absolute() or image.resolve() not in paths or not image.is_file():
            raise ValueError(f'关键位 {slot} 的拼图须存在，并列入阶段 2 证据')
        with image.open('rb') as f:
            signature = f.read(12)
        if not (signature.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff'))
                or (signature.startswith(b'RIFF') and signature[8:12] == b'WEBP')):
            raise ValueError(f'关键位 {slot} 需要导出的 PNG、JPEG 或 WebP 拼图')
        if image.resolve() in images:
            raise ValueError(f'关键位 {slot} 使用了其他镜头位的同一张拼图')
        slots.add(slot)
        images.add(image.resolve())
    return slots


def stage_errors(records, through, verify_evidence=True):
    errors = []
    for index in range(through + 1):
        if index >= len(records) or records[index].get('stage') != index:
            errors.append(f'SOP 阶段 {index} 缺回执：{STAGES[index]}')
            continue
        record = records[index]
        evidence = record.get('evidence', [])
        if not meaningful(record.get('result')) or not evidence or (verify_evidence and not all(is_file(path) for path in evidence)):
            errors.append(f'SOP 阶段 {index} 缺实际结果或可读取的证据文件')
    return errors


def record_stage(path, state, index, result, evidence):
    if not 0 <= index < len(STAGES):
        raise ValueError('阶段只能是 0 到 5')
    g = state.setdefault('production_checks', {})
    records = g.setdefault('sop_stages', {}).setdefault(version_key(state), [])
    errors = stage_errors(records, index - 1, verify_evidence=index != 5)
    if errors:
        raise ValueError('。'.join(errors))
    if not meaningful(result):
        raise ValueError('写本阶段的实际结果，例如选择及依据、发现和修正的差异')
    paths = list(dict.fromkeys(str(Path(item).resolve(strict=True)) for item in evidence))
    if not paths or not all(is_file(item) for item in paths):
        raise ValueError('至少提供一个实际证据文件')
    if index == 1:
        errors, _ = check('prepare', state)
        if errors:
            raise ValueError('阶段 1 开剪检查未过：' + '。'.join(errors))
    if index == 2 and not is_light(state):
        candidate_comparisons(paths)
    next_doc = str(STAGE_DOCS / f'{STAGES[index + 1]}.md') if index + 1 < len(STAGES) else None
    now = datetime.now().astimezone()
    receipt = {'stage': index, 'time': now.isoformat(timespec='seconds'),
               'result': result, 'evidence': paths, 'next_doc': next_doc}
    if index == 0 and state.get('version_started_at'):
        start = datetime.fromisoformat(state['version_started_at'])
        if start.tzinfo is None or start > now:
            raise ValueError('version_started_at 须为带时区的实际开工时间，且早于接单回执')
        receipt['started_at'] = start.isoformat()
    if index == 4:
        errors = showcase_duration_errors(state, records, now)
        if errors:
            raise ValueError('。'.join(errors))
        deliver = g.get('deliver', {})
        if deliver.get('viewing') not in ('pending_user', 'user_confirmed'):
            raise ValueError('记录用户原速看片状态：deliver.viewing 写 pending_user 或 user_confirmed')
        if not any(Path(item).name == '自查记录.md' for item in paths):
            raise ValueError('阶段 4 需要自查记录.md 作为证据')
        if not any(Path(item).suffix.lower() in ('.mp4', '.mov')
                   and ('并排' in Path(item).stem or '对照' in Path(item).stem) for item in paths):
            raise ValueError('阶段 4 需要 1× 并排视频作为证据')
        sha256 = deliver.get('sha256')
        if not isinstance(sha256, str) or len(sha256) != 64:
            raise ValueError('先写最终导出对应的 deliver.sha256，再登记阶段 4')
        receipt['video_sha256'] = sha256
    # 重做一段时，下游回执随依赖失效，原有证据文件仍保留。
    records[index:] = [receipt]
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix=path.name + '.', suffix='.tmp', delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
            f.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return receipt


def repeats(ledger, allowed):
    """轻量重复源镜检查：同一素材文件里源时间窗重叠>0.2 秒的两段，除非在 intentional_repeats 里写了理由。"""
    segs = [s for s in ledger.get('segments', []) if isinstance(s, dict) and 'asset' in s and 'source_in' in s and 'source_out' in s]
    out = []
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            a, b = segs[i], segs[j]
            if Path(str(a['asset'])).name != Path(str(b['asset'])).name: continue
            ov = min(a['source_out'], b['source_out']) - max(a['source_in'], b['source_in'])
            if ov > 0.2:
                ids = frozenset([str(a.get('id', i)), str(b.get('id', j))])
                if ids not in allowed: out.append(' / '.join(sorted(ids)) + f'（重叠 {ov:.2f}s）')
    return out


def check(stage, state):
    errs, notes = [], []
    g = state.get('production_checks', {})
    pre = g.get('prepare', {})
    reads = {str(Path(r['path']).resolve()): r for r in pre.get('reads', []) if isinstance(r, dict) and isinstance(r.get('path'), str)}
    for doc in CORE:
        r = reads.get(str(doc.resolve()))
        if not doc.is_file(): errs.append(f'必读文件不存在: {doc}')
        elif not r or r.get('sha256') != digest(doc): errs.append(f'{doc.name}: 没有当前 sha256 记录（读完后运行 `process_gate.py core` 把指纹抄进 reads；文件改过要重读）')
    light = is_light(state)
    repair = g.get('repair', {})
    if light:
        baseline = repair.get('baseline')
        if repair.get('item') not in REPAIR_ITEMS:
            errs.append('轻量档只限单项返修：production_checks.repair.item 填本次改动项')
        if not is_file(baseline) or Path(baseline).suffix.lower() not in ('.mp4', '.mov'):
            errs.append('轻量档须在 production_checks.repair.baseline 写真实上一版成片的绝对路径')
    ids = pre.get('required_reference_ids', [])
    if not light:  # 单项返修可以沿用上一版的参考编号和开剪三问。
        if not ids or any(not isinstance(s, str) or not s.strip() for s in ids): errs.append('required_reference_ids 为空：写本次参考编号')
        for k in ('opening', 'progression', 'ending'):
            if not meaningful(pre.get('story', {}).get(k)): errs.append(f'开剪三问缺：{k}')
    led = pre.get('source_ledger')
    if led:
        if not is_file(led): errs.append(f'source_ledger 路径不存在: {led}')
        else:
            allowed = {frozenset(map(str, r.get('segments', []))) for r in pre.get('intentional_repeats', []) if isinstance(r, dict) and meaningful(r.get('reason'))}
            for x in repeats(json.loads(Path(led).read_text(encoding='utf-8-sig')), allowed): errs.append('同片源镜重叠未说明: ' + x)
    else:
        notes.append('未提供 source_ledger：跳过同片重复源镜检查（建议写账本 json：segments[{id, asset, source_in, source_out}]）')
    if stage == 'deliver':
        d = g.get('deliver', {})
        records = stage_records(state)
        phase_errors = stage_errors(records, 4)
        errs.extend(phase_errors)
        if not phase_errors:
            errs.extend(showcase_duration_errors(state, records))
        if not phase_errors and records[4].get('video_sha256') != d.get('sha256'):
            errs.append('SOP 阶段 4 的复核证据不对应当前成片版本')
        fv = state.get('final_video')
        if not is_file(d.get('file')): errs.append('deliver.file 不存在或不是绝对路径')
        else:
            if d.get('sha256') != digest(d['file']): errs.append('deliver.sha256 与当前成片不一致（换版后要重填）')
            if not is_file(fv) or Path(fv).resolve() != Path(d['file']).resolve(): errs.append('final_video 与 deliver.file 不是同一文件')
        pkg = d.get('package') or state.get('delivery_package')
        if not pkg or not Path(pkg).is_dir(): errs.append('缺交付包目录（deliver.package 或 delivery_package）')
        else:
            if not light and not phase_errors:
                try:
                    reviewed = candidate_comparisons(records[2]['evidence'])
                    board = next(Path(pkg).rglob('选镜编排板.md'), None)
                    if board:
                        missing = key_slot_names(board) - reviewed
                        if missing:
                            errs.append('阶段 2 缺这些关键位的候选拼图：' + '、'.join(sorted(missing)))
                except (OSError, ValueError) as e:
                    errs.append(str(e))
            cmd = [sys.executable, str(CHECK), str(pkg)]
            if light and repair.get('item') in REPAIR_ITEMS and is_file(repair.get('baseline')):
                cmd += ['--light', '--repair-item', repair['item'], '--baseline', repair['baseline']]
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8', errors='replace')
            if r.returncode != 0:
                errs.append('check_delivery.py 未通过：' + '；'.join(l[5:] for l in r.stdout.splitlines() if l.startswith('FAIL'))[:600])
        fr = d.get('ai_viewed_frames', {})
        ev = fr.get('evidence')
        if not isinstance(fr.get('count'), int) or fr.get('count') < 1 or not isinstance(ev, str) or not Path(ev).is_absolute() or not Path(ev).exists():
            errs.append('ai_viewed_frames 缺：写 AI 抽帧看过的数量 count 和证据路径 evidence（接触表/帧图目录）')
        if d.get('viewing') not in ('pending_user', 'user_confirmed'):
            errs.append('deliver.viewing 记录用户原速看片状态：pending_user 或 user_confirmed')
        if d.get('listening') not in ('pending_user', 'user_confirmed'):
            errs.append('listening 必须写 pending_user（待用户听）或 user_confirmed（用户确认）；AI 不得写已听')
        if not isinstance(d.get('open_issues'), list): errs.append('open_issues 必须是列表（没有写 []）')
        elif d['open_issues']: notes.append(f"仍有 {len(d['open_issues'])} 条未解决问题：交付时如实告知")
    return errs, notes


def main():
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    a = sys.argv[1:]
    if a and a[0] == 'core':
        print(json.dumps([{'path': str(p), 'sha256': digest(p)} for p in CORE if p.is_file()], ensure_ascii=False, indent=1)); return 0
    if len(a) >= 5 and a[0] == 'stage':
        try:
            path = Path(a[1]).resolve(strict=True)
            st = json.loads(path.read_text(encoding='utf-8-sig'))
            receipt = record_stage(path, st, int(a[2]), a[3], a[4:])
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f'SOP 阶段回执未写入：{e}')
            return 1
        print(json.dumps(receipt, ensure_ascii=False, indent=2))
        return 0
    if len(a) == 2 and a[0] == 'delivered':
        try:
            path = Path(a[1]).resolve(strict=True)
            st = json.loads(path.read_text(encoding='utf-8-sig'))
            records = stage_records(st)
            errs = stage_errors(records, 4)
            if errs:
                raise ValueError('。'.join(errs))
            if records[4].get('video_sha256') != st['production_checks']['deliver']['sha256']:
                raise ValueError('阶段 4 回执与实际交付版本不符')
            when = datetime.now().astimezone().isoformat(timespec='seconds')
            print(f'实际交付记录：{record_delivery(path, st, when)}')
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f'没有写入实际交付记录：{e}')
            return 1
        return 0
    if len(a) != 2 or a[0] not in ('prepare', 'deliver'):
        print(__doc__); return 2
    try:
        st = json.loads(Path(a[1]).read_text(encoding='utf-8-sig'))
        errs, notes = check(a[0], st)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        errs, notes = [f'状态文件无法读取或格式不对: {e}'], []
    print(json.dumps({'stage': a[0], 'status': 'needs_work' if errs else 'pass', 'errors': errs, 'notes': notes,
                      'scope': '只核事实性证据（文件指纹、路径、账本、门检结果）；不证明理解、实际听看或审美'}, ensure_ascii=False, indent=2))
    return 1 if errs else 0


if __name__ == '__main__':
    sys.exit(main())
