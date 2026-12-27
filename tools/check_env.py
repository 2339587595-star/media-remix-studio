"""Check local runtime readiness for media-remix-studio.

Usage:
    python tools/check_env.py
"""
import importlib
import os
import shutil
import sys
from pathlib import Path

REQUIRED = [
    ("numpy", "numpy"),
    ("cv2", "opencv-python"),
    ("PIL", "Pillow"),
    ("scipy", "scipy"),
    ("soundfile", "soundfile"),
    ("matplotlib", "matplotlib"),
    ("imageio_ffmpeg", "imageio-ffmpeg"),
    ("librosa", "librosa"),
    ("requests", "requests"),
]

OPTIONAL_ML = [
    ("torch", "torch"),
    ("open_clip", "open-clip-torch"),
    ("onnxruntime", "onnxruntime"),
    ("whisper", "openai-whisper"),
]


def check_group(title, items):
    print(f"\n[{title}]")
    missing = []
    for mod, pkg in items:
        try:
            importlib.import_module(mod)
            print(f"  OK       {pkg} ({mod})")
        except Exception:
            print(f"  MISSING  {pkg} ({mod})")
            missing.append(pkg)
    return missing


def resolve_ffmpeg():
    env = os.environ.get("FFMPEG_BIN")
    if env and os.path.exists(env):
        return env, "FFMPEG_BIN"
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff, "PATH"
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe(), "imageio-ffmpeg"
    except Exception:
        return None, None


def main():
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    repo = Path(__file__).resolve().parents[1]
    print(f"Repo:   {repo}")

    ff, src = resolve_ffmpeg()
    if ff:
        print(f"FFmpeg: OK ({src}) -> {ff}")
    else:
        print("FFmpeg: MISSING (install FFmpeg or pip install imageio-ffmpeg)")

    missing_req = check_group("Core dependencies (requirements.txt)", REQUIRED)
    missing_ml = check_group("Optional ML/GPU dependencies (requirements-ml.txt)", OPTIONAL_ML)

    if missing_req or not ff:
        print("\nNext step: pip install -r requirements.txt")
        return 1
    if missing_ml:
        print("\nCore pipeline is ready. Optional ML extras not installed:", ", ".join(missing_ml))
    else:
        print("\nAll core and optional ML dependencies are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
