# -*- coding: utf-8 -*-
"""速切模板入口：python make.py 镜头清单.json 输出.mp4 [--audio 音频 --audio-start 秒] [--beats 节拍.json] [--bpm 132.5] [--res 1080] [--frames 起,止]
清单格式兼容 AI协作交接/作品/林锦岐·造型速切/交付/镜头清单_v01.json：
  顶层 "镜头": [ {源文件, 入点, 出点, 段落类型(连闪/滑入/收尾), 定格帧?, 建议倍速?, 拍数?, 方向?(左上/右上), 缩放?, 取景?[x,y], 滑入帧数?(4/3)} ]
  可选顶层 "模板参数": {覆盖 s09kit.S09 里的默认值}，"音频": 路径，"音频起点": 秒，"节拍": [秒...]
"""
import sys, json, math, argparse, subprocess
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
import s09kit as K

ap = argparse.ArgumentParser()
ap.add_argument("plan"); ap.add_argument("out")
ap.add_argument("--audio"); ap.add_argument("--audio-start", type=float); ap.add_argument("--beats"); ap.add_argument("--bpm", type=float)
ap.add_argument("--res", type=int, default=1080); ap.add_argument("--frames", help="只渲染输出帧区间 a,b（预览用）")
A = ap.parse_args()
plan = json.load(open(A.plan, encoding="utf-8"))
P = dict(K.S09); P.update(plan.get("模板参数", {}))
H = A.res; W = H * 16 // 9
FPS = K.FPS

# ---------- 节拍 ----------
audio = A.audio or plan.get("音频")
if audio: audio = K.to_wav(audio)   # .m4s/.m4a 等先转 wav
a0 = A.audio_start if A.audio_start is not None else float(plan.get("音频起点", 0))
if A.beats: beats = json.load(open(A.beats, encoding="utf-8"))
elif plan.get("节拍"): beats = plan["节拍"]
elif audio and not A.bpm: beats, bpm = K.beats_from_audio(audio, a0, 60); print(f"音频节拍：{bpm:.1f} BPM，{len(beats)} 拍")
else:
    bl = 60 / (A.bpm or P["bpm"]); beats = [i * bl for i in range(400)]
bt = lambda x: K.beat_time(beats, x)

# ---------- 镜头 ----------
shots = plan["镜头"]
def typ(s):
    m = s.get("模块") or s.get("段落类型", "")
    return "开场" if "开场" in m else "连闪" if "连闪" in m else "收尾" if "收尾" in m else "台词" if "台词" in m else "滑入"
intros = [s for s in shots if typ(s) == "开场"][:1]
flashes = [s for s in shots if typ(s) == "连闪"]
slides = [s for s in shots if typ(s) in ("滑入", "台词", "收尾")]
BL = float(np.median(np.diff(beats[:40]))) if len(beats) > 2 else 60 / P["bpm"]
fb = P["flash_beats"]
while fb * BL < P["flash_min_sec"]: fb *= 2

ev = []   # 时间线：每项 dict(kind, start_frame, end_frame, ...)
n = len(flashes)
ib = float(intros[0].get("拍数", P["intro_beats"])) if intros else 0
if n:
    Bw = math.ceil(ib + n * fb - 1e-6)
    if intros: ev.append(dict(kind="intro", shot=intros[0], t0=bt(Bw - n * fb - ib), t1=bt(Bw - n * fb)))
    for i, s in enumerate(flashes):
        ev.append(dict(kind="flash", shot=s, t0=bt(Bw - (n - i) * fb), t1=bt(Bw - (n - i - 1) * fb)))
    tw = bt(Bw) - P["white_lead"] / FPS; land_b = Bw + P["fade_beats"]
    ev.append(dict(kind="white", t0=tw))
else:
    land_b = 1.0
