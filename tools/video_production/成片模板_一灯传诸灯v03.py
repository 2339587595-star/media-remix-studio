# -*- coding: utf-8 -*-
"""兰香如故·知春馆姐妹《一灯传诸灯》v03（用户看v02：整体很好；顶部小白字说明突兀；1分10秒原声出现时带背景音。
  v03：说明改为贴留白的竖排行楷，暗处暖白、亮处墨色，柔影无描边；蕺儿含泪镜去字；原声加伴奏参照残留抑制、收紧门控，少抬人声、多让歌曲）
v02原说明：（v01修正：取帧加fps统一帧率，原VFR素材按真实时间戳取帧；全部切点按真实镜头边界内收；结尾改字卡）
v01原说明：（owner: claude-yideng-20261022）
故事三问：
  开头：EP44 马车里兰香说“经文中说，以一灯传诸灯”，二妹妹跟着复述；兰香说“可我点一盏灯，你点一盏灯，
        玉蝉 甘棠 宝盖 小莲，还有芙蓉秀蕺儿她们，都点一盏灯”——一盏灯很弱，她把姐妹们一个个点名。
  中间：她们曾经互相点亮的真实小事（守岁同去跌千金、庆功宴互敬、为甘棠买《三字经》、给蕺儿凑盘缠、
        蕺儿含泪、雪中送别），再到 EP45 夜里女眷们一人一盏灯站出来、兰香点起火折子。
  结尾：劫后“大嫂 没事吧”“我没事 你们呢”，众女子聚在一起；二妹妹在 EP44 那句没说完的后半句
        “终至万灯皆明”在此落下——灯从兰香传到了她嘴里。
台词全部为原剧演员原声；EP45 夜里那句“终至万灯皆明”画面不见说话人，故不用它的声音，改用 EP44 正面可核的版本。
复用：juelu/build_v04.py 的取帧、文字、Codex 05b 混音与 Demucs 门控做法；特效按本片重写（暖光点名、灯光晕、漏光、烛光径向接管）。
避开：绝路 v04 的 EP45 1851–1905 窗；红昭愿/以花喻人用过的 EP45 1779.0–1779.6 兰香执灯；codex-jier 用过的 EP31 1946.8–1953.7、2103.8–2112.9。
跳过 EP45 2006–2031 片中赌场广告。"""
# 2026-10-23：本文件是原版个案源码，非通用混音预设。
# 下方原混音保留用于追溯；随对白加深降乐不能默认移植。
# 先核共识、场景前提和已验证案例，再在新owner中适配并实际听审。
import json, math, subprocess, hashlib
import numpy as np, cv2, soundfile as sf
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import uniform_filter1d

FF = (lambda _p: _p if __import__("os").path.exists(_p) else __import__("imageio_ffmpeg").get_ffmpeg_exe())("C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe")
SRC = "E:/自媒体原剧素材/兰香如故/全47集_小体积/EP{ep}_兰香如故.mp4"
HERE = Path(__file__).parent
SONG = HERE / "sep/yiqu_44k.wav"   # 由 E:/CodexWork/自媒体旧工作区_20261011/outputs/兰香如故OST试听/02_郁可唯_一曲微茫.mp3 解码（44.1k立体声，与分析用wav零偏移）
VOC = {"44": (HERE / "voice/sep/htdemucs/ep44/vocals.wav", 822.0), "45": (HERE / "voice/sep/htdemucs/ep45/vocals.wav", 2031.5)}
OUT = Path("D:/Users/Lenovo/Documents/ChatGPT/自媒体/outputs/2026-10-22/兰香如故/知春馆姐妹/一灯传诸灯/v03_claude-yideng-20261022")
OUT.mkdir(parents=True, exist_ok=True)
FPS, W, H, FW, FH, SR = 30, 1280, 720, 1920, 1080, 44100
SFPS = 30000 / 1001
CROP = "crop=924:520:78:0"     # 去掉底部压制字幕与左侧竖排字（沿用绝路v04）
TOTAL = 83.90
rng = np.random.default_rng(22)
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

