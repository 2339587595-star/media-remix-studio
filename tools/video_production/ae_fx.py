"""
ae_fx.py — 准 AE 级电影质感动效、转场与光效库（Codex 影视制作专用，零剪辑软件依赖）
位置：D:/Users/Lenovo/Documents/ChatGPT/自媒体/work/_工具/影视制作/ae_fx.py

彻底解决纯 FFmpeg 滤镜“线性僵硬、假模糊、硬边缘、发灰”的问题：
1. 真三次贝塞尔缓动曲线（AE Speed Graph）：ease_out_expo / ease_in_out_quint / ease_out_back / whip_curve
2. 真实多采样快门动态模糊：whip_pan_transition（横/竖甩镜）、zoom_blur_transition（缩放冲击）、swirl_transition（旋涡）
3. 电影级光效与闪切：bloom_glow（Screen高光辉光）、rgb_split_flash（RGB色散闪切）、glitch_cut（故障闪）、light_leak_transition（暖橙/冷蓝光斑）
4. 高频爆款构图与字效：diagonal_wipe_transition（抗锯齿斜角白/黑边划切）、half_face_split（中线半脸明暗/红影拼接）、bw_to_color（胶片黑白入彩）、render_ae_title（缓动回弹发光大字）

所有函数均接收标准 OpenCV BGR uint8 图像 (H, W, 3)，返回同尺寸 BGR uint8，
可直接嵌入任意 Python 剪辑脚本，也支持命令行 --self-test 快速自检。
"""
import math
import pathlib
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter

DEFAULT_FONTS = [
    "C:/Windows/Fonts/STXINGKA.TTF",
    "C:/Windows/Fonts/STKAITI.TTF",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/msyhbd.ttc",
]


def _find_font(preferred=None):
    if preferred and pathlib.Path(preferred).exists():
        return preferred
    for f in DEFAULT_FONTS:
        if pathlib.Path(f).exists():
            return f
    return None


# ==================== 1. AE 三次贝塞尔缓动曲线 ====================

def cubic_bezier(t, x1, y1, x2, y2):
    """精确求解 CSS/AE 三次贝塞尔缓动值，t in [0, 1]。"""
    t = float(np.clip(t, 0.0, 1.0))
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    # 牛顿迭代求参数 u 使得 B_x(u) = t
    u = t
    for _ in range(6):
        inv = 1.0 - u
        bx = 3 * inv * inv * u * x1 + 3 * inv * u * u * x2 + u * u * u
        dbx = 3 * inv * inv * x1 + 6 * inv * u * (x2 - x1) + 3 * u * u * (1.0 - x2)
        if abs(dbx) < 1e-6:
            break
        u = float(np.clip(u - (bx - t) / dbx, 0.0, 1.0))
    inv = 1.0 - u
    return 3 * inv * inv * u * y1 + 3 * inv * u * u * y2 + u * u * u


def ease_out_expo(t):
    return cubic_bezier(t, 0.16, 1.0, 0.30, 1.0)


def ease_in_out_quint(t):
    return cubic_bezier(t, 0.83, 0.0, 0.17, 1.0)


def ease_out_back(t):
    return cubic_bezier(t, 0.34, 1.45, 0.64, 1.0)


def whip_curve(t):
    """甩镜/冲击专用高速曲线：两端缓、中段极速爆发。"""
    return cubic_bezier(t, 0.88, 0.0, 0.12, 1.0)


# ==================== 2. 电影级光效与闪切 ====================

