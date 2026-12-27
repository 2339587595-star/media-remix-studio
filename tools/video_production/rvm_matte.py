"""
RVM (Robust Video Matting) 发丝级视频抠像与前景合成工具（Codex 影视制作专用）
模型存放路径（E 盘，不占 C 盘）：E:/Apps/VideoModels/rvm/
  - rvm_mobilenetv3_fp32.onnx (~15 MB，极速，适合快速预览或大批量)
  - rvm_resnet50_fp32.onnx    (~108 MB，高精度发丝级，推荐成片使用)

支持两种用法：
1. Python 模块直接调用（推荐在剪辑脚本里逐帧/逐段合成，零中间文件画质损失）：
   from rvm_matte import RVMMatteEngine
   eng = RVMMatteEngine(model="resnet50")  # 或 "mobilenetv3"
   eng.reset()
   fgr, pha = eng.step(bgr_frame)          # 返回前景 BGR (uint8) 和发丝级透明度 alpha (float32, 0..1)
   # 高阶现成合成函数：
   out = eng.compose_behind_text(bgr, pha, text="宿命", font_path=..., color=(230,30,30))
   out = eng.compose_comic_outline(bgr, pha, bg_color=(28,24,185), outline_px=6)
   out = eng.compose_triple_shadow(bgr, pha, bg_bgr=..., offset_x=110)

2. 命令行直接处理视频片段：
   python rvm_matte.py --input clip.mp4 --output out.mp4 --mode behind_text --text "命运" --model resnet50
   python rvm_matte.py --input clip.mp4 --output out.mp4 --mode comic_outline --bg-hex "#B91C1C" --outline 6
   python rvm_matte.py --input clip.mp4 --output out.mp4 --mode triple_shadow --offset-x 110
   python rvm_matte.py --input clip.mp4 --output out.mp4 --mode composite --bg-image ink_bg.jpg
   python rvm_matte.py --input clip.mp4 --output mask.mp4 --mode mask
"""
import argparse
import os
import pathlib
import subprocess
import numpy as np
import cv2
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageFont, ImageFilter

MODEL_DIR = pathlib.Path("E:/Apps/VideoModels/rvm")
MODEL_FILES = {
    "mobilenetv3": MODEL_DIR / "rvm_mobilenetv3_fp32.onnx",
    "resnet50": MODEL_DIR / "rvm_resnet50_fp32.onnx",
}

DEFAULT_FONTS = [
    "C:/Windows/Fonts/STXINGKA.TTF",   # 华文行楷（古风书法首选）
    "C:/Windows/Fonts/STKAITI.TTF",    # 华文楷体
    "C:/Windows/Fonts/simhei.ttf",     # 黑体
    "C:/Windows/Fonts/msyhbd.ttc",     # 微软雅黑粗体
]


def get_ffmpeg_exe():
    env_ff = os.environ.get("FFMPEG_BINARY")
    if env_ff and pathlib.Path(env_ff).exists():
        return env_ff
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def find_font(preferred=None):
    if preferred and pathlib.Path(preferred).exists():
        return preferred
    for f in DEFAULT_FONTS:
        if pathlib.Path(f).exists():
            return f
    return None


def hex_to_bgr(hex_str):
    s = hex_str.lstrip("#")
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    return (b, g, r)


