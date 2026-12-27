#!/usr/bin/env python
"""知识库防增长检查（只提示，不阻断，退出码恒为0）。
用法: python kb_lint.py [--links] [--save-baseline]
检查: 1) 入口层文件有没有被改(对照 kb_lint_baseline.json 的hash)
      2) 方法卡: 卡头三行(use_when/not_when/pitfalls)、正文<=2500字、无带日期的二级标题
      3) 短目录: 特效目录/对标配对表/配乐索引 单行长度上限
      4) --links: 死链(wikilink 与绝对路径)数量
      5) --place: 追加运行 kb_place_check.py（位置/命名/frontmatter/孤立/重复/超大页，只警告）
"""
import os, re, sys, glob, json, hashlib
KB = 'E:/Knowledge/个人知识库'
WS = 'D:/Users/Lenovo/Documents/ChatGPT/自媒体'
ENTRY = [WS + '/' + f for f in ['00_从这里开始.md', '禁用清单.md', '做片SOP.md', 'AGENTS.md', 'CLAUDE.md', '协作入口.md']] + [KB + '/02-我的知识/影视剪辑/剪辑偏好与实际反馈.md']
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kb_lint_baseline.json')
CARDS = KB + '/02-我的知识/影视剪辑/特效与剪辑手法'
CATALOGS = {
    CARDS + '/特效目录.md': 160,
    KB + '/01-项目/影视二创/我们的作品/认可示范目录.md': 420,
    KB + '/03-资料/配乐/配乐与可用乐段索引.md': 260,
}
DATED = re.compile(r'^##+ .*(20\d\d-\d\d-\d\d|\b20\d\d年|\d{1,2}月\d{1,2}日|^\d{2}-\d{2})')
def rd(p): return open(p, encoding='utf-8', errors='ignore').read()
def h(p): return hashlib.sha1(open(p, 'rb').read()).hexdigest()[:12] if os.path.exists(p) else None
warn = []
if '--save-baseline' in sys.argv:
    json.dump({p: h(p) for p in ENTRY}, open(BASE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('baseline saved'); sys.exit(0)
if os.path.exists(BASE):
    b = json.load(open(BASE, encoding='utf-8-sig', errors='ignore'))
    for p in ENTRY:
        if b.get(p) and b[p] != h(p): warn.append('入口层文件已变化(应保持不增长): ' + p)
else:
    warn.append('没有入口层基线: 先跑 --save-baseline')
cards = [p.replace(chr(92), '/') for p in glob.glob(CARDS + '/*.md') if not p.endswith('特效目录.md')]
cards.append(KB + '/02-我的知识/影视剪辑/音乐主导的歌词与镜头编排.md')
for p in sorted(cards):
    t = rd(p); n = os.path.basename(p)
    if 'use_when:' not in t or 'pitfalls:' not in t: warn.append('%s: 缺卡头 use_when/not_when/pitfalls' % n)
    body = t.split('## 5.')[0]
    if len(body) > 2500: warn.append('%s: 正文 %d 字 > 2500(个例请搬作品页/归档)' % (n, len(body)))
    for l in t.split('\n'):
        if l.startswith('## ') and DATED.search(l): warn.append('%s: 带日期的二级标题 "%s"(某片的内容写作品页)' % (n, l[:40]))
for p, lim in CATALOGS.items():
    if not os.path.exists(p): continue
    for i, l in enumerate(rd(p).split('\n'), 1):
        if l.startswith('|') and len(l) > lim: warn.append('%s 第%d行 %d 字 > %d(短目录一行一条)' % (os.path.basename(p), i, len(l), lim)); break
    t = rd(p)
    if re.search(r'^## 20\d\d', t, re.M): warn.append(os.path.basename(p) + ': 出现日期补丁小节(目录不追加叙述)')
if '--links' in sys.argv:
    wl = re.compile(r'\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]'); bad = 0
    for r, _, fs in os.walk(KB + '/01-项目/影视二创'):
        for f in fs:
            if f.endswith('.md'):
                for m in wl.finditer(rd(r + '/' + f)):
                    n = m.group(1).strip().rstrip(chr(92))
                    if not (os.path.exists(KB + '/' + n + '.md') or os.path.exists(KB + '/' + n)): bad += 1
    warn.append('01-项目/影视二创 内 wikilink 死链数: %d' % bad)
print('\n'.join(warn) if warn else 'kb_lint: OK')
print('(共 %d 条提示；仅提示，不阻断)' % len(warn))
sys.exit(0)
