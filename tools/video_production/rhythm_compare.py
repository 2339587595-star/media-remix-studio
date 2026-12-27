"""节奏对照：参考片 vs 成片，输出同一时间轴的对照图 + 差异表。
用法：python rhythm_compare.py <参考片> <成片> <输出目录>
      规格卡：python rhythm_compare.py --spec <参考片> <输出目录>  → 规格卡.md、spec.json、规格卡_镜头图.jpg（只分析参考片，开工第一步用） [--align start|scale] [--ref-events a.json] [--final-events b.json]
输出（写入输出目录）：节奏对照表.md、节奏对照图.png、rhythm.json
规格：D:/Users/Lenovo/Documents/ChatGPT/自媒体/AI协作交接/节奏对照规格.md
说明：切点=画面帧间突变；运动强度=帧间平均亮度差；BGM重音=音频频谱通量峰值（含台词/音效，不分离人声）；
      字幕/特效时刻：自动只给“非切点的画面突变峰”候选，字幕出现时刻靠 --*-events 人工/脚本提供（[{"t":秒,"label":"文字"}]）。
"""
import sys, os, re, json, subprocess, pathlib
import numpy as np

FF = (lambda _p: _p if __import__("os").path.exists(_p) else __import__("imageio_ffmpeg").get_ffmpeg_exe())("C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe")
W, H, FPS = 128, 72, 25
SR, NFFT, HOP = 22050, 1024, 441  # 441=20ms


def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def duration(p):
    r = run([FF, "-i", str(p)])
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr.decode("utf-8", "ignore"))
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


def frames(p):
    r = run([FF, "-v", "error", "-i", str(p), "-vf", f"fps={FPS},scale={W}:{H}", "-pix_fmt", "gray", "-f", "rawvideo", "-"])
    a = np.frombuffer(r.stdout, np.uint8)
    n = a.size // (W * H)
    return a[: n * W * H].reshape(n, H, W).astype(np.float32)


def audio(p):
    r = run([FF, "-v", "error", "-i", str(p), "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"])
    a = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768
    return a


def detect(fr):
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))  # d[i]: 帧i->i+1
    d = np.concatenate([[0.0], d])  # d[i]: 帧i-1->i
    cuts = []
    for i in range(1, len(d)):
        lo, hi = max(0, i - 6), min(len(d), i + 7)
        nb = np.delete(d[lo:hi], i - lo)
        base = np.median(nb) if len(nb) else 0
        if d[i] > 14 and d[i] > 3.0 * base + 6:
            if not cuts or i - cuts[-1] > 3:
                cuts.append(i)
    motion = d.copy()
    for c in cuts:
        motion[c] = (motion[c - 1] + motion[min(c + 1, len(d) - 1)]) / 2
    return np.array(cuts) / FPS, motion


def smooth(x, n):
    k = np.ones(n) / n
    return np.convolve(x, k, mode="same")


def onsets(a):
    if a.size < NFFT * 2:
        return np.array([]), np.array([]), np.array([])
    win = np.hanning(NFFT)
    nfr = 1 + (a.size - NFFT) // HOP
    idx = np.arange(NFFT)[None, :] + HOP * np.arange(nfr)[:, None]
    S = np.abs(np.fft.rfft(a[idx] * win, axis=1))
    S = np.log1p(S * 20)
    flux = np.maximum(0, np.diff(S, axis=0)).sum(axis=1)
    flux = np.concatenate([[0], flux])
    env = smooth(flux, 3)
    t = np.arange(len(env)) * HOP / SR
    w = int(0.5 * SR / HOP)
    peaks = []
    for i in range(2, len(env) - 2):
        lo, hi = max(0, i - w), min(len(env), i + w + 1)
        if env[i] == env[lo:hi].max() and env[i] > env[lo:hi].mean() + 1.2 * env[lo:hi].std() and env[i] > 0.15 * env.max():
            if not peaks or t[i] - peaks[-1] > 0.12:
                peaks.append(t[i])
    return np.array(peaks), t, env


def effect_peaks(motion, cuts):
    """非切点的画面突变峰：运动强度明显高于局部背景，且离切点>0.2秒。"""
    s = smooth(motion, 5)
    thr = np.percentile(s, 90)
    out = []
    for i in range(3, len(s) - 3):
        if s[i] == s[i - 3 : i + 4].max() and s[i] > max(thr, 4.0):
            t = i / FPS
            if len(cuts) and np.min(np.abs(cuts - t)) < 0.2:
                continue
            if not out or t - out[-1] > 0.5:
                out.append(t)
    return np.array(out)


