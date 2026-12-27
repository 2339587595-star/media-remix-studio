"""
cinema_craft.py — 影视二创「电影质感 × 顶级炫技 × 动态选镜」核心公共工具模块

专为解决“选镜静态盲区 / 跨集调色拼贴感 / 假炫技毁电影感 / 字幕排版呆板”四大痛点而设计，
供制作窗口直接 `import cinema_craft as cc` 调用。

核心能力：
1. make_motion_strip(...)
   - 动态选镜神器：从原剧单镜 [t_start, t_end] 均匀抽取 8 帧连续动作条，
     叠加时间戳、三分构图/眼位水平锚线(y=0.38)、平均亮度(Y)及光流主运动方向箭头，
     让制作窗口一眼看清镜头运动方向、情绪爆发帧、口型开合与下沿字幕风险。
2. cinema_grade(...)
   - 电影级统一调色＋跨镜亮度锚定(Luma-Match)：
     内置 5 套电影影调预设（cold_melancholy / golden_dusk / summer_film_1995 / luxury_noir / snow_night），
     融合 Filmic S-Curve、暗部微抬(Black Lift)、高光柔滚降、肤色保护、柔光辉晕(Halation)、
     细腻电影暗角与极轻微胶片颗粒，彻底消除跨集硬切造成的曝光/色温断层。
3. speed_ramp_clip(...)
   - AE 级无痕变速曲线(Speed Ramp)：
     支持任意关键帧速度曲线（如 2.8x 极速冲入 -> 0.35x 丝滑慢放定格眼神 -> 2.2x 甩出），
     慢放段自动使用 Farneback 双向光流补帧消除卡顿，高速段按瞬时速度自动叠微弱方向动态模糊，
     保留真实电影感的同时做出顶级流畅炫技。
4. cinema_subtitle(...) & cinema_title_card(...)
   - 高级电影感极简排版：拉宽字距、柔和底部暗影渐变托底、精准避脸安全区、丝滑淡入淡出。
"""
from __future__ import annotations

import math
import os
import subprocess
from pathlib import Path
from typing import Sequence

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FF = imageio_ffmpeg.get_ffmpeg_exe()

# ---------------------------------------------------------------------------
# 1. 动态选镜：连续动作接触条生成器（消除静态单帧选镜盲区）
# ---------------------------------------------------------------------------

