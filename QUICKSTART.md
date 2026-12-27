# Quickstart

克隆仓库后，按模块依赖分为两类：**开箱即用（无需自备剧集库）** 与 **需自备本地素材/配置路径**。

---

## 1. 安装依赖与环境自检

```bash
git clone https://github.com/2339587595-star/media-remix-studio.git
cd media-remix-studio

# 安装核心依赖（脚本分析、模板渲染、节奏对照、本地工具）
pip install -r requirements.txt

# 检查 Python / FFmpeg / 依赖状态
python tools/check_env.py
```

如需运行向量检索（`embed_lib.py` / `find_shots.py`）或 RVM 抠像（`rvm_matte.py`），再按需安装重依赖：

```bash
pip install -r requirements-ml.txt
```

---

## 2. 开箱即用（无需原剧素材库）

### A. 参考片拆解与节奏量化
对任意本地 `.mp4` 参考片生成镜头规格卡、切点数据与缩略图：

```bash
python tools/video_production/rhythm_compare.py --spec path/to/reference.mp4 out/spec
```

对比参考片与自制片的时间轴切点、运动强度与音频重音：

```bash
python tools/video_production/rhythm_compare.py path/to/reference.mp4 path/to/cut.mp4 out/compare
```

### B. 三层动态字幕模板（纯 Python 标准库 + CSV）
修改 `tools/video_production/至少并非孤独过_三层字幕模板/` 下的三张 CSV（左下字母小字 / 歌词 / 台词），即可生成带展开展缩与模糊淡退动效的 ASS 字幕或直接压制到无字幕 16:9 视频上：

```bash
# 仅生成 ASS 字幕文件（无需 FFmpeg）
python "tools/video_production/至少并非孤独过_三层字幕模板/生成字幕.py"

# 直接叠加到你的 16:9 视频（需要带 libass 的 FFmpeg）
python "tools/video_production/至少并非孤独过_三层字幕模板/生成字幕.py" path/to/input.mp4 --output out/subtitled.mp4
```

### C. 速切与倒放回卷模板（自备任意 MP4 + 音频）
按模板目录内的 `README.md` 编写镜头清单 JSON，即可直接渲染 1080p 成品：

```bash
# S09 斜角滑入速切模板（连闪 -> 白闪 -> 交替斜角滑入 -> 星芒收尾）
python "tools/video_production/S09速切模板/make.py" plan.json out/s09.mp4 --audio music.mp3 --audio-start 0

# S04 倒放回卷模板（正放 -> 短倒放 -> 原样重播，自动压拍）
python "tools/video_production/倒放回卷模板/rewind.py" plan.json out/rewind.mp4 --sheet out/frames.jpg
```

### D. 流程门禁文档校验
读取并校验本仓库内 4 份核心规范文档的 SHA-256（可直接填入工作状态 JSON）：

```bash
python tools/video_production/process_gate.py core
```

### E. 零依赖本地发片台
直接用浏览器打开 `apps/creator_desk/dist/index.html`，或启动本地静态服务：

```bash
python -m http.server 13226 --bind 127.0.0.1 --directory apps/creator_desk/dist
```

---

## 3. 需要自备本地素材库的模块

以下模块依赖你自己建立的原剧片源目录、镜头索引（`.jsonl`）或外部服务，使用前需参考 `docs/methods/新剧素材库怎么建.md` 建库并修改脚本顶部路径常量（或在环境变量中覆盖，参见 `.env.example`）：

- **剧集索引与检索**：`shotlib.py`、`embed_lib.py`、`find_shots.py`、`find_lines.py`、`build_quality.py`、`check_library.py`
- **硬切与抽帧快捷脚本**：`cuts.py`、`frames.py`、`sheet.py`（当前默认 `SRC` 指向本地片源命名规则，修改顶部 `SRC` 即可用于你的视频）
- **本地协作工作台与发片服务**：`apps/remix_workbench/`、`apps/creator_publisher/`、`apps/bgm_audition/`（各自目录下有独立 `README.md`）

---

## 4. 建议阅读顺序

1. `docs/methods/系统设计依据.md` — 整个智能体系统的架构逻辑与设计原则
2. `docs/00_从这里开始.md` 与 `docs/禁用清单.md` — 最小必读约束入口
3. `docs/methods/高通过率黄金标准.md` 与 `docs/methods/必查坑点.md` — 实战验证过的质量线与常见故障
4. `docs/methods/特效与剪辑手法/特效目录.md` — 44 篇特效与剪辑方法卡总索引
