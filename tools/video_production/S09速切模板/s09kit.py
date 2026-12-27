# -*- coding: utf-8 -*-
"""速切模板核心库（模块化）。默认参数全部取自 S09 逐帧实测，见 S09参数.md。
模块注册在 MODULES；以后补 S04/S05/S01/W08 时各写一个模块函数并在参数.md 里登记来源与自测状态。
"""
import math, subprocess, json
import numpy as np, cv2

def _resolve_ffmpeg():
    import os, shutil
    env = os.environ.get("FFMPEG_BIN")
    if env and os.path.exists(env):
        return env
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

FF = _resolve_ffmpeg()
FPS = 30

# ---------------- S09 实测参数（改这里 = 改默认；每项出处见 S09参数.md） ----------------
S09 = dict(
    bpm=132.5,                 # S09 配乐实测（librosa，打击乐成分）
    flash_beats=0.25,          # 连闪：S09 每张 1/4 拍（实测 3/4 帧交替，≈3.4 帧）
    flash_min_sec=0.22,        # 用户 2026-10-24：连闪太快看不清，每张不少于约 0.25 秒 → 拍长不够时自动翻倍到 1/2 拍、1 拍
    intro_beats=3,             # 用户 2026-10-24：开头先给稳住的人物镜头立住主角（约 1–1.5 秒），清单有“开场”段时生效
    line_duck_db=-4.0,         # 台词段：音乐只轻让（不压没），原声按实际电平放
    white_hold=5,              # 白闪：纯白保持帧数（帧 80–84）
    white_level=(254, 246),    # 白闪 中心/边缘 亮度（原片帧 80–84 平均 249）
    fade_curve=(234, 221, 205, 188, 175, 162, 148, 136, 124, 115, 104, 95, 86, 77, 69, 59, 51, 41, 32, 24, 22),  # 原片帧 85–105 平均亮度
    star_curve=(242, 218, 175, 128, 88, 58, 38, 24, 14, 8, 4, 2, 1, 1, 0, 0),  # 原片帧 489–504 平均亮度
    white_lead=0.8,            # 白闪比拍点提前帧数（原片帧 80 vs 拍点 80.8）
    land_lead=0.3,             # 滑入落定比拍点提前帧数（26 次实测平均）
    fade_beats=2.0,            # 白闪那一拍 → 第一次滑入落定，共 2 拍（帧 80 → 108）
    fade_edge_ratio=0.88,      # 渐暗时边缘/中心亮度比（暗角）
    fade_floor=16,             # 渐暗末端中心亮度（帧 104–105）
    # 滑入 4 帧：(该帧末进度, 快门占比, 填充) —— 自测 v2 按原片 105–108、119–122 等逐帧校准
    #   帧0 实心卡片角（角尖约到画面 20%,30%）；帧1 实心卡片约到 45%,55%；帧2 镜像铺满+整段方向重模糊；帧3 落定清晰
    slide_frames=((0.22, 0.15, "card"), (0.47, 0.15, "card"), (0.95, 0.5, "fill"), (1.0, 0.0, "card")),
    slide_frames3=((0.35, 0.15, "card"), (0.95, 0.5, "fill"), (1.0, 0.0, "card")),
    slide_offset=(1.0, 0.85),  # 起点在画外：横向 1 个画宽、纵向 0.85 个画高（卡片走向略偏横）
    slide_tilt=0.0,            # 入场倾角（度），自测择优后填
    slide_overshoot=0.0,       # 落位过冲：实测无
    shot_beats=1.0,            # 高速段：一拍一镜（落定帧压拍）
    push_in=0.0,               # 镜内推近：S09 未加（镜内运动来自原片）
    end_beats=1.0,             # 收尾镜：一拍（帧 476 落定 → 489 星芒）
    star_frames=16,            # 星芒：1 帧全白 + 衰减到黑
    star_color=(255, 205, 120),  # BGR，偏青蓝
    tail_black=6,              # 星芒后黑场帧数
    first_dir="TL",            # 第一次滑入方向；之后左上/右上交替
)