def ease(p): p = float(np.clip(p, 0, 1)); return p * p * (3 - 2 * p)

# ---------------- 节拍：伴奏重音网格（analysis.json 节拍，按片段切点就近吸附） ----------------
_an = json.load(open("D:/Users/Lenovo/Documents/ChatGPT/自媒体/work/music/analysis.json", encoding="utf-8"))
BEATS = np.array([b for k, v in _an.items() if "微茫" in k for b in v["beats"]])
def snap(t, tol=.24):
    b = BEATS[np.argmin(np.abs(BEATS - t))]
    return float(b) if abs(b - t) <= tol else t

# ---------------- 片段表：(id, ep, 源入, 源出, 出入, 出出, 风格, 字幕) ----------------
SEG = []
def seg(i, ep, s0, s1, o0, o1, style, cap=None): SEG.append(dict(id=i, ep=ep, s0=s0, s1=s1, o0=o0, o1=o1, style=style, cap=cap))
bc = [snap(x) for x in (22.55, 26.30, 30.00, 33.30, 36.90, 40.60, 43.40, 45.90)]
# A 前奏：EP44 原声（同期，原速）
seg("A2_兰香_一灯传诸灯", "44", 823.80, 830.30, 0.00, 6.50, "ep44")
seg("A3_二妹妹_复述", "44", 833.20, 837.60, 6.50, 10.90, "ep44")
seg("A4_兰香_点名", "44", 847.25, 847.25 + bc[0] - 10.90, 10.90, bc[0], "ep44")
# B 主歌：往事（无对白，画面承担）
seg("B1_守岁跌千金", "10", 2109.60, 2113.35, bc[0], bc[1], "mem", "守岁夜  一起去跌千金")
seg("B2_庆功宴互敬", "18", 1948.15, 1951.10, bc[1], bc[2], "mem", "庆功宴上  姐妹们互相敬酒")
seg("B3_三字经", "19", 718.80, 722.00, bc[2], bc[3], "mem", "甘棠想识字  兰香送来《三字经》")
seg("B4_凑盘缠", "31", 1918.52, 1921.95, bc[3], bc[4], "mem", "要去泉州了  姐妹们给蕺儿凑盘缠")
seg("B5_蕺儿含泪", "31", 1938.30, 1941.90, bc[4], bc[5], "mem")
seg("B6_雪中送别", "31", 2083.50, 2086.25, bc[5], bc[6], "mem", "雪中  送她们去泉州")
seg("B7_兰香送别笑", "31", 2120.52, 2123.00, bc[6], bc[7], "mem")
# 空隙：第一排灯
seg("G_一排灯", "45", 1722.72, 1723.58, bc[7], 47.44, "night")
# C 副歌：EP45 夜里的灯
cc = [47.44] + [snap(x) for x in (47.88, 49.20, 51.06, 52.92, 54.78, 59.43, 61.29, 63.15)] + [69.00]
seg("C1_火苗", "45", 1725.14, 1725.30, cc[0], cc[1], "night")
seg("C2_人群中的灯", "45", 1725.64, 1726.18, cc[1], cc[2], "night")
seg("C3_兰香抬眼", "45", 1728.93, 1730.30, cc[2], cc[3], "night")
seg("C4_两人执灯", "45", 1737.52, 1738.30, cc[3], cc[4], "night")
seg("C5_女眷成列", "45", 1740.05, 1741.30, cc[4], cc[5], "night")
seg("C6_兰香点火", "45", 1775.70, 1778.90, cc[5], cc[6], "night")
seg("C7_众人相望", "45", 1779.90, 1781.20, cc[6], cc[7], "night")
seg("C8_灯阵", "45", 1783.95, 1785.25, cc[7], cc[8], "night")
seg("C9_烛光一笑", "45", 1809.62, 1813.40, cc[8], cc[9], "night")
# D 间奏：劫后（同期原声，原速），尾句 EP44 二妹妹画外
seg("D1_大嫂没事吧", "45", 2031.97, 2034.92, 69.00, 71.95, "after")
seg("D2_众人赶来", "45", 2039.90, 2042.45, 71.95, 74.50, "after")
seg("D3_我没事你们呢", "45", 2043.40, 2047.30, 74.50, 78.40, "after")
seg("D4_聚在一起", "45", 2051.82, 2053.42, 78.40, 81.40, "after")
seg("E_字卡", "45", 2053.40, 2053.42, 81.40, TOTAL, "card")

