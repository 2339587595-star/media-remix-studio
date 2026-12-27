"""合并莲花楼优选镜头：待并入/*.jsonl -> 优选镜头库.jsonl。不删文件，处理过的移到 已并入/。
用法：python merge_shots.py [--dry-run]
同一镜头＝同集且起止秒各差≤0.5；状态 A>B>C；from 累加；其余字段取非空新值。"""
import json, sys, shutil, time
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
D = Path('E:/Knowledge/个人知识库/03-资料/影视素材/莲花楼/镜头/优选镜头')
RANK = {'A': 3, 'B': 2, 'C': 1, None: 0}
dry = '--dry-run' in sys.argv
def load(p):
    rows = []
    for i, line in enumerate(p.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = line.strip()
        if not line: continue
        try: rows.append(json.loads(line))
        except Exception as e: print(f'跳过 {p.name}:{i} 不是合法JSON：{e}')
    return rows
def ok(r):
    return all(k in r for k in ('ep', 'start', 'end', 'who', 'desc', 'from'))
master = load(D / '优选镜头库.jsonl') if (D / '优选镜头库.jsonl').exists() else []
pending = sorted((D / '待并入').glob('*.jsonl'))
added = merged = bad = 0
def find(r):
    for m in master:
        if m['ep'] == r['ep'] and abs(m['start'] - r['start']) <= 0.5 and abs(m['end'] - r['end']) <= 0.5: return m
for p in pending:
    for r in load(p):
        if not ok(r): bad += 1; print(f'缺必填字段，跳过：{p.name} {str(r)[:80]}'); continue
        m = find(r)
        if m is None:
            r['from'] = [r['from']] if isinstance(r['from'], str) else r['from']
            master.append(r); added += 1
        else:
            for k, v in r.items():
                if k == 'from':
                    m['from'] = sorted(set((m['from'] if isinstance(m['from'], list) else [m['from']]) + ([v] if isinstance(v, str) else v)))
                elif k == 'status':
                    if RANK.get(v, 0) > RANK.get(m.get('status'), 0): m['status'] = v
                elif k == 'tags':
                    m['tags'] = sorted(set(m.get('tags', []) + v))
                elif v not in (None, '', []) and k not in ('ep', 'start', 'end'):
                    m[k] = v
            merged += 1
master.sort(key=lambda m: (m['ep'], m['start']))
print(f'待并入文件 {len(pending)} 个；新增 {added}，合并 {merged}，缺字段 {bad}；总表共 {len(master)} 个镜头' + ('（dry-run，不写文件）' if dry else ''))
if not dry:
    out = D / '优选镜头库.jsonl'
    tmp = D / '优选镜头库.jsonl.tmp'
    tmp.write_text('\n'.join(json.dumps(m, ensure_ascii=False) for m in master) + ('\n' if master else ''), encoding='utf-8')
    tmp.replace(out)
    for p in pending:
        shutil.move(str(p), str(D / '已并入' / f'{time.strftime("%Y%m%d_%H%M%S")}_{p.name}'))