dirs = ["TL", "TR"] if P["first_dir"] == "TL" else ["TR", "TL"]
for k, s in enumerate(slides):
    d = {"左上": "TL", "右上": "TR"}.get(s.get("方向"), dirs[k % 2])
    nf = int(s.get("滑入帧数", 4))
    dflt = P["end_beats"] if typ(s) == "收尾" else math.ceil((float(s["出点"]) - float(s["入点"])) / BL - 0.2) if typ(s) == "台词" else P["shot_beats"]
    beats_len = float(s.get("拍数", dflt))
    ev.append(dict(kind="slide", shot=s, dir=d, nf=nf, land=bt(land_b) - P["land_lead"] / FPS, land_b=land_b, beats=beats_len))
    land_b += beats_len
ev.append(dict(kind="star", t0=bt(land_b)))

t_start = ev[0]["t0"] if (n or intros) else ev[0]["land"] - 4 / FPS
F = lambda t: int(round((t - t_start) * FPS))
for e in ev:
    if e["kind"] in ("flash", "intro"): e["f0"], e["f1"] = F(e["t0"]), F(e["t1"])
    elif e["kind"] in ("white", "star"): e["f0"] = F(e["t0"])
    else: e["fl"] = F(e["land"]); e["f0"] = e["fl"] - (e["nf"] - 1)
sl = [e for e in ev if e["kind"] == "slide"]
for i, e in enumerate(sl): e["f1"] = sl[i + 1]["f0"] if i + 1 < len(sl) else [x for x in ev if x["kind"] == "star"][0]["f0"]
star = ev[-1]; TOTAL = star["f0"] + P["star_frames"] + (30 if audio else P["tail_black"])   # 有音乐时黑场 1 秒，让音乐淡完
white = next((e for e in ev if e["kind"] == "white"), None)

# ---------- 取源 ----------
def src_of(e):
    s = e["shot"]; sp = float(s.get("建议倍速", s.get("倍速", 1.0)))
    zoom = s.get("缩放"); anc = tuple(s.get("取景", (0.5, 0.1)))
    if e["kind"] == "intro":
        t0 = float(s["入点"]); t1 = float(s["出点"]); f0 = e["f0"]
        e["src"] = K.Source(s["源文件"], t0, t1 - t0 + 0.3, W, H, zoom, anc); e["ts"] = lambda f, f0=f0, t0=t0, t1=t1, sp=sp: min(t1, t0 + (f - f0) / FPS * sp)
    elif e["kind"] == "flash":
        t = float(s.get("定格帧", (s["入点"] + s["出点"]) / 2)); e["src"] = K.Source(s["源文件"], t, 0.2, W, H, zoom, anc); e["ts"] = lambda f: t
    else:
        need = (e["f1"] - e["f0"] + e.get("nf", 4) + 2) / FPS * sp
        avail = float(s["出点"]) - float(s["入点"])
        if need > avail + 1e-3: print(f"提示：{Path(s['源文件']).name} {s['入点']} 需要 {need:.2f}s 源素材，清单只给了 {avail:.2f}s，出点后定格")
        e["src"] = K.Source(s["源文件"], float(s["入点"]), need + 0.3, W, H, zoom, anc)
        f0 = e["fl"] if s.get("入点在落定帧") else e["f0"]; t0 = float(s["入点"]); t1 = float(s["出点"])
        # 出点之后定格，不往后读（防夹镜）；入点在落定帧时，落定前定格在入点
        e["ts"] = lambda f, f0=f0, t0=t0, t1=t1, sp=sp: min(t1, max(t0, t0 + (f - f0) / FPS * sp))
for e in ev:
    if e["kind"] in ("flash", "slide", "intro"): src_of(e)

def shot_img(e, f):
    img = e["src"].at(e["ts"](f))
    pi = float(e["shot"].get("推近", P["push_in"])) if "shot" in e else 0
    if pi and e["kind"] in ("slide", "intro"):
        import cv2
        q = (f - e["f0"]) / max(1, e["f1"] - e["f0"]); M = cv2.getRotationMatrix2D((W / 2, H / 2), 0, 1 + pi * q)
        img = cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REFLECT)
    return img