# 声音：(id, ep, 源入, 源出, 出入, 同步片段)
VO = [("v_A2", "44", 825.25, 829.45, None, "A2_兰香_一灯传诸灯"),
      ("v_A3", "44", 833.45, 837.00, None, "A3_二妹妹_复述"),
      ("v_A4", "44", 847.45, 857.90, None, "A4_兰香_点名"),
      ("v_D1", "45", 2031.97, 2034.30, None, "D1_大嫂没事吧"),
      ("v_D3", "45", 2044.85, 2046.95, None, "D3_我没事你们呢"),
      ("v_end_二妹妹_终至万灯皆明", "44", 838.40, 840.55, 79.00, None)]

# ---------------- 取帧（内部 1280x720，原生帧率，按需加载） ----------------
CACHE = {}
def load(sg):
    if sg["id"] in CACHE: return CACHE[sg["id"]]
    a = sg["s0"] - .15; dur = sg["s1"] - sg["s0"] + .45
    raw = subprocess.run([FF, "-v", "error", "-ss", f"{a:.3f}", "-i", SRC.format(ep=sg["ep"]), "-t", f"{dur:.3f}",
                          "-vf", f"fps=30000/1001,{CROP},scale={W}:{H}:flags=lanczos", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8)[: len(raw) // (W * H * 3) * W * H * 3].reshape(-1, H, W, 3)
    CACHE[sg["id"]] = (a, fr); return CACHE[sg["id"]]

def frame_at(sg, t):
    """输出时刻 t → 该片段的源画面（线性映射；慢放时相邻帧加权）"""
    a, fr = load(sg)
    st = sg["s0"] + (t - sg["o0"]) * (sg["s1"] - sg["s0"]) / (sg["o1"] - sg["o0"])
    st = float(np.clip(st, sg["s0"], sg["s1"] - 1 / SFPS))
    x = (st - a) * SFPS; i = int(np.clip(math.floor(x), 0, len(fr) - 1)); j = min(i + 1, len(fr) - 1); w = float(np.clip(x - i, 0, 1))
    if w < .02 or i == j: return fr[i].astype(np.float32)
    return fr[i].astype(np.float32) * (1 - w) + fr[j].astype(np.float32) * w

# ---------------- 调色与光 ----------------
VIG = np.clip(1 - .38 * (((xx - W / 2) / (W * .62)) ** 2 + ((yy - H / 2) / (H * .7)) ** 2), .55, 1)[..., None]
def mem(f):    # 往事：轻微暖、柔，提一点黑位
    soft = cv2.GaussianBlur(f, (0, 0), 3)
    g = f * .82 + soft * .18
    g = g * np.array([.93, 1.0, 1.07], np.float32) + np.array([6, 8, 12], np.float32)
    return np.clip(g * (VIG * .6 + .4), 0, 255)
def bloom(f, k=.55, th=185, sig=16):   # 灯光晕：只放大原画里的灯火亮部
    lum = f @ np.array([.114, .587, .299], np.float32)
    hi = np.clip((lum - th) / (255 - th), 0, 1)[..., None] * f
    b = cv2.GaussianBlur(hi, (0, 0), sig) * np.array([.55, .85, 1.25], np.float32)
    return np.clip(f + b * k, 0, 255)
def night(f): return bloom(f * (VIG * .5 + .5))
def after(f): return bloom(f, .35)

def glow_dot(c, cx, cy, r, inten, col=(90, 175, 255)):
    lay = np.zeros((H, W), np.float32); cv2.circle(lay, (int(cx), int(cy)), max(1, int(r * .6)), 1.0, -1, cv2.LINE_AA)
    lay = cv2.GaussianBlur(lay, (0, 0), r * .45) * inten * 2.2 + cv2.GaussianBlur(lay, (0, 0), r * 1.8) * inten * 1.6
    return np.clip(c + lay[..., None] * np.array(col, np.float32), 0, 255)

def leak(c, p):   # 暖色漏光：p 0..1，中段最亮
    a = math.sin(math.pi * np.clip(p, 0, 1)) ** 1.5
    if a <= 0: return c
    cx = W * (-.1 + 1.2 * p); g1 = np.exp(-(((xx - cx) / (W * .30)) ** 2 + ((yy - H * .35) / (H * .65)) ** 2))
    g2 = np.exp(-(((xx - (W - cx)) / (W * .22)) ** 2 + ((yy - H * .8) / (H * .5)) ** 2))
    add = g1[..., None] * np.array([60, 150, 255], np.float32) + g2[..., None] * np.array([110, 120, 235], np.float32)
    return np.clip(255 - (255 - c) * (1 - add * a / 255 * .42), 0, 255)

def radial(cx, cy, p, feather=170):
    R = p * math.hypot(W, H) * 1.05
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) + 5 * np.sin(np.arctan2(yy - cy, xx - cx) * 5 + p * 4)
    return np.clip((R - d) / feather, 0, 1), np.exp(-((d - R + feather * .5) / 70) ** 2)

# ---------------- 文字（在 1080p 画面上排） ----------------
def font(n, s):
    try: return ImageFont.truetype(f"C:/Windows/Fonts/{n}", s)
    except Exception: return ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", s)
F_BIG, F_END, F_CAP, F_NAME, F_TITLE = font("STXINGKA.TTF", 104), font("STXINGKA.TTF", 120), font("simkai.ttf", 40), font("STXINGKA.TTF", 50), font("STXINGKA.TTF", 40)
RED, WHITE, GOLD = (236, 44, 48), (255, 249, 238), (240, 208, 140)

def draw_text(img, items):
    """items: (段列表[(文字,颜色)], 字体, (x,y), alpha, anchor['mm'|'lm'], 描边)"""
    pim = Image.fromarray(img[..., ::-1]).convert("RGBA"); lay = Image.new("RGBA", pim.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    for parts, f, (x, y), al, anc, sw in items:
        if al <= 0: continue
        tw = sum(d.textlength(s, font=f) for s, _ in parts); x0 = x - tw / 2 if anc == "mm" else x
        for s, col in parts:
            d.text((x0, y), s, font=f, fill=col + (int(255 * al),), stroke_width=sw, stroke_fill=(18, 10, 6, int(200 * al)), anchor="lm")
            x0 += d.textlength(s, font=f)
    return np.array(Image.alpha_composite(pim, lay).convert("RGB"))[..., ::-1].copy()

from PIL import ImageFilter
# 竖排说明：(片段id, 文本(两空格分列), 首列中心x, 顶端y, 色调 'light'|'ink')；位置按各镜留白（check/caption_layout.jpg）
VCAP = {"B1_守岁跌千金": ("守岁夜  一起去跌千金", 96, 330, "light"),
        "B2_庆功宴互敬": ("庆功宴上  姐妹们互相敬酒", 128, 150, "light"),
        "B3_三字经": ("甘棠想识字  兰香送来︽三字经︾", 112, 120, "light"),
        "B4_凑盘缠": ("要去泉州了  姐妹们给蕺儿凑盘缠", 700, 70, "ink"),
        "B6_雪中送别": ("雪中  送她们去泉州", 1770, 160, "light"),
        "D1_大嫂没事吧": ("劫后", 110, 200, "light")}
F_V = font("STXINGKA.TTF", 50)
def vcap(img, text, x0, y0, tone, al, drift):
    if al <= 0: return img
    pim = Image.fromarray(img[..., ::-1]).convert("RGBA"); W_, H_ = pim.size
    lay = Image.new("RGBA", (W_, H_), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    col = (247, 236, 212) if tone == "light" else (46, 34, 28)
    for ci, colt in enumerate(text.split("  ")):
        x = x0 - ci * 70; y = y0 + drift + (ci * 52)
        for ch in colt:
            d.text((x, y), ch, font=F_V, fill=col + (255,), anchor="mt"); y += 57
    a = lay.split()[3]
    sh = a.filter(ImageFilter.GaussianBlur(7)).point(lambda v: int(v * (.85 if tone == "light" else .6)))
    shc = (8, 5, 3) if tone == "light" else (255, 250, 240)
    shadow = Image.new("RGBA", (W_, H_), shc + (0,)); shadow.putalpha(sh)
    blur = 2.2 * (1 - min(1, al * 1.4))
    if blur > .2: lay = lay.filter(ImageFilter.GaussianBlur(blur))
    for L_ in (shadow, lay):
        A = L_.split()[3].point(lambda v: int(v * al)); L_.putalpha(A); pim = Image.alpha_composite(pim, L_)
    return np.array(pim.convert("RGB"))[..., ::-1].copy()

def env(t, a, b, fi=.35, fo=.35): return ease((t - a) / fi) * ease((b - t) / fo)

# A4 点名：名字落点（源秒，按分离人声起音）→ 背景暖光位置（内部坐标）与名字位置（1080p）
NAMES = [("玉蝉", 851.85, (230, 150), (330, 205)), ("甘棠", 852.65, (1060, 130), (1520, 180)),
         ("宝盖", 853.35, (170, 420), (250, 640)), ("小莲", 853.95, (1110, 400), (1670, 610)),
         ("芙蓉秀", 855.05, (330, 610), (500, 935)), ("蕺儿", 855.85, (960, 620), (1430, 940))]
ALL_LIT = 856.60   # “都点一盏灯”

def seg_at(t): return [s for s in SEG if s["o0"] - 1e-6 <= t < s["o1"] - 1e-6] or [SEG[-1]]

def styled(sg, t):
    st = sg["style"]
    if st == "card": return np.zeros((H, W, 3), np.float32)
    f = frame_at(sg, t)
    if st == "mem": return mem(f)
    if st == "night": return night(f)
    if st == "after": return after(f)
    if st == "card": return np.zeros((H, W, 3), np.float32)
    return f

# 转场：(输出切点, 类型, 半宽)
TR = {round(bc[0], 3): ("leak", .32), round(bc[1], 3): ("leak", .26), round(bc[2], 3): ("dis", .2), round(bc[3], 3): ("leak", .26),
      round(bc[4], 3): ("dis", .2), round(bc[5], 3): ("leak", .26), round(bc[6], 3): ("dis", .22), round(bc[7], 3): ("dark", .25),
      round(cc[6], 3): ("radial", .45), 69.00: ("whitedip", .35), 81.40: ("dark", .45)}

def render(t):
    cur = seg_at(t)[0]; idx = SEG.index(cur)
    img = styled(cur, t)
    # 交叠转场
    for cut, (kind, hw) in TR.items():
        if abs(t - cut) < hw and kind in ("leak", "dis", "dark", "whitedip"):
            p = (t - (cut - hw)) / (2 * hw)
            a_s = [s for s in SEG if abs(s["o1"] - cut) < 1e-3][0]; b_s = [s for s in SEG if abs(s["o0"] - cut) < 1e-3][0]
            A = img if cur is a_s else styled(a_s, t)     # 越界时 frame_at 夹在本片段源窗内（不借邻镜）
            B = img if cur is b_s else styled(b_s, t)
            if kind == "dark":
                m = ease(p); img = A * max(0, 1 - 2 * m) ** 1.2 if m < .5 else B * min(1, 2 * m - 1) ** 1.2
            elif kind == "whitedip":
                m = ease(p); base = A * (1 - m) + B * m; img = np.clip(base + 255 * .55 * math.sin(math.pi * m) * np.array([.85, .95, 1.0], np.float32), 0, 255)
            else:
                m = ease(p); img = A * (1 - m) + B * m
                if kind == "leak": img = leak(img, p)
    # 烛光径向接管：C6 末尾火折子处 → C7
    cut = cc[6]; hw = .45
    if cut - .05 <= t < cut + hw * 2 - .05:
        p = (t - (cut - .05)) / (hw * 2)
        A = styled(SEG[[s["id"] for s in SEG].index("C6_兰香点火")], cut - 1e-3); B = styled(SEG[[s["id"] for s in SEG].index("C7_众人相望")], max(t, cut))
        m, ring = radial(642, 455, ease(p))
        img = A * (1 - m[..., None]) + B * m[..., None] + ring[..., None] * np.array([30, 95, 190], np.float32) * (1 - p) * .6
    # 开头淡入
    if t < 1.0: img = img * ease(t / 1.0)
    # A4 点名：画面先暗下来，每念一个名字，那一处被一盏暖光重新照亮；“都点一盏灯”时整幅回亮
    if cur["id"] == "A4_兰香_点名":
        st = cur["s0"] + (t - cur["o0"])
        dim = .58 * ease((st - 850.2) / 1.5) * (1 - ease((st - ALL_LIT) / .9))
        lit = np.zeros((H, W), np.float32)
        for nm, ts, (cx, cy), _ in NAMES:
            k = ease((st - ts) / .35)
            if k > 0: lit = np.maximum(lit, k * np.exp(-(((xx - cx) / 170) ** 2 + ((yy - cy) / 150) ** 2)))
        face = np.exp(-(((xx - 640) / 210) ** 2 + ((yy - 340) / 250) ** 2))      # 脸始终留亮，不被压暗
        keep = np.clip(1 - dim * (1 - np.maximum(lit, face * .85)), 0, 1)[..., None]
        img = img * keep
        for nm, ts, (cx, cy), _ in NAMES:
            k = ease((st - ts) / .35)
            if k > 0:
                fl = 1 + .07 * math.sin(t * 8.5 + cx)
                img = glow_dot(img, cx, cy, 34, (.75 + .25 * ease((st - ALL_LIT) / .6)) * k * fl)
        img = np.clip(img + 18 * ease((st - ALL_LIT) / .9) * (1 - ease((st - 858.3) / .5)) * np.array([.5, .8, 1.0], np.float32), 0, 255)
        z = 1 + .045 * (t - cur["o0"]) / (cur["o1"] - cur["o0"])
        M = np.float32([[z, 0, W / 2 - z * W / 2], [0, z, H * .42 - z * H * .42]]); img = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    # 副歌第一拍与点火瞬间的短亮
    for hit, k0 in ((47.44, .38), (cc[5] + (1777.75 - 1775.70) / ((1778.90 - 1775.70) / (cc[6] - cc[5])), .10)):
        d = t - hit
        if 0 <= d < .18: img = np.clip(img * (1 - k0 * (1 - d / .18)) + 255 * k0 * (1 - d / .18) * np.array([.8, .92, 1.0], np.float32), 0, 255)
    # 结尾淡出
    up = cv2.resize(np.clip(img, 0, 255).astype(np.uint8), (FW, FH), interpolation=cv2.INTER_LANCZOS4)
    # ---- 文字 ----
    items = []
    if cur["id"] == "A2_兰香_一灯传诸灯":
        al = env(t, 3.35, 6.35, .45, .35)
        items.append(([("以", WHITE), ("一灯", RED), ("传诸灯", WHITE)], F_BIG, (FW * .50, 150), al, "mm", 3))
    if cur["id"] == "A4_兰香_点名":
        st = cur["s0"] + (t - cur["o0"])
        for nm, ts, (cx, cy), _ in NAMES:
            al = ease((st - ts) / .35) * ease((858.75 - st) / .4)
            items.append(([(nm, GOLD)], F_NAME, (cx * 1.5, cy * 1.5 + 62 + 10 * (1 - ease((st - ts) / .35))), al, "mm", 2))
    if t > 79.2:
        al = env(t, 79.10, TOTAL - .1, .6, .9)
        items.append(([("终至", WHITE), ("万灯", RED), ("皆明", WHITE)], F_END, (FW * .5, FH * .17), al, "mm", 3))
    if items: up = draw_text(up, items)
    if cur["id"] in VCAP:
        tx, x0, y0, tone = VCAP[cur["id"]]
        a0, a1 = cur["o0"] + .45, cur["o1"] - .1
        if cur["id"] == "D1_大嫂没事吧": a0, a1 = 69.35, 71.6
        al = env(t, a0, a1, .55, .4); drift = 14 * (1 - ease((t - a0) / .8))
        up = vcap(up, tx, x0, y0, tone, al, drift)
    # 释放不再需要的片段
    for k in list(CACHE):
        s = next(x for x in SEG if x["id"] == k)
        if s["o1"] < t - 1.0: del CACHE[k]
    return up

from scipy.signal import stft as _stft, istft as _istft
def clean_voice(v, n, sr):
    """分离人声里残留的原剧配乐：以同窗伴奏轨为参照做软掩膜（越像伴奏的频点压得越多），保留人声主体"""
    out = np.zeros_like(v)
    for c in range(v.shape[1]):
        _, _, V = _stft(v[:, c], sr, nperseg=2048, noverlap=1536); _, _, N = _stft(n[:, c], sr, nperseg=2048, noverlap=1536)
        Pv, Pn = np.abs(V) ** 2, np.abs(N) ** 2
        Pn = uniform_filter1d(Pn, 5, axis=1)
        m = Pv / (Pv + 1.6 * Pn + 1e-12); m = uniform_filter1d(m, 3, axis=1); m = np.clip(m, .12, 1)
        _, x = _istft(V * m, sr, nperseg=2048, noverlap=1536); out[:, c] = x[: len(v)] if len(x) >= len(v) else np.pad(x, (0, len(v) - len(x)))
    return out.astype(np.float32)

def write_ledger():
    segd = {s['id']: s for s in SEG}
    rows = [dict(id=s["id"], asset=SRC.format(ep=s["ep"]), source_in=s["s0"], source_out=s["s1"], timeline_in=round(s["o0"], 3), timeline_out=round(s["o1"], 3),
                 continuity_id=s["id"]) for s in SEG if s["style"] != "card"]
    for vid_, ep, a, b, out_in, sync in VO:
        if sync: s = segd[sync]; oi = s["o0"] + (a - s["s0"]); rows.append(dict(id=vid_, asset=SRC.format(ep=ep), source_in=a, source_out=b, timeline_in=round(oi, 3), timeline_out=round(oi + b - a, 3), continuity_id=sync))
        else: rows.append(dict(id=vid_, asset=SRC.format(ep=ep), source_in=a, source_out=b, timeline_in=out_in, timeline_out=round(out_in + b - a, 3)))
    rows.append(dict(id="music_一曲微茫", asset=str(SONG), source_in=0.0, source_out=TOTAL, timeline_in=0.0, timeline_out=TOTAL))
    json.dump(dict(fps=FPS, segments=rows), open(HERE / "source-usage_v03.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    write_ledger()
    n = int(round(TOTAL * FPS)); vid = OUT / "_v.mp4"
    final_prev = OUT / "一灯传诸灯_知春馆姐妹_v03_1080p.mp4"
    if not vid.exists() and final_prev.exists():   # 只改音频时复用已渲染画面（视频流直接复制）
        subprocess.run([FF, "-y", "-v", "error", "-i", str(final_prev), "-an", "-c:v", "copy", str(vid)])
    if not vid.exists():
      pp = subprocess.Popen([FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{FW}x{FH}", "-r", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", str(vid)], stdin=subprocess.PIPE)
      for i in range(n):
          pp.stdin.write(render(i / FPS).tobytes())
          if i % 300 == 0: print("frame", i, "/", n, flush=True)
      pp.stdin.close(); pp.wait()

    # ---------------- 音频：原版个案参数（非共识；实际目标+4dB，降乐2.5至9dB，不能默认复用） ----------------
    L = int(TOTAL * SR); song, ssr = sf.read(str(SONG), dtype="float32")
    if song.ndim == 1: song = np.stack([song, song], 1)
    assert ssr == SR, ssr
    music = song[:L].copy(); voice = np.zeros_like(music); duck = np.zeros(L, np.float32); rep = []
    segd = {s["id"]: s for s in SEG}
    for vid_, ep, a, b, out_in, sync in VO:
        if sync: s = segd[sync]; out_in = s["o0"] + (a - s["s0"])
        y, vsr = sf.read(str(VOC[ep][0]), dtype="float32"); off = VOC[ep][1]
        nv, _ = sf.read(str(VOC[ep][0]).replace("vocals.wav", "no_vocals.wav"), dtype="float32")
        i0, i1 = int((a - off) * vsr), int((b - off) * vsr)
        y = clean_voice(y[i0:i1].copy(), nv[i0:i1].copy(), vsr)
        hop = int(.02 * vsr); nfr = len(y) // hop
        db = 20 * np.log10(np.array([np.sqrt(np.mean(y[i * hop:(i + 1) * hop] ** 2)) for i in range(nfr)]) + 1e-9)
        on = uniform_filter1d((db > db.max() - 20).astype(float), 9) > .3; on = uniform_filter1d(on.astype(float), 7) > 0
        g = np.pad(np.repeat(on.astype(np.float32), hop), (0, len(y) - nfr * hop)); g = uniform_filter1d(g, int(.03 * vsr))
        fade = int(.04 * vsr); g[:fade] *= np.linspace(0, 1, fade); g[-fade:] *= np.linspace(1, 0, fade)
        y *= g[:, None]; at = int(out_in * SR); y = y[: L - at]; act = g[: len(y)] > .8; ml = music[at:at + len(y)]
        vr = float(np.sqrt(np.mean(y[act] ** 2) + 1e-12)); mr = float(np.sqrt(np.mean(ml[act] ** 2) + 1e-12))
        need = 20 * math.log10(mr * 10 ** (4 / 20) / max(vr, 1e-7))     # 人声比当地音乐高约4dB
        g_db = float(np.clip(need, -12, 6)); d_db = float(np.clip(2.5 + max(0, need - g_db), 2.5, 9))   # 人声最多抬6dB，其余靠让歌曲
        gain = 10 ** (g_db / 20)
        voice[at:at + len(y)] += y * gain; duck[at:at + len(y)] = np.maximum(duck[at:at + len(y)], g[: len(y)] * d_db)
        rep.append(dict(id=vid_, src=[a, b], out_in=round(out_in, 3), gain_db=round(g_db, 1), duck_db=round(d_db, 1), music_db=round(20 * math.log10(mr), 1)))
        sf.write(str(HERE / f'check/voice_{vid_}_v03.wav'), y * gain, SR)
    music *= 10 ** (-uniform_filter1d(duck, int(.22 * SR))[:, None] / 20)
    fo0 = int(82.4 * SR); music[fo0:] *= np.linspace(1, 0, L - fo0)[:, None] ** 1.3
    mix = music + voice; pk = float(np.max(np.abs(mix))); mix *= min(1, .79 / max(pk, 1e-8))   # 预留AAC过冲余量（v02首导出峰值+2.06dBFS）
    sf.write(str(OUT / "_a.wav"), mix, SR)
    final = OUT / "一灯传诸灯_知春馆姐妹_v03_1080p.mp4"
    subprocess.run([FF, "-y", "-v", "error", "-i", str(vid), "-i", str(OUT / "_a.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(final)])
    vid.unlink(); (OUT / "_a.wav").unlink()

    json.dump(dict(duration=TOTAL, segments=SEG, voice=rep, beats_verse=bc, beats_chorus=cc, music="《一曲微茫》郁可唯 本地wav 0–83.9（前奏+主歌+副歌+间奏前段）"),
              open(OUT / "_时间线与混音.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    print("mix", rep); print("OUT", final)
