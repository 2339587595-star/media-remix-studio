#!/usr/bin/env python
"""知识库“防乱跑”检查（第一阶段：只警告，不拦截、不动文件，退出码恒为0）。
规则出处：E:/Knowledge/个人知识库/02-我的知识/影视剪辑/知识库入库规则.md（本脚本只是它的可执行参考，冲突以规则页为准）。

用法:
  python kb_place_check.py                 # 全库影视相关区域体检，每类只显示前 12 条
  python kb_place_check.py --new 3         # 只看最近 3 天改过/新建的文件（窗口收尾时自查用）
  python kb_place_check.py --all           # 每类全部列出
  python kb_place_check.py --md 报告.md    # 完整结果写成 Markdown 文件
检查项: 1 顶层目录 2 frontmatter 3 位置/命名 4 孤立文件(没人链接) 5 重复(同名/同标题/内容高度相似) 6 超大页 7 知识库里的大媒体文件
"""
import os, re, sys, time, hashlib, collections
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
KB = 'E:/Knowledge/个人知识库'
WS = 'D:/Users/Lenovo/Documents/ChatGPT/自媒体'
TOP_OK = {'00-收集箱', '01-项目', '02-我的知识', '03-资料', '04-归档', '05-模板', '06-日记', '90-附件', 'AGENTS.md', '使用说明.md', '目录总览.md', '首页.md', '.obsidian'}
ZONES = ['01-项目/影视二创', '02-我的知识/影视剪辑', '03-资料/影视素材', '03-资料/优秀二创参考', '03-资料/二创参考', '03-资料/配乐', '03-资料/选题线索']
ARCH = '04-归档/影视二创'
DATA_DIRS = ('台词',)            # 原始逐字台词等数据页：不查大小/孤立/相似
INDEX_RE = re.compile(r'(总目录|目录|索引|总览|首页|README|入口)\.md$')
BAD_NAME = re.compile(r'副本|[ _-]copy|新建|临时|tmp|草稿|未命名|最终版|final|\(\d+\)|~\$|\.bak|\.orig', re.I)
DUP_OK = {'规格卡.md', 'README.md', '说明.md', 'OWNER.md', '作品页.md', '台词.md'}
LIM_NORMAL, LIM_INDEX = 12000, 30000
args = sys.argv[1:]
SHOW_ALL = '--all' in args
NEW_DAYS = float(args[args.index('--new') + 1]) if '--new' in args else None
NOW = time.time()

def rel(p): return p.replace('\\', '/').replace(KB + '/', '')
def walk_md(zone):
    base = KB + '/' + zone
    for r, ds, fs in os.walk(base):
        for f in fs:
            yield (r + '/' + f).replace('\\', '/')
files = []
seen = set()
for z in ZONES + [ARCH]:
    for p in walk_md(z):
        if p in seen: continue
        seen.add(p); files.append(p)
mds = [p for p in files if p.endswith('.md')]
def rd(p):
    try: return open(p, encoding='utf-8-sig', errors='ignore').read()
    except Exception: return ''
TXT = {p: rd(p) for p in mds}
def is_arch(p): return rel(p).startswith(ARCH)
def is_data(p): return any('/' + d + '/' in p for d in DATA_DIRS)
live = [p for p in mds if not is_arch(p)]
W = collections.OrderedDict()
def warn(cat, p, msg=''): W.setdefault(cat, []).append((rel(p) if os.path.isabs(p) or ':' in p else p, msg))
def is_new(p):
    if NEW_DAYS is None: return True
    try: return NOW - os.path.getmtime(p) <= NEW_DAYS * 86400
    except Exception: return False

# 1 顶层目录
for n in os.listdir(KB):
    if n not in TOP_OK: warn('1 顶层目录不在允许清单', n, '不新建顶层目录；请放进对应编号目录')
# 2 frontmatter
for p in live:
    if not is_new(p) or is_data(p): continue
    t = TXT[p]
    if not t.startswith('---') or not re.search(r'^title:', t.split('\n---', 1)[0], re.M):
        warn('2 缺 frontmatter(title)', p, '文件开头需 --- title: … ---')
