"""交付门检查：python check_delivery.py <交付包目录> [--seconds 成片秒数] [--light] [--help]
流程：制作窗口自查（AI协作交接/自查清单.md → 自查记录.md；选镜编排板.md）→ 本脚本 RESULT PASS → 上架 → 总管/大管家事后抽查。
严禁安排制作窗口替别的窗口挑刺或评审。
包内文件（靠文件名识别）：成片（名含“成片”或 vN）、参考原片（含“参考”）、并排对照（含“并排/对照”）、
  交付检查.md（只有头部信息+门检结果）、选镜编排板.md（唯一的逐镜位候选表）、节奏对照表.md+节奏对照图.png、自查记录.md（唯一的审查记录）。
--light：仅单项返修。提供 --repair-item 与 --baseline，仍交三视频并完成四项复核。
通过输出 RESULT PASS，否则 RESULT FAIL；没过不得上架、不得给用户。"""
import os, re, sys, math, struct, pathlib, subprocess

FF = os.environ.get("FFMPEG_BINARY") or (lambda _p: _p if __import__("os").path.exists(_p) else __import__("imageio_ffmpeg").get_ffmpeg_exe())("C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe")
REPAIR_ITEMS = ('选镜', '字幕', '转场', '音轨', '画质', '调色')
REVIEW_ITEMS = ('选镜情绪', '字幕进退', '转场残影', '音轨残音')
BGM_SOURCES = ('参考纯音乐直抽', '干净同曲原声', '换用相似干净BGM')
BGM_BANNED = re.compile(r'人声分离|去人声|对白剥离|干声剥离|demucs|spleeter|uvr5?|直接用参考混音|参考混音直用', re.I)
KEY_ROW = re.compile(r'\s*(是|Y|y|✓|√|关键)')
REVIEW_EVIDENCE = re.compile(r'\d+:\d{2}|\d+(?:\.\d+)?\s*(?:秒|s\b)|\.(?:png|jpe?g|webp|md|json|csv|txt|wav)\b', re.I)
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp')


def image_width(path):
    """零依赖读取常见图片宽度，避免拿极小缩略图糊弄自查。"""
    try:
        data = path.read_bytes()
        if len(data) < 24:
            return None
        if data[:8] == b'\x89PNG\r\n\x1a\n':
            return struct.unpack('>I', data[16:20])[0]
        if data[:2] == b'\xff\xd8':
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                    return struct.unpack('>H', data[i + 7:i + 9])[0]
                if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg_len = struct.unpack('>H', data[i + 2:i + 4])[0]
                i += 2 + max(seg_len, 2)
        if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
            chunk = data[12:16]
            if chunk == b'VP8X' and len(data) >= 30:
                return 1 + int.from_bytes(data[24:27], 'little')
            if chunk == b'VP8 ' and len(data) >= 30:
                return struct.unpack('<H', data[26:28])[0] & 0x3FFF
            if chunk == b'VP8L' and len(data) >= 25:
                bits = struct.unpack('<I', data[21:25])[0]
                return (bits & 0x3FFF) + 1
    except Exception:
        return None
    return None


def resolve_pkg_image(record, raw_path, images, min_width=800):
    rel = raw_path.strip().strip('`')
    target = (record.parent / rel).resolve()
    if target not in images:
        return None, f'缺包内实际图片：{rel}'
    w = image_width(target)
    if w is not None and w < min_width:
        return target, f'图片分辨率过小（宽 {w}px < {min_width}px），不得用缩略图糊弄：{rel}'
    return target, None


def table_rows(sec, with_header=False):
    rows = []
    for ln in sec.splitlines():
        ln = ln.strip()
        if ln.startswith('|') and not re.match(r'^\|[\s\-:|]+\|?$', ln):
            rows.append([c.strip() for c in ln.strip('|').split('|')])
    return rows if with_header else (rows[1:] if rows else [])


def real(cell):
    return bool(cell) and not re.fullmatch(r'[\s…\.\-_/待填]*', cell) and '待填' not in cell


def num(cell):
    m = re.search(r'\d+', cell or '')
    return int(m.group()) if m else 0


def key_slot_names(board):
    rows = table_rows(board.read_text(encoding='utf-8-sig'), with_header=True)
    if not rows:
        return set()
    slot = next((i for i, name in enumerate(rows[0]) if '镜头位' in name), None)
    key = next((i for i, name in enumerate(rows[0]) if '关键' in name), None)
    if slot is None or key is None:
        return set()
    return {row[slot] for row in rows[1:] if len(row) > max(slot, key) and KEY_ROW.match(row[key])}


