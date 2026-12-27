"""参考调色迁移：把参考片的整体色调（LAB 均值/方差）迁移到我们的素材镜头上，让不同镜头色调统一并贴近参考。
用法（Python）：
    import ref_grade as g
    st = g.stats_from_video("参考.mp4")          # 或直接用前置分析 slots.json 里的 grade 字段
    out = g.transfer(frame_bgr, st, strength=0.7)  # strength 0~1，建议 0.5~0.8，过高会失真
命令行预览： python ref_grade.py 参考.mp4 素材帧.jpg 输出.jpg [强度]
只做调色，不做视觉特效。肤色失真时降低 strength，或只迁移亮度(L)通道：transfer(..., channels=(0,))。"""
import sys
import numpy as np, cv2

def stats_from_frames(frames):
    lab = np.concatenate([cv2.cvtColor(f, cv2.COLOR_BGR2LAB).reshape(-1, 3) for f in frames]).astype(np.float32)
    return dict(lab_mean=lab.mean(0).tolist(), lab_std=lab.std(0).tolist())

def stats_from_video(path, step=6, size=(320, 180)):
    cap = cv2.VideoCapture(path); fr = []; i = 0
    while True:
        ok, f = cap.read()
        if not ok: break
        if i % step == 0:
            s = cv2.resize(f, size)
            if 25 < float(cv2.cvtColor(s, cv2.COLOR_BGR2GRAY).mean()) < 230: fr.append(s)
        i += 1
    cap.release(); return stats_from_frames(fr)

def transfer(frame_bgr, st, strength=0.7, channels=(0, 1, 2)):
    lab = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    out = lab.copy()
    for c in channels:
        m, s = lab[:, :, c].mean(), lab[:, :, c].std() + 1e-6
        tm, ts = st["lab_mean"][c], st["lab_std"][c]
        tgt = (lab[:, :, c] - m) * (ts / s) + tm
        out[:, :, c] = lab[:, :, c] * (1 - strength) + tgt * strength
    return cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)

if __name__ == "__main__":
    ref, src, dst = sys.argv[1:4]; k = float(sys.argv[4]) if len(sys.argv) > 4 else 0.7
    st = stats_from_video(ref); img = cv2.imdecode(np.fromfile(src, np.uint8), cv2.IMREAD_COLOR)
    cv2.imencode(".jpg", np.hstack([img, transfer(img, st, k)]))[1].tofile(dst); print("ok", dst)