def bloom_glow(bgr, threshold=0.68, strength=0.65, radius=27):
    """电影级 Screen 混合高光辉光（高光柔和扩散，不糊脸、不发灰）。"""
    f = bgr.astype(np.float32) / 255.0
    lum = 0.114 * f[..., 0] + 0.587 * f[..., 1] + 0.299 * f[..., 2]
    mask = np.clip((lum - threshold) / max(1e-4, 1.0 - threshold), 0.0, 1.0)[..., None]
    bright = f * mask
    k1 = max(3, int(radius) | 1)
    k2 = max(5, int(radius * 2.1) | 1)
    g1 = cv2.GaussianBlur(bright, (k1, k1), 0)
    g2 = cv2.GaussianBlur(bright, (k2, k2), 0)
    glow = (0.55 * g1 + 0.45 * g2) * strength
    # Screen 混合：1 - (1-a)*(1-b)
    out = 1.0 - (1.0 - f) * (1.0 - np.clip(glow, 0.0, 1.0))
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def rgb_split_flash(bgr, shift_px=14, flash_alpha=0.28):
    """RGB 色散闪切（鼓点强冲击）：R/B 双向偏移 + 柔光微闪。"""
    h, w = bgr.shape[:2]
    s = int(round(shift_px))
    b, g, r = cv2.split(bgr)
    M_pos = np.float32([[1, 0, s], [0, 1, -s // 4]])
    M_neg = np.float32([[1, 0, -s], [0, 1, s // 4]])
    r_s = cv2.warpAffine(r, M_pos, (w, h), borderMode=cv2.BORDER_REFLECT_101)
    b_s = cv2.warpAffine(b, M_neg, (w, h), borderMode=cv2.BORDER_REFLECT_101)
    merged = cv2.merge([b_s, g, r_s]).astype(np.float32) / 255.0
    if flash_alpha > 0:
        # Screen 柔和提亮而非死白覆盖
        merged = 1.0 - (1.0 - merged) * (1.0 - float(np.clip(flash_alpha, 0.0, 0.85)))
    return np.clip(merged * 255.0, 0, 255).astype(np.uint8)


def glitch_cut(bgr, intensity=0.65, seed=0):
    """AE 数字故障闪切（横向随机切片错位 + RGB 分离 + 微扫描线）。"""
    rng = np.random.default_rng(seed)
    h, w = bgr.shape[:2]
    out = rgb_split_flash(bgr, shift_px=int(18 * intensity), flash_alpha=0.12 * intensity)
    slices = max(4, int(14 * intensity))
    for _ in range(slices):
        y0 = int(rng.integers(0, max(1, h - 12)))
        sh = int(rng.integers(6, max(12, int(h * 0.08))))
        y1 = min(h, y0 + sh)
        dx = int(rng.integers(-int(w * 0.08 * intensity), int(w * 0.08 * intensity) + 1))
        out[y0:y1] = np.roll(out[y0:y1], dx, axis=1)
    # 细微暗色扫描线增强电子质感
    out[::4] = (out[::4].astype(np.float32) * (1.0 - 0.18 * intensity)).astype(np.uint8)
    return out


def light_leak_transition(frame_a, frame_b, t, tone="warm"):
    """电影暖橙/冷蓝/金光光斑叠层转场（Screen 混合，绝不发灰）。"""
    h, w = frame_a.shape[:2]
    b_rs = cv2.resize(frame_b, (w, h)) if frame_b.shape[:2] != (h, w) else frame_b
    p = ease_in_out_quint(t)
    base = cv2.addWeighted(frame_a, 1.0 - p, b_rs, p, 0.0).astype(np.float32) / 255.0

    # 钟形光斑强度（中点最亮）
    peak = math.sin(math.pi * float(np.clip(t, 0.0, 1.0))) ** 1.35
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx = w * (0.25 + 0.55 * t)
    cy = h * 0.48
    dist = np.sqrt(((xx - cx) / (w * 0.65)) ** 2 + ((yy - cy) / (h * 0.75)) ** 2)
    blob = np.clip(1.0 - dist, 0.0, 1.0) ** 1.6

    if tone == "warm":
        c1, c2 = np.array([0.12, 0.45, 1.0], dtype=np.float32), np.array([0.55, 0.85, 1.0], dtype=np.float32)
    elif tone == "cold":
        c1, c2 = np.array([1.0, 0.62, 0.18], dtype=np.float32), np.array([1.0, 0.92, 0.72], dtype=np.float32)
    else:  # gold
        c1, c2 = np.array([0.20, 0.72, 1.0], dtype=np.float32), np.array([0.75, 0.95, 1.0], dtype=np.float32)

    leak = (blob[..., None] * c1 + (blob ** 3)[..., None] * c2) * (0.95 * peak)
    out = 1.0 - (1.0 - base) * (1.0 - np.clip(leak, 0.0, 0.98))
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


# ==================== 3. 真实多采样快门动态模糊转场 ====================

def _directional_blur(bgr, ksize, horizontal=True):
    """连续 1D 运动模糊核，彻底消除离散多采样在极速甩镜时的重影台阶。"""
    k = max(3, int(ksize) | 1)
    if horizontal:
        kernel = np.ones((1, k), dtype=np.float32) / k
    else:
        kernel = np.ones((k, 1), dtype=np.float32) / k
    return cv2.filter2D(bgr, -1, kernel, borderType=cv2.BORDER_REFLECT_101)


def whip_pan_transition(frame_a, frame_b, t, direction="left", blur_strength=72, chroma=False):
    """
    真 AE 丝滑极速甩镜（Whip Pan）：
    - direction: 'left' | 'right' | 'up' | 'down'
    - 连续 1D 定向运动模糊核（零重影台阶）+ 贝塞尔高速位移 + 峰值微色散
    """
    h, w = frame_a.shape[:2]
    b_rs = cv2.resize(frame_b, (w, h)) if frame_b.shape[:2] != (h, w) else frame_b
    t = float(np.clip(t, 0.0, 1.0))
    p = whip_curve(t)
    vel = math.sin(math.pi * t) ** 1.35

    if direction in ("left", "right"):
        canvas = np.hstack([frame_a, b_rs]) if direction == "left" else np.hstack([b_rs, frame_a])
        ox = int(round(p * w)) if direction == "left" else int(round((1.0 - p) * w))
        crop = canvas[:, ox : ox + w]
        k = int(round(blur_strength * vel * (w / 1280.0)))
        out = _directional_blur(crop, k, horizontal=True) if k >= 3 else crop
    else:
        canvas = np.vstack([frame_a, b_rs]) if direction == "up" else np.vstack([b_rs, frame_a])
        oy = int(round(p * h)) if direction == "up" else int(round((1.0 - p) * h))
        crop = canvas[oy : oy + h, :]
        k = int(round(blur_strength * vel * (h / 720.0)))
        out = _directional_blur(crop, k, horizontal=False) if k >= 3 else crop

    if chroma and vel > 0.35:
        out = rgb_split_flash(out, shift_px=int(10 * vel), flash_alpha=0.06 * vel)
    return out


def _scale_center(bgr, scale):
    h, w = bgr.shape[:2]
    M = cv2.getRotationMatrix2D((w * 0.5, h * 0.5), 0.0, float(scale))
    return cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def zoom_blur_transition(frame_a, frame_b, t, zoom_in=True, strength=0.22, samples=9, chroma=False):
    """AE 级径向多采样缩放冲击转场（默认关闭 RGB 错位与闪白，零镜像黑边）。"""
    h, w = frame_a.shape[:2]
    b_rs = cv2.resize(frame_b, (w, h)) if frame_b.shape[:2] != (h, w) else frame_b
    t = float(np.clip(t, 0.0, 1.0))
    vel = math.sin(math.pi * t) ** 1.4
    acc = np.zeros((h, w, 3), dtype=np.float32)

    if t < 0.5:
        local = whip_curve(t * 2.0)
        base_scale = (1.0 + strength * local) if zoom_in else (1.0 + strength * 0.45 * (1.0 - local))
        src = frame_a
    else:
        local = whip_curve((t - 0.5) * 2.0)
        # zoom_in 后镜不回缩，仅顺势稳落；zoom_out 后镜单调拉回 1.0
        base_scale = (1.0 + 0.02 * local) if zoom_in else (1.0 + strength * 0.55 * (1.0 - local))
        src = b_rs

    for i in range(samples):
        offset = (i / max(1, samples - 1) - 0.5) * 0.10 * vel
        sc = max(1.0, base_scale + offset)
        acc += _scale_center(src, sc).astype(np.float32)

    out = np.clip(acc / samples, 0, 255).astype(np.uint8)
    if chroma and vel > 0.4:
        out = rgb_split_flash(out, shift_px=int(10 * vel), flash_alpha=0.10 * vel)
    return out


def swirl_transition(frame_a, frame_b, t, max_angle=2.0):
    """AE 级旋涡扭曲冲击转场（极坐标平滑旋转 + 边缘镜像防黑边）。"""
    h, w = frame_a.shape[:2]
    b_rs = cv2.resize(frame_b, (w, h)) if frame_b.shape[:2] != (h, w) else frame_b
    t = float(np.clip(t, 0.0, 1.0))
    vel = math.sin(math.pi * t) ** 1.4
    angle = max_angle * vel * (1.0 if t < 0.5 else -1.0)
    src = frame_a if t < 0.5 else b_rs

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.5
    dx, dy = xx - cx, yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    max_r = math.hypot(cx, cy)
    theta = angle * np.exp(-((r / (max_r * 0.65)) ** 2))
    cos_t, sin_t = np.cos(theta), np.sin(theta)
    map_x = (cx + dx * cos_t - dy * sin_t).astype(np.float32)
    map_y = (cy + dx * sin_t + dy * cos_t).astype(np.float32)
    warped = cv2.remap(src, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
    if vel > 0.35:
        warped = rgb_split_flash(warped, shift_px=int(10 * vel), flash_alpha=0.14 * vel)
    return warped


# ==================== 4. 高频爆款构图与字效 ====================

def diagonal_wipe_transition(
    frame_a, frame_b, t, angle_deg=24.0, border_px=10, border_color_bgr=(255, 255, 255), feather_px=3
):
    """抗锯齿斜角白边/黑边划切转场（如《人海唯独望向你》《斜幕黑眸反杀》）。"""
    h, w = frame_a.shape[:2]
    b_rs = cv2.resize(frame_b, (w, h)) if frame_b.shape[:2] != (h, w) else frame_b
    p = ease_in_out_quint(t)

    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    proj = xx * ca + yy * sa
    pmin, pmax = float(proj.min()), float(proj.max())
    # 让划切线从画面外完全扫到另一端外
    pad = border_px + feather_px + 4
    cut = (pmin - pad) + p * ((pmax + pad) - (pmin - pad))
    dist = proj - cut

    alpha_b = np.clip(0.5 - dist / max(1.0, float(feather_px)), 0.0, 1.0)[..., None]
    out = frame_a.astype(np.float32) * (1.0 - alpha_b) + b_rs.astype(np.float32) * alpha_b

    if border_px > 0:
        b_mask = np.clip(1.0 - np.abs(dist) / (border_px * 0.5 + 1e-4), 0.0, 1.0)[..., None]
        b_col = np.array(border_color_bgr, dtype=np.float32)
        out = out * (1.0 - b_mask) + b_col * b_mask

    return np.clip(out, 0, 255).astype(np.uint8)


def bw_to_color(bgr, t, contrast=1.18):
    """电影胶片感黑白抽色 ↔ 原彩过渡（t=0 高对比胶片黑白，t=1 原彩）。"""
    t = float(np.clip(t, 0.0, 1.0))
    f = bgr.astype(np.float32) / 255.0
    gray = 0.114 * f[..., 0] + 0.587 * f[..., 1] + 0.299 * f[..., 2]
    # 胶片 S 曲线增强暗部与高光层次
    gray = np.clip((gray - 0.5) * contrast + 0.5, 0.0, 1.0)
    bw3 = np.repeat(gray[..., None], 3, axis=2)
    out = bw3 * (1.0 - t) + f * t
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def half_face_split(frame_left, frame_right, mode="bw_color", divider_px=3, divider_color_bgr=(240, 240, 240)):
    """
    中线左右半脸明暗/红影拼接（如《清纯到黑化半脸拼》《暗夜魅影半脸拼》）：
    - mode='bw_color': 左半明亮原彩，右半高对比冷暗黑白
    - mode='red_dark': 左半冷暗黑白，右半暗红魅影色调
    - mode='clean': 两侧保持原色拼接
    """
    h, w = frame_left.shape[:2]
    r_rs = cv2.resize(frame_right, (w, h)) if frame_right.shape[:2] != (h, w) else frame_right
    mid = w // 2
    left = frame_left.copy()
    right = r_rs.copy()

    if mode == "bw_color":
        right = bw_to_color(right, 0.0, contrast=1.25)
        right = np.clip(right.astype(np.float32) * 0.82, 0, 255).astype(np.uint8)
    elif mode == "red_dark":
        left = bw_to_color(left, 0.0, contrast=1.28)
        r_f = right.astype(np.float32)
        r_f[..., 2] = np.clip(r_f[..., 2] * 1.35 + 25, 0, 255)
        r_f[..., 1] *= 0.45
        r_f[..., 0] *= 0.45
        right = r_f.astype(np.uint8)

    out = np.zeros_like(left)
    out[:, :mid] = left[:, :mid]
    out[:, mid:] = right[:, mid:]
    if divider_px > 0:
        x0 = max(0, mid - divider_px // 2)
        x1 = min(w, x0 + divider_px)
        out[:, x0:x1] = divider_color_bgr
    return out


def render_ae_title(
    bgr,
    text,
    t=1.0,
    anim="scale_bounce",
    font_path=None,
    font_size=None,
    color_rgb=(255, 255, 255),
    glow_rgb=(220, 35, 35),
    glow_radius=14,
    pos_ratio=(0.5, 0.5),
):
    """
    AE 级带缓动曲线＋发光＋投影的高级书法大字叠加：
    - t in [0, 1] 为入场进度（t=1 停稳）
    - anim: 'scale_bounce'（缩放回弹入场）| 'slide_up'（上移淡入）| 'static'
    """
    h, w = bgr.shape[:2]
    fp = _find_font(font_path)
    base_sz = int(font_size if font_size else h * 0.14)

    t = float(np.clip(t, 0.0, 1.0))
    if anim == "scale_bounce":
        sc = 0.65 + 0.35 * ease_out_back(t)
        alpha = ease_out_expo(min(1.0, t * 1.8))
        dy = 0
    elif anim == "slide_up":
        sc = 1.0
        alpha = ease_out_expo(t)
        dy = int((1.0 - ease_out_expo(t)) * h * 0.06)
    else:
        sc, alpha, dy = 1.0, 1.0, 0

    cur_sz = max(12, int(round(base_sz * sc)))
    font = ImageFont.truetype(fp, cur_sz) if fp else ImageFont.load_default()
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = int(w * pos_ratio[0] - tw * 0.5) - bbox[0]
    y = int(h * pos_ratio[1] - th * 0.5) - bbox[1] + dy

    if glow_radius > 0:
        gl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(gl).text((x, y), text, font=font, fill=(*glow_rgb, int(210 * alpha)))
        gl = gl.filter(ImageFilter.GaussianBlur(glow_radius))
        layer = Image.alpha_composite(layer, gl)
        draw = ImageDraw.Draw(layer)

    draw.text((x + 3, y + 4), text, font=font, fill=(0, 0, 0, int(150 * alpha)))
    draw.text((x, y), text, font=font, fill=(*color_rgb, int(255 * alpha)))

    base_rgba = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGBA))
    comp = Image.alpha_composite(base_rgba, layer)
    return cv2.cvtColor(np.array(comp), cv2.COLOR_RGBA2BGR)


if __name__ == "__main__":
    # 简单自检
    a = np.full((720, 1280, 3), (40, 60, 140), dtype=np.uint8)
    b = np.full((720, 1280, 3), (140, 80, 40), dtype=np.uint8)
    for fn_name, res in [
        ("bloom_glow", bloom_glow(a)),
        ("rgb_split_flash", rgb_split_flash(a)),
        ("glitch_cut", glitch_cut(a)),
        ("light_leak", light_leak_transition(a, b, 0.5)),
        ("whip_pan", whip_pan_transition(a, b, 0.5)),
        ("zoom_blur", zoom_blur_transition(a, b, 0.5)),
        ("swirl", swirl_transition(a, b, 0.5)),
        ("diagonal_wipe", diagonal_wipe_transition(a, b, 0.5)),
        ("half_face", half_face_split(a, b)),
        ("ae_title", render_ae_title(a, "宿命", 0.7)),
    ]:
        assert res.shape == a.shape and res.dtype == np.uint8, f"{fn_name} failed"
    print("AE_FX_SELF_TEST_PASSED")
