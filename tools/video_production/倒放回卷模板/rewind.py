"""倒放回卷（倒带回放）模板：python rewind.py 清单.json 输出.mp4 [--frames 起,止] [--sheet 接触表.jpg]
清单：
{"音乐":"…wav","音乐起点":秒,"节拍":[可选，从音乐起点算的秒],"bpm":可选,
 "段":[
  {"类型":"正放","源文件":"…","入点":秒,"出点":秒,"倍速":1,"对拍点":源秒,"落拍":拍序号,"缩放":1.0,"取景":[0.5,0.5]},
  {"类型":"倒带","回到":源秒,"帧数":4,"模糊":true},     # 从上一段出点倒着走回“回到”，帧数不写就自动算到下一段对拍
  {"类型":"正放", …  入点 = 上面的“回到”  …}          # 原样重播
 ]}
规则（来自 S04 逐帧拆解，见 S04参数.md）：
- 倒带很短（S04 为 3–4 帧，约 0.1 秒），每帧把跳过的源帧平均成运动模糊，倒放藏在模糊里；
- 倒带结束直接接回放第一帧，回放与第一遍完全相同；
- 第一遍的对拍点、回放的对拍点各压一个拍（S04：129 BPM，正放转场落 0.46，倒回落 0.95，回放转场落 1.42）。
- 正放写“落拍”会自动挪入点让对拍点压拍；倒带后面的正放不挪入点（要原样重播），改为自动定倒带帧数。
"""
import sys, os, json, math, subprocess, argparse
import numpy as np, cv2
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "S09速切模板"))
import s09kit as K

FPS = 30; W, H = 1920, 1080