def render(f):
    if f >= star["f0"]:
        k = f - star["f0"]
        if k >= P["star_frames"]: return np.zeros((H, W, 3), np.float32)
        last = shot_img(sl[-1], f) if k == 0 else None
        return K.s09_star(k, P, W, H, last)
    for e in ev:
        if e["kind"] in ("flash", "intro") and e["f0"] <= f < e["f1"]: return shot_img(e, f)
    first = sl[0]
    if white and white["f0"] <= f < first["f0"]:
        return K.s09_white(f - white["f0"], first["fl"] - white["f0"] - P["white_hold"], P, W, H)
    for i, e in enumerate(sl):
        if e["f0"] <= f < e["f1"]:
            img = shot_img(e, f); j = f - e["f0"]
            if j < e["nf"]:
                if i > 0: bg = shot_img(sl[i - 1], f)
                elif white: bg = K.s09_white(f - white["f0"], first["fl"] - white["f0"] - P["white_hold"], P, W, H)
                else: bg = np.zeros((H, W, 3), np.float32)
                img = K.s09_slide(bg, img, e["dir"], j, P, e["nf"])
            return img
    return np.zeros((H, W, 3), np.float32)

# ---------- 输出 ----------
fa, fb = (0, TOTAL) if not A.frames else map(int, A.frames.split(","))
cmd = [K.FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
if audio:
    mix = K.build_mix(audio, a0 + t_start, TOTAL / FPS - 0.05, [dict(src=e["shot"]["源文件"], v_in=float(e["shot"].get("原声入点", e["shot"]["入点"])),
                      v_out=float(e["shot"].get("原声出点", e["shot"]["出点"])), at=e["f0"] / FPS + (float(e["shot"].get("原声入点", e["shot"]["入点"])) - float(e["shot"]["入点"])) / float(e["shot"].get("建议倍速", 1.0)),
                      gain=float(e["shot"].get("原声增益", 0)), duck=float(e["shot"].get("台词压乐", P["line_duck_db"])))
                      for e in sl if typ(e["shot"]) == "台词"], star_end=(star["f0"] + P["star_frames"]) / FPS, tail=0.05)
    cmd += ["-ss", f"{fa / FPS:.3f}", "-t", f"{(fb - fa) / FPS:.3f}", "-i", mix, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
cmd += ["-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", A.out]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
for f in range(fa, fb): p.stdin.write(np.clip(render(f), 0, 255).astype(np.uint8).tobytes())
p.stdin.close(); p.wait()

# ---------- 时间线 / 源镜账本 ----------
segs = []
for e in ev:
    if e["kind"] not in ("flash", "slide", "intro"): continue
    s = e["shot"]; f1 = e["f1"] + (e.get("nf", 0))
    si = e["ts"](e["f0"]); so = e["ts"](f1) if e["kind"] != "flash" else si + 1 / FPS
    segs.append(dict(id=f"{len(segs)+1:02d}_{s.get('集数','')}_{e['kind']}", asset=s["源文件"], source_in=round(si, 3), source_out=round(so, 3),
                     timeline_in=round(e["f0"] / FPS, 3), timeline_out=round(e["f1"] / FPS, 3), module={"flash": "S09.连闪", "intro": "开场立人", "slide": {"收尾": "S09.收尾", "台词": "台词停顿"}.get(typ(s), "S09.滑入")}[e["kind"]],
                     direction=e.get("dir"), land_frame=e.get("fl")))
meta = dict(fps=FPS, total_frames=TOTAL, white_frame=white["f0"] if white else None, star_frame=star["f0"], audio=audio, audio_start=a0 + t_start, segments=segs)
json.dump(meta, open(Path(A.out).with_suffix(".时间线.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"{A.out}  {TOTAL} 帧 = {TOTAL / FPS:.2f}s  白闪帧 {meta['white_frame']}  星芒帧 {star['f0']}")