def analyse(p, ev_path=None):
    dur = duration(p)
    fr = frames(p)
    cuts, motion = detect(fr)
    a = audio(p)
    ons, t_env, env = onsets(a)
    edges = np.concatenate([[0], cuts, [len(fr) / FPS]])
    shots = np.diff(edges)
    hit = 0
    for c in cuts:
        if len(ons) and np.min(np.abs(ons - c)) <= 0.10:
            hit += 1
    events = json.load(open(ev_path, encoding="utf-8")) if ev_path else None
    return dict(dur=dur, cuts=cuts, shots=shots, motion=motion, onsets=ons, t_env=t_env, env=env,
                fx=effect_peaks(motion, cuts), hit=hit, events=events, has_audio=a.size > 0)


def win_stats(r, step, total):
    rows = []
    t = 0.0
    while t < total - 1e-6:
        e = min(t + step, total)
        c = int(((r["cuts"] >= t) & (r["cuts"] < e)).sum())
        m = r["motion"][int(t * FPS): int(e * FPS)]
        o = int(((r["onsets"] >= t) & (r["onsets"] < e)).sum())
        rows.append((t, e, c, float(m.mean()) if m.size else 0.0, o))
        t = e
    return rows


def pair_cuts(a, b, tol):
    """贪心配对：参考切点→最近的成片切点（容差tol秒）。"""
    used, pairs = set(), []
    for x in a:
        if not len(b):
            pairs.append((x, None)); continue
        d = np.abs(b - x)
        j = int(np.argmin(d))
        if d[j] <= tol and j not in used:
            used.add(j); pairs.append((x, b[j]))
        else:
            pairs.append((x, None))
    return pairs


def plot(R, F, out, align_note):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    T = max(R["x"], F["x"])
    fig, ax = plt.subplots(4, 1, figsize=(14, 9), sharex=True)
    for k, (r, name, col) in enumerate([(R, "参考", "#2b6cb0"), (F, "成片", "#c05621")]):
        y = 1 - k
        edges = np.concatenate([[0], r["cx"], [r["x"]]])
        for i in range(len(edges) - 1):
            ax[0].barh(y, edges[i + 1] - edges[i], left=edges[i], height=0.8, color=col, alpha=0.35 + 0.35 * (i % 2), edgecolor="white")
        ax[0].text(-0.01 * T, y, name, ha="right", va="center")
    ax[0].set_yticks([]); ax[0].set_title(f"镜头时长序列（每格一镜）　{align_note}")
    for r, name, col in [(R, "参考", "#2b6cb0"), (F, "成片", "#c05621")]:
        m = smooth(r["motion"], 12)
        ax[1].plot(np.arange(len(m)) / FPS * r["sc"], m, color=col, label=name)
    ax[1].set_title("画面运动强度（帧间亮度差，0.5秒平滑）"); ax[1].legend(loc="upper right")
    for r, name, col, off in [(R, "参考", "#2b6cb0", 1), (F, "成片", "#c05621", 0)]:
        if len(r["env"]):
            e = r["env"] / (r["env"].max() + 1e-9)
            ax[2].plot(r["t_env"] * r["sc"], e * 0.9 + off, color=col, lw=0.6)
        ax[2].vlines(r["cx"], off, off + 0.95, color="k", lw=0.8)
        ax[2].plot(r["ox"], [off + 0.97] * len(r["ox"]), "v", color=col, ms=5)
    ax[2].set_yticks([0.5, 1.5]); ax[2].set_yticklabels(["成片", "参考"])
    ax[2].set_title("BGM/音频重音（▼）与切点（黑线）对位")
    for r, name, col, off in [(R, "参考", "#2b6cb0", 1), (F, "成片", "#c05621", 0)]:
        ax[3].plot(r["fxx"], [off] * len(r["fxx"]), "o", color=col, label=f"{name} 非切点突变峰")
        ev = r.get("evx") or []
        for t, lab in ev:
            ax[3].plot([t], [off + 0.3], "s", color=col)
            ax[3].text(t, off + 0.4, lab[:6], fontsize=7, rotation=45, color=col)
    ax[3].set_yticks([0, 1]); ax[3].set_yticklabels(["成片", "参考"]); ax[3].set_ylim(-0.5, 2)
    ax[3].set_title("字幕/特效出现时刻（○自动突变峰，□人工提供的事件）"); ax[3].set_xlabel("秒"); ax[3].set_xlim(0, T)
    fig.tight_layout(); fig.savefig(out, dpi=110); plt.close(fig)