class RVMMatteEngine:
    """时间连贯的 RVM 发丝级抠像引擎（自动优先 GPU DirectML/CUDA，否则自动回退多线程 CPU）。"""

    def __init__(self, model="resnet50", downsample_ratio=None, providers=None):
        model_path = MODEL_FILES.get(model, pathlib.Path(model))
        if not model_path.exists():
            # Fallback to the other model if one is missing
            alt = MODEL_FILES["mobilenetv3"] if model == "resnet50" else MODEL_FILES["resnet50"]
            if alt.exists():
                model_path = alt
            else:
                raise FileNotFoundError(f"未找到 RVM 模型权重：{model_path}")

        avail = ort.get_available_providers()
        if providers is None:
            providers = []
            for p in ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider"):
                if p in avail:
                    providers.append(p)
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if "CPUExecutionProvider" in providers and len(providers) == 1:
            so.intra_op_num_threads = max(1, (os.cpu_count() or 8) - 2)
        self.sess = ort.InferenceSession(str(model_path), sess_options=so, providers=providers)
        self.active_provider = self.sess.get_providers()[0]
        self.model_name = model_path.name
        self.downsample_ratio = downsample_ratio
        self.rec = None
        self.reset()

    def reset(self):
        """切换新镜头时务必调用 reset()，避免上一镜头的隐状态残影带入新镜头！"""
        self.rec = [np.zeros((1, 1, 1, 1), dtype=np.float32) for _ in range(4)]

    @staticmethod
    def _auto_downsample(h, w):
        # 官方建议：让推理短边落在 ~512px 左右，发丝精度与速度最均衡
        return float(min(512.0 / max(h, w), 1.0))

    def step(self, bgr_frame, refine_alpha=True):
        """
        输入单帧 BGR (H, W, 3) uint8，返回:
          fgr_bgr: (H, W, 3) uint8 前景净色图（消除背景溢色）
          pha:     (H, W) float32 发丝级透明度 [0.0, 1.0]
        """
        h, w = bgr_frame.shape[:2]
        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        src = np.transpose(rgb, (2, 0, 1))[None, ...]  # (1, 3, H, W)
        dsr = np.array(
            [self.downsample_ratio if self.downsample_ratio is not None else self._auto_downsample(h, w)],
            dtype=np.float32,
        )
        fgr, pha, r1, r2, r3, r4 = self.sess.run(
            None,
            {
                "src": src,
                "r1i": self.rec[0],
                "r2i": self.rec[1],
                "r3i": self.rec[2],
                "r4i": self.rec[3],
                "downsample_ratio": dsr,
            },
        )
        self.rec = [r1, r2, r3, r4]
        pha_2d = np.clip(pha[0, 0], 0.0, 1.0)
        if refine_alpha:
            # 轻微压制极低背景噪点(<0.03)并保持边缘羽化平滑
            pha_2d = np.where(pha_2d < 0.03, 0.0, pha_2d)
        fgr_rgb = np.clip(np.transpose(fgr[0], (1, 2, 0)) * 255.0, 0, 255).astype(np.uint8)
        fgr_bgr = cv2.cvtColor(fgr_rgb, cv2.COLOR_RGB2BGR)
        return fgr_bgr, pha_2d

    @staticmethod
    def alpha_blend(fg_bgr, bg_bgr, pha):
        a = pha[..., None]
        out = fg_bgr.astype(np.float32) * a + bg_bgr.astype(np.float32) * (1.0 - a)
        return np.clip(out, 0, 255).astype(np.uint8)

    @staticmethod
    def compose_behind_text(
        orig_bgr,
        fgr_bgr,
        pha,
        text,
        font_path=None,
        font_size=None,
        color_rgb=(235, 35, 35),
        glow_rgb=(255, 80, 60),
        glow_radius=14,
        y_ratio=0.45,
        letter_spacing=None,
        opacity=0.96,
    ):
        """AE 级文字穿插人物背后（人物遮挡大字）：背景原画 → 发光书法大字 → 发丝级抠出的人物前景。"""
        h, w = orig_bgr.shape[:2]
        fp = find_font(font_path)
        if font_size is None:
            font_size = int(h * 0.36)
        if letter_spacing is None:
            # 2字短词自动拉开字距，避免被居中特写人头完全挡死，让笔画从双肩两侧霸气探出
            letter_spacing = int(w * (0.20 if len(text) <= 2 else 0.04))
        font = ImageFont.truetype(fp, font_size) if fp else ImageFont.load_default()

        # 在透明画布上绘制发光书法大字
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        chars = list(text)
        widths = [draw.textbbox((0, 0), ch, font=font)[2] - draw.textbbox((0, 0), ch, font=font)[0] for ch in chars]
        total_w = sum(widths) + letter_spacing * max(0, len(chars) - 1)
        x = (w - total_w) // 2
        y = int(h * y_ratio - font_size * 0.55)

        if glow_radius > 0:
            glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow_layer)
            cx = x
            for ch, cw in zip(chars, widths):
                gd.text((cx, y), ch, font=font, fill=(*glow_rgb, int(200 * opacity)))
                cx += cw + letter_spacing
            glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(glow_radius))
            layer = Image.alpha_composite(layer, glow_layer)
            draw = ImageDraw.Draw(layer)

        cx = x
        for ch, cw in zip(chars, widths):
            # 细微暗影增强立体层次
            draw.text((cx + 3, y + 4), ch, font=font, fill=(0, 0, 0, int(130 * opacity)))
            draw.text((cx, y), ch, font=font, fill=(*color_rgb, int(255 * opacity)))
            cx += cw + letter_spacing

        # 1) 把文字合成到原画面上
        base_rgba = Image.fromarray(cv2.cvtColor(orig_bgr, cv2.COLOR_BGR2RGBA))
        with_text = Image.alpha_composite(base_rgba, layer)
        bg_with_text = cv2.cvtColor(np.array(with_text), cv2.COLOR_RGBA2BGR)

        # 2) 用发丝级 alpha 把人物前景盖回文字上方，形成真实遮挡
        return RVMMatteEngine.alpha_blend(fgr_bgr, bg_with_text, pha)

    @staticmethod
    def compose_comic_outline(
        fgr_bgr,
        pha,
        bg_bgr=None,
        bg_color_bgr=(30, 24, 175),
        outline_px=7,
        outline_color_bgr=(250, 250, 250),
        shadow_offset=(12, 10),
    ):
        """抖音爆款红底白边漫画描边抠像（如《清纯到黑化》《红底拼贴》）。"""
        h, w = fgr_bgr.shape[:2]
        if bg_bgr is None:
            bg = np.full((h, w, 3), bg_color_bgr, dtype=np.uint8)
            # 加微妙中心径向暗角，避免纯色底塑料感
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            dist = np.sqrt(((xx - w * 0.5) / (w * 0.5)) ** 2 + ((yy - h * 0.5) / (h * 0.5)) ** 2)
            vig = np.clip(1.0 - 0.35 * (dist ** 1.8), 0.55, 1.0)[..., None]
            bg = (bg.astype(np.float32) * vig).astype(np.uint8)
        else:
            bg = cv2.resize(bg_bgr, (w, h))

        # 柔和投影
        sx, sy = shadow_offset
        if sx != 0 or sy != 0:
            M = np.float32([[1, 0, sx], [0, 1, sy]])
            sh = cv2.warpAffine(pha, M, (w, h))
            sh = cv2.GaussianBlur(sh, (0, 0), sigmaX=8) * 0.45
            bg = (bg.astype(np.float32) * (1.0 - sh[..., None])).astype(np.uint8)

        # 膨胀 alpha 生成光滑白边描边
        k = max(3, int(outline_px) * 2 + 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        dilated = cv2.dilate((pha * 255).astype(np.uint8), kernel).astype(np.float32) / 255.0
        dilated = cv2.GaussianBlur(dilated, (0, 0), sigmaX=1.2)
        outline_layer = np.full((h, w, 3), outline_color_bgr, dtype=np.uint8)
        with_outline = RVMMatteEngine.alpha_blend(outline_layer, bg, dilated)
        return RVMMatteEngine.alpha_blend(fgr_bgr, with_outline, pha)

    @staticmethod
    def compose_triple_shadow(
        orig_bgr,
        fgr_bgr,
        pha,
        bg_bgr=None,
        offset_x=120,
        side_scale=0.92,
        side_alpha=0.72,
        tint_bgr=(35, 30, 175),
    ):
        """AE 级三连人影破屏（左影 + 右影 + 居中主人物，带红暗影调与景深缩放）。"""
        h, w = orig_bgr.shape[:2]
        if bg_bgr is None:
            # 原画面压暗并偏冷/偏红做深邃背景
            bg = (orig_bgr.astype(np.float32) * 0.35 + np.array(tint_bgr, dtype=np.float32) * 0.35)
            bg = np.clip(bg, 0, 255).astype(np.uint8)
            bg = cv2.GaussianBlur(bg, (0, 0), sigmaX=6)
        else:
            bg = cv2.resize(bg_bgr, (w, h))

        canvas = bg.copy()
        for sign in (-1, 1):
            sw, sh = int(w * side_scale), int(h * side_scale)
            sf = cv2.resize(fgr_bgr, (sw, sh), interpolation=cv2.INTER_LINEAR)
            sa = cv2.resize(pha, (sw, sh), interpolation=cv2.INTER_LINEAR) * side_alpha
            # 给左右分身轻微色调统一
            sf = np.clip(sf.astype(np.float32) * 0.82 + np.array(tint_bgr, dtype=np.float32) * 0.18, 0, 255).astype(np.uint8)
            cx = (w - sw) // 2 + sign * int(offset_x)
            cy = (h - sh) // 2 + int((h - sh) * 0.35)
            # 安全裁切粘贴
            x1, y1 = max(0, cx), max(0, cy)
            x2, y2 = min(w, cx + sw), min(h, cy + sh)
            if x2 > x1 and y2 > y1:
                sub_fg = sf[y1 - cy : y2 - cy, x1 - cx : x2 - cx]
                sub_a = sa[y1 - cy : y2 - cy, x1 - cx : x2 - cx]
                canvas[y1:y2, x1:x2] = RVMMatteEngine.alpha_blend(sub_fg, canvas[y1:y2, x1:x2], sub_a)

        return RVMMatteEngine.alpha_blend(fgr_bgr, canvas, pha)


def process_video_cli(args):
    cap = cv2.VideoCapture(args.input)
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频：{args.input}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    eng = RVMMatteEngine(model=args.model, downsample_ratio=args.downsample)
    print(f"[RVM] model={eng.model_name} provider={eng.active_provider} size={w}x{h} fps={fps:.2f} frames={total}")

    bg_img = cv2.imread(args.bg_image) if args.bg_image else None
    bg_color = hex_to_bgr(args.bg_hex)
    text_rgb = tuple(int(args.text_hex.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))

    ff = get_ffmpeg_exe()
    cmd = [
        ff, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{w}x{h}", "-pix_fmt", "bgr24", "-r", f"{fps:.6f}",
        "-i", "-",
        "-i", args.input,
        "-map", "0:v:0", "-map", "1:a?",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-shortest",
        args.output,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if args.max_frames and idx >= args.max_frames:
            break
        fgr, pha = eng.step(frame)
        if args.mode == "mask":
            m = np.clip(pha * 255.0, 0, 255).astype(np.uint8)
            out = cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)
        elif args.mode == "behind_text":
            out = eng.compose_behind_text(frame, fgr, pha, text=args.text, color_rgb=text_rgb)
        elif args.mode == "comic_outline":
            out = eng.compose_comic_outline(fgr, pha, bg_bgr=bg_img, bg_color_bgr=bg_color, outline_px=args.outline)
        elif args.mode == "triple_shadow":
            out = eng.compose_triple_shadow(frame, fgr, pha, bg_bgr=bg_img, offset_x=args.offset_x, tint_bgr=bg_color)
        elif args.mode == "composite":
            bg = cv2.resize(bg_img, (w, h)) if bg_img is not None else np.full((h, w, 3), bg_color, dtype=np.uint8)
            out = eng.alpha_blend(fgr, bg, pha)
        else:
            out = fgr
        proc.stdin.write(out.tobytes())
        idx += 1

    cap.release()
    proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", "ignore")
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg 编码失败 (rc={rc}): {err[-400:]}")
    print(f"[RVM] DONE -> {args.output} ({idx} frames)")


def main():
    p = argparse.ArgumentParser(description="RVM 发丝级视频抠像与 AE 级前景合成工具")
    p.add_argument("--input", required=True, help="输入视频路径")
    p.add_argument("--output", required=True, help="输出视频路径")
    p.add_argument("--mode", default="behind_text", choices=["behind_text", "comic_outline", "triple_shadow", "composite", "mask"])
    p.add_argument("--model", default="resnet50", choices=["resnet50", "mobilenetv3"])
    p.add_argument("--downsample", type=float, default=None, help="推理降采样比（默认自动适配512px）")
    p.add_argument("--text", default="宿命", help="behind_text 模式下的书法大字")
    p.add_argument("--text-hex", default="#DC2626", help="文字颜色 HEX")
    p.add_argument("--bg-hex", default="#991B1B", help="背景色 HEX")
    p.add_argument("--bg-image", default=None, help="自定义背景图片路径")
    p.add_argument("--outline", type=int, default=7, help="comic_outline 白边像素宽度")
    p.add_argument("--offset-x", type=int, default=120, help="triple_shadow 左右分身水平偏移")
    p.add_argument("--max-frames", type=int, default=0, help="调试用：最大处理帧数")
    args = p.parse_args()
    process_video_cli(args)


if __name__ == "__main__":
    main()