# 3 位置与命名
def okname(p): return os.path.basename(p)
for p in live:
    if not is_new(p): continue
    r = rel(p); n = okname(p)
    if BAD_NAME.search(n): warn('3 命名像临时/副本/草稿', p, '临时件放 scratchpad 或回收站，不进知识库')
    if r.startswith('01-项目/影视二创/总管/'):
        sub = r.split('总管/', 1)[1]
        if sub not in ('接力简报.md', '批次历史.md', '战绩表.md') and not re.match(r'复盘/\d{4}-\d\d-\d\d\.md$', sub):
            warn('3 位置：总管/ 只放 接力简报、批次历史、战绩表、复盘/YYYY-MM-DD.md', p)
    if r.startswith('02-我的知识/影视剪辑/') and r.count('/') == 2 and re.search(r'影视制作\d|_v\d|小样|_\d{8}|批次', n):
        warn('3 位置：疑似个例/批次文件放在“怎么做”层(02)', p, '个例进作品页或归档，02 只放方法与共识')
    if r.startswith('01-项目/影视二创/我们的作品/') and r.count('/') == 3 and not re.search(r'作品总目录|认可示范目录|不通过记录', n):
        warn('3 位置：我们的作品/ 根目录除三个总页外只放剧名文件夹', p)
    if '已归档指针' in TXT[p][:600]: warn('3 残留指针页（内容已搬走，只剩跳转）', p, '确认无人引用后移 04-归档，只移动不删除')
    if re.search(r'_20\d{6}', n) and not r.startswith(('03-资料/选题线索',)) and r.startswith(('02-我的知识/', '01-项目/影视二创/总管/')):
        warn('3 命名：长期页带日期后缀', p, '长期页不带日期；日期写进 frontmatter updated')
# 4 孤立
stem_idx = collections.defaultdict(list); rel_idx = {}
for p in mds:
    r = rel(p)[:-3]; rel_idx[r] = p; stem_idx[os.path.basename(r)].append(p)
refd = set()
LINK = [re.compile(r'\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]'), re.compile(r'\]\(<?([^)>#]+?\.md)(?:#[^)>]*)?>?\)'), re.compile(r'((?:[A-Za-z]:)?[/\\][^\s`"\'<>()|\]]+?\.md)')]
srcs = list(mds)
for f in os.listdir(WS):
    if f.endswith('.md'): srcs.append(WS + '/' + f)
for z in ('02-我的知识/影视剪辑', '03-资料', '01-项目/影视二创'):
    pass
TXT.update({s: rd(s) for s in srcs if s not in TXT})
import urllib.parse
for s in srcs:
    t = TXT[s]
    for rx in LINK:
        for m in rx.finditer(t):
            x = urllib.parse.unquote(m.group(1).strip()).replace('\\', '/')
            x = re.sub(r'\.md$', '', x).replace(KB + '/', '').lstrip('/')
            tgt = rel_idx.get(x)
            if tgt: refd.add(tgt); continue
            for q in stem_idx.get(os.path.basename(x), []): refd.add(q)
    # 目录页同级链接：文件夹被链接也算
reached = set()
for q in refd:
    d = os.path.dirname(q); reached.add(d)
    if os.path.basename(d) == '版本与记录': reached.add(os.path.dirname(d))
for p in live:
    if not is_new(p) or is_data(p): continue
    n = okname(p); r = rel(p)
    if INDEX_RE.search(n) or n in ('OWNER.md',): continue
    if p in refd: continue
    # 被同名文件夹里的“同名主页”引用也不算孤立；作品页下 版本与记录/ 规格卡 等随主页走
    if '/版本与记录/' in p or n == '规格卡.md' or os.path.dirname(p) in reached: continue   # 同一作品文件夹里已有页被链接，算可达
    warn('4 孤立文件（没有任何页面链接它）', p, '在所属目录的目录页/作品页加一条链接，或移 04-归档')
# 5 重复
byname = collections.defaultdict(list)
for p in live:
    if is_data(p): continue
    byname[okname(p)].append(p)
for n, ps in byname.items():
    if len(ps) > 1 and n not in DUP_OK and any(is_new(p) for p in ps) and not all(('/我们的作品/' in x or '/影视素材/' in x or '/版本与记录/' in x or '/已移除记录/' in x) for x in ps):
        warn('5 同名文件在多个目录', ps[0], '同名还有: ' + '；'.join(rel(x) for x in ps[1:4]))
