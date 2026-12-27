"""并排对照 MP4（左参考、右成片，同一时间轴 1x）。
用法：python side_by_side.py <参考片> <成片> [输出.mp4] [--ref-start 秒] [--final-start 秒] [--dur 秒] [--height 540] [--audio final|ref|both] [--slow 1]
--ref-start/--final-start：两片对齐点（各自从第几秒开始放）；默认都从 0。--dur 默认取较短者。
--audio 默认 final（只听成片声音）；ref=只听参考；both=两路混合。--slow 2 表示慢放 2 倍（交付包要求的 1x 对照用默认 1）。
输出省略时写到成片同目录的 `并排对照.mp4`；输出文件名必须含“并排”或“对照”（交付门按文件名认文件）。
只运行，不修改。"""
import sys, re, subprocess, pathlib
FF = (lambda _p: _p if __import__("os").path.exists(_p) else __import__("imageio_ffmpeg").get_ffmpeg_exe())("C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe")
FONT = "C\\:/Windows/Fonts/msyh.ttc"

def dur(p):
    r = subprocess.run([FF, "-i", str(p)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr.decode("utf-8", "ignore"))
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0

def main():
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    a = sys.argv[1:]
    if len(a) < 2 or a[0] in ('-h', '--help') or a[1].startswith('--'): print(__doc__); sys.exit(0 if a and a[0] in ('-h', '--help') else 2)
    ref, fin = a[:2]
    out = a[2] if len(a) > 2 and not a[2].startswith('--') else str(pathlib.Path(fin).parent / '并排对照.mp4')
    if not re.search('并排|对照', pathlib.Path(out).name): print('WARN 输出文件名不含“并排/对照”，交付门会认不出')
    o = lambda k, d: a[a.index(k) + 1] if k in a else d
    rs, fs, h, au, slow = float(o("--ref-start", 0)), float(o("--final-start", 0)), int(o("--height", 540)), o("--audio", "final"), float(o("--slow", 1))
    d = float(o("--dur", 0)) or min(dur(ref) - rs, dur(fin) - fs)
    if d <= 0: print("FAIL 时长无效"); sys.exit(1)
    lab = lambda t: f"drawtext=text='{t}':x=8:y=8:fontsize=24:fontcolor=yellow:box=1:boxcolor=black@0.5:fontfile='{FONT}'"
    v = (f"[0:v]fps=25,scale=-2:{h},{lab('参考')}[a];[1:v]fps=25,scale=-2:{h},{lab('成片')}[b];[a][b]hstack=2,setpts={slow}*PTS[v]")
    if au == "ref": af = "[0:a]aresample=44100,asetpts=PTS-STARTPTS[aud]"
    elif au == "both": af = "[0:a]aresample=44100,pan=mono|c0=c0[x];[1:a]aresample=44100,pan=mono|c0=c0[y];[x][y]amix=inputs=2:normalize=0[aud]"
    else: af = "[1:a]aresample=44100,asetpts=PTS-STARTPTS[aud]"
    if slow != 1: af = af.replace("[aud]", f",atempo={1/slow}[aud]") if slow <= 2 and slow >= 0.5 else af
    cmd = [FF, "-v", "error", "-y", "-ss", str(rs), "-t", str(d), "-i", ref, "-ss", str(fs), "-t", str(d), "-i", fin,
           "-filter_complex", v + ";" + af, "-map", "[v]", "-map", "[aud]", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", out]
    r = subprocess.run(cmd, stderr=subprocess.PIPE)
    if r.returncode: print("FAIL", r.stderr.decode("utf-8", "ignore")[-400:]); sys.exit(1)
    print("OK", out, f"{d:.2f}s")

if __name__ == "__main__": main()