def read(src, a, b, zoom=1.0, frame=(0.5, 0.5)):
    """读源 [a,b) 秒，统一 30fps，铺满 1920x1080；小体积片源(高<700)默认放大 1.2 并靠上取景去掉硬字幕"""
    info = subprocess.run([K.FF, "-i", src], capture_output=True).stderr.decode("utf-8", "ignore")
    import re
    m = re.search(r", (\d{3,4})x(\d{3,4})", info); sw, sh = int(m.group(1)), int(m.group(2))
    if sh < 700 and zoom == 1.0 and frame == (0.5, 0.5): zoom, frame = 1.2, (0.5, 0.3)
    s = max(W / sw, H / sh) * zoom; tw, th = int(math.ceil(sw * s / 2) * 2), int(math.ceil(sh * s / 2) * 2)
    x, y = int((tw - W) * frame[0]), int((th - H) * frame[1])
    raw = subprocess.run([K.FF, "-v", "error", "-ss", f"{a:.3f}", "-i", src, "-t", f"{b - a:.3f}", "-vf",
                          f"fps=30000/1001,fps={FPS},scale={tw}:{th}:flags=lanczos,crop={W}:{H}:{x}:{y}",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    n = len(raw) // (W * H * 3)
    return np.frombuffer(raw, np.uint8)[: n * W * H * 3].reshape(n, H, W, 3)

def rewind_frames(fr, i_from, i_to, n, blur=True):
    """从源帧 i_from 倒着走到 i_to，共 n 帧；每帧平均它跨过的源帧 = 运动模糊"""
    pos = np.linspace(i_from, i_to, n + 1)
    out = []
    for k in range(n):
        lo, hi = sorted((pos[k], pos[k + 1])); idx = list(range(int(round(lo)), int(round(hi)) + 1))
        idx = [min(max(i, 0), len(fr) - 1) for i in idx] or [int(round(pos[k]))]
        out.append(fr[idx].astype(np.float32).mean(0).astype(np.uint8) if blur and len(idx) > 1 else fr[min(max(int(round(pos[k])), 0), len(fr) - 1)])
    return out

def build(cfg):
    beats = cfg.get("节拍")
    if not beats and cfg.get("音乐"):
        beats, bpm = K.beats_from_audio(cfg["音乐"], cfg.get("音乐起点", 0), 30); print(f"测拍 {bpm:.1f} BPM")
    bt = (lambda x: K.beat_time(beats, x)) if beats else (lambda x: x * 60 / cfg.get("bpm", 120))
    segs = cfg["段"]; frames = []; log = []
    for i, s in enumerate(segs):
        t0 = len(frames) / FPS
        if s["类型"] == "正放":
            sp = s.get("倍速", 1.0); a, b = s["入点"], s["出点"]
            after_rw = i > 0 and segs[i - 1]["类型"] == "倒带"
            if "落拍" in s and not after_rw:
                lead = bt(s["落拍"]) - t0; a = s["对拍点"] - lead * sp
                if a < s.get("最早入点", a): print(f"! 段{i} 入点被挪到 {a:.2f}，早于最早入点")
            fr = read(s["源文件"], a, b + 0.2, s.get("缩放", 1.0), tuple(s.get("取景", (0.5, 0.5))))
            n = int(round((b - a) / sp * FPS)); idx = list(np.minimum((np.arange(n) * sp).astype(int), len(fr) - 1))
            for ht, hn in s.get("停顿", []):  # 在源秒 ht 处多停 hn 帧（蓄力/让下一个动作压拍）
                k = int(round((ht - a) * FPS / sp)); idx = idx[:k] + [idx[k]] * hn + idx[k:]
            for ht, m, r in sorted(s.get("搓", []), reverse=True):  # 快速来回搓：到源秒 ht 后倒回 m 帧再正放 m 帧，重复 r 次
                k = int(round((ht - a) * FPS / sp)); k = min(max(k, m), len(idx))
                back = idx[k - m:k][::-1][1:] + [idx[k - m]]; fwd = idx[k - m + 1:k]
                idx = idx[:k] + (back + fwd) * r + idx[k:]
            if "拍长" in s:  # 输出长度定为若干拍：截断或在尾部补帧
                L = int(round(s["拍长"] * (bt(1) - bt(0)) * FPS)); idx = (idx + [idx[-1]] * L)[:L] if len(idx) < L else idx[:L]
            idx = np.array(idx)
            s["_fr"], s["_a"] = fr, a
            frames += list(fr[idx])
            if "对拍点" in s:
                land = t0 + (s["对拍点"] - a) / sp + sum(h for t, h in s.get("停顿", []) if t <= s["对拍点"]) / FPS
                log.append(f"段{i} 正放 源{a:.2f}-{b:.2f} 输出{t0:.2f}-{len(frames)/FPS:.2f} 对拍点落 {land:.2f}" + (f"（第{s['落拍']}拍 {bt(s['落拍']):.2f}）" if "落拍" in s else ""))
            else: log.append(f"段{i} 正放 源{a:.2f}-{b:.2f} 输出{t0:.2f}-{len(frames)/FPS:.2f}")
        elif s["类型"] == "倒带":
            p = segs[i - 1]; q = segs[i + 1]; fr, a = p["_fr"], p["_a"]
            i_from = int(round((s.get("从", p["出点"] - 1 / FPS) - a) * FPS)); i_to = int(round((s["回到"] - a) * FPS))  # “从”：从哪一源秒开始倒；静止部分可跳过
            n = s.get("帧数")
            if n is None and "落拍" in q:  # 自动：让回放的对拍点压拍
                need = bt(q["落拍"]) - (q["对拍点"] - q["入点"]) / q.get("倍速", 1.0) - sum(h for _, h in q.get("停顿", [])) / FPS - t0
                n = int(round(need * FPS)); print(f"段{i} 倒带自动 {n} 帧")
                if not 3 <= n <= 12: print(f"! 倒带 {n} 帧超出自然范围(3–12)，请改段落或落拍"); n = min(max(n, 3), 12)
            n = n or 4
            frames += rewind_frames(fr, i_from, i_to, n, s.get("模糊", True))
            log.append(f"段{i} 倒带 源{a + i_from / FPS:.2f}→{s['回到']:.2f} {n}帧 倍速≈{(i_from - i_to) / n:.1f}x 输出{t0:.2f}-{len(frames)/FPS:.2f}")
        s["_rng"] = (int(round(t0 * FPS)), len(frames))
    for s in segs: s.pop("_fr", None)
    frames = finish(frames, segs, cfg)
    return frames, log, bt

# ---------------- 美化（2026-10-24 对照 S04 连看后加）：调色、推近、甩切/径向模糊、白闪 ----------------
def _zoom(img, z, cx=0.5, cy=0.5):
    if abs(z - 1) < 1e-3: return img
    h, w = img.shape[:2]; M = cv2.getRotationMatrix2D((w * cx, h * cy), 0, z)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

def _radial(img, k):  # 径向(变焦)模糊，k∈[0,1]
    if k <= 0.01: return img
    acc = np.zeros(img.shape, np.float32); n = 7
    for j in range(n): acc += _zoom(img, 1 + 0.30 * k * j / (n - 1)).astype(np.float32)
    return (acc / n).astype(np.uint8)

def _whip(img, k, dx):  # 甩动模糊+位移，dx=±1 方向
    if k <= 0.01: return img
    L = int(1 + 140 * k) | 1; ker = np.zeros((1, L), np.float32); ker[0, :] = 1 / L
    b = cv2.filter2D(img, -1, ker); M = np.float32([[1, 0, dx * 260 * k], [0, 1, 0]])
    return cv2.warpAffine(b, M, (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REFLECT)

def _grade(img, g):
    x = img.astype(np.float32) / 255
    x = (x - 0.5) * g.get("对比", 1.0) + 0.5 + g.get("亮度", 0.0)
    t = g.get("冷暖", 0.0); x[..., 0] -= t; x[..., 2] += t          # BGR：冷=加蓝减红
    m = x.mean(2, keepdims=True); x = m + (x - m) * g.get("饱和", 1.0)
    return (np.clip(x, 0, 1) * 255).astype(np.uint8)

def finish(frames, segs, cfg):
    frames = list(frames); N = len(frames)
    for s in segs:  # 镜内推近 "推近":[起,止] 倍数
        if "推近" in s and "_rng" in s:
            a, b = s["_rng"]; z0, z1 = s["推近"]
            for k in range(a, b): frames[k] = _zoom(frames[k], z0 + (z1 - z0) * (k - a) / max(1, b - a - 1))
    for s in segs:  # 单镜调色（暗镜提亮），在整体调色之前
        if s.get("调色") and "_rng" in s:
            a, b = s["_rng"]
            for k in range(a, b): frames[k] = _grade(frames[k], s["调色"])
    for i, s in enumerate(segs):  # 转场：写在“后一段”上，作用于切点前后各 n 帧
        tr = s.get("转场");
        if not tr or "_rng" not in s or i == 0: continue
        c = s["_rng"][0]; n = s.get("转场帧", 3)
        for k in range(-n, n):
            j = c + k
            if not 0 <= j < N: continue
            kk = (1 - (abs(k + 0.5) - 0.5) / n) * s.get("转场强度", 1.0)  # 切点处最强
            if tr == "径向": frames[j] = _radial(frames[j], kk)
            elif tr in ("甩左", "甩右"): frames[j] = _whip(frames[j], kk, -1 if tr == "甩左" else 1)
            elif tr == "白闪" and k >= 0:
                w = max(0.0, 1 - k / n); frames[j] = (frames[j] * (1 - w) + 255 * w).astype(np.uint8)
    if cfg.get("调色"): frames = [_grade(f, cfg["调色"]) for f in frames]
    nb = int(cfg.get("收黑", 0) * FPS)  # 结尾渐黑（S04 结尾收黑）
    for k in range(nb): j = N - nb + k; frames[j] = (frames[j] * (1 - (k + 1) / nb)).astype(np.uint8)
    return frames

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cfg"); ap.add_argument("out"); ap.add_argument("--frames"); ap.add_argument("--sheet")
    ap.add_argument("--no-render", action="store_true"); g = ap.parse_args()
    cfg = json.load(open(g.cfg, encoding="utf-8")); frames, log, bt = build(cfg)
    print("\n".join(log)); dur = len(frames) / FPS; print(f"总长 {dur:.2f}s")
    if g.sheet:
        sm = [cv2.resize(f, (240, 135)) for f in frames]; cols = 15; rows = (len(sm) + cols - 1) // cols
        S = np.zeros((rows * 150, cols * 240, 3), np.uint8)
        for k, f in enumerate(sm):
            y, x = (k // cols) * 150, (k % cols) * 240; S[y + 15:y + 150, x:x + 240] = f
            cv2.putText(S, str(k), (x + 3, y + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (120, 220, 255), 1)
        cv2.imencode(".jpg", S)[1].tofile(g.sheet)
    if g.no_render: return
    fa, fb = (map(int, g.frames.split(","))) if g.frames else (0, len(frames))
    cmd = [K.FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if cfg.get("音乐"):
        tail = cfg.get("尾声", 0.0)
        cmd += ["-ss", f"{cfg.get('音乐起点', 0) + fa / FPS:.3f}", "-t", f"{(fb - fa) / FPS:.3f}", "-i", cfg["音乐"], "-map", "0:v", "-map", "1:a",
                "-af", f"afade=t=out:st={max(0,(fb - fa) / FPS - cfg.get('淡出', 1.0)):.3f}:d={cfg.get('淡出', 1.0)}", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p", "-shortest", g.out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in frames[fa:fb]: p.stdin.write(np.ascontiguousarray(f).tobytes())
    p.stdin.close(); p.wait(); print(g.out)

if __name__ == "__main__": main()