bytitle = collections.defaultdict(list)
for p in live:
    if is_data(p): continue
    m = re.search(r'^title:\s*["\']?(.+?)["\']?\s*$', TXT[p][:600], re.M)
    if m: bytitle[m.group(1)].append(p)
for ti, ps in bytitle.items():
    if len(ps) > 1 and os.path.basename(ps[0]) not in DUP_OK and not all(okname(x) == okname(ps[0]) for x in ps) and any(is_new(p) for p in ps):
        warn('5 不同文件同 title', ps[0], 'title=%s；还有: %s' % (ti, '；'.join(rel(x) for x in ps[1:3])))
# 内容相似：5 字滑窗取哈希尾数为 0 的“抽样指纹”，倒排索引求 Jaccard
sig = {}; inv = collections.defaultdict(list)
for p in live:
    t = re.sub(r'\s+', '', TXT[p])
    if len(t) < 600 or is_data(p) or INDEX_RE.search(okname(p)): continue
    s = set()
    for i in range(0, len(t) - 5):
        h = hash(t[i:i + 5]) & 0xFFFFFFFF
        if h % 8 == 0: s.add(h)
    if len(s) < 40: continue
    sig[p] = s
    for h in s: inv[h].append(p)
pairs = collections.Counter()
for h, ps in inv.items():
    if 1 < len(ps) <= 8:
        for i in range(len(ps)):
            for j in range(i + 1, len(ps)): pairs[(ps[i], ps[j])] += 1
done = set()
for (a, b), c in pairs.most_common():
    ja = c / len(sig[a] | sig[b]) if c > 20 else 0
    if ja >= float(os.environ.get('KB_SIM', '0.8')) and (is_new(a) or is_new(b)) and os.path.basename(a) != os.path.basename(b):
        warn('5 内容高度相似(≥80%)', a, '与 %s 相似约 %d%%' % (rel(b), round(ja * 100)))
# 6 超大页
for p in live:
    if is_data(p) or not is_new(p): continue
    n = len(TXT[p]); lim = LIM_INDEX if INDEX_RE.search(okname(p)) else LIM_NORMAL
    if rel(p).startswith('02-我的知识/影视剪辑/特效与剪辑手法/') and not INDEX_RE.search(okname(p)): lim = 8000
    if n > lim: warn('6 超大页', p, '%d 字 > %d；按“一件事一页”拆：个例→作品页/归档，列表→分卷目录' % (n, lim))
# 7 知识库里的大媒体
for z in ZONES:
    for r, ds, fs in os.walk(KB + '/' + z):
        for f in fs:
            if f.endswith('.md'): continue
            p = (r + '/' + f).replace('\\', '/')
            try: sz = os.path.getsize(p)
            except Exception: continue
            if sz > 50 * 1024 * 1024 and is_new(p): warn('7 知识库内大媒体文件(>50MB)', p, '%.0f MB；成片应在 outputs/，知识库只放页面与小图' % (sz / 1e6))

lines = ['# 知识库放置检查（只警告，不拦截）  共扫描 %d 个 md（含归档 %d）' % (len(mds), len(mds) - len(live)) + ('；仅最近 %g 天改动的文件' % NEW_DAYS if NEW_DAYS else '；存量全检')]
tot = 0
for cat in sorted(W):
    items = W[cat]; tot += len(items)
    lines.append('\n## %s：%d 条' % (cat, len(items)))
    for p, m in (items if SHOW_ALL or '--md' in args else items[:12]):
        lines.append('- %s%s' % (p, ('  —— ' + m) if m else ''))
    if not (SHOW_ALL or '--md' in args) and len(items) > 12: lines.append('- …另 %d 条（--all 全部列出）' % (len(items) - 12))
lines.append('\n（共 %d 条提示；仅提示，不阻断，不动任何文件）' % tot if tot else '\nkb_place_check: OK')
out = '\n'.join(lines)
if '--md' in args:
    open(args[args.index('--md') + 1], 'w', encoding='utf-8', newline='\n').write(out + '\n'); print('已写', args[args.index('--md') + 1], '共', tot, '条')
else: print(out)
sys.exit(0)