# ---------------- 取帧：统一 30fps，缩放 + 取景（去底部硬字幕） ----------------
class Source:
    def __init__(self, path, t0, dur, W, H, zoom=None, anchor=(0.5, 0.1)):
        self.t0 = t0
        info = subprocess.run([FF, "-i", path], capture_output=True, text=True, errors="ignore").stderr
        import re
        m = re.search(r"Video:.*?(\d{3,5})x(\d{3,5})", info); sw, sh = (int(m.group(1)), int(m.group(2))) if m else (1920, 1080)
        if zoom is None: zoom = 1.2 if sh < 700 else 1.0   # 小体积 1080x606 片源底部 86–93% 有硬字幕，默认放大 1.2 靠上取景
        # 先等比铺满 16:9，再按 zoom 取窗
        cw, ch = sw / zoom, sw / zoom * 9 / 16
        if ch > sh: ch = sh / zoom; cw = ch * 16 / 9
        x0 = (sw - cw) * anchor[0]; y0 = (sh - ch) * anchor[1]
        vf = f"fps=30,crop={int(cw)}:{int(ch)}:{int(x0)}:{int(y0)},scale={W}:{H}:flags=lanczos"
        raw = subprocess.run([FF, "-v", "error", "-ss", f"{max(t0,0):.3f}", "-i", path, "-t", f"{dur:.3f}", "-vf", vf,
                              "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
        self.fr = np.frombuffer(raw, np.uint8)[: len(raw) // (W * H * 3) * W * H * 3].reshape(-1, H, W, 3)
        if len(self.fr) == 0: raise RuntimeError(f"取不到帧：{path} @ {t0}")
    def at(self, t):
        i = int(round((t - self.t0) * FPS)); return self.fr[int(np.clip(i, 0, len(self.fr) - 1))].astype(np.float32)

# ---------------- 模块 ----------------
def _place(img, d, p, W, H, tilt, off_xy, border=cv2.BORDER_CONSTANT):
    sx = -1 if d == "TL" else 1; off = 1 - p
    M = cv2.getRotationMatrix2D((W / 2, H / 2), (-tilt if d == "TL" else tilt) * off, 1.0)
    M[0, 2] += sx * W * off_xy[0] * off; M[1, 2] += -H * off_xy[1] * off
    lay = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=border, borderValue=0)
    if border != cv2.BORDER_CONSTANT: return lay, np.ones((H, W), np.float32)
    m = cv2.warpAffine(np.ones((H, W), np.float32), M, (W, H), flags=cv2.INTER_LINEAR, borderValue=0)
    return lay, m

def s09_slide(bg, img, d, j, P, n_frames=4):
    """S09 斜角滑入第 j 帧（0..n-1）。bg=上一镜当前帧（照常播放），img=本镜当前帧"""
    fr = P["slide_frames"] if n_frames == 4 else P["slide_frames3"]
    H, W = img.shape[:2]
    b, shut, mode = fr[j]; a0 = fr[j - 1][0] if j > 0 else 0.0; a = b - (b - a0) * shut
    border = cv2.BORDER_REFLECT if mode == "fill" else cv2.BORDER_CONSTANT
    sub = max(1, int(abs(b - a) * 80))
    acc = np.zeros_like(img); am = np.zeros((H, W), np.float32)
    for k in range(sub):
        q = a + (b - a) * (k + .5) / sub if sub > 1 else b
        lay, m = _place(img, d, q, W, H, P["slide_tilt"], P["slide_offset"], border); acc += lay * m[..., None]; am += m
    am_n = am / sub
    lay = acc / np.maximum(am, 1e-4)[..., None]
    return bg * (1 - am_n[..., None]) + lay * am_n[..., None]

def _vig(W, H):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
    return r
def s09_white(k, n_fade, P, W, H):
    """白闪第 k 帧：前 white_hold 帧纯白，之后 n_fade 帧按原片实测亮度曲线渐暗（带暗角）"""
    r = _vig(W, H); shape = 1 - (1 - P["fade_edge_ratio"]) * r ** 2
    if k < P["white_hold"]:
        c, e = P["white_level"]; v = c - (c - e) * r ** 2
    else:
        cur = np.array(P["fade_curve"], np.float32); q = (k - P["white_hold"]) / max(1, n_fade - 1) * (len(cur) - 1)
        m = float(np.interp(min(q, len(cur) - 1), np.arange(len(cur)), cur))
        v = shape * m / shape.mean()
    return np.repeat(np.clip(v, 0, 255)[..., None], 3, 2).astype(np.float32)

_SS = {}
def _star_size(k, P):
    """按原片星芒亮度曲线二分出每帧星芒大小（在 320x180 上算一次后缓存）"""
    key = (k, tuple(P["star_curve"]))
    if key in _SS: return _SS[key]
    tgt = P["star_curve"][min(k, len(P["star_curve"]) - 1)]
    lo, hi = 1e-3, 8.0
    for _ in range(22):
        mid = (lo * hi) ** .5
        if _star_img(mid, P, 320, 180).mean() < tgt: lo = mid
        else: hi = mid
    _SS[key] = (lo * hi) ** .5; return _SS[key]

def _star_img(s, P, W, H):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); cx, cy = W / 2, H * .5
    R = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) + 1e-3; TH = np.arctan2(yy - cy, xx - cx)
    core = np.exp(-(R / (W * .30 * s + 1)) ** 2) * 1.5 + np.exp(-(R / (W * .07 * s + .5)) ** 2) * 2.2
    rng = np.random.default_rng(9); ang = np.r_[np.sort(rng.uniform(0, np.pi, 12)), 0, np.pi / 2]
    rays = np.zeros((H, W), np.float32)
    for i, a in enumerate(ang):
        dth = np.abs(np.angle(np.exp(1j * 2 * (TH - a)))) / 2
        rays += np.exp(-(dth / (0.006 if i >= 12 else 0.010)) ** 2) * np.exp(-R / (W * .33 * s + 2)) * (1.2 if i >= 12 else .7)
    v = core + rays; col = np.array(P["star_color"], np.float32) / 255
    img = np.clip(v[..., None] * col * 255, 0, 255); hot = np.clip(core - 1, 0, 1)[..., None] * 255
    return np.maximum(img, hot)

