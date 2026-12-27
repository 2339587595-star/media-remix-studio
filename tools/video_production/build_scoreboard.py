#!/usr/bin/env python
"""战绩表 + 复盘骨架自动生成（只读数据源，只写两类输出；退出码恒为0）。

用法:
  python build_scoreboard.py                      # 生成 战绩表.md
  python build_scoreboard.py --review [YYYY-MM-DD] [--days 7]   # 另生成 复盘/YYYY-MM-DD.md 骨架（人只补结论）
  python build_scoreboard.py --dry                # 只打印统计摘要，不写文件
  python build_scoreboard.py --out DIR            # 输出到别的目录（试跑用）

数据源（全部只读）:
  work/_agents/codex-*/模型工作状态.json + OWNER.json   窗口状态、用户原话、版本、时间
  AI协作交接/提示词_*/清单.json 与 回执/*.json            参考原片、类型、博主、剧名、交付/否决事件
  01-项目/影视二创/我们的作品/不通过记录.md              不通过及原因
  01-项目/影视二创/我们的作品/认可示范目录.md            认可行（交叉核对通过数）
统计口径与局限见 战绩表.md 末尾“方法与局限”和 验收抽查与复盘.md。数据缺失一律写“未说明/未标注”，不推断。
"""
import os, re, sys, json, glob, shutil, datetime, collections
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

WS = 'D:/Users/Lenovo/Documents/ChatGPT/自媒体'
KB = 'E:/Knowledge/个人知识库'
AGENTS = WS + '/work/_agents'
HANDOFF = WS + '/AI协作交接'
WORKS = KB + '/01-项目/影视二创/我们的作品'
MGR = KB + '/01-项目/影视二创/总管'
CARDS = KB + '/02-我的知识/影视剪辑/特效与剪辑手法'

def rd(p):
    try: return open(p, encoding='utf-8-sig', errors='ignore').read()
    except Exception: return ''
def jl(p):
    try: return json.load(open(p, encoding='utf-8-sig', errors='ignore'))
    except Exception: return None
def norm(s): return re.sub(r'[\W_]+', '', (s or '').replace('xWT111', '').replace('低清代用片', '').replace('低清代用', ''))
def stem(p): return os.path.splitext(os.path.basename(p.replace('\\', '/')))[0]

# ---------------- 参考原片表（来自各批清单 + 回执） ----------------
REFS = {}      # key=(batch,序号) -> dict
for f in sorted(glob.glob(HANDOFF + '/提示词_*/清单.json')):
    batch = os.path.basename(os.path.dirname(f)).replace('提示词_', '')
    for x in (jl(f) or []):
        p = x.get('对标路径') or x.get('对标原片') or ''
        if not p: continue          # 逍遥10条/第二批是“按成品做法”的批次，没有对标原片，归入做法统计
        blogger = p.replace('\\', '/').split('/优秀博主二创/')[-1].split('/')[0] if '/优秀博主二创/' in p.replace('\\', '/') else (x.get('博主') or '未标注')
        typ = x.get('类型') or '未标注'
        typ = ('歌词字幕' if '歌词' in typ else '特效转场' if '特效' in typ else '转场与剪辑节奏' if ('转场' in typ or '节奏' in typ) else typ)
        REFS[(batch, x['序号'])] = dict(batch=batch, no=x['序号'], path=p, key=norm(stem(p)), blogger=blogger,
                                       type=typ, drama=x.get('剧名') or ('今天是太阳雨' if '太阳雨' in batch else '逍遥' if '逍遥' in batch else '未标注'),
                                       title=x.get('作品') or '')
REF_BY_KEY = {}
for r in REFS.values(): REF_BY_KEY.setdefault(r['key'], r)

