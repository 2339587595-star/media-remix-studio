from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
DATA = ROOT / '.local'
DATA.mkdir(exist_ok=True)
FFMPEG = Path(r'C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/ffmpeg-bin/ffmpeg.exe')
FFPROBE = Path(r'E:/Apps/ChatCut/App/resources/app.asar.unpacked/node_modules/ffmpeg-ffprobe-static/ffprobe.exe')
CODEX_BIN_ROOT = Path(r'C:/Users/39516/AppData/Local/OpenAI/Codex/bin')
CODEX_DESKTOP_BINS = sorted(CODEX_BIN_ROOT.glob('*/codex.exe'),key=lambda p:p.stat().st_mtime,reverse=True)
CODEX = [str(CODEX_DESKTOP_BINS[0])] if CODEX_DESKTOP_BINS else [r'D:/node.exe', r'D:/Users/Lenovo/AppData/Local/Programs/nodejs/node_modules/@openai/codex/bin/codex.js']
CODEX_MODEL = 'gpt-6-astra'
CODEX_EFFORT = 'ultra'
CODEX_POLICY_VERSION = '20261015-astra-ultra'
CODEX_LOCKED = False
PLANNING_CONCURRENCY = 5
CHATCUT = Path(r'C:/Users/39516/AppData/Roaming/ChatCut/chatcut-mcp.cmd')
PORT = 13214
ALLOWED_ROOTS = [WORKSPACE.resolve(), Path(r'E:/自媒体原剧素材').resolve(), Path(r'E:/自媒体公共素材').resolve()]
CONSENSUS_FILE = WORKSPACE / 'outputs/学习沉淀_20261013/人物情绪二创_镜头声画与艺术字共识_20261014.md'

def allowed_file(value):
    p = Path(value).resolve()
    if not any(p.is_relative_to(root) for root in ALLOWED_ROOTS):
        raise ValueError('请选择自媒体工作区或已登记素材目录中的文件')
    if not p.is_file():
        raise ValueError('文件不存在')
    return p