def s09_star(k, P, W, H, last=None):
    """星芒第 k 帧：0 帧全白（叠在最后一镜上），之后青蓝星芒由大缩成点"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); cx, cy = W / 2, H * .5
    R = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) + 1e-3; TH = np.arctan2(yy - cy, xx - cx)
    if k == 0:
        base = last if last is not None else np.zeros((H, W, 3), np.float32)
        wv = np.clip(1.05 - 0.15 * (R / (W * .6)) ** 2, 0, 1)[..., None]
        return np.clip(base * (1 - wv) + 252 * wv, 0, 255)
    return _star_img(_star_size(k, P), P, W, H)

MODULES = {
    "S09.连闪": "每张 1/4 拍硬切定格；结束后接 S09.白闪",
    "S09.白闪": "白 5 帧 + 线性渐暗到下一次滑入落定，共 2 拍",
    "S09.滑入": "4 帧斜角滑入，左上/右上交替，落定帧压拍，一拍一镜",
    "S09.收尾": "滑入后停 end_beats 拍，下一拍星芒",
    # 待补：S04.速度模糊 / S04.三帧闪 / S05.线稿闪 / S01.动作接动作 / W08.前静后切
}

# ---------------- 节拍 ----------------
def to_wav(path):
    """非 wav（如 Codex 常交的 .m4s/.m4a）先用 ffmpeg 转成同目录旁的临时 wav，librosa 才读得了"""
    import os, tempfile, hashlib
    if path.lower().endswith(".wav"): return path
    h = hashlib.md5((path + str(os.path.getmtime(path))).encode()).hexdigest()[:10]
    out = os.path.join(tempfile.gettempdir(), f"speedcut_{h}.wav")
    if not os.path.exists(out):
        subprocess.run([FF, "-v", "error", "-y", "-i", path, "-ac", "2", "-ar", "44100", out], check=True)
    return out

def beats_from_audio(path, start, dur):
    import librosa
    y, sr = librosa.load(to_wav(path), sr=22050, offset=start, duration=dur)
    _, p = librosa.effects.hpss(y); env = librosa.onset.onset_strength(y=p, sr=sr, hop_length=256)
    tempo, bt = librosa.beat.beat_track(onset_envelope=env, sr=sr, hop_length=256)
    return [float(x) for x in librosa.frames_to_time(bt, sr=sr, hop_length=256)], float(np.atleast_1d(tempo)[0])

def beat_time(beats, x):
    """x 为拍序号（可带小数）；超出已知拍时按平均拍长外推"""
    bl = float(np.median(np.diff(beats))) if len(beats) > 1 else 60 / S09["bpm"]
    i = int(math.floor(x)); f = x - i
    def b(i): return beats[i] if 0 <= i < len(beats) else (beats[-1] + (i - len(beats) + 1) * bl if i >= len(beats) else beats[0] + i * bl)
    return b(i) + f * (b(i + 1) - b(i))

# ---------------- 混音：音乐 + 台词原声 ----------------
def _decode(path, ss, dur, sr=44100):
    raw = subprocess.run([FF, "-v", "error", "-ss", f"{max(ss,0):.3f}", "-t", f"{dur:.3f}", "-i", path, "-vn", "-ac", "2", "-ar", str(sr),
                          "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()

def build_mix(music, start, dur, lines, star_end=None, sr=44100, tail=1.0):
    """music 从 start 起取 dur+tail 秒；lines=[{src,v_in,v_out,at,gain,duck}]：在 at 秒处放原声，音乐在原声期间降 duck dB（带 0.25s 渐变）。
    结尾：星芒结束后音乐再淡出 tail 秒，不在句中硬断。返回临时 wav 路径。"""
    import tempfile, os, soundfile as sf
    n = int((dur + tail) * sr); mus = _decode(music, start, dur + tail, sr)
    if len(mus) < n: mus = np.vstack([mus, np.zeros((n - len(mus), 2), np.float32)])
    mus = mus[:n]; g = np.ones(n, np.float32); voice = np.zeros((n, 2), np.float32)
    for L in lines:
        v = _decode(L["src"], L["v_in"], L["v_out"] - L["v_in"], sr)
        fl = int(0.03 * sr); ramp = np.linspace(0, 1, fl, dtype=np.float32)[:, None]
        if len(v) > 2 * fl: v[:fl] *= ramp; v[-fl:] *= ramp[::-1]
        v *= 10 ** (L["gain"] / 20); a = int(L["at"] * sr); b = min(n, a + len(v))
        if b <= a: continue
        voice[a:b] += v[: b - a]
        r = int(0.25 * sr); d = 10 ** (L["duck"] / 20)
        env = np.ones(n, np.float32); env[max(0, a - r):a] = np.linspace(1, d, a - max(0, a - r)); env[a:b] = d
        e2 = min(n, b + r); env[b:e2] = np.linspace(d, 1, e2 - b); g = np.minimum(g, env)
    out = mus * g[:, None] + voice
    if star_end is not None:
        a = int(star_end * sr); fade = np.ones(n, np.float32); fade[a:] = np.linspace(1, 0, n - a) if n > a else 1
        out *= fade[:, None]; out = out[: n]
    pk = np.abs(out).max()
    if pk > 0.98: out *= 0.98 / pk
    p = os.path.join(tempfile.gettempdir(), f"speedcut_mix_{os.getpid()}.wav"); sf.write(p, out, sr); return p