OWNER_RE = re.compile(r'(codex-[A-Za-z0-9\-]+?)(?=[\\/\"\s\.,;]|$)')
RECEIPTS = []   # (batch,序号,事件,时间,owner_ids,原因/原话,整段文本)
for f in glob.glob(HANDOFF + '/提示词_*/回执/*.json'):
    d = jl(f)
    if not isinstance(d, dict): continue
    batch = os.path.basename(os.path.dirname(os.path.dirname(f))).replace('提示词_', '')
    txt = json.dumps(d, ensure_ascii=False)
    RECEIPTS.append(dict(batch=batch, no=d.get('序号'), ev=str(d.get('事件', '')), t=d.get('时间') or d.get('更新时间') or '',
                         owners=set(m for m in re.findall(r'(codex-[A-Za-z0-9\-]+)', txt)), why=str(d.get('原因') or d.get('用户原话') or ''), txt=txt))

# ---------------- 窗口状态 ----------------
CARD_NAMES = [os.path.splitext(n)[0] for n in os.listdir(CARDS) if n.endswith('.md') and n != '特效目录.md'] if os.path.isdir(CARDS) else []
QKEYS = {'quote', 'user_quote', 'user_words', 'accepted_quote', 'latest_user_feedback', 'user_feedback', 'latest_feedback', 'rejection', 'accepted_words', 'user_feedback_text'}
def collect_quotes(o, out, key=''):
    if isinstance(o, dict):
        for k, v in o.items(): collect_quotes(v, out, k)
    elif isinstance(o, list):
        for v in o: collect_quotes(v, out, key)
    elif isinstance(o, str) and key in QKEYS and len(o.strip()) > 1: out.append(o.strip())