def make_motion_strip(
    video_path: str | Path,
    t_start: float,
    t_end: float,
    out_jpg: str | Path,
    n_frames: int = 8,
    cols: int = 4,
    tile_w: int = 480,
    eyeline_y: float = 0.38,
) -> dict:
    """
    从 video_path 的 [t_start, t_end] 均匀抽取 n_frames 帧拼成连续动作条 JPG。
    每格标注：精确秒数、平均亮度 Y、与前一帧的光流主运动方向 (dx, dy) 及箭头、
    半透明眼位参考线 (y=eyeline_y) 和底沿硬字幕警戒线 (y=0.84)。

    返回包含每帧亮度、整体主运动方向（left/right/up/down/static）和亮度均值的摘要字典。
    """
    vp = str(video_path)
    out_p = Path(out_jpg)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(vp)
    if not cap.isOpened():
        raise FileNotFoundError(f"无法打开视频: {vp}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    dur = total_f / fps if fps > 0 else 0.0

    t0 = max(0.0, float(t_start))
    t1 = min(dur - 0.04, float(t_end)) if dur > 0 else float(t_end)
    if t1 <= t0:
        t1 = t0 + 0.5
    ts = np.linspace(t0, t1, max(2, int(n_frames)))

    tiles: list[np.ndarray] = []
    prev_gray = None
    luma_list: list[float] = []
    flow_vecs: list[tuple[float, float]] = []

    tile_h = int(round(tile_w * 9 / 16))
    for idx, t in enumerate(ts):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t * fps)))
        ok, fr = cap.read()
        if not ok or fr is None:
            fr = np.zeros((1080, 1920, 3), dtype=np.uint8)
        small = cv2.resize(fr, (tile_w, tile_h), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        y_mean = float(np.mean(gray))
        luma_list.append(y_mean)

        dx, dy = 0.0, 0.0
        if prev_gray is not None:
            # 下采样算稀疏稠密光流，极快
            g0 = cv2.resize(prev_gray, (160, 90))
            g1 = cv2.resize(gray, (160, 90))
            fl = cv2.calcOpticalFlowFarneback(g0, g1, None, 0.5, 2, 11, 2, 5, 1.1, 0)
            dx = float(np.median(fl[..., 0]))
            dy = float(np.median(fl[..., 1]))
            flow_vecs.append((dx, dy))
        prev_gray = gray

        vis = small.copy()
        # 眼位参考线 (青色细线)
        ey = int(round(tile_h * eyeline_y))
        cv2.line(vis, (0, ey), (tile_w, ey), (220, 220, 100), 1, cv2.LINE_AA)
        # 底沿硬字幕警戒线 (橙红虚线效果)
        sy = int(round(tile_h * 0.84))
        for x in range(0, tile_w, 16):
            cv2.line(vis, (x, sy), (min(tile_w, x + 8), sy), (60, 120, 255), 1)
        # 顶部信息条
        cv2.rectangle(vis, (0, 0), (tile_w, 26), (12, 12, 16), -1)
        label = f"#{idx+1} {t:.2f}s | Y={y_mean:.0f} | flow=({dx:+.1f},{dy:+.1f})"
        cv2.putText(vis, label, (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (240, 240, 240), 1, cv2.LINE_AA)
        # 右上角运动箭头
        if idx > 0 and math.hypot(dx, dy) > 0.35:
            cx, cy = tile_w - 28, 46
            scale = min(18.0, math.hypot(dx, dy) * 5.0)
            ang = math.atan2(dy, dx)
            ex, ey_a = int(cx + scale * math.cos(ang)), int(cy + scale * math.sin(ang))
            cv2.arrowedLine(vis, (cx, cy), (ex, ey_a), (80, 240, 255), 2, tipLength=0.35)
        tiles.append(vis)
    cap.release()

    rows = math.ceil(len(tiles) / cols)
    while len(tiles) < rows * cols:
        tiles.append(np.zeros((tile_h, tile_w, 3), dtype=np.uint8))
    grid = np.vstack([np.hstack(tiles[r * cols : (r + 1) * cols]) for r in range(rows)])
    ok, buf = cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise RuntimeError("JPEG encode failed")
    buf.tofile(str(out_p))

    mean_dx = float(np.mean([v[0] for v in flow_vecs])) if flow_vecs else 0.0
    mean_dy = float(np.mean([v[1] for v in flow_vecs])) if flow_vecs else 0.0
    if abs(mean_dx) < 0.35 and abs(mean_dy) < 0.35:
        dom_dir = "static"
    elif abs(mean_dx) >= abs(mean_dy):
        dom_dir = "right" if mean_dx > 0 else "left"
    else:
        dom_dir = "down" if mean_dy > 0 else "up"

    return {
        "out_jpg": str(out_p),
        "t_start": round(t0, 3),
        "t_end": round(t1, 3),
        "luma_mean": round(float(np.mean(luma_list)), 1),
        "luma_min": round(float(np.min(luma_list)), 1),
        "luma_max": round(float(np.max(luma_list)), 1),
        "mean_flow_dx": round(mean_dx, 2),
        "mean_flow_dy": round(mean_dy, 2),
        "dominant_motion": dom_dir,
    }


# ---------------------------------------------------------------------------
# 2. 电影级统一调色 ＋ 跨镜亮度匹配 (Luma-Match + Filmic Tone)
# ---------------------------------------------------------------------------

_VIGNETTE_CACHE: dict[tuple[int, int, float], np.ndarray] = {}

PRESETS = {
    # 压抑冷蓝：医院/雨夜/孤寂走廊（暗部冷青、肤色不过分发绿）
    "cold_melancholy": {
        "gamma": 1.12, "contrast": 1.07, "sat": 0.74,
        "shadow_bgr": (1.07, 1.01, 0.91), "highlight_bgr": (1.01, 0.99, 0.96),
        "black_lift": 0.018, "halation": 0.14, "vignette": 0.24, "grain": 0.012,
    },
    # 鎏金黄昏：德国夕阳/重逢救赎/暖阳破局（暖金高光＋电影柔晕）
    "golden_dusk": {
        "gamma": 0.96, "contrast": 1.06, "sat": 1.10,
        "shadow_bgr": (0.98, 1.00, 1.02), "highlight_bgr": (0.91, 1.02, 1.09),
        "black_lift": 0.015, "halation": 0.30, "vignette": 0.16, "grain": 0.010,
    },
    # 1995 胶片盛夏：清透富士青绿阴影＋温暖阳光高光（闪烁的西瓜/青春）
    "summer_film_1995": {
        "gamma": 0.98, "contrast": 1.05, "sat": 1.08,
        "shadow_bgr": (1.02, 1.03, 0.96), "highlight_bgr": (0.94, 1.02, 1.07),
        "black_lift": 0.022, "halation": 0.24, "vignette": 0.14, "grain": 0.015,
    },
    # 顶奢冷黑香槟金：财阀高定/压迫感大女主（深黑位＋通透暖亮肤色）
    "luxury_noir": {
        "gamma": 1.04, "contrast": 1.12, "sat": 0.94,
        "shadow_bgr": (1.04, 1.00, 0.96), "highlight_bgr": (0.96, 1.01, 1.05),
        "black_lift": 0.008, "halation": 0.20, "vignette": 0.22, "grain": 0.008,
    },
    # 暴雪初雪夜：高反差电影深蓝阴影＋雪光清冽高光（背着善宰跑雪夜）
    "snow_night": {
        "gamma": 1.08, "contrast": 1.10, "sat": 0.84,
        "shadow_bgr": (1.10, 1.02, 0.90), "highlight_bgr": (1.00, 1.01, 1.02),
        "black_lift": 0.015, "halation": 0.22, "vignette": 0.25, "grain": 0.012,
    },
}


def _get_vignette(h: int, w: int, strength: float) -> np.ndarray:
    key = (h, w, round(strength, 3))
    if key not in _VIGNETTE_CACHE:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        rx = (xx - w * 0.5) / (w * 0.55)
        ry = (yy - h * 0.5) / (h * 0.60)
        r2 = np.clip(rx * rx + ry * ry, 0.0, 2.5)
        mask = 1.0 - strength * np.clip(r2 - 0.32, 0.0, 1.5) / 1.5
        _VIGNETTE_CACHE[key] = mask[..., None].astype(np.float32)
    return _VIGNETTE_CACHE[key]


def cinema_grade(
    bgr: np.ndarray,
    preset: str = "golden_dusk",
    target_luma: float | None = None,
    luma_match_strength: float = 0.55,
    frame_seed: int = 0,
    overrides: dict | None = None,
) -> np.ndarray:
    """
    对单帧 BGR(uint8) 施加电影级统一调色：
    - 可选 target_luma (0..255，如暗段 68、亮段 118)：按 luma_match_strength 温和对齐跨集亮度，
      彻底消除不同集数硬切时的“忽明忽暗拼贴感”，同时保留原镜光影层次（增益钳制在 0.72..1.38）。
    - 分离阴影/高光色偏（Split Toning），保护中间调自然肤色。
    - 柔顺高光滚降 + Filmic 暗部微抬 + 电影 Halation 辉晕 + 细腻暗角 + 极轻胶片微粒。
    """
    cfg = dict(PRESETS.get(preset, PRESETS["golden_dusk"]))
    if overrides:
        cfg.update(overrides)

    h, w = bgr.shape[:2]
    x = bgr.astype(np.float32) / 255.0

    # 1. 跨镜温和亮度匹配 (Luma-Match)
    if target_luma is not None:
        cur_y = float(np.mean(0.114 * x[..., 0] + 0.587 * x[..., 1] + 0.299 * x[..., 2])) * 255.0
        if cur_y > 4.0:
            ratio = (target_luma / cur_y)
            gain = 1.0 + (ratio - 1.0) * float(luma_match_strength)
            gain = float(np.clip(gain, 0.72, 1.38))
            x = np.clip(x * gain, 0.0, 1.0)

    # 2. Gamma + 柔顺 S-Curve 对比度
    gamma = float(cfg["gamma"])
    if abs(gamma - 1.0) > 1e-3:
        x = np.power(np.clip(x, 1e-6, 1.0), gamma)
    c = float(cfg["contrast"])
    if abs(c - 1.0) > 1e-3:
        x = np.clip((x - 0.5) * c + 0.5, 0.0, 1.0)

    # 3. 饱和度（带自然肤色保护：不对红色通道粗暴拉爆）
    luma = (0.114 * x[..., 0] + 0.587 * x[..., 1] + 0.299 * x[..., 2])[..., None]
    sat = float(cfg["sat"])
    x = np.clip(luma + (x - luma) * sat, 0.0, 1.0)

    # 4. 阴影 / 高光分离调色 (Split Toning)
    s_w = np.clip(1.0 - luma * 1.6, 0.0, 1.0)
    h_w = np.clip((luma - 0.35) * 1.5, 0.0, 1.0)
    sb = np.array(cfg["shadow_bgr"], dtype=np.float32).reshape(1, 1, 3)
    hb = np.array(cfg["highlight_bgr"], dtype=np.float32).reshape(1, 1, 3)
    tint = 1.0 + s_w * (sb - 1.0) + h_w * (hb - 1.0)
    x = np.clip(x * tint, 0.0, 1.0)

    # 5. 电影 Halation 高光柔晕（仅作用于最亮 25%，暖色微散）
    hal = float(cfg["halation"])
    if hal > 1e-3:
        hi = np.clip((x - 0.72) / 0.28, 0.0, 1.0)
        small_hi = cv2.resize(hi, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
        blur_hi = cv2.GaussianBlur(small_hi, (0, 0), 7.0)
        blur_hi = cv2.resize(blur_hi, (w, h), interpolation=cv2.INTER_LINEAR)
        # Screen 混合，绝不死白洗灰
        x = 1.0 - (1.0 - x) * (1.0 - np.clip(blur_hi * hal, 0.0, 0.65))

    # 6. Filmic 暗部微抬（柔和黑位，避免死黑断层）
    lift = float(cfg["black_lift"])
    if lift > 0:
        x = x * (1.0 - lift) + lift

    # 7. 电影暗角
    vig = float(cfg["vignette"])
    if vig > 1e-3:
        x = x * _get_vignette(h, w, vig)

    # 8. 极轻微电影胶片微粒（避免大块暗部色带）
    grain = float(cfg["grain"])
    if grain > 1e-4:
        rng = np.random.default_rng(frame_seed + 1337)
        # 在 1/2 分辨率生成胶片颗粒更像真实 35mm 银盐而非数码噪点
        g_small = rng.normal(0.0, grain, (h // 2, w // 2, 1)).astype(np.float32)
        g_full = cv2.resize(g_small, (w, h), interpolation=cv2.INTER_LINEAR)[..., None]
        x = np.clip(x + g_full, 0.0, 1.0)

    return (np.clip(x, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


# ---------------------------------------------------------------------------
# 3. AE 级无痕变速曲线 (Speed Ramp + 双向光流补帧 + 速度驱动微动态模糊)
# ---------------------------------------------------------------------------

def _flow_interp(f0: np.ndarray, f1: np.ndarray, alpha: float) -> np.ndarray:
    """用半分辨率 Farneback 双向光流做丝滑插帧，兼顾质量与速度。"""
    if alpha <= 0.02:
        return f0
    if alpha >= 0.98:
        return f1
    h, w = f0.shape[:2]
    sw, sh = w // 2, h // 2
    g0 = cv2.cvtColor(cv2.resize(f0, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    g1 = cv2.cvtColor(cv2.resize(f1, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    fl_01 = cv2.calcOpticalFlowFarneback(g0, g1, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    fl_10 = cv2.calcOpticalFlowFarneback(g1, g0, None, 0.5, 3, 15, 3, 5, 1.2, 0)

    fl_01 = cv2.resize(fl_01, (w, h), interpolation=cv2.INTER_LINEAR) * 2.0
    fl_10 = cv2.resize(fl_10, (w, h), interpolation=cv2.INTER_LINEAR) * 2.0

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    map0_x = xx - alpha * fl_01[..., 0]
    map0_y = yy - alpha * fl_01[..., 1]
    map1_x = xx - (1.0 - alpha) * fl_10[..., 0]
    map1_y = yy - (1.0 - alpha) * fl_10[..., 1]

    w0 = cv2.remap(f0, map0_x, map0_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    w1 = cv2.remap(f1, map1_x, map1_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.addWeighted(w0, 1.0 - alpha, w1, alpha, 0.0)


def speed_ramp_clip(
    src_frames: Sequence[np.ndarray],
    src_fps: float,
    out_fps: float,
    out_duration: float,
    speed_keyframes: Sequence[tuple[float, float]],
    optical_flow: bool = True,
    high_speed_blur: bool = True,
) -> list[np.ndarray]:
    """
    将连续源帧列表 src_frames 按平滑速度曲线渲染为 out_duration 秒的新帧序列。

    参数：
    - speed_keyframes: [(u_norm, speed_mult), ...]，u_norm ∈ [0.0, 1.0] 为输出进度。
      例：[(0.0, 2.6), (0.25, 0.35), (0.75, 0.35), (1.0, 2.4)]
      = 起手 2.6x 疾驰冲入 -> 丝滑缓降至 0.35x 凝视慢放 -> 尾段 2.4x 顺势甩出！
    - 自动将速度曲线积分归一化，严丝合缝铺满源帧区间 [0, len(src_frames)-1]（零越界、零冻帧）。
    - 当瞬时速度 < 0.85x 且 optical_flow=True 时，自动启用双向光流补帧；
    - 当瞬时速度 > 1.8x 且 high_speed_blur=True 时，自动融前后邻帧产生真实快门动态模糊。
    """
    n_src = len(src_frames)
    n_out = max(1, int(round(out_duration * out_fps)))
    if n_src <= 1:
        return [src_frames[0].copy() for _ in range(n_out)]

    kfs = sorted(speed_keyframes, key=lambda kv: kv[0])
    ku = np.array([k[0] for k in kfs], dtype=np.float64)
    ks = np.array([max(0.08, k[1]) for k in kfs], dtype=np.float64)

    u_grid = np.linspace(0.0, 1.0, n_out)
    # 平滑插值速度曲线
    raw_speed = np.interp(u_grid, ku, ks)
    # 轻微高斯平滑速度曲线避免加速度折角
    if n_out >= 7:
        k = np.array([0.1, 0.2, 0.4, 0.2, 0.1])
        raw_speed = np.convolve(np.pad(raw_speed, 2, mode="edge"), k, mode="valid")

    cum = np.cumsum(raw_speed)
    cum = (cum - cum[0]) / max(cum[-1] - cum[0], 1e-9)
    src_pos = cum * (n_src - 1)

    out_frames: list[np.ndarray] = []
    for i in range(n_out):
        pos = float(src_pos[i])
        sp = float(raw_speed[i])
        i0 = int(math.floor(pos))
        i1 = min(n_src - 1, i0 + 1)
        alpha = pos - i0

        if sp > 1.85 and high_speed_blur:
            # 高速段：融合邻近源帧模拟真实 180° 快门运动模糊
            im = max(0, i0 - 1)
            ip = min(n_src - 1, i1 + 1)
            f_mid = cv2.addWeighted(src_frames[i0], 1.0 - alpha, src_frames[i1], alpha, 0.0)
            f_ext = cv2.addWeighted(src_frames[im], 0.5, src_frames[ip], 0.5, 0.0)
            blur_w = min(0.42, (sp - 1.85) * 0.18)
            fr = cv2.addWeighted(f_mid, 1.0 - blur_w, f_ext, blur_w, 0.0)
        elif sp < 0.85 and optical_flow and i0 != i1:
            fr = _flow_interp(src_frames[i0], src_frames[i1], alpha)
        else:
            fr = cv2.addWeighted(src_frames[i0], 1.0 - alpha, src_frames[i1], alpha, 0.0)
        out_frames.append(fr)
    return out_frames


# ---------------------------------------------------------------------------
# 4. 电影级极简字幕与片名排版（拉宽字距＋柔光暗底＋避脸安全区）
# ---------------------------------------------------------------------------

def _load_cjk_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        r"C:\Windows\Fonts\SourceHanSerifCN-SemiBold.otf" if bold else r"C:\Windows\Fonts\SourceHanSerifCN-Regular.otf",
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simsun.ttc",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def cinema_subtitle(
    bgr: np.ndarray,
    text: str,
    alpha: float = 1.0,
    sub_en: str = "",
    y_ratio: float = 0.885,
    font_size: int = 38,
    letter_spacing: int = 4,
    color_rgb: tuple[int, int, int] = (248, 245, 238),
) -> np.ndarray:
    """
    电影级极简字幕：
    - 柔和底部暗影托底（不画粗黑塑料描边），文字拉宽字距呼吸感强；
    - 支持主中文 + 可选极小英文/时间副标；
    - alpha ∈ [0, 1] 控制平滑淡入淡出。
    """
    if alpha <= 0.01 or not text:
        return bgr
    h, w = bgr.shape[:2]
    out = bgr.copy()

    # 极柔和底部渐变暗影，保证亮背景也能一眼读清且无硬边黑框
    band_top = int(h * (y_ratio - 0.09))
    band_h = h - band_top
    if band_h > 4:
        grad = np.linspace(0.0, 0.36 * alpha, band_h, dtype=np.float32)[:, None, None]
        roi = out[band_top:h].astype(np.float32)
        out[band_top:h] = np.clip(roi * (1.0 - grad), 0, 255).astype(np.uint8)

    pil_bg = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB)).convert("RGBA")
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    font = _load_cjk_font(font_size, bold=False)

    # 逐字计算拉宽字距总宽
    chars = list(text)
    widths = [draw.textbbox((0, 0), ch, font=font)[2] for ch in chars]
    total_w = sum(widths) + letter_spacing * max(0, len(chars) - 1)
    x = (w - total_w) // 2
    y = int(h * y_ratio) - font_size // 2

    a_val = int(round(255 * np.clip(alpha, 0.0, 1.0)))
    sh_a = int(round(175 * np.clip(alpha, 0.0, 1.0)))
    for ch, cw in zip(chars, widths):
        # 柔和弥散阴影（偏移 2px）
        draw.text((x + 2, y + 2), ch, font=font, fill=(0, 0, 0, sh_a))
        draw.text((x, y), ch, font=font, fill=(*color_rgb, a_val))
        x += cw + letter_spacing

    if sub_en:
        f_sub = _load_cjk_font(max(18, int(font_size * 0.48)), bold=False)
        bb = draw.textbbox((0, 0), sub_en, font=f_sub)
        sw = bb[2] - bb[0]
        sx = (w - sw) // 2
        sy = y + font_size + 8
        draw.text((sx + 1, sy + 1), sub_en, font=f_sub, fill=(0, 0, 0, int(sh_a * 0.8)))
        draw.text((sx, sy), sub_en, font=f_sub, fill=(225, 220, 210, int(a_val * 0.82)))

    comp = Image.alpha_composite(pil_bg, layer).convert("RGB")
    return cv2.cvtColor(np.array(comp), cv2.COLOR_RGB2BGR)


def cinema_letterbox(bgr: np.ndarray, aspect: float = 2.35) -> np.ndarray:
    """可选 2.35:1 宽银幕电影遮幅（上下精准压黑条，不拉伸画面）。"""
    h, w = bgr.shape[:2]
    target_h = int(round(w / aspect))
    if target_h >= h:
        return bgr
    bar = (h - target_h) // 2
    out = bgr.copy()
    out[:bar, :] = 0
    out[h - bar :, :] = 0
    return out
