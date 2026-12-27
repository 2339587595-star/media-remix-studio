"""影视二创公共渲染底包（可组合工具｜解决漏淡入淡出、BGM错拍对齐、对白压低与转场生硬）
路径：D:/Users/Lenovo/Documents/ChatGPT/自媒体/work/_工具/影视制作/render_helpers.py

核心能力（任何制作窗口一行 import 即可组合调用，无需重复手写）：
1. draw_caption_fade(...)     : 默认自带平滑 alpha 淡入(0.18s)+淡出(0.20s)、安全区避脸、抗锯齿描边
2. find_audio_offset(...)     : 数学互相关精确寻找干净原曲中与参考片对齐的入点秒数（±0.02s精度）
3. measure_audio_sync(...)    : 测量成片与参考片音轨的节拍包络相关度与错拍延迟（ms）
4. mix_bgm_and_dialogue(...)  : 按精确入点裁剪 BGM、对白出现时平滑自动压低 BGM (ducking)、首尾平滑淡入淡出
5. blend_transition(...)      : 标准丝滑转场（dissolve / flash_white / dip_black / whip_left / whip_right / zoom_in）
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FF = (
    os.environ.get("FFMPEG_BINARY")
    or (
        lambda _p: _p
        if os.path.exists(_p)
        else __import__("imageio_ffmpeg").get_ffmpeg_exe()
    )(
        "C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"
    )
)

DEFAULT_FONTS = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]


def _pick_font(font_path: Optional[str], size_px: int) -> ImageFont.FreeTypeFont:
    cands = ([font_path] if font_path else []) + DEFAULT_FONTS
    for fp in cands:
        if fp and os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, max(12, int(size_px)))
            except Exception:
                continue
    return ImageFont.load_default()


def _smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, float(x)))
    return x * x * (3.0 - 2.0 * x)


def draw_caption_fade(
    frame_bgr: np.ndarray,
    text: str,
    t: float,
    t_start: float,
    t_end: float,
    fade_in: float = 0.18,
    fade_out: float = 0.20,
    pos: str = "bottom",
    y_ratio: Optional[float] = None,
    x_ratio: float = 0.50,
    font_pct: float = 0.048,
    color: Tuple[int, int, int] = (255, 255, 255),
    stroke_color: Tuple[int, int, int] = (0, 0, 0),
    stroke_width: int = 2,
    font_path: Optional[str] = None,
    slide_px: int = 0,
    max_alpha: float = 1.0,
) -> np.ndarray:
    """在 BGR 帧上绘制默认带平滑淡入淡出的抗锯齿中文/英文字幕或旁注。

    Args:
        frame_bgr: OpenCV BGR 图像 (H, W, 3) uint8
        text: 字幕文字（支持 '\\n' 多行）
        t: 当前时间（秒）
        t_start, t_end: 字幕起止时间（秒）
        fade_in, fade_out: 淡入/淡出时长（秒），默认 0.18s / 0.20s，杜绝硬蹦
        pos: 'bottom' | 'top' | 'center' | 'lower_left' | 'upper_left'
        y_ratio: 若指定则覆盖 pos 的垂直位置（0.0~1.0）
        font_pct: 字号占画高比例（默认 4.8%，清晰且不喧宾夺主）
        color, stroke_color: RGB 颜色元组
        slide_px: 可选进场微上移像素（如 10 表示淡入时上移 10px 停稳）
    """
    if not text or t < t_start or t > t_end:
        return frame_bgr

    # Compute smooth alpha envelope
    alpha = 1.0
    if fade_in > 0 and (t - t_start) < fade_in:
        alpha = min(alpha, _smoothstep((t - t_start) / fade_in))
    if fade_out > 0 and (t_end - t) < fade_out:
        alpha = min(alpha, _smoothstep((t_end - t) / fade_out))
    alpha *= max(0.0, min(1.0, max_alpha))
    if alpha <= 0.01:
        return frame_bgr

    H, W = frame_bgr.shape[:2]
    font_px = max(14, int(round(H * font_pct)))
    font = _pick_font(font_path, font_px)

    # Render text onto transparent RGBA canvas
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    lines = text.splitlines()
    line_boxes = [draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_width) for ln in lines]
    line_heights = [(b[3] - b[1]) for b in line_boxes]
    line_widths = [(b[2] - b[0]) for b in line_boxes]
    gap = int(font_px * 0.28)
    total_h = sum(line_heights) + gap * max(0, len(lines) - 1)

    if y_ratio is not None:
        base_y = int(H * y_ratio - total_h / 2)
    elif pos == "top":
        base_y = int(H * 0.10)
    elif pos == "center":
        base_y = int((H - total_h) / 2)
    elif pos == "upper_left":
        base_y = int(H * 0.12)
    elif pos == "lower_left":
        base_y = int(H * 0.84 - total_h)
    else:  # bottom
        base_y = int(H * 0.88 - total_h)

    # Optional subtle slide-in during fade_in
    dy = 0
    if slide_px and fade_in > 0 and (t - t_start) < fade_in:
        dy = int(round(slide_px * (1.0 - _smoothstep((t - t_start) / fade_in))))

    cur_y = max(8, min(H - total_h - 8, base_y + dy))
    a_fill = int(round(255 * alpha))
    a_stroke = int(round(230 * alpha))
    fill_rgba = (color[0], color[1], color[2], a_fill)
    stroke_rgba = (stroke_color[0], stroke_color[1], stroke_color[2], a_stroke)

    for ln, lw, lh in zip(lines, line_widths, line_heights):
        if pos in ("lower_left", "upper_left"):
            x = int(W * 0.06)
        else:
            x = int(round(W * x_ratio - lw / 2))
        x = max(12, min(W - lw - 12, x))
        draw.text(
            (x, cur_y),
            ln,
            font=font,
            fill=fill_rgba,
            stroke_width=stroke_width,
            stroke_fill=stroke_rgba,
        )
        cur_y += lh + gap

    ov = np.array(overlay, dtype=np.float32)
    ov_a = ov[:, :, 3:4] / 255.0
    ov_bgr = ov[:, :, [2, 1, 0]]
    out = frame_bgr.astype(np.float32) * (1.0 - ov_a) + ov_bgr * ov_a
    return np.clip(out, 0, 255).astype(np.uint8)


def _extract_mono_pcm(path: str | Path, sr: int = 16000, max_sec: Optional[float] = None) -> np.ndarray:
    cmd = [FF, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr)]
    if max_sec is not None:
        cmd += ["-t", f"{max_sec:.3f}"]
    cmd += ["-f", "s16le", "-"]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if not r.stdout:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768.0


def _onset_envelope(sig: np.ndarray, sr: int = 16000, hop: int = 320) -> np.ndarray:
    """20ms-hop spectral flux onset envelope (robust against dialogue/EQ differences)."""
    nfft = 1024
    if sig.size < nfft * 2:
        return np.zeros(0, dtype=np.float32)
    win = np.hanning(nfft).astype(np.float32)
    nfr = 1 + (sig.size - nfft) // hop
    idx = np.arange(nfft)[None, :] + hop * np.arange(nfr)[:, None]
    spec = np.abs(np.fft.rfft(sig[idx] * win, axis=1))
    spec = np.log1p(spec * 20.0)
    flux = np.maximum(0.0, np.diff(spec, axis=0)).sum(axis=1)
    flux = np.concatenate([[0.0], flux]).astype(np.float32)
    flux -= flux.mean()
    std = float(flux.std())
    return flux / (std + 1e-8)


def find_audio_offset(
    ref_video: str | Path,
    bgm_audio: str | Path,
    sr: int = 16000,
    max_search_sec: float = 240.0,
) -> dict:
    """在完整干净原曲 bgm_audio 中，精确找出参考视频 ref_video 音乐起点的秒数。

    Returns:
        {"offset_sec": float, "corr": float, "confidence": "high"|"medium"|"low"}
    """
    from scipy.signal import correlate

    hop = 320  # 20ms per frame at 16kHz
    ref_sig = _extract_mono_pcm(ref_video, sr=sr, max_sec=35.0)
    bgm_sig = _extract_mono_pcm(bgm_audio, sr=sr, max_sec=max_search_sec)
    e_ref = _onset_envelope(ref_sig, sr=sr, hop=hop)
    e_bgm = _onset_envelope(bgm_sig, sr=sr, hop=hop)
    if e_ref.size < 25 or e_bgm.size < e_ref.size:
        return {"offset_sec": 0.0, "corr": 0.0, "confidence": "low"}

    cc = correlate(e_bgm, e_ref, mode="valid", method="fft") / float(e_ref.size)
    best_i = int(np.argmax(cc))
    best_c = float(cc[best_i])
    off_sec = round(best_i * hop / sr, 3)
    conf = "high" if best_c >= 0.35 else ("medium" if best_c >= 0.20 else "low")
    return {"offset_sec": off_sec, "corr": round(best_c, 3), "confidence": conf}


def measure_audio_sync(ref_video: str | Path, final_video: str | Path, sr: int = 16000, max_lag_sec: float = 2.0) -> dict:
    """测量成片与参考片音轨的包络互相关偏移（lag_ms > 0 表示成片比参考晚）。"""
    from scipy.signal import correlate

    hop = 160  # 10ms resolution at 16kHz
    a = _extract_mono_pcm(ref_video, sr=sr, max_sec=45.0)
    b = _extract_mono_pcm(final_video, sr=sr, max_sec=45.0)
    ea = _onset_envelope(a, sr=sr, hop=hop)
    eb = _onset_envelope(b, sr=sr, hop=hop)
    n = min(ea.size, eb.size)
    if n < 50:
        return {"lag_ms": 0.0, "corr": 0.0, "same_track_likely": False}
    ea, eb = ea[:n], eb[:n]
    cc = correlate(eb, ea, mode="full", method="fft") / float(n)
    center = n - 1
    max_lag_frames = min(int(max_lag_sec * sr / hop), center)
    window = cc[center - max_lag_frames : center + max_lag_frames + 1]
    best_idx = int(np.argmax(window))
    lag_frames = best_idx - max_lag_frames
    lag_ms = round(lag_frames * (hop * 1000.0 / sr), 1)
    best_corr = round(float(window[best_idx]), 3)
    return {
        "lag_ms": lag_ms,
        "corr": best_corr,
        "same_track_likely": best_corr >= 0.32,
    }


def mix_bgm_and_dialogue(
    bgm_path: str | Path,
    out_wav: str | Path,
    duration: float,
    bgm_offset: float = 0.0,
    dialogue_clips: Optional[Sequence[Tuple[str | Path, float, float]]] = None,
    bgm_db: float = -2.0,
    duck_db: float = -9.0,
    fade_in: float = 0.15,
    fade_out: float = 0.45,
    sr: int = 44100,
) -> Path:
    """精确入点裁剪 BGM，自动在对白出现处平滑压低 BGM (ducking)，并输出标准立体声 WAV。

    Args:
        bgm_path: 干净 BGM 文件路径（音频或纯音乐参考视频）
        out_wav: 输出 WAV 路径
        duration: 目标总时长（秒）
        bgm_offset: BGM 入点秒数（建议先用 find_audio_offset 算出）
        dialogue_clips: 可选列表 [(对白wav路径, 放入时间秒, 增益dB), ...]
        bgm_db: 背景音乐基础增益 (dB)
        duck_db: 有对白时 BGM 压低到的相对增益 (dB, 例如 -9.0)
    """
    import soundfile as sf

    def _load_stereo(p: str | Path, ss: float = 0.0, dur: Optional[float] = None) -> np.ndarray:
        cmd = [FF, "-v", "error"]
        if ss > 0:
            cmd += ["-ss", f"{ss:.3f}"]
        cmd += ["-i", str(p), "-vn", "-ac", "2", "-ar", str(sr)]
        if dur is not None:
            cmd += ["-t", f"{dur:.3f}"]
        cmd += ["-f", "f32le", "-"]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        arr = np.frombuffer(r.stdout, np.float32)
        if arr.size < 2:
            return np.zeros((0, 2), dtype=np.float32)
        return arr[: (arr.size // 2) * 2].reshape(-1, 2)

    n_total = int(round(duration * sr))
    bgm = _load_stereo(bgm_path, ss=bgm_offset, dur=duration + 0.2)
    if bgm.shape[0] < n_total:
        pad = np.zeros((n_total - bgm.shape[0], 2), dtype=np.float32)
        bgm = np.vstack([bgm, pad])
    else:
        bgm = bgm[:n_total].copy()

    bgm *= float(10.0 ** (bgm_db / 20.0))

    # Build smooth ducking envelope for dialogue
    duck_env = np.ones(n_total, dtype=np.float32)
    dlg_mix = np.zeros((n_total, 2), dtype=np.float32)
    duck_gain = float(10.0 ** (duck_db / 20.0))
    ramp = int(0.22 * sr)

    if dialogue_clips:
        for dlg_path, start_t, gain_db in dialogue_clips:
            d = _load_stereo(dlg_path)
            if d.shape[0] == 0:
                continue
            s_i = max(0, int(round(start_t * sr)))
            e_i = min(n_total, s_i + d.shape[0])
            if e_i <= s_i:
                continue
            seg = d[: e_i - s_i] * float(10.0 ** (gain_db / 20.0))
            dlg_mix[s_i:e_i] += seg
            # Duck BGM smoothly around [s_i, e_i]
            duck_env[s_i:e_i] = np.minimum(duck_env[s_i:e_i], duck_gain)
            # Ramp in before s_i
            r0 = max(0, s_i - ramp)
            if s_i > r0:
                curve = np.linspace(1.0, duck_gain, s_i - r0, dtype=np.float32)
                duck_env[r0:s_i] = np.minimum(duck_env[r0:s_i], curve)
            # Ramp out after e_i
            r1 = min(n_total, e_i + ramp)
            if r1 > e_i:
                curve = np.linspace(duck_gain, 1.0, r1 - e_i, dtype=np.float32)
                duck_env[e_i:r1] = np.minimum(duck_env[e_i:r1], curve)

    mix = bgm * duck_env[:, None] + dlg_mix

    # Smooth fade-in and fade-out
    fi = min(int(round(fade_in * sr)), n_total // 3)
    fo = min(int(round(fade_out * sr)), n_total // 3)
    if fi > 1:
        mix[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    if fo > 1:
        mix[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]

    # Soft limiter to prevent clipping
    peak = float(np.abs(mix).max())
    if peak > 0.96:
        mix *= 0.96 / peak

    out_p = Path(out_wav)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_p), mix, sr, subtype="PCM_16")
    return out_p


def blend_transition(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    progress: float,
    mode: str = "dissolve",
) -> np.ndarray:
    """平滑过渡两帧 BGR 图像，progress in [0.0, 1.0]。"""
    p = _smoothstep(progress)
    if mode == "dissolve":
        return cv2.addWeighted(frame_a, 1.0 - p, frame_b, p, 0.0)
    if mode == "flash_white":
        if p < 0.5:
            w = p * 2.0
            return np.clip(frame_a.astype(np.float32) * (1.0 - w) + 255.0 * w, 0, 255).astype(np.uint8)
        w = (p - 0.5) * 2.0
        return np.clip(255.0 * (1.0 - w) + frame_b.astype(np.float32) * w, 0, 255).astype(np.uint8)
    if mode == "dip_black":
        return soft_light_dissolve(frame_a, frame_b, p, glow=0.0, dip_floor=0.05)
    if mode in ("whip_left", "whip_right", "whip_up", "whip_down"):
        direction = mode.split("_", 1)[1]
        return clean_whip_transition(frame_a, frame_b, p, direction=direction, travel_ratio=0.14, blur_max=13)
    if mode in ("zoom_in", "zoom_out"):
        zmode = "push_in" if mode == "zoom_in" else "pull_out"
        return clean_zoom_transition(frame_a, frame_b, p, mode=zmode, zoom_amount=0.12, blur_max=9)
    return cv2.addWeighted(frame_a, 1.0 - p, frame_b, p, 0.0)


# =====================================================================
# 高频炫技可复用代码函数（2026-11-30 代码优先沉淀｜一行调用、零手写出错）
# =====================================================================

def ink_fade_out(frame_bgr: np.ndarray, progress: float, seed: int = 42, target_color: Tuple[int, int, int] = (0, 0, 0)) -> np.ndarray:
    """水墨晕染淡出（有机墨迹扩散消隐），progress in [0.0, 1.0]。"""
    p = _smoothstep(progress)
    if p <= 0.001:
        return frame_bgr
    if p >= 0.999:
        out = np.empty_like(frame_bgr)
        out[:] = target_color
        return out
    H, W = frame_bgr.shape[:2]
    rng = np.random.default_rng(seed)
    # Multi-scale organic ink noise mask
    n1 = cv2.resize(rng.random((max(4, H // 24), max(4, W // 24)), dtype=np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
    n2 = cv2.resize(rng.random((max(8, H // 8), max(8, W // 8)), dtype=np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    radial = np.sqrt(((xx / W - 0.5) * 1.4) ** 2 + ((yy / H - 0.5) * 1.4) ** 2)
    ink_field = 0.45 * n1 + 0.25 * n2 + 0.30 * np.clip(radial, 0.0, 1.0)
    ink_field = (ink_field - ink_field.min()) / (ink_field.max() - ink_field.min() + 1e-6)
    # Soft threshold expanding with p
    edge = 0.14
    mask = np.clip((p * (1.0 + edge) - ink_field) / edge, 0.0, 1.0)[:, :, None]
    bg = np.full_like(frame_bgr, target_color, dtype=np.float32)
    out = frame_bgr.astype(np.float32) * (1.0 - mask) + bg * mask
    return np.clip(out, 0, 255).astype(np.uint8)


def selective_color_keep(frame_bgr: np.ndarray, target_hue: str = "red", boost: float = 1.25) -> np.ndarray:
    """局部保色 / 抽色留主色（如红袍/暖金/青衣），其余区域转为电影黑白灰阶。

    Args:
        target_hue: 'red' | 'gold' | 'cyan'
        boost: 保留色相的饱和度增强倍数
    """
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    if target_hue == "gold":
        hue_mask = ((h >= 12) & (h <= 34) & (s >= 55)).astype(np.float32)
    elif target_hue == "cyan":
        hue_mask = ((h >= 82) & (h <= 122) & (s >= 45)).astype(np.float32)
    else:  # red (wraps around 0/180 in OpenCV HSV)
        hue_mask = (((h <= 12) | (h >= 165)) & (s >= 55)).astype(np.float32)
    hue_mask = cv2.GaussianBlur(hue_mask, (9, 9), 0)
    new_s = np.clip(s * hue_mask * boost, 0, 255)
    out_hsv = np.stack([h, new_s, v], axis=-1).astype(np.uint8)
    return cv2.cvtColor(out_hsv, cv2.COLOR_HSV2BGR)


def split_screen_pair(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    ratio: float = 0.5,
    divider_px: int = 4,
    divider_color: Tuple[int, int, int] = (245, 245, 245),
    mode: str = "lr",
) -> np.ndarray:
    """精准双格分屏（自动居中裁切不拉伸变形），mode='lr' 左右 或 'tb' 上下。"""
    H, W = frame_a.shape[:2]
    if frame_b.shape[:2] != (H, W):
        frame_b = cv2.resize(frame_b, (W, H), interpolation=cv2.INTER_AREA)

    def _fit_crop(img: np.ndarray, tw: int, th: int) -> np.ndarray:
        ih, iw = img.shape[:2]
        scale = max(tw / iw, th / ih)
        nw, nh = max(tw, int(round(iw * scale))), max(th, int(round(ih * scale)))
        rs = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
        x0, y0 = (nw - tw) // 2, (nh - th) // 2
        return rs[y0 : y0 + th, x0 : x0 + tw]

    canvas = np.zeros((H, W, 3), dtype=np.uint8)
    ratio = max(0.15, min(0.85, float(ratio)))
    if mode == "tb":
        h1 = int(round(H * ratio))
        h2 = H - h1
        canvas[:h1, :] = _fit_crop(frame_a, W, h1)
        canvas[h1:, :] = _fit_crop(frame_b, W, h2)
        if divider_px > 0:
            y0 = max(0, h1 - divider_px // 2)
            canvas[y0 : min(H, y0 + divider_px), :] = divider_color
    else:
        w1 = int(round(W * ratio))
        w2 = W - w1
        canvas[:, :w1] = _fit_crop(frame_a, w1, H)
        canvas[:, w1:] = _fit_crop(frame_b, w2, H)
        if divider_px > 0:
            x0 = max(0, w1 - divider_px // 2)
            canvas[:, x0 : min(W, x0 + divider_px)] = divider_color
    return canvas


def gold_title_reveal(
    frame_bgr: np.ndarray,
    text: str,
    progress: float,
    font_pct: float = 0.085,
    y_ratio: float = 0.50,
    font_path: Optional[str] = None,
) -> np.ndarray:
    """鎏金片名逐字柔光显影（金属暖金垂直渐变 + 从左至右柔边渐显），progress in [0.0, 1.0]。"""
    p = _smoothstep(progress)
    if not text or p <= 0.01:
        return frame_bgr
    H, W = frame_bgr.shape[:2]
    font_px = max(20, int(round(H * font_pct)))
    font = _pick_font(font_path, font_px)

    mask_im = Image.new("L", (W, H), 0)
    draw = ImageDraw.Draw(mask_im)
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=2)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x0 = max(12, (W - tw) // 2)
    y0 = max(12, min(H - th - 12, int(H * y_ratio - th / 2)))
    draw.text((x0, y0), text, font=font, fill=255, stroke_width=2, stroke_fill=180)
    txt_mask = np.array(mask_im, dtype=np.float32) / 255.0

    # Left-to-right soft reveal wipe across [x0, x0+tw]
    xx = np.arange(W, dtype=np.float32)[None, :]
    feather = max(24.0, tw * 0.18)
    cut_x = x0 + (tw + feather) * p
    wipe = np.clip((cut_x - xx) / feather, 0.0, 1.0)
    alpha = (txt_mask * wipe)[:, :, None]

    # Metallic warm gold vertical gradient (BGR)
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    gold_top = np.array([155, 225, 255], dtype=np.float32)   # bright champagne gold
    gold_mid = np.array([65, 175, 238], dtype=np.float32)    # rich warm gold
    gold_bot = np.array([45, 130, 195], dtype=np.float32)    # deep antique gold
    grad = np.where(yy < 0.5, gold_top * (1 - yy * 2) + gold_mid * (yy * 2), gold_mid * (2 - yy * 2) + gold_bot * (yy * 2 - 1))
    gold_layer = np.broadcast_to(grad[:, None, :], (H, W, 3))

    # Subtle outer warm glow
    glow = cv2.GaussianBlur(alpha[:, :, 0], (15, 15), 0)[:, :, None] * 0.35
    out = frame_bgr.astype(np.float32) * (1.0 - alpha) + gold_layer * alpha + gold_layer * glow
    return np.clip(out, 0, 255).astype(np.uint8)


def spotlight_dim(
    frame_bgr: np.ndarray,
    cx_ratio: float = 0.50,
    cy_ratio: float = 0.45,
    radius_ratio: float = 0.42,
    dim_factor: float = 0.32,
) -> np.ndarray:
    """暗场点名亮灯 / 人物聚光压暗四周（柔和径向压暗，突出主角五官与神态）。"""
    H, W = frame_bgr.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = (xx - W * cx_ratio) / (W * max(0.05, radius_ratio))
    dy = (yy - H * cy_ratio) / (H * max(0.05, radius_ratio))
    dist = np.sqrt(dx * dx + dy * dy)
    spot = np.clip(1.0 - _smoothstep_arr((dist - 0.55) / 0.75), 0.0, 1.0)
    gain = (dim_factor + (1.0 - dim_factor) * spot)[:, :, None]
    return np.clip(frame_bgr.astype(np.float32) * gain, 0, 255).astype(np.uint8)


def _smoothstep_arr(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


# =====================================================================
# 零回弹丝滑转场引擎（2026-12-01 基于历次用户认可版提炼，直接对接 analyze_transitions.py）
# 核心原则：
# 1) 严禁 sin(pi*p) 放大又缩小回弹、严禁旋转摇晃、严禁 BORDER_REFLECT101 镜像黑边
# 2) 所有运动严格锁死在切点前后短窗口内：切前加速出镜、切后 ease_out_expo 减速定格
# 3) 固定画幅动作切 (LOCKED_HARD_CUT) 100% 原帧硬切，绝不注入假晃动
# =====================================================================

def ease_out_expo(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return 1.0 if t >= 1.0 else (1.0 - (2.0 ** (-10.0 * t)))


def ease_in_cubic(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return t * t * t


def ease_in_out_sine(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return 0.5 * (1.0 - float(np.cos(np.pi * t)))


def _directional_blur(frame: np.ndarray, ksize: int, axis: str = "x") -> np.ndarray:
    k = int(round(ksize))
    if k < 3:
        return frame
    k = k | 1
    if axis == "x":
        kernel = np.zeros((1, k), dtype=np.float32)
        kernel[0, :] = 1.0 / k
    else:
        kernel = np.zeros((k, 1), dtype=np.float32)
        kernel[:, 0] = 1.0 / k
    return cv2.filter2D(frame, -1, kernel)


def _safe_translate(frame: np.ndarray, dx_px: float, dy_px: float) -> np.ndarray:
    """带微量安全过扫的平移，使用 BORDER_REPLICATE 避免镜像伪影或黑边。"""
    H, W = frame.shape[:2]
    if abs(dx_px) < 0.25 and abs(dy_px) < 0.25:
        return frame
    M = np.float32([[1.0, 0.0, dx_px], [0.0, 1.0, dy_px]])
    return cv2.warpAffine(frame, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _safe_scale_center(frame: np.ndarray, scale: float) -> np.ndarray:
    """无回弹中心缩放，使用 BORDER_REPLICATE 避免边缘镜像伪影。"""
    H, W = frame.shape[:2]
    if abs(scale - 1.0) < 1e-4:
        return frame
    M = np.float32([[scale, 0.0, (1.0 - scale) * W * 0.5], [0.0, scale, (1.0 - scale) * H * 0.5]])
    return cv2.warpAffine(frame, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def clean_whip_transition(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    progress: float,
    direction: str = "left",
    travel_ratio: float = 0.14,
    blur_max: int = 13,
) -> np.ndarray:
    """
    零回弹、零镜像伪影的真甩镜过门：
    - progress in [0.0, 0.5): 前镜单向加速甩出 + 方向动态模糊递增
    - progress in [0.5, 1.0]: 后镜从同方向滑入，按 ease_out_expo 减速定格至 0 位移、0 模糊
    - 切点极短 1 帧交叉过渡避免硬拼缝，绝无 RGB 错位、绝无闪白。
    """
    p = max(0.0, min(1.0, float(progress)))
    H, W = frame_a.shape[:2]
    axis = "x" if direction in ("left", "right") else "y"
    sign = -1.0 if direction in ("left", "up") else 1.0
    dist = (W if axis == "x" else H) * max(0.04, min(0.28, float(travel_ratio)))

    if p < 0.5:
        u = p / 0.5  # 0 -> 1 加速出镜
        e = ease_in_cubic(u)
        shift = sign * dist * e
        blur_k = int(round(blur_max * e))
        dx, dy = (shift, 0.0) if axis == "x" else (0.0, shift)
        out = _safe_translate(frame_a, dx, dy)
        out = _directional_blur(out, blur_k, axis=axis)
        # 切点前最后 15% 轻微融入后镜入口，消除接缝生硬感
        if u > 0.85:
            mix_a = (u - 0.85) / 0.15 * 0.35
            in_b = _safe_translate(frame_b, -sign * dist * 0.85 if axis == "x" else 0.0, -sign * dist * 0.85 if axis == "y" else 0.0)
            in_b = _directional_blur(in_b, blur_max, axis=axis)
            out = cv2.addWeighted(out, 1.0 - mix_a, in_b, mix_a, 0.0)
        return out
    else:
        u = (p - 0.5) / 0.5  # 0 -> 1 减速定格
        e = ease_out_expo(u)
        rem = 1.0 - e
        shift = -sign * dist * rem
        blur_k = int(round(blur_max * (rem ** 1.25)))
        dx, dy = (shift, 0.0) if axis == "x" else (0.0, shift)
        out = _safe_translate(frame_b, dx, dy)
        return _directional_blur(out, blur_k, axis=axis)


def clean_zoom_transition(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    progress: float,
    mode: str = "push_in",
    zoom_amount: float = 0.12,
    blur_max: int = 9,
) -> np.ndarray:
    """
    零回弹单向推拉过门（彻底替代旧版 1.0->1.18->1.0 的橡皮筋缩放）：
    - push_in: 前镜加速推近 (1.0 -> 1+z)，切点后后镜从 (1-0.45z -> 1.0) 平顺推进定格（同方向单调！）
    - pull_out: 前镜加速拉远 (1+0.45z -> 1.0)，切点后后镜从 (1+z -> 1.0) 平顺拉回定格
    """
    p = max(0.0, min(1.0, float(progress)))
    z = max(0.04, min(0.20, float(zoom_amount)))

    if p < 0.5:
        u = p / 0.5
        e = ease_in_cubic(u)
        scale = (1.0 + z * e) if mode == "push_in" else (1.0 + z * 0.45 * (1.0 - e))
        out = _safe_scale_center(frame_a, scale)
        k = int(round(blur_max * e))
        if k >= 3:
            k = k | 1
            out = cv2.GaussianBlur(out, (k, k), 0)
        return out
    else:
        u = (p - 0.5) / 0.5
        e = ease_out_expo(u)
        rem = 1.0 - e
        # 严禁后镜从 >1.0 缩回 1.0（那会直接产生用户最反感的“先放大再缩小”橡皮筋观感）！
        # 后镜直接 1.0 稳落定格，仅保留 2~3 帧极短柔和模糊自然消散，实现 100% 零回弹。
        out = frame_b
        k = int(round(blur_max * (rem ** 1.45)))
        if k >= 3:
            k = k | 1
            out = cv2.GaussianBlur(out, (k, k), 0)
        return out


def soft_light_dissolve(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    progress: float,
    glow: float = 0.0,
    dip_floor: float = 1.0,
) -> np.ndarray:
    """
    《戏文道不明》v02 / 《握住以前先停一下》同款丝滑柔化叠化 / 短压暗过门：
    - 无硬切跳变、无高频闪白，可选极轻暖光 (glow<=0.30) 或短压暗 (dip_floor<1.0)
    """
    p = ease_in_out_sine(progress)
    blended = cv2.addWeighted(frame_a, 1.0 - p, frame_b, p, 0.0)
    mid = float(np.sin(np.pi * max(0.0, min(1.0, float(progress)))))
    if dip_floor < 0.99:
        factor = 1.0 - (1.0 - max(0.0, dip_floor)) * (mid ** 1.2)
        blended = np.clip(blended.astype(np.float32) * factor, 0, 255).astype(np.uint8)
    if glow > 0.01:
        g = min(0.32, float(glow)) * (mid ** 1.4)
        soft = cv2.GaussianBlur(blended, (0, 0), 7.0)
        blended = np.clip(blended.astype(np.float32) * (1.0 - g * 0.35) + soft.astype(np.float32) * (g * 0.55) + 240.0 * (g * 0.22), 0, 255).astype(np.uint8)
    return blended


def smooth_split_slide(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    progress: float,
    axis: str = "x",
    direction: int = -1,
    offset_ratio: float = 0.14,
    blur_max: int = 9,
) -> np.ndarray:
    """《戏文道不明》v02 认可版同款：单轴短距减速滑入定格，绝无反跳。"""
    dname = ("left" if direction < 0 else "right") if axis == "x" else ("up" if direction < 0 else "down")
    return clean_whip_transition(frame_a, frame_b, progress, direction=dname, travel_ratio=offset_ratio, blur_max=blur_max)


def same_source_window_expand(
    frame: np.ndarray,
    progress: float,
    rect_start: Tuple[float, float, float, float] = (0.14, 0.14, 0.86, 0.86),
    feather_px: int = 10,
) -> np.ndarray:
    """
    《旧事从小窗里回来》《蒙眼提剑斩迷局》同款同源扩屏：
    始终保持原画幅 1:1 纵横比（不压扁变形），仅通过羽化遮罩从内窗平滑展开至全屏。
    """
    p = ease_out_expo(progress)
    if p >= 0.995:
        return frame
    H, W = frame.shape[:2]
    x0 = int(round(W * rect_start[0] * (1.0 - p)))
    y0 = int(round(H * rect_start[1] * (1.0 - p)))
    x1 = int(round(W * (rect_start[2] + (1.0 - rect_start[2]) * p)))
    y1 = int(round(H * (rect_start[3] + (1.0 - rect_start[3]) * p)))
    mask = np.zeros((H, W), dtype=np.float32)
    mask[max(0, y0):min(H, y1), max(0, x0):min(W, x1)] = 1.0
    if feather_px >= 3:
        k = (int(feather_px) * 2 + 1) | 1
        mask = cv2.GaussianBlur(mask, (k, k), 0)
    return np.clip(frame.astype(np.float32) * mask[:, :, None], 0, 255).astype(np.uint8)


def apply_cut_transition(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    progress: float,
    cut_spec: dict,
) -> np.ndarray:
    """
    直接消费 analyze_transitions.py 生成的 transition_template.json 单条切点规格：
    - LOCKED_HARD_CUT: 100% 干净硬切，绝不加任何假晃动/缩放
    - WHIP_PAN: 调用 clean_whip_transition
    - ZOOM_CUT: 调用 clean_zoom_transition
    - SOFT_DISSOLVE / LIGHT_BRIDGE / DIP_TO_BLACK: 调用 soft_light_dissolve
    """
    ctype = (cut_spec or {}).get("type", "LOCKED_HARD_CUT")
    params = (cut_spec or {}).get("params") or {}
    p = max(0.0, min(1.0, float(progress)))

    if ctype == "LOCKED_HARD_CUT":
        return frame_a if p < 0.5 else frame_b
    if ctype == "WHIP_PAN":
        return clean_whip_transition(
            frame_a, frame_b, p,
            direction=params.get("direction", "left"),
            travel_ratio=float(params.get("travel_ratio", 0.14)),
            blur_max=int(params.get("blur_max", 13)),
        )
    if ctype == "ZOOM_CUT":
        return clean_zoom_transition(
            frame_a, frame_b, p,
            mode=params.get("mode", "push_in"),
            zoom_amount=float(params.get("zoom_amount", 0.12)),
            blur_max=int(params.get("blur_max", 9)),
        )
    if ctype == "DIP_TO_BLACK":
        return soft_light_dissolve(frame_a, frame_b, p, glow=0.0, dip_floor=float(params.get("dip_floor", 0.08)))
    if ctype == "LIGHT_BRIDGE":
        return soft_light_dissolve(frame_a, frame_b, p, glow=float(params.get("glow", 0.24)), dip_floor=1.0)
    if ctype == "SOFT_DISSOLVE":
        return soft_light_dissolve(frame_a, frame_b, p, glow=float(params.get("glow", 0.0)), dip_floor=1.0)
    return frame_a if p < 0.5 else frame_b


def match_cut_templates(
    cut_times_sec: List[float],
    template_path_or_dict,
    max_tol_sec: float = 0.36,
    fps: float = 25.0,
) -> dict:
    """
    一行复用参考片转场模板（1对1最近邻贪心匹配，杜绝近邻两切点重复消费同一转场）：
    - cut_times_sec: 成片各切点时间列表（秒），索引 i 对应第 i 个切点
    - template_path_or_dict: analyze_transitions.py 生成的 transition_template.json 路径或 dict
    - 返回: {cut_idx: cut_spec}，未匹配切点默认 LOCKED_HARD_CUT（零假晃动）
    """
    if isinstance(template_path_or_dict, (str, Path)):
        tpl = json.loads(Path(template_path_or_dict).read_text(encoding="utf-8"))
    else:
        tpl = template_path_or_dict or {}
    tpl_cuts = tpl.get("cuts") or []
    fps_ratio = float(fps) / float(tpl.get("fps") or fps or 25.0)

    # 生成所有候选 (dt, my_idx, ref_idx) 按距离升序做 1对1 匹配
    pairs = []
    for mi, mt in enumerate(cut_times_sec):
        for ri, rc in enumerate(tpl_cuts):
            dt = abs(float(rc.get("time_sec", -999.0)) - float(mt))
            if dt <= max_tol_sec:
                pairs.append((dt, mi, ri))
    pairs.sort(key=lambda x: x[0])

    used_m, used_r = set(), set()
    matched = {}
    for dt, mi, ri in pairs:
        if mi in used_m or ri in used_r:
            continue
        used_m.add(mi)
        used_r.add(ri)
        spec = json.loads(json.dumps(tpl_cuts[ri]))
        ctype = spec.get("type", "LOCKED_HARD_CUT")
        p = spec.get("params") or {}
        if ctype == "WHIP_PAN":
            p["duration_frames"] = min(6, max(4, int(round(p.get("duration_frames", 5) * fps_ratio))))
            p["travel_ratio"] = min(0.15, max(0.08, float(p.get("travel_ratio", 0.12))))
            p["blur_max"] = min(13, max(7, int(p.get("blur_max", 11))))
        elif ctype == "ZOOM_CUT":
            p["duration_frames"] = min(6, max(4, int(round(p.get("duration_frames", 5) * fps_ratio))))
            p["zoom_amount"] = min(0.12, max(0.07, float(p.get("zoom_amount", 0.09))))
            p["blur_max"] = min(9, max(5, int(p.get("blur_max", 7))))
        elif ctype in ("SOFT_DISSOLVE", "LIGHT_BRIDGE", "DIP_TO_BLACK"):
            p["duration_frames"] = min(8, max(4, int(round(p.get("duration_frames", 6) * fps_ratio))))
            if ctype == "LIGHT_BRIDGE":
                p["glow"] = min(0.22, float(p.get("glow", 0.20)))
        spec["params"] = p
        spec["matched_dt"] = round(dt, 3)
        matched[mi] = spec

    for mi in range(len(cut_times_sec)):
        if mi not in matched:
            matched[mi] = {"type": "LOCKED_HARD_CUT", "params": {"duration_frames": 0}, "matched_dt": None}
    return matched