def vnums(s): return [int(x) for x in re.findall(r'(?<![A-Za-z0-9])v(\d{1,2})(?!\d)', s or '')]
def pdate(s):
    s = re.sub(r'(\.\d{6})\d+', lambda m: m.group(1), str(s or ''))
    for fmt in ('%Y-%m-%dT%H:%M:%S.%f%z', '%Y-%m-%dT%H:%M:%S%z', '%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            d = datetime.datetime.strptime(str(s)[:32], fmt)
            return d.replace(tzinfo=None) if d.tzinfo is None else d.astimezone().replace(tzinfo=None)
        except Exception: pass
    return None

OWNERS = []
for sf in sorted(glob.glob(AGENTS + '/codex-*/模型工作状态.json')):
    d = jl(sf)
    if not isinstance(d, dict): continue
    od = os.path.dirname(sf); oid = os.path.basename(od)
    ow = jl(od + '/OWNER.json') or {}
    txt = json.dumps(d, ensure_ascii=False)
    q = []; collect_quotes(d, q)
    # 去重保序
    seen = set(); quotes = [x for x in q if not (x in seen or seen.add(x))]
    status = str(d.get('status') or ow.get('status') or '')
    task = str(d.get('task') or d.get('title') or ow.get('task') or '')
    vers = vnums(str(d.get('version', '')) + ' ' + str(d.get('version_path', '')) + ' ' + status + ' ' + str(d.get('accepted_version', '')) + ' ' + json.dumps(d.get('feedback', ''), ensure_ascii=False))
    vcount = max(vers) if vers else None
    # 开工时间：OWNER 记录 > 目录创建时间（近似）
    st = pdate(ow.get('created_at') or ow.get('created_client_date') or d.get('started_at') or d.get('started_utc'))
    if st is None:
        try: st = datetime.datetime.fromtimestamp(os.stat(od).st_ctime)
        except Exception: st = None
    fv = d.get('final_video') or ''
    try: fm = datetime.datetime.fromtimestamp(os.path.getmtime(fv)) if fv and os.path.exists(fv) else None
    except Exception: fm = None
    # 方法卡：优先结构化字段，其次 task/status
    mtxt = ' '.join(str(x) for x in [d.get('method', ''), d.get('borrowed_mechanism', ''), d.get('borrowed', ''), (d.get('production_checks') or {}).get('prepare', {}).get('method', '') if isinstance(d.get('production_checks'), dict) else '', task, d.get('title', '')])
    cards = [c for c in CARD_NAMES if c in mtxt]
    acc = bool(d.get('user_accepted')) is True or bool(d.get('accepted_quote')) or bool(re.search(r'验收通过|用户认可|已验收|user_accepted|accepted|高清定稿', status)) and not re.search(r'否决|未通过|不通过', status)
    rej = bool(re.search(r'否决|不通过|用户否定|rejected|stopped_recycled', status + str(d.get('rejection', '')))) and not acc
    OWNERS.append(dict(id=oid, d=d, txt=txt, quotes=quotes, status=status, task=task, vcount=vcount, start=st, fmtime=fm, final=fv,
                       cards=cards, acc=acc, rej=rej, has_final=bool(fv), key_norm=norm(txt), refkey=None, drama=None, receipts=[]))
OWN = {o['id']: o for o in OWNERS}

# ---------------- 关联：窗口 ↔ 参考 ----------------
def link(o, r, how):
    if o['refkey'] is None: o['refkey'] = (r['batch'], r['no']); o['link'] = how
for rc in RECEIPTS:
    r = REFS.get((rc['batch'], rc['no']))
    for oid in rc['owners']:
        o = OWN.get(oid)
        if o is not None:
            o['receipts'].append(rc)
            if r: link(o, r, '回执')
for o in OWNERS:
    if o['refkey'] is None:
        for k, r in REFS.items():
            if len(r['key']) >= 8 and r['key'][:24] in o['key_norm']: link(o, r, '原片名'); break
    m = re.search(r'/outputs/\d{4}-\d\d-\d\d/([^/]+)/', (o['final'] or str(o['d'].get('version_path', ''))).replace('\\', '/'))
    o['drama'] = m.group(1) if m else None

# ---------------- 不通过记录 ----------------
REJ_LINES = []
for l in rd(WORKS + '/不通过记录.md').split('\n'):
    if not l.startswith('- 20'): continue
    p = [x.strip() for x in l[2:].split('｜')]
    if len(p) < 4: continue
    REJ_LINES.append(dict(date=p[0], work=p[1], typ=p[2], why='｜'.join(p[3:]), raw=l))
def reason_of(s):
    s = (s or '').strip().strip('“”"「」')
    core = re.sub(r'验收|不通过|通过|回收站|拉入|移到|移进|全部|都|这个|直接|然后|把|这些|不要了|删掉|[，。,\.！!？?\s“”"]', '', s)
    return '' if (not s or s.startswith('未说明') or len(core) < 3) else s
for rl in REJ_LINES:
    w = norm(rl['work'])
    title = re.findall(r'《([^》]+)》', rl['work'])
    hit = None
    for o in OWNERS:
        if title and title[0] in (o['task'] + str(o['d'].get('version_path', ''))): hit = o; break
    if hit is None:
        for k, r in REFS.items():
            if len(r['key']) >= 8 and r['key'][:12] in w: hit = ('ref', r); break
    rl['hit'] = hit
    if isinstance(hit, dict): hit['rej'] = True; hit['acc'] = False; hit.setdefault('rej_line', rl)
    elif hit is None and rl['date'] <= '2026-11-12': pass

# ---------------- 攻略：生成“尝试”记录 ----------------
class A(dict): pass
ATT = []
for o in OWNERS:
    rc_rej = [rc for rc in o['receipts'] if '否决' in rc['ev'] or '未通过' in rc['ev']]
    rc_acc = [rc for rc in o['receipts'] if '验收通过' in rc['ev'] or re.search(r'验收|通过', rc['ev']) and '未' not in rc['ev']]
    rej = o['rej'] or (rc_rej and not o['acc'])
    acc = o['acc'] and not rej
    if o['refkey'] is None and not (rej or acc): continue
    ref = REFS.get(o['refkey']) if o['refkey'] else None
    state = '通过' if acc else '不通过' if rej else '待验收' if o['has_final'] else '进行中/未知'
    quote = ''
    if rej:
        cand = [q for q in o['quotes'] if len(q) > 1 and not re.search(r'验收通过|^通过|高清定稿|按流程超分', q)]
        rl = o.get('rej_line'); why = reason_of(rl['why']) if rl else ''
        quote = reason_of(cand[-1] if cand else '') or reason_of(why) or reason_of(rc_rej[0]['why'] if rc_rej else '')
    t_end = None
    ts = sorted(pdate(rc['t']) for rc in o['receipts'] if '已交付' in rc['ev'] and pdate(rc['t']))
    if ts: t_end = ts[0]
    elif o['fmtime']: t_end = o['fmtime']
    mins = (t_end - o['start']).total_seconds() / 60 if (t_end and o['start'] and t_end > o['start']) else None
    ATT.append(A(owner=o['id'], ref=ref, state=state, versions=o['vcount'], minutes=mins, quote=quote, quotes=o['quotes'],
                 cards=o['cards'], drama=(ref['drama'] if ref and ref['drama'] != '未标注' else o['drama']) or '未标注', t_end=t_end,
                 title=(ref['title'] if ref and ref['title'] else o['task'])[:30], status=o['status']))
# 只存在于回执（否决后窗口状态已没有）或只存在于不通过记录的条目
have_ref = set(a['ref']['path'] for a in ATT if a['ref'])
for rc in RECEIPTS:
    if '否决' in rc['ev'] and not any(OWN.get(x) for x in rc['owners']):
        r = REFS.get((rc['batch'], rc['no']))
        if r and r['path'] not in have_ref:
            have_ref.add(r['path'])
            ATT.append(A(owner='(回执)', ref=r, state='不通过', versions=None, minutes=None, quote=reason_of(rc['why']), quotes=[], cards=[], drama=r['drama'], t_end=pdate(rc['t']), title=(r['title'] or stem(r['path']))[:30], status=rc['ev']))
for rl in REJ_LINES:
    h = rl['hit']
    if h is None or (isinstance(h, tuple) and h[1]['path'] in have_ref):
        if h is None:
            ATT.append(A(owner='(不通过记录)', ref=None, state='不通过', versions=None, minutes=None, quote=reason_of(rl['why']), quotes=[], cards=[], drama='未标注', t_end=pdate(rl['date']), title=rl['work'][:30], status='仅见于不通过记录'))
    elif isinstance(h, tuple) and h[1]['path'] not in have_ref:
        r = h[1]; have_ref.add(r['path'])
        ATT.append(A(owner='(不通过记录)', ref=r, state='不通过', versions=None, minutes=None, quote=reason_of(rl['why']), quotes=[], cards=[], drama=r['drama'], t_end=pdate(rl['date']), title=(r['title'] or rl['work'])[:30], status='仅见于不通过记录'))
UNLINKED = [a for a in ATT if a['ref'] is None]
ATT = [a for a in ATT if a['ref'] is not None]
# 同一窗口在“回执否决”与“状态”各出一条的情况：已按 owner 去重（回执否决只在无 owner 状态时补）

# ---------------- 逍遥10条/第二批：做法维度（按成品做法的批次，无对标原片） ----------------
def pct(a, b): return '%d%%' % round(100 * a / b) if b else '—'
def avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None
def fmt(x, n=1): return '—' if x is None else ('%.*f' % (n, x))
def short(q, n=34):
    q = re.sub(r'\s+', ' ', q or '').strip().strip('“”"「」')
    return q if len(q) <= n else q[:n] + '…'

def group(key):
    g = collections.defaultdict(list)
    for a in ATT:
        ks = key(a)
        if not isinstance(ks, list): ks = [ks]
        for k in ks: g[k or '未标注'].append(a)
    return g
def row(name, xs, with_reason=True):
    n = len(xs); ok = sum(a['state'] == '通过' for a in xs); bad = sum(a['state'] == '不通过' for a in xs); wait = sum(a['state'] == '待验收' for a in xs)
    reasons = [short(a['quote']) for a in xs if a['state'] == '不通过' and a['quote']]
    miss = sum(1 for a in xs if a['state'] == '不通过' and not a['quote'])
    rs = '；'.join('“%s”' % r for r in reasons[:2]) + ('；' if reasons and miss else '') + ('未说明×%d' % miss if miss else '')
    if not reasons and not miss: rs = '—'
    return dict(name=name, n=n, ok=ok, bad=bad, wait=wait, rate=(ok / (ok + bad)) if (ok + bad) else None, ver=avg([a['versions'] for a in xs if a['state'] == '通过']),
                mins=avg([a['minutes'] for a in xs if a['minutes'] and a['minutes'] < 24 * 60]), rs=rs)
def table(title, g, minn=1, label='项'):
    rows = [row(k, v) for k, v in g.items() if len(v) >= minn]
    rows.sort(key=lambda r: (-r['n'], r['name']))
    out = ['### %s' % title, '', '| %s | 做了 | 通过 | 不通过 | 待验收 | 通过率* | 通过版平均版本数 | 平均耗时(分)** | 不通过原因（用户原话短引） |' % label, '|---|--:|--:|--:|--:|--:|--:|--:|---|']
    for r in rows:
        out.append('| %s | %d | %d | %d | %d | %s | %s | %s | %s |' % (r['name'].replace('|', '/'), r['n'], r['ok'], r['bad'], r['wait'], pct(r['ok'], r['ok'] + r['bad']), fmt(r['ver']), fmt(r['mins'], 0), r['rs'].replace('|', '/')))
    return out, rows

REAS = [('BGM/音乐', r'BGM|音乐|配乐|曲|歌'), ('镜头选择/重复/身份', r'镜头|重复|顺序|身份|不是李|人物'), ('台词/字幕/歌词', r'台词|字幕|歌词|嘴型|声音'),
        ('节奏/时长/卡点', r'节奏|太快|太慢|卡点|时长|速度|卡住'), ('转场/特效没学到', r'特效|转场|模板|效果'), ('没感觉/不好看', r'没感觉|没有感觉|不好看|丑|无聊'), ('参考原片不好', r'参考原片|原片.{0,6}不')]
def cat_of(q):
    return [n for n, p in REAS if re.search(p, q or '')] or (['其他'] if q else ['未说明'])

def build_scoreboard():
    now = datetime.datetime.now()
    tot = len(ATT)
    ok = sum(a['state'] == '通过' for a in ATT); bad = sum(a['state'] == '不通过' for a in ATT); wait = sum(a['state'] == '待验收' for a in ATT); run = tot - ok - bad - wait
    noq = sum(1 for a in ATT if a['state'] == '不通过' and not a['quote'])
    L = ['---', 'title: "战绩表"', 'updated: "%s"' % now.strftime('%Y-%m-%d'), 'generated_by: "work/_工具/影视制作/build_scoreboard.py（自动生成，勿手改；改了下次会被覆盖）"', '---', '',
         '# 战绩表（自动生成，用户不用填）', '',
         '> 给总管写提示词时选参考、选做法用（《怎么写提示词》引用本页）。重新生成：`python D:/Users/Lenovo/Documents/ChatGPT/自媒体/work/_工具/影视制作/build_scoreboard.py`。口径与局限见文末，**数字看量级，不当精确值**。', '',
         '**总览（%s）**：统计 %d 次尝试｜通过 %d｜不通过 %d（其中用户没说原因 %d）｜待验收 %d｜进行中/未知 %d｜整体通过率* %s' % (now.strftime('%Y-%m-%d %H:%M'), tot, ok, bad, noq, wait, run, pct(ok, ok + bad)), '',
         '\\* 通过率＝通过÷(通过＋不通过)，待验收不计入。\\*\\* 耗时＝开工到首次交付的估算，见局限第3条。样本小于 3 次的行只供参考。', '']
    parts = []
    t, rows_type = table('按类型', group(lambda a: a['ref']['type'] if a['ref'] else '未标注'), 1, '类型'); parts += t + ['']
    t, rows_dr = table('按目标剧', group(lambda a: a['drama']), 1, '剧'); parts += t + ['']
    t, rows_bl = table('按博主（参考原片的来源）', group(lambda a: a['ref']['blogger'] if a['ref'] else '未标注'), 1, '博主'); parts += t + ['']
    t, rows_m = table('按做法（方法卡；只统计窗口状态里写明了方法卡名的）', group(lambda a: a['cards'] or ['未标注']), 1, '方法卡'); parts += t + ['']
    # 按参考原片
    t, rows_ref = table('按参考原片（只列做过≥2次的；只做 1 次的不通过原因见《不通过记录》）', {k: v for k, v in group(lambda a: (a['ref']['blogger'] + '／' + stem(a['ref']['path'])[:28]) if a['ref'] else '未关联参考').items() if len(v) >= 2}, 1, '参考原片'); parts += t + ['']
    # 推荐 / 少用
    base = ok / (ok + bad) if (ok + bad) else 0
    def pick(rows, good):
        r = [x for x in rows if x['ok'] + x['bad'] >= 3 and x['name'] not in ('未标注', '未关联参考')]
        r = [x for x in r if (x['rate'] >= base + 0.10 if good else x['rate'] <= base - 0.10)]
        r.sort(key=lambda x: (-x['rate'], -x['n']) if good else (x['rate'], -x['bad']))
        return r[:5]
    rec = ['## 推荐做法/博主（已定论≥3 次，通过率比整体 %s 高 10 个点以上）' % pct(ok, ok + bad), '']; avoid = ['## 少用的做法/博主（已定论≥3 次，通过率比整体低 10 个点以上；“少用”是倾向，不是禁用）', '']
    for lab, rows in [('博主', rows_bl), ('做法（方法卡）', rows_m), ('类型', rows_type), ('目标剧', rows_dr)]:
        g = pick(rows, True); b = pick(rows, False)
        rec.append('- **%s**：' % lab + ('；'.join('%s（%s，已定论%d次/过%d）' % (x['name'], pct(x['ok'], x['ok'] + x['bad']), x['ok'] + x['bad'], x['ok']) for x in g) or '无达标项/样本不足'))
        avoid.append('- **%s**：' % lab + ('；'.join('%s（%s，已定论%d次/过%d）' % (x['name'], pct(x['ok'], x['ok'] + x['bad']), x['ok'] + x['bad'], x['ok']) for x in b) or '无达标项/样本不足'))
    cats = collections.Counter(c for a in ATT if a['state'] == '不通过' for c in cat_of(a['quote']))
    reason = ['## 不通过原因分布（按关键词归类，一条可入多类）', '', '| 原因 | 次数 |', '|---|--:|'] + ['| %s | %d |' % kv for kv in cats.most_common()] + ['', '用户原话没说原因的占 %s（%d/%d）。**“未说明”不等于“没原因”，不要据此推断。**' % (pct(noq, bad), noq, bad), '']
    method = ['## 方法与局限（必读，防误用）', '',
              '1. **单位**＝一个制作窗口（`work/_agents/codex-*`）对应一次尝试；同一参考做过多次则多行。关联到参考原片的方式：回执里的成片路径含窗口号，或窗口状态文本含原片文件名；两者都没有的窗口（多为 10 月旧窗口、手工小样）只在“未关联”里，不进博主/参考统计。',
              '2. **通过**＝状态里 `user_accepted=true`、有 `accepted_quote`、或状态文字含“验收通过/用户认可”。**不通过**＝状态含“否决/不通过/用户否定”、回执事件为“否决”、或在 `不通过记录.md` 里匹配到。**待验收**＝已有成片但无上述两种结论。用户“只提修改意见”算返修，不算不通过。',
              '3. **耗时**＝窗口 OWNER 记录的创建时间（缺失时用文件夹创建时间）到首次“已交付”回执（缺失时用成片文件修改时间）；**是估算**，窗口重连、返修会拉长或缩短。按实际耗时统计。',
              '4. **版本数**＝从版本路径/状态/反馈里的 `vN` 取最大值，近似；只对“通过”的取平均。',
              '5. **方法卡**＝窗口 `method/borrowed_mechanism/task` 里写了的方法卡名；多数窗口没写，所以大量“未标注”。逍遥10条类“按成品做法”批次也未单独统计。',
              '6. **原因**是用户原话短引；原话取自状态里的 quote/feedback 字段与不通过记录；约四分之三不通过没有原因（用户只说“不通过”或直接删掉）。',
              '7. **只统计能关联到参考原片的作品**（%d 次）。另有 %d 个旧窗口/小样/逍遥按做法批次/不通过记录里无法匹配的行未纳入（其中通过 %d、不通过 %d），原因是缺参考原片就没法按博主和类型归类；它们的“不通过”数不在上面。' % (len(ATT), len(UNLINKED), sum(a['state'] == '通过' for a in UNLINKED), sum(a['state'] == '不通过' for a in UNLINKED)),
              '8. 用户的口味在变，**旧结论会过期**；本表只给选参考提供倾向，不是规则，不进共识。样本小的行不要据此淘汰某博主。', '',
              '数据源：`work/_agents/codex-*/模型工作状态.json`、`AI协作交接/提示词_*/清单.json` 与 `回执/`、`不通过记录.md`。']
    return L + parts + rec + [''] + avoid + [''] + reason + method, dict(tot=tot, ok=ok, bad=bad, wait=wait, run=run, noq=noq)

def mdf(a): return a['t_end'].strftime('%Y-%m-%d') if a['t_end'] else '?'
def build_review(end, days):
    start = end - datetime.timedelta(days=days)
    W = [a for a in ATT if a['t_end'] and start <= a['t_end'] <= end + datetime.timedelta(days=1)]
    ok = [a for a in W if a['state'] == '通过']; bad = [a for a in W if a['state'] == '不通过']; wait = [a for a in W if a['state'] == '待验收']
    L = ['---', 'title: "复盘 %s"' % end.strftime('%Y-%m-%d'), 'period: "%s ~ %s"' % (start.strftime('%Y-%m-%d'), end.strftime('%Y-%m-%d')), 'generated_by: "build_scoreboard.py --review（数字自动，结论由总管补）"', '---', '',
         '# 复盘 %s（统计 %s ~ %s）' % (end.strftime('%Y-%m-%d'), start.strftime('%m-%d'), end.strftime('%m-%d')), '',
         '> 数字由脚本填，总管只补“结论”“怎么办”。口径同《战绩表》。', '', '## 1. 数字', '',
         '| 项 | 数 |', '|---|--:|', '| 本期有交付/结论的作品 | %d |' % len(W), '| 通过 | %d |' % len(ok), '| 不通过 | %d |' % len(bad), '| 待验收（还在用户手里） | %d |' % len(wait), '| 通过率（通过÷(通过+不通过)） | %s |' % pct(len(ok), len(ok) + len(bad)), '']
    vc = collections.Counter(min(a['versions'], 6) if a['versions'] else 0 for a in W if a['state'] == '通过')
    L += ['**返修轮次分布（通过的作品，最终版本号）**：' + ('；'.join('v%s%s %d 个' % (k if k else '?', '+' if k == 6 else '', v) for k, v in sorted(vc.items())) or '无'), '']
    ms = [a['minutes'] for a in W if a['minutes'] is not None and a['minutes'] < 24 * 60]
    L += ['**用时分布（估算）**：有数据 %d 个；<30 分 %d 个，30–60 分 %d，1–3 小时 %d，>3 小时 %d；平均 %s 分。' % (len(ms), sum(m < 30 for m in ms), sum(30 <= m < 60 for m in ms), sum(60 <= m < 180 for m in ms), sum(m >= 180 for m in ms), fmt(avg(ms), 0))]
    cats = collections.Counter(c for a in bad for c in cat_of(a['quote']))
    L += ['', '## 2. 不通过原因 Top 3（本期）', '']
    for k, v in cats.most_common(3): L.append('- %s：%d 次' % (k, v))
    if not cats: L.append('- 本期无不通过')
    L += ['', '明细（用户原话）：'] + ['- %s｜%s｜%s' % (mdf(a), a['title'], ('“%s”' % short(a['quote'], 60)) if a['quote'] else '未说明') for a in bad[:30]]
    # 趋势：全期归类 + 本期返修意见归类
    fb = collections.Counter()
    for a in W:
        for q in a['quotes']:
            for c in cat_of(q):
                if c not in ('未说明', '其他'): fb[c] += 1
    L += ['', '## 3. BGM／镜头／台词类问题趋势（用户全部原话，含返修意见，按关键词）', '', '| 类 | 本期 | 全期 |', '|---|--:|--:|']
    allc = collections.Counter(c for a in ATT for q in a['quotes'] for c in cat_of(q) if c not in ('未说明', '其他'))
    for n, _ in REAS: L.append('| %s | %d | %d |' % (n, fb.get(n, 0), allc.get(n, 0)))
    # 磁盘
    L += ['', '## 4. 磁盘', '']
    for drv in ('D:/', 'E:/'):
        try: u = shutil.disk_usage(drv); L.append('- %s 剩余 %.1f GB / 共 %.0f GB（低于 15 GB 要停补位并报告用户）' % (drv, u.free / 1e9, u.total / 1e9))
        except Exception: L.append('- %s 读取失败' % drv)
    prev = sorted(glob.glob(MGR + '/复盘/*.md'))
    L += ['- 与上期相比：上期复盘 %s（请总管对照其第 4 节，写“增/减多少 GB”）' % (os.path.basename(prev[-1]) if prev else '无')]
    L += ['', '## 5. Codex 重连次数（可选，脚本不统计）', '', '- 总管手填：', '']
    # 升级建议
    L += ['## 6. 建议升级（脚本按规则列出，**总管不得自改共识/必查坑点**，只写进简报“建议升级”栏）', '']
    allbad = collections.Counter(c for a in ATT if a['state'] == '不通过' for c in cat_of(a['quote']) if c not in ('未说明', '其他'))
    up = []
    for k, v in allbad.most_common():
        if v >= 3: up.append('- **建议进必查坑点**：不通过原因“%s”累计 %d 次（≥3）。先核对必查坑点是否已有该条；已有则说明为何仍发生。' % (k, v))
    qc = collections.defaultdict(dict)
    for a in ATT:
        for q in a['quotes']:
            if re.search(r'验收通过|^通过|高清定稿', q): continue
            for c in cat_of(q):
                if c not in ('未说明', '其他', '没感觉/不好看'): qc[c].setdefault(a['owner'], q)
    for k, d in sorted(qc.items(), key=lambda kv: -len(kv[1]))[:3]:
        if len(d) >= 2 and allbad.get(k, 0) < 3:
            up.append('- **候选：是否进共识**：“%s”类原话出现在 %d 个不同窗口（关键词归类，**是否同一条要求、是否用户说过“共同要求”须人工核对**）。例：%s' % (k, len(d), '；'.join('“%s”' % short(q, 40) for q in list(d.values())[:2])))
    L += (up or ['- 本期脚本未触发升级条件']) + ['']
    L += ['## 7. 结论与动作（总管填，每项一句）', '', '- 最大问题：', '- 本周要改的提示词/做法：', '- 抽查发现（见《验收抽查与复盘》清单）：', '- 需用户拍板：', '']
    return L

def main():
    a = sys.argv[1:]
    out_dir = MGR
    if '--out' in a: out_dir = a[a.index('--out') + 1]
    lines, s = build_scoreboard()
    print('尝试 %(tot)d｜通过 %(ok)d｜不通过 %(bad)d（未说明原因 %(noq)d）｜待验收 %(wait)d｜进行中/未知 %(run)d' % s)
    print('窗口总数 %d，关联到参考原片 %d' % (len(OWNERS), sum(1 for o in OWNERS if o['refkey'])))
    if '--dry' in a: return
    os.makedirs(out_dir, exist_ok=True)
    open(out_dir + '/战绩表.md', 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n'); print('写入', out_dir + '/战绩表.md')
    if '--review' in a:
        i = a.index('--review'); end = datetime.datetime.now()
        if i + 1 < len(a) and re.match(r'\d{4}-\d\d-\d\d$', a[i + 1]): end = datetime.datetime.strptime(a[i + 1], '%Y-%m-%d')
        days = int(a[a.index('--days') + 1]) if '--days' in a else 7
        os.makedirs(out_dir + '/复盘', exist_ok=True)
        p = out_dir + '/复盘/%s.md' % end.strftime('%Y-%m-%d')
        if os.path.exists(p) and '--force' not in a: print('复盘已存在，未覆盖（加 --force 才覆盖）:', p)
        else: open(p, 'w', encoding='utf-8', newline='\n').write('\n'.join(build_review(end, days)) + '\n'); print('写入', p)
if __name__ == '__main__':
    try: main()
    except Exception as e:
        import traceback; traceback.print_exc(); print('build_scoreboard 出错（不影响其他流程）:', e)
    sys.exit(0)