def duration(p):
    try:
        r = subprocess.run([FF, '-i', str(p)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', r.stderr.decode('utf-8', 'ignore'))
        return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None
    except Exception:
        return None


def sec_map(text, keys):
    S = {}
    for m in re.finditer(r'(?ms)^##\s*([A-Z])\b[^\n]*\n(.*?)(?=^##\s*[A-Z]\b|\Z)', text):
        if m.group(1) in keys: S[m.group(1)] = m.group(2)
    return S


def caption_review(text, record, files):
    section = re.search(r'^## 字幕与旁注同轴对照\s*\n(.*?)(?=^##\s|\Z)', text, re.M | re.S)
    rows = table_rows(section[1]) if section else []
    if not rows:
        return ['缺「字幕与旁注同轴对照」：按自查清单提交参考与成片的字样、字高、位置、进场、停稳、退场和同轴帧图']

    images = {p.resolve() for p in files if p.suffix.lower() in IMAGE_EXT and p.stat().st_size}
    layers = {'字幕', '旁注'}
    seen = set()
    failures = []
    for index, row in enumerate(rows, 1):
        if len(row) != 10 or not all(real(cell) for cell in row) or row[0] not in layers:
            failures.append(f'字幕与旁注同轴对照第 {index} 行缺有效列或文字层')
            continue
        layer, times, style, height, position, enter, hold, leave, image, result = row
        seen.add(layer)
        seconds = [part.strip() for part in times.split('/')]
        points = [float(point) for point in seconds if re.fullmatch(r'\d+(?:\.\d+)?', point)]
        if len(points) != len(seconds) or len(points) < 3 or any(a >= b for a, b in zip(points, points[1:])):
            failures.append(f'同轴对照第 {index} 行须按时间顺序列至少三个不同秒位')
        _, img_err = resolve_pkg_image(record, image, images, min_width=800)
        if img_err:
            failures.append(f'同轴对照第 {index} 行{img_err}')
        if result == '双方无字':
            if [style, height, position, enter, hold, leave] != ['无 → 无'] * 6:
                failures.append(f'同轴对照第 {index} 行标为「双方无字」时，各对照项须为「无 → 无」')
            continue
        if result.startswith('成片无字：'):
            reason = result.removeprefix('成片无字：').strip()
            pairs = [list(map(str.strip, item.split('→'))) for item in (style, height, position, enter, hold, leave)]
            if len(reason) < 8 or not all(len(pair) == 2 and real(pair[0]) and pair[0] != '无' and pair[1] == '无' for pair in pairs):
                failures.append(f'同轴对照第 {index} 行需填写参考侧各项、成片侧统一填「无」，并说明为何成片无字')
            elif not re.fullmatch(r'\d+(?:\.\d+)?%', pairs[1][0]) or not 0 < float(pairs[1][0][:-1]) <= 100:
                failures.append(f'同轴对照第 {index} 行参考字高须填写可测的百分比')
            continue
        if result not in ('已核实', '已修并复核'):
            failures.append(f'同轴对照第 {index} 行差距未处理，修完再复核')
        for label, value in (('字样', style), ('字高', height), ('位置', position), ('进场', enter), ('停稳', hold), ('退场', leave)):
            pair = [part.strip() for part in value.split('→')]
            valid = len(pair) == 2 and all(real(part) and part not in ('无', '同上', '一致', '同参考') for part in pair)
            if valid and label == '字高':
                pcts = [re.search(r'(\d+(?:\.\d+)?)%', part) for part in pair]
                valid = all(p and 0 < float(p.group(1)) <= 100 for p in pcts)
                if valid:
                    r_h, o_h = float(pcts[0].group(1)), float(pcts[1].group(1))
                    if abs(o_h - r_h) / r_h > 0.25 and not re.search(r'放大|清晰|换算|可读|横屏', value):
                        failures.append(f'同轴对照第 {index} 行字高偏差超 25%（{r_h:.1f}% → {o_h:.1f}%），请调齐字号，或确需放大清晰度时在字高栏注明理由')
            if valid and label in ('进场', '停稳', '退场'):
                valid = all(not re.fullmatch(r'[\d\s.:%秒帧smS]+', part) for part in pair)
                # 硬检：参考有淡入/淡出/弹入等动效，成片不得偷懒硬切
                if valid and label in ('进场', '退场'):
                    ref_has_fade = bool(re.search(r'淡入|淡出|渐显|渐隐|柔入|柔退|弹入|弹出|滑入|滑出|缩放', pair[0]))
                    out_is_hard = bool(re.search(r'硬切|直出|直灭|无动效|瞬间', pair[1]))
                    if ref_has_fade and out_is_hard:
                        failures.append(f'同轴对照第 {index} 行「{label}」参考有动效（{pair[0]}）而成片偷懒硬切（{pair[1]}），请改用 render_helpers.draw_caption_fade 实现平滑淡入淡出')
            if not valid:
                failures.append(f'同轴对照第 {index} 行「{label}」须实填参考 → 成片的两侧结果')
    if seen != layers:
        failures.append('同轴对照须覆盖字幕、旁注两层。全片某层双方均无字时，附同轴帧图注明「双方无字」')
    return failures


def bgm_review(text, record, files):
    section = re.search(r'^## BGM 来源与纯净度核验\s*\n(.*?)(?=^##\s|\Z)', text, re.M | re.S)
    rows = table_rows(section[1]) if section else []
    if not rows:
        return ['缺「## BGM 来源与纯净度核验」：须填表写清 BGM来源（参考纯音乐直抽/干净同曲原声/换用相似干净BGM）、曲目与文件、卡点与转场说明、波形核验图相对路径']
    images = {p.resolve() for p in files if p.suffix.lower() in IMAGE_EXT and p.stat().st_size}
    failures = []
    for index, row in enumerate(rows, 1):
        if len(row) != 4 or not all(real(cell) for cell in row):
            failures.append(f'BGM 来源核验第 {index} 行缺有效列（需4列：BGM来源｜曲目与文件｜卡点与转场说明｜波形核验图相对路径）')
            continue
        source, track, note, img = row
        if BGM_BANNED.search(source) or BGM_BANNED.search(track):
            failures.append(f'BGM 严禁红线：第 {index} 行出现人声分离/对白剥离/参考混音直用（{source} / {track}）。必须换干净同曲，找不到则换风格相似的干净 BGM 并重卡点')
            continue
        if source not in BGM_SOURCES:
            failures.append(f'BGM 来源核验第 {index} 行「BGM来源」只能填：{" / ".join(BGM_SOURCES)}')
        if source == '换用相似干净BGM' and len(note) < 12:
            failures.append(f'BGM 来源核验第 {index} 行换曲说明过短（需≥12字，写清换曲依据、按新音频重卡点、特效转场逻辑与参考一致）')
        _, img_err = resolve_pkg_image(record, img, images, min_width=600)
        if img_err:
            failures.append(f'BGM 来源核验第 {index} 行波形图{img_err}')
    return failures


def transition_review(text, record, files):
    section = re.search(r'^## 转场与特效逐帧并排核验\s*\n(.*?)(?=^##\s|\Z)', text, re.M | re.S)
    rows = table_rows(section[1]) if section else []
    if not rows:
        return ['缺「## 转场与特效逐帧并排核验」：须交出关键转场/特效起止3帧的参考vs成片并排图（宽≥800px）并填表核验']
    images = {p.resolve() for p in files if p.suffix.lower() in IMAGE_EXT and p.stat().st_size}
    failures = []
    for index, row in enumerate(rows, 1):
        if len(row) != 5 or not all(real(cell) for cell in row):
            failures.append(f'转场与特效逐帧核验第 {index} 行缺有效列（需5列：转场/特效位｜参考秒位 → 成片秒位｜机制与参数｜3帧起止并排图相对路径｜结论）')
            continue
        slot, times, params, img, result = row
        if result not in ('已核实', '已修并复核'):
            failures.append(f'转场与特效逐帧核验第 {index} 行结论须为「已核实」或「已修并复核」')
        if len(params) < 6:
            failures.append(f'转场与特效逐帧核验第 {index} 行机制与参数过短，须写清方向/时长/幅度或硬切接点')
        _, img_err = resolve_pkg_image(record, img, images, min_width=800)
        if img_err:
            failures.append(f'转场与特效逐帧核验第 {index} 行并排图{img_err}')
    return failures


def self_review(files, light, secs):
    f = []
    cc = [p for p in files if p.name == '自查记录.md']
    if not cc: return ['缺 自查记录.md（制作窗口自己按 AI协作交接/自查清单.md 写；严禁让别的窗口代写）']
    x = cc[0].read_text(encoding='utf-8', errors='ignore')
    review = re.search(r'^## 交付前四项复核\s*\n(.*?)(?=^##\s|\Z)', x, re.M | re.S)
    rows = table_rows(review[1]) if review else []
    for name in REVIEW_ITEMS:
        matches = [row for row in rows if row[0] == name]
        if (len(matches) != 1 or len(matches[0]) != 3 or matches[0][1] not in ('已核实', '已修并复核')
                or len(matches[0][2]) < 8 or not real(matches[0][2]) or not REVIEW_EVIDENCE.search(matches[0][2])):
            f.append(f'四项复核缺“{name}”的具体证据，发现问题先修并复核')
    f.extend(caption_review(x, cc[0], files))
    if not light:
        f.extend(bgm_review(x, cc[0], files))
        f.extend(transition_review(x, cc[0], files))
    slim = bool(re.search(r'精简自查|瘦身自查', x))
    need = 'AD' if light else ('ADH' if slim else 'ABCDEFGH')
    names = {'A': '一句话', 'B': '十步自查', 'C': '候选多样性自检', 'D': '用户原话逐条', 'E': '自质疑清单', 'F': '时长预算', 'G': '逐段对照', 'H': '美感'}
    S = sec_map(x, set(names))
    for k in need:
        if k not in S or not S[k].strip(): f.append(f'自查记录.md 缺“## {k} {names[k]}”或内容为空')
    if '待填' in x: f.append('自查记录.md 仍有“待填”')
    if 'A' in S and len(re.sub(r'\s', '', S['A'])) < 12: f.append('A 一句话太短：必须说清“这版比上一版/锚点多了什么、凭什么值得”；答不出视为未完成')
    if 'B' in S and not light and not slim:
        rows = {}
        for r in table_rows(S['B']):
            m = re.match(r'\d+', r[0]) if r else None
            if m and int(m.group()) in range(1, 11): rows[int(m.group())] = r
        miss = [n for n in range(1, 11) if n not in rows]
        if miss: f.append('B 十步表缺第 ' + '、'.join(map(str, miss)) + ' 步')
        for n, r in rows.items():
            if len(r) < 4 or not real(r[1]) or not real(r[2]) or not real(r[3]):
                f.append(f'B 第{n}步缺结论/证据/已处理（任何一格为空都不行）')
    if 'D' in S and not re.search(r'无|\|', S['D']): f.append('D 用户原话要逐条写“做了什么/没做/为什么”，新作品写“无”')
    if 'F' in S and not light and not re.search(r'\d', S['F']): f.append('F 时长预算缺预计/实际耗时数字')
    if not light:
        if 'C' in S and not re.search(r'选镜编排板', S['C']): f.append('C 写一行结论并指向 选镜编排板.md（逐镜位候选表只在编排板里写一次）')
        if 'G' in S:
            rows = [r for r in table_rows(S['G']) if len(r) >= 4 and real(r[1]) and real(r[2]) and real(r[3])]
            need_rows = max(2, math.ceil((secs or 10) / 5))
            if len(rows) < need_rows: f.append(f'G 逐段对照只有 {len(rows)} 行有效，应覆盖整条时间轴，至少 {need_rows} 行（约每5秒一行）')
            if not re.search(r'第\s*[2-9一二三四五六七八九]\s*轮|r[2-9]\b|轮次', S['G']): f.append('G 未体现≥2 轮对照打磨（写“第1轮/第2轮…”）')
        if 'H' in S:
            for kw in ['神态', '构图', '光色', '调色', '画质', '节奏', '结尾']:
                if not re.search(kw + r'[^\n]{8,}', S['H']): f.append(f'H 美感“{kw}”没有实质回答（≥8 字并给帧证据）')
            pkg_imgs = {p.resolve() for p in files if p.suffix.lower() in IMAGE_EXT and p.stat().st_size}
            h_img_refs = re.findall(r'[\w\u4e00-\u9fff./\\-]+\.(?:png|jpe?g|webp)', S['H'], re.I)
            valid_h_img = any(resolve_pkg_image(cc[0], ref, pkg_imgs, min_width=800)[1] is None for ref in h_img_refs)
            if not valid_h_img:
                f.append('H 美感须附至少 1 张包内真实帧图/美感对照大图（宽≥800px，写相对路径），不能只写空泛文字')
            if not re.search(r'\d+:\d{2}|\d+(?:\.\d+)?\s*(?:秒|s\b)', S['H'], re.I):
                f.append('H 美感须结合具体秒位（如 00:03 或 3.2s）评价画面美感，不能脱离时间点空谈')
    return f


def board_check(files):
    """选镜编排板.md：关键位候选≥5 且（场景/集数、动作类型数）至少一项≥3；其余镜头位写选用+理由+落选1–2个。"""
    f = []
    bb = [p for p in files if p.name == '选镜编排板.md']
    if not bb: return ['缺 选镜编排板.md（唯一的逐镜位候选表；列：镜头位｜关键位(是/否)｜要什么｜候选数｜不同场景/集数｜不同动作类型数｜选用｜胜出理由｜落选1–2个｜身份核实依据｜前后镜）']
    rows = table_rows(bb[0].read_text(encoding='utf-8', errors='ignore'), True)
    if len(rows) < 2: return ['选镜编排板.md 没有表格']
    h = rows[0]
    col = lambda *ks: next((i for i, c in enumerate(h) if any(k in c for k in ks)), None)
    ci = dict(key=col('关键'), n=col('候选'), sc=col('场景', '集数'), act=col('动作'), why=col('理由'), out=col('落选'), idn=col('身份'), pos=col('镜头位'))
    names_ = dict(key='关键位', n='候选数', sc='不同场景/集数', act='不同动作类型数', why='胜出理由', out='落选', idn='身份核实依据', pos='镜头位'); miss = [names_[k] for k, v in ci.items() if v is None]
    if miss: return ['选镜编排板.md 表头缺列：' + '、'.join(miss) + '（列名见 自查清单.md）']
    data = [r for r in rows[1:] if len(r) > max(ci.values())]
    if len(data) < 3: f.append('选镜编排板.md 镜头位行数太少')
    keyrows = [r for r in data if KEY_ROW.match(r[ci['key']])]
    if len(keyrows) < 2: f.append('选镜编排板.md 关键位（开头首镜、转折点、结尾、特效机制接管点）至少标 2 个')
    for r in data:
        nm = r[ci['pos']]
        if not real(r[ci['why']]): f.append(f'镜头位“{nm}”缺胜出理由')
        if not real(r[ci['idn']]): f.append(f'镜头位“{nm}”缺身份核实依据')
        if r in keyrows:
            if num(r[ci['n']]) < 5: f.append(f'关键位“{nm}”候选数 {num(r[ci["n"]])} <5')
            if max(num(r[ci['sc']]), num(r[ci['act']])) < 3: f.append(f'关键位“{nm}”不同场景/集数 {num(r[ci["sc"]])}、动作类型 {num(r[ci["act"]])}，两项都<3')
        elif not real(r[ci['out']]): f.append(f'镜头位“{nm}”缺落选的 1–2 个镜头')
    return f


def main():
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'): print(__doc__); sys.exit(0 if a else 2)
    d = pathlib.Path(a[0])
    secs = float(a[a.index('--seconds') + 1]) if '--seconds' in a else None
    light = '--light' in a
    fails, warns = [], []
    if not d.is_dir(): print('FAIL 目录不存在', d); sys.exit(1)
    files = [p for p in d.rglob('*') if p.is_file()]
    vids = [p for p in files if p.suffix.lower() in ('.mp4', '.mov')]
    has = lambda pred: [p for p in vids if pred(p.name)]
    final = has(lambda n: re.search(r'成片|v\d|final', n, re.I) and not re.search(r'参考|对照|并排|reference|试听|ref', n, re.I))
    ref = has(lambda n: re.search(r'参考|reference|ref', n, re.I) and not re.search(r'对照|并排', n))
    side = has(lambda n: re.search(r'并排|对照', n))
    if not final: fails.append('缺成片视频（文件名含“成片”或 vN）')
    if not ref: fails.append('缺参考原片/对标视频（文件名含“参考”或 reference）')
    if not side: fails.append('缺同时间轴并排对照视频（文件名含“并排”或“对照”）')
    if light:
        options = dict(zip(a[1:], a[2:]))
        baseline = pathlib.Path(options.get('--baseline', ''))
        if options.get('--repair-item') not in REPAIR_ITEMS:
            fails.append('轻量档只限单项返修：用 --repair-item 说明改动项')
        if not baseline.is_absolute() or not baseline.is_file() or baseline.suffix.lower() not in ('.mp4', '.mov'):
            fails.append('轻量档须提供真实上一版成片 --baseline 的绝对路径')
        elif any(p.resolve() == baseline.resolve() for p in final):
            fails.append('轻量档的上一版与本次成片须分别保留')
    if secs is None and final: secs = duration(final[0])
    if not light:
        # 精简三文档模式（2026-11-30）：若 自查记录.md 标明「精简自查」且头部已含作品/参考/版本/复用的卡，则免交独立 交付检查.md（向下兼容旧6文档包）
        cc_pre = [p for p in files if p.name == '自查记录.md']
        zc_pre_txt = cc_pre[0].read_text(encoding='utf-8', errors='ignore') if cc_pre else ''
        slim_3doc = bool(re.search(r'精简自查|瘦身自查', zc_pre_txt)) and ('复用的卡' in zc_pre_txt)
        chk = [p for p in files if p.name == '交付检查.md']
        if not chk and not slim_3doc:
            fails.append('缺 交付检查.md（或使用精简三文档模式：在 自查记录.md 头部写明「模式：精简自查」并含作品/参考/版本/复用的卡）')
        elif chk:
            t = chk[0].read_text(encoding='utf-8', errors='ignore')
            if len(t.strip()) < 60 or '复用的卡' not in t: fails.append('交付检查.md 缺头部信息（作品、参考、版本、复用的卡、成片/参考/并排路径）')
        fails += board_check(files)
        if not any(p.name == '规格卡.md' for p in files): fails.append('包内没有 规格卡.md（开工第一步：python work/_工具/影视制作/rhythm_compare.py --spec <参考片> <目录>，填好后连同成品一起放进包里）')
        rt = [p for p in files if p.name == '节奏对照表.md']
        if not rt: fails.append('缺 节奏对照表.md（python work/_工具/影视制作/rhythm_compare.py <参考> <成片> <交付包目录> 生成）')
        else:
            rtext = rt[0].read_text(encoding='utf-8', errors='ignore')
            if not any(p.name == '节奏对照图.png' and p.parent == rt[0].parent for p in files): fails.append('缺 节奏对照图.png（应与节奏对照表.md 同目录）')
            if '待填' in rtext: fails.append('节奏对照表.md 第6节仍有“待填”：每条超阈值差异必须写解释类别（有意/素材限制/已改）和理由')
            if '## 1 总览' not in rtext or '## 6 差异解释' not in rtext: fails.append('节奏对照表.md 不是 rhythm_compare.py 的输出格式')
            # 硬门槛（2026-11-06，2026-12-01 按片型分层）：
            # - 动作/炫技快切类：平均运动强度 ≥70%
            # - 文戏/对白/情绪类（无明显打斗炫技）：切点贴合度仍严格 ≥80%，运动强度硬下限放宽至 ≥35%（35%–60% 给提示），避免逼窗口靠假晃动/白闪硬凑运动分
            # 可用 --style action 或 --style dialogue 显式指定；用户明确同意才可 --waive-rhythm
            if '--waive-rhythm' not in sys.argv:
                _style_arg = a[a.index('--style') + 1].lower() if ('--style' in a and a.index('--style') + 1 < len(a)) else ''
                _sp_j = [p for p in files if p.name == 'spec.json']
                _zc_f = [p for p in files if p.name == '自查记录.md']
                _gg_f = [p for p in files if p.name == '规格卡.md']
                _meta_txt = (
                    (_zc_f[0].read_text(encoding='utf-8', errors='ignore') if _zc_f else '') + '\n' +
                    (_gg_f[0].read_text(encoding='utf-8', errors='ignore') if _gg_f else '')
                )
                _speech_ratio = 0.0
                if _sp_j:
                    try:
                        import json as _json
                        _speech_ratio = float((_json.loads(_sp_j[0].read_text(encoding='utf-8', errors='ignore')).get('audio_xray') or {}).get('speech_ratio', 0.0))
                    except Exception:
                        pass
                _is_action_hint = bool(re.search(r'打斗|武打|动作戏|高燃快切|炫技快切|卡点炫技', _meta_txt))
                _is_dialogue_hint = (_speech_ratio >= 0.20) or bool(re.search(r'台词串联|原声对白|文戏|抒情|情绪戏|剧情片段', _meta_txt))
                if _style_arg in ('dialogue', 'drama', 'wenxi'):
                    _is_dialogue_mode = True
                elif _style_arg in ('action', 'fx', 'xuaji'):
                    _is_dialogue_mode = False
                else:
                    _is_dialogue_mode = _is_dialogue_hint and not _is_action_hint

                _motion_floor = 0.35 if _is_dialogue_mode else 0.70
                _tier_label = '文戏/对白类(运动硬下限35%，切点仍≥80%)' if _is_dialogue_mode else '动作/炫技类(运动硬下限70%，切点≥80%)'
                print(f'节奏档位：{_tier_label}')

                m1 = re.search(r'\|\s*平均运动强度\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|', rtext)
                if not m1:
                    fails.append('节奏对照表缺平均运动强度实测行')
                elif float(m1.group(1)) > 0:
                    _mratio = float(m1.group(2)) / float(m1.group(1))
                    if _mratio < _motion_floor:
                        fails.append(f'节奏硬门槛[{_tier_label}]：成片平均运动强度 {m1.group(2)} 只有参考 {m1.group(1)} 的 {_mratio:.0%}（要求≥{_motion_floor:.0%}）。请通过选动作镜与参考真过门提升动感，严禁用整帧假晃动/放大缩小回弹/闪白硬凑运动分（可用 analyze_transitions.py --audit 自检）；确实受原剧素材限制请报告用户，由用户同意后加 --waive-rhythm')
                    elif _is_dialogue_mode and _mratio < 0.60:
                        warns.append(f'文戏/对白类运动提示：成片平均运动强度 {m1.group(2)} 为参考 {m1.group(1)} 的 {_mratio:.0%}（已过文戏35%下限，若观感偏平请优先换动作更丰富的原剧镜头，切勿加假晃动）')
                m2 = re.search(r'参考切点在成片[^|]*\|\s*—\s*\|\s*(\d+)\s*/\s*(\d+)', rtext)
                if not m2 or int(m2.group(1)) > int(m2.group(2)):
                    fails.append('节奏对照表缺有效的参考切点对应实测行')
                elif int(m2.group(2)) > 0 and int(m2.group(1)) / int(m2.group(2)) < 0.8:
                    fails.append(f'节奏硬门槛：参考的切点只有 {m2.group(1)}/{m2.group(2)}（{int(m2.group(1))/int(m2.group(2)):.0%}）在成片±0.3秒内有对应切点（要求≥80%）。把参考切点时间表当骨架重排；确实做不到请报告用户，由用户同意后加 --waive-rhythm')
            # 音轨包络同步与同曲核验硬检查（2026-11-29）：
            # 1) 同曲 BGM 错拍偏移不得超过 ±150ms；
            # 2) 声称「参考纯音乐直抽 / 干净同曲原声」却相关度过低(<0.22)直接拦下（防挂羊头卖狗肉或错段入点）；
            # 3) 参考为纯音乐却擅自「换用相似干净BGM」直接拦下（防偷懒换曲丢魂）。
            if '--waive-audio' not in sys.argv:
                rj = [p for p in files if p.name == 'rhythm.json']
                cc_f = [p for p in files if p.name == '自查记录.md']
                sp_j = [p for p in files if p.name == 'spec.json']
                zc_txt = cc_f[0].read_text(encoding='utf-8', errors='ignore') if cc_f else ''
                bgm_sec_m = re.search(r'^## BGM 来源与纯净度核验\s*\n(.*?)(?=^##\s|\Z)', zc_txt, re.M | re.S)
                bgm_rows = table_rows(bgm_sec_m[1]) if bgm_sec_m else []
                bgm_src_val = bgm_rows[0][0] if (bgm_rows and bgm_rows[0]) else ''
                if rj:
                    try:
                        import json as _json
                        _rd = _json.loads(rj[0].read_text(encoding='utf-8', errors='ignore'))
                        _as = _rd.get('audio_sync') or {}
                        _corr = float(_as.get('corr', 0.0))
                        _lag = float(_as.get('lag_ms', 0.0))
                        if _as.get('same_track_likely') and abs(_lag) > 150.0:
                            fails.append(f"音频同步硬门槛：成片与参考 BGM 包络偏移 {_lag:+.0f}ms（超 ±150ms，相关度 {_corr:.2f}）。请用 render_helpers.find_audio_offset 重算精确入点后重混再交")
                        if bgm_src_val in ('参考纯音乐直抽', '干净同曲原声') and _corr < 0.22:
                            fails.append(f"BGM 同曲核验失败：自查表声称「{bgm_src_val}」，但实测音频包络相关度仅 {_corr:.2f}（<0.22），说明入点段错位超过2秒或未用对同曲。请用 render_helpers.find_audio_offset 精确对齐")
                    except Exception:
                        pass
                # 声画串联硬检：如果 spec.json 的音频透视卡检出明显语音/歌词，必须写明串联判定（台词串联/歌词串联）
                if sp_j:
                    try:
                        import json as _json
                        _sd = _json.loads(sp_j[0].read_text(encoding='utf-8', errors='ignore'))
                        _ax = _sd.get('audio_xray') or {}
                        if len(_ax.get('segments') or []) >= 2 or float(_ax.get('speech_ratio', 0.0)) >= 0.22:
                            if not re.search(r'台词串联|歌词串联|原声串联|乐句串联|纯音乐卡点', zc_txt):
                                fails.append('声画串联核验缺失：规格卡「音频透视卡」检出参考有明显语音/歌词，但自查记录未写明【台词串联/歌词串联】判定及镜头对应方式')
                        elif float(_ax.get('speech_ratio', 0.0)) < 0.05 and bgm_src_val == '换用相似干净BGM':
                            if not re.search(r'禁用|版权|杂音|人声|对白', bgm_rows[0][2] if bgm_rows and len(bgm_rows[0]) > 2 else ''):
                                fails.append('BGM 换曲拦阻：参考音轨几乎无对白（纯音乐），原则上应直接沿用原片 BGM，不得随意换曲；确需换曲须写明禁用/杂音/对白依据')
                    except Exception:
                        pass
            # 检查成片确有音轨
            if final:
                _ar = subprocess.run([FF, '-i', str(final[0])], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if 'Audio:' not in _ar.stderr.decode('utf-8', 'ignore'):
                    fails.append('成片视频缺少音轨（无 Audio 流），不得交付静音成片')
            # 转场稳定性防回弹/防狂闪硬检（2026-12-01）：拦截切镜后高频缩放回弹(>20%且≥4处)或高频白闪(≥6处)
            if final and '--waive-stability' not in sys.argv:
                _at = pathlib.Path(__file__).resolve().parent / 'analyze_transitions.py'
                if _at.is_file():
                    try:
                        import json as _json
                        _sr = subprocess.run(
                            [sys.executable, str(_at), '--audit', str(final[0])],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90
                        )
                        if _sr.returncode == 0 and _sr.stdout:
                            _sd = _json.loads(_sr.stdout.decode('utf-8', 'ignore'))
                            _tc = max(1, int(_sd.get('total_cuts', 0)))
                            _bc = int(_sd.get('bounce_cuts', 0))
                            _wc = int(_sd.get('wobble_cuts', 0))
                            _fc = int(_sd.get('flash_cuts', 0))
                            if _bc >= 4 and (_bc / _tc) >= 0.20:
                                fails.append(
                                    f'转场稳定性硬门槛：成片检出 {_bc}/{_tc}（{_bc/_tc:.0%}）处切镜缩放回弹（先放大再缩小）。'
                                    f'请移除全局 optical/CAMERA_MOVES 假晃动，改用 analyze_transitions.py + render_helpers.apply_cut_transition 零回弹引擎（用户明确特批才可加 --waive-stability）'
                                )
                            elif _bc >= 2:
                                warns.append(f'转场稳定性提示：检出 {_bc}/{_tc} 处轻微缩放变化，建议抽查对应切点是否有多余回缩')
                            if _fc >= 6:
                                fails.append(
                                    f'转场稳定性硬门槛：成片检出 {_fc} 处切镜高频白闪（一闪一闪）。请移除多余 EXPOSURE/LIGHT_BRIDGES 白闪层（用户明确特批才可加 --waive-stability）'
                                )
                            if _wc >= 10 and (_wc / _tc) >= 0.25:
                                fails.append(
                                    f'转场稳定性硬门槛：成片检出 {_wc}/{_tc}（{_wc/_tc:.0%}）处切镜整帧旋转晃动。严禁切镜叠加旋转抖动'
                                )
                    except Exception:
                        pass
    fails += self_review(files, light, secs)
    print('交付门检查' + ('（轻量档）' if light else '') + '：', d)
    for w in warns: print('WARN', w)
    for f_ in fails: print('FAIL', f_)
    print('RESULT', 'PASS' if not fails else 'FAIL')
    sys.exit(0 if not fails else 1)


if __name__ == '__main__':
    main()