def audio_xray(video_path, dur):
    """开工自动做音频透视：本地 openai-whisper (small.pt, RTX GPU/CPU) 带时间戳转写参考台词与歌词 + 驱动类型初判。"""
    segs = []
    err = None
    try:
        r = run([FF, "-v", "error", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"])
        pcm = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768.0
        if pcm.size > 1600:
            import torch, whisper
            dev = "cuda" if torch.cuda.is_available() else "cpu"
            model = whisper.load_model("small", device=dev)
            res = model.transcribe(pcm, language="zh", fp16=(dev == "cuda"), condition_on_previous_text=False, verbose=False)
            _hallu = ("字幕by", "请不吝点赞", "感谢观看", "订阅本频道", "Amara.org", "优优独播", "明镜与点点")
            for s in res.get("segments") or []:
                txt = (s.get("text") or "").strip()
                if txt and float(s.get("no_speech_prob", 0.0)) < 0.80 and not any(h in txt for h in _hallu):
                    segs.append(dict(start=round(float(s["start"]), 2), end=round(float(s["end"]), 2), text=txt))
    except Exception as e:
        err = str(e)[:120]

    speech_sec = sum(max(0.0, s["end"] - s["start"]) for s in segs)
    ratio = (speech_sec / dur) if dur > 0 else 0.0
    if len(segs) >= 2 or ratio >= 0.22:
        hint = f"检测到明显语音/歌词（共 {len(segs)} 句，占时长 {ratio:.0%}）：开工必须核清是【台词串联】还是【歌词串联】，按需先读对应方法卡再选镜！"
    elif len(segs) == 1:
        hint = f"检测到 1 句短语音（占时长 {ratio:.0%}）：核清是否为关键开场/转折台词或演唱钩子。"
    else:
        hint = "语音/歌词占比极低（约 0%）：偏向【纯音乐卡点 / 画面与转场主导】，重点对齐鼓点重音与转场起止帧。"
    return dict(segments=segs, speech_sec=round(speech_sec, 2), speech_ratio=round(ratio, 3), hint=hint, error=err)


def make_spec(ref, out):
    """只分析参考片，生成《规格卡》：自动给骨架数字、音频透视卡和镜头图，窗口再补类型、槽位、特效清单、内容映射。"""
    from PIL import Image, ImageDraw, ImageFont
    R = analyse(ref)
    xray = audio_xray(ref, R["dur"])
    n = len(R["shots"]); edges = np.concatenate([[0], R["cuts"], [R["dur"]]])
    mot = R["motion"]
    rows = []
    for i in range(n):
        s, e = float(edges[i]), float(edges[i + 1])
        m = mot[int(s * FPS): max(int(e * FPS), int(s * FPS) + 1)]
        o = int(((R["onsets"] >= s) & (R["onsets"] < e)).sum())
        rows.append(dict(i=i + 1, start=round(s, 2), end=round(e, 2), dur=round(e - s, 2), motion=round(float(m.mean()) if m.size else 0, 1), onsets=o))
    # 每镜中间帧图
    out.mkdir(parents=True, exist_ok=True)
    tw = 240
    thumbs = []
    for r in rows[:48]:
        tmid = (r["start"] + r["end"]) / 2
        raw = run([FF, "-v", "error", "-ss", f"{tmid:.3f}", "-i", str(ref), "-frames:v", "1", "-vf", f"scale={tw}:-2", "-f", "image2pipe", "-vcodec", "png", "-"]).stdout
        try:
            import io; thumbs.append(Image.open(io.BytesIO(raw)).convert("RGB"))
        except Exception:
            thumbs.append(Image.new("RGB", (tw, 135), (40, 40, 40)))
    if thumbs:
        th = max(x.size[1] for x in thumbs); cols = 6; rws = (len(thumbs) + cols - 1) // cols
        S = Image.new("RGB", (cols * tw, rws * (th + 16)), (20, 20, 20)); d = ImageDraw.Draw(S)
        try: f = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 13)
        except Exception: f = None
        for k, im in enumerate(thumbs):
            x, y = (k % cols) * tw, (k // cols) * (th + 16)
            S.paste(im, (x, y + 16)); d.text((x + 3, y + 1), f"#{rows[k]['i']}  {rows[k]['start']:.2f}-{rows[k]['end']:.2f}s", fill=(255, 220, 120), font=f)
        S.save(out / "规格卡_镜头图.jpg", quality=80)
    ws = win_stats(R, 5.0, R["dur"])
    avg_motion = float(mot.mean())
    hit_rate = (R["hit"] / len(R["cuts"])) if len(R["cuts"]) else 0.0
    L = ["# 规格卡（开工只读这一页）", "",
         f"参考：`{ref}`　时长 {R['dur']:.2f}s　切点 {len(R['cuts'])}　镜头 {n}　平均镜长 {R['shots'].mean():.2f}s　平均运动强度 {avg_motion:.2f}　音频重音 {len(R['onsets'])}　切点落在重音±0.1s内 {R['hit']}/{len(R['cuts'])}（{hit_rate:.0%}）　非切点突变峰（特效候选）{len(R['fx'])}", "",
         "> 自动部分由 `rhythm_compare.py --spec` 生成；下面「窗口填写」的栏目由制作窗口看完镜头图和参考后补。切点=画面帧间突变（溶解检不出）；重音=频谱通量；AI 不判断听感。", "",
         "## 0 任务清单（开工先看；完成一项勾一项，**勾之前必须写证据路径或数字**，没有证据不许勾）",
         "| # | 步骤 | 完成标准（要有证据） | 状态 | 证据（文件路径/数字） |", "| --- | --- | --- | --- | --- |",
         "| 1 | 补完本规格卡第4节 | 4.1类型、4.2特效清单、4.3声音与文字、4.4内容映射、4.5难度级别都填了，每镜功能和槽位都填了 | ☐ |  |",
         "| 2 | 选镜编排板 | 每个关键位比较≥5个候选（场景/集数与动作类型至少一项≥3），人物身份和时期已核实，写进 选镜编排板.md | ☐ |  |",
         "| 3 | 小样 | 只验证最难的机制；与参考并排看过，写下差距 | ☐ |  |",
         "| 4 | 成品骨架对齐 | 运行 rhythm_compare 对照表：运动强度和切点对应率达到本卡第1节门槛 | ☐ |  |",
         "| 5 | 自查记录 | 一句话说清这版多了什么；用户原话逐条回应；与参考并排差距 | ☐ |  |",
         "| 6 | 交付门 | check_delivery.py 输出 RESULT PASS | ☐ |  |",
         "| 7 | 交给用户 | 成片、参考原片、1x并排三个视频已发，第一句说清是什么、多长 | ☐ |  |",
         "| 8 | 验收后沉淀 | 方法卡、作品页、本规格卡+成品配对入库，废稿进回收站 | ☐ |  |", "",
         "## 1 交付硬门槛（对标复刻必须达到，交付门会检查）",
         f"- 成片平均运动强度 ≥ {avg_motion*0.7:.2f}（参考的70%）；参考切点在成片±0.3s内有对应切点的比例 ≥ 80%（约 {int(np.ceil(len(R['cuts'])*0.8))}/{len(R['cuts'])} 个）。",
         f"- 若沿用同曲 BGM，音频包络偏移须 ≤ ±150ms（用 `render_helpers.find_audio_offset` 自动算精确入点）；有字幕/旁注默认用 `render_helpers.draw_caption_fade` 带淡入淡出。",
         f"- 建议成片切点数 {int(len(R['cuts'])*0.7)}–{int(len(R['cuts'])*1.4)}；时长与参考一致或写明原因。", "",
         "## 1.5 音频透视卡（自动转写｜开工第一眼听清台词/歌词串联与 BGM 节拍）",
         f"- **自动判定提示**：{xray['hint']}",
         f"- **参考音轨状态**：语音占比 {xray['speech_ratio']:.0%}（{xray['speech_sec']:.1f}s / {R['dur']:.1f}s）；音频重音 {len(R['onsets'])} 个；若混有别剧台词严禁人声分离，须找干净同曲并用 `render_helpers.find_audio_offset` 对齐入点。",
         "| 起(s) | 止(s) | 自动识别语音/歌词（供判定台词串联或歌词串联） |", "| --- | --- | --- |"]
    if xray["segments"]:
        for sg in xray["segments"][:25]:
            L.append(f"| {sg['start']:.2f} | {sg['end']:.2f} | {sg['text'].replace('|', '/')} |")
    else:
        L.append("| — | — | 未检出明显人声（偏向纯音乐或纯器乐，仍请人工核实） |")
    L += ["",
         "## 2 骨架：每镜表（把这张表当时间线骨架，同样的切点时间，换成我们的镜头）",
         "| # | 起 | 止 | 长 | 运动强度 | 重音数 | **功能**（窗口填：开场钩子/铺垫/动作/反应/高潮/收） | **槽位要求**（人物·动作·景别·情绪） | **我们的内容**（选用镜头 集/秒） |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        L.append(f"| {r['i']} | {r['start']:.2f} | {r['end']:.2f} | {r['dur']:.2f} | {r['motion']} | {r['onsets']} |  |  |  |")
    L += ["", "镜头图：`规格卡_镜头图.jpg`（每镜取中间一帧，编号对应上表）。", "",
          "## 3 每5秒窗口（切点数 / 运动强度 / 重音数）", "| 窗口 | 切点 | 运动强度 | 重音 |", "| --- | --- | --- | --- |"]
    for (t0, t1, c, m, o) in ws: L.append(f"| {t0:.0f}–{t1:.0f}s | {c} | {m:.1f} | {o} |")
    L += ["", f"重音时刻(s)：{', '.join(f'{x:.2f}' for x in R['onsets']) or '无'}",
          f"非切点突变峰（特效/字幕候选，s）：{', '.join(f'{x:.2f}' for x in R['fx']) or '无'}", "",
          "## 4 窗口填写",
          "**4.1 类型**（可多选）：□ 卡点型 □ 特效型（分屏/几何/转场/先入） □ 备注型 □ 台词叠压型 □ 歌词字幕型 □ 日常治愈型 □ 其他：",
          "**类型 → 必须对齐的指标**：卡点＝切点落在重音的比例和切点数；特效＝特效的分层顺序和时序、运动强度；备注＝备注数量、位置、字大小、语气；台词叠压＝台词出现时间、整句；歌词字幕＝每句落在乐句上、字样式；日常治愈＝镜长、节奏、色调。",
          "**4.2 特效机制清单**（先分清每条属于哪类：视觉特效（火焰、法术、内力光，多为原剧自带，不学不搬）/转场/剪辑节奏/合成与包装；只学后三类，用得上才用）：| 效果 | 类别（视觉特效/转场/剪辑节奏/合成与包装） | 参考哪几秒 | 怎么做（一句话） | 用哪张方法卡/脚本 |", "| --- | --- | --- | --- | --- |", "|  |  |  |  |  |",
          "**4.3 声音与文字**：音乐设计（原片音乐、是否去人声/说唱、换曲依据，听感写待用户听）；台词（是否剧中原话、出现秒数）；备注/字幕（出现秒数、字数、位置、语气）。**歌词/字幕逐句表**（人工看镜头图和参考片填）：| 秒数 | 文字 | 来源（剧中原话/歌词） | 对应画面 |", "| --- | --- | --- | --- |", "|  |  |  |  |",
          "**4.4 内容映射（创意在这里）**：这次我们放什么人物/事件/情绪，每个关键槽位 ≥3 个候选想法，选哪个、为什么。",
          "**4.5 难度级别**：□ 复刻（骨架不动只换素材） □ 变体（同机制换主题/排序，写明改了什么）。创新机制需用户同意。"]
    (out / "规格卡.md").write_text("\n".join(L), encoding="utf-8")
    json.dump(dict(ref=str(ref), dur=R["dur"], cuts=[float(x) for x in R["cuts"]], shots=rows, onsets=[float(x) for x in R["onsets"]], fx=[float(x) for x in R["fx"]], avg_motion=avg_motion, hit=R["hit"], audio_xray=xray), open(out / "spec.json", "w", encoding="utf-8"), ensure_ascii=False)
    print("OK", out / "规格卡.md", "镜头", n, "语音句", len(xray["segments"]))


def main():
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    a = sys.argv[1:]
    if a and a[0] == "--spec":
        if len(a) < 3: print(__doc__); sys.exit(2)
        make_spec(a[1], pathlib.Path(a[2])); return
    if len(a) < 3: print(__doc__); sys.exit(2)
    ref, fin, out = a[0], a[1], pathlib.Path(a[2])
    opt = lambda k: a[a.index(k) + 1] if k in a else None
    align = opt("--align") or "start"
    out.mkdir(parents=True, exist_ok=True)
    R, F = analyse(ref, opt("--ref-events")), analyse(fin, opt("--final-events"))
    sc_f = R["dur"] / F["dur"] if align == "scale" and F["dur"] else 1.0
    for r, sc in ((R, 1.0), (F, sc_f)):
        r["sc"] = sc; r["x"] = r["dur"] * sc
        r["cx"] = r["cuts"] * sc; r["ox"] = r["onsets"] * sc; r["fxx"] = r["fx"] * sc
        r["evx"] = [(e["t"] * sc, e.get("label", "")) for e in (r["events"] or [])]
    note = "（成片按参考时长等比缩放）" if align == "scale" else "（两片从0秒对齐，绝对秒）"
    plot(R, F, out / "节奏对照图.png", note)
    step = 5.0
    total = max(R["x"], F["x"])
    ws_r, ws_f = win_stats({**R, "cuts": R["cx"], "onsets": R["ox"]}, step, total), win_stats({**F, "cuts": F["cx"], "onsets": F["ox"]}, step, total)
    pairs = pair_cuts(R["cx"], F["cx"], 0.3)
    matched = sum(1 for _, y in pairs if y is not None)
    rate = lambda r: (r["hit"] / len(r["cuts"])) if len(r["cuts"]) else float("nan")
    flags = []
    cr = len(F["cuts"]) / max(1, len(R["cuts"]))
    if not 0.7 <= cr <= 1.4: flags.append(f"切点数比 成片/参考={cr:.2f}（超出0.7–1.4）")
    sr = (F["shots"].mean() / R["shots"].mean()) if len(R["shots"]) and len(F["shots"]) else 1
    if not 0.7 <= sr <= 1.4: flags.append(f"平均镜长比 成片/参考={sr:.2f}（超出0.7–1.4）")
    if R["has_audio"] and F["has_audio"] and rate(F) + 0.2 < rate(R): flags.append(f"切点对上重音比例 成片{rate(F):.0%} 低于参考{rate(R):.0%}超过20个百分点")
    # 音频包络同步检测（测量成片与参考 BGM 错拍偏移）
    audio_sync = dict(lag_ms=0.0, corr=0.0, same_track_likely=False)
    try:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import render_helpers as _rh
        audio_sync = _rh.measure_audio_sync(ref, fin)
    except Exception:
        pass
    if audio_sync.get("same_track_likely") and abs(audio_sync.get("lag_ms", 0.0)) > 150.0:
        flags.append(f"BGM音频包络错拍偏移 {audio_sync['lag_ms']:+.0f}ms（超±150ms，相关度 {audio_sync['corr']:.2f}），请用 render_helpers.find_audio_offset 重对齐入点")
    for (t0, t1, c1, m1, o1), (_, _, c2, m2, o2) in zip(ws_r, ws_f):
        if abs(c1 - c2) >= 3: flags.append(f"{t0:.0f}–{t1:.0f}s 切点数 参考{c1}/成片{c2} 相差≥3")
        if m1 > 0.5 and (m2 / m1 < 0.5 or m2 / m1 > 2.0): flags.append(f"{t0:.0f}–{t1:.0f}s 运动强度 参考{m1:.1f}/成片{m2:.1f} 相差超2倍")
    L = [f"# 节奏对照表", "",
         f"参考：`{ref}`（{R['dur']:.2f}s）　成片：`{fin}`（{F['dur']:.2f}s）　对齐方式：{'成片等比缩放到参考时长' if align=='scale' else '从0秒对齐，绝对秒'}　容差：切点配对0.3s，重音对位0.1s", "",
         "> 自动检测：切点=帧间突变（溶解/淡入淡出检不出，需人工补记）；重音=音频频谱通量（含台词与音效，未分离人声）；AI不能判断听感，重音对位只说明时间关系。", "",
         "## 1 总览", "| 指标 | 参考 | 成片 |", "| --- | --- | --- |",
         f"| 时长(s) | {R['dur']:.2f} | {F['dur']:.2f} |",
         f"| 切点数 | {len(R['cuts'])} | {len(F['cuts'])} |",
         f"| 平均/中位镜长(s) | {R['shots'].mean():.2f} / {np.median(R['shots']):.2f} | {F['shots'].mean():.2f} / {np.median(F['shots']):.2f} |",
         f"| 最短/最长镜(s) | {R['shots'].min():.2f} / {R['shots'].max():.2f} | {F['shots'].min():.2f} / {F['shots'].max():.2f} |",
         f"| 平均运动强度 | {R['motion'].mean():.2f} | {F['motion'].mean():.2f} |",
         f"| 音频重音数 | {len(R['onsets'])} | {len(F['onsets'])} |",
         f"| 切点落在重音±0.1s内 | {R['hit']}/{len(R['cuts'])} ({rate(R):.0%}) | {F['hit']}/{len(F['cuts'])} ({rate(F):.0%}) |",
         f"| 非切点突变峰（特效候选）数 | {len(R['fx'])} | {len(F['fx'])} |",
         f"| 参考切点在成片±0.3s内有对应切点 | — | {matched}/{len(R['cuts'])} |",
         f"| 音轨包络同步（相关度 / 偏移ms） | — | {audio_sync['corr']:.3f} / {audio_sync['lag_ms']:+.0f}ms（{'同曲对齐' if (audio_sync['same_track_likely'] and abs(audio_sync['lag_ms'])<=150) else ('同曲错拍!' if audio_sync['same_track_likely'] else '换曲或低相关')}） |", "",
         "## 2 每5秒窗口对照", "| 窗口(s) | 切点 参考 | 切点 成片 | 运动强度 参考 | 运动强度 成片 | 重音 参考 | 重音 成片 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for (t0, t1, c1, m1, o1), (_, _, c2, m2, o2) in zip(ws_r, ws_f):
        L.append(f"| {t0:.0f}–{t1:.0f} | {c1} | {c2} | {m1:.1f} | {m2:.1f} | {o1} | {o2} |")
    L += ["", "## 3 切点时间对照（参考切点 → 成片最近切点）", "| 序 | 参考切点(s) | 成片对应切点(s) | 差(s) |", "| --- | --- | --- | --- |"]
    for i, (x, y) in enumerate(pairs, 1):
        L.append(f"| {i} | {x:.2f} | {'—' if y is None else f'{y:.2f}'} | {'—' if y is None else f'{y-x:+.2f}'} |")
    L += ["", "## 4 镜头时长序列(s)", f"- 参考：{', '.join(f'{x:.2f}' for x in R['shots'])}", f"- 成片：{', '.join(f'{x:.2f}' for x in F['shots'])}", "",
          "## 5 特效/字幕出现时刻", f"- 参考 非切点突变峰(s)：{', '.join(f'{x:.2f}' for x in R['fx']) or '无'}", f"- 成片 非切点突变峰(s)：{', '.join(f'{x:.2f}' for x in F['fx']) or '无'}",
          f"- 参考 人工事件：{'; '.join(f'{e['t']:.2f}s {e.get('label','')}' for e in (R['events'] or [])) or '未提供（字幕出现时刻待补）'}",
          f"- 成片 人工事件：{'; '.join(f'{e['t']:.2f}s {e.get('label','')}' for e in (F['events'] or [])) or '未提供（字幕出现时刻待补）'}", "",
          "![节奏对照图](节奏对照图.png)", "",
          "## 6 差异解释（每条自动标出的差异必须逐条答：有意改变 / 素材限制 / 已改正；写“待填”视为未完成）",
          "| 差异 | 解释类别 | 理由与证据 |", "| --- | --- | --- |"]
    L += [f"| {f} | 待填 | 待填 |" for f in flags] or ["| 自动检测未发现超阈值差异 | 无 | 仍须人工复看对照图 |"]
    L += ["", "> 声音/BGM 听感：AI 未听，待用户听。"]
    (out / "节奏对照表.md").write_text("\n".join(L), encoding="utf-8")
    js = {k: {kk: (vv.tolist() if hasattr(vv, "tolist") else vv) for kk, vv in r.items() if kk in ("dur", "cuts", "shots", "onsets", "fx", "hit")} for k, r in (("ref", R), ("final", F))}
    js["audio_sync"] = audio_sync
    json.dump(js, open(out / "rhythm.json", "w", encoding="utf-8"), ensure_ascii=False)
    print("OK", out / "节奏对照表.md", "flags:", len(flags))


if __name__ == "__main__":
    main()
