# 按真实时间戳(fps=30000/1001)统计镜头边界并为每个镜头取中帧拼小图：python shotlist.py EP 起 止 输出.jpg [TW]
import sys, subprocess, numpy as np
from PIL import Image, ImageDraw, ImageFont
FF = (lambda _p: _p if __import__("os").path.exists(_p) else __import__("imageio_ffmpeg").get_ffmpeg_exe())("C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe")
ep, a, b, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]; TW = int(sys.argv[5]) if len(sys.argv) > 5 else 200
w, h = 160, 90; SF = 30000 / 1001
raw = subprocess.run([FF, "-v", "error", "-ss", f"{a:.3f}", "-i", f"E:/自媒体原剧素材/兰香如故/全47集_小体积/EP{int(ep):02d}_兰香如故.mp4", "-t", f"{b-a:.3f}",
                      "-vf", f"fps=30000/1001,scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
fr = np.frombuffer(raw, np.uint8)[: len(raw) // (w*h*3) * w*h*3].reshape(-1, h, w, 3)
g = fr.mean(3)
hs = [np.histogram(x, 32, (0, 256))[0] / x.size for x in g]
d = [0] + [np.abs(hs[i] - hs[i-1]).sum() + np.abs(g[i] - g[i-1]).mean() / 40 for i in range(1, len(g))]
cuts = [0] + [i for i in range(1, len(d)) if d[i] > .45] + [len(fr)]
shots = [(cuts[i], cuts[i+1]) for i in range(len(cuts)-1) if cuts[i+1] - cuts[i] >= 6]
print(f"EP{ep}", " ".join(f"{a+s/SF:.2f}-{a+e/SF:.2f}" for s, e in shots))
th = int(TW*9/16); cols = 8; rows = (len(shots)+cols-1)//cols
S = Image.new("RGB", (cols*TW, rows*(th+16)), (20, 20, 20)); dr = ImageDraw.Draw(S); f = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 12)
for k, (s, e) in enumerate(shots):
    im = Image.fromarray(fr[(s+e)//2]).resize((TW, th)); X, Y = (k % cols)*TW, (k//cols)*(th+16)
    S.paste(im, (X, Y+16)); dr.text((X+2, Y), f"{ep}:{a+s/SF:.1f}-{a+e/SF:.1f}", fill=(255, 220, 120), font=f)
S.save(out, quality=82)
