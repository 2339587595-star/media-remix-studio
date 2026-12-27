# Media Remix Studio

> **别再靠手搓轨道和玄学抽卡做影视二创了——但也别信什么“AI 一键封神”的鬼话。**
> 这是一套把 AI 强行拉齐到**稳定中等剪辑水平**、把**人类审美留给最关键 20%** 的工业化影视二创生产线。

这里没有水文、没有玩具 Demo、也没有盲目吹牛。仓库里每一份 SOP、每一行 Python 脚本、每一个本地应用，都是在真实高频出片、反复踩坑与严苛验收里逼出来的实战武器。

*(注：本仓库仅包含纯源码、自动化工具脚本与核心工作流文档；原剧素材、AI 模型权重、虚拟环境及个人账号凭据均已彻底剥离。精选成片案例统一托管在 [GitHub Releases](https://github.com/2339587595-star/media-remix-studio/releases/tag/v1.0-showcase)，不污染 Git 代码历史。)*

---

## 实战成片案例（Showcase）

空口无凭，直接看这套管线跑出来的 3 支不同类型代表成片（经人工筛选定稿，点击直链查看/下载，或在 [Release 页面](https://github.com/2339587595-star/media-remix-studio/releases/tag/v1.0-showcase) 统一浏览）：

| 类型 | 剧集 | 作品名 | 亮点说明 | 云端直链 |
|---|---|---|---|---|
| **硬核抠像与破画特效** | 《背着善宰跑》 | 六镜发丝破画接力 A03 | RVM 发丝级人像抠像 + 连续破画接力转场（12.1 MB） | [下载 / 观看 MP4](https://github.com/2339587595-star/media-remix-studio/releases/download/v1.0-showcase/01_lovely-runner_rvm-hair-breakout-a03.mp4) |
| **HTML 叙事与转场美学** | 《兰香如故》 | 镜中岁月·故人渐远 HTML v04 | HTML 动态版式渲染 + 空座顺接庭院的故人叙事（8.6 MB） | [下载 / 观看 MP4](https://github.com/2339587595-star/media-remix-studio/releases/download/v1.0-showcase/02_lanxiang-rugu_mirror-of-years-html-v04.mp4) |
| **两分钟长篇跨集史诗** | 《眼泪女王》 | 你最可惜了·全季跨集虐甜对照史诗长剪 | 128 秒长弧线跨集情绪对照与节奏编排（37.5 MB） | [下载 / 观看 MP4](https://github.com/2339587595-star/media-remix-studio/releases/download/v1.0-showcase/03_queen-of-tears_epic-128s-cross-episode.mp4) |

---

## 我们为什么这么做（先说大实话）

在真实生产里把 AI 当剪辑师使，很快就会撞上三堵硬墙：
1. **顶级剪辑拼的是人类审美**：节奏呼吸、情绪留白、神来之笔，AI 替不了，也不该指望它替。
2. **AI 多模态读视频能力天然受限**：直接把整段视频喂给模型，微表情、音画错位、瞬时切点它大概率看花眼。
3. **长上下文注意力必然涣散**：对话一长，模型就开始忘规矩、漏要求、自己给自己放水。

**这套仓库干的事很简单：用工程手段锁死 AI 的下限，用人类审美拉高作品的上限。**
把 AI 看不清的画面变成脚本可算的确定性证据，把 AI 记不住的规矩焊死进流程门禁，让机器稳稳扛住**中等水平的全链路粗活与质检**，人类只管在看片台前做最后的审美拍板。

---

## 核心火力

- **专治“上下文注意力涣散”的工程化 SOP（`docs/`）**
  不靠模型自觉，靠硬规矩。协作入口、分阶段 SOP、禁用清单配合门禁脚本，把多智能体强行按在轨道上干活——漏检、越界、自嗨，连交付门都过不去。
- **专治“多模态看视频发虚”的 40+ 枚硬核脚本（`tools/video_production/`）**
  既然模型肉眼看片不靠谱，那就直接上代码把视听信息拆明白：
  - 镜头切点与边缘检测：`cuts.py`、`edges.py`、`analyze_transitions.py`
  - 极速抽帧、联系表与分镜总览：`frames.py`、`sheet.py`、`vsheet.py`、`shotlib.py`
  - 参考片级调色与节奏曲线硬刚：`ref_grade.py`、`rhythm_compare.py`、`cinema_craft.py`
  - 人像抠像与特效渲染辅助：`rvm_matte.py`、`ae_fx.py`、`render_helpers.py`
  - 交付门禁、AB 对照与移动端看片服务：`process_gate.py`、`check_delivery.py`、`ab_compare_server.py`、`mobile_review_server.py`
- **把“人机分工”落地的自研轻量应用（`apps/` & `tools/review_deck/`）**
  - `remix_workbench`：影视二创中控工作台，统一编排素材、配乐、特效研究与本地渲染任务。
  - `creator_publisher`：多平台发片台与插件架构，打通从交付到发布的最后一公里。
  - `bgm_audition` & `storyboard_previews`：配乐批量试听与分镜预览插件。
  - `review_deck`：极速看片台生成器，让人用最短时间完成审美决策，不把生命浪费在翻文件夹上。

---

## 仓库架构

```text
media-remix-studio/
├── apps/                        # 自研全栈轻量应用源码
│   ├── remix_workbench/         # 影视二创中控工作台
│   ├── creator_publisher/       # 多平台发布台与插件（纯源码，无本地凭据）
│   ├── bgm_audition/            # 配乐试听与批量筛选
│   └── storyboard_previews/     # 分镜预览插件
├── tools/
│   ├── video_production/        # 40+ 剪辑自动化、调色、节奏对比与交付质检脚本
│   └── review_deck/             # 极速看片台生成脚本与页面模板
├── docs/                        # 影视二创 SOP、协作入口、禁用清单与能力地图
└── .gitignore                   # 彻底封杀音视频、模型权重、缓存与敏感凭据
```

---

## 环境要求

- **Python** 3.10+
- **FFmpeg**（需加入系统 `PATH`）
- **Node.js** 18+（部分前端/脚本工具需要）

---

## 快速上手与安全底线

1. 各子应用均自带独立 `README.md`，进入对应目录按说明安装依赖（如 `pip install -r requirements.txt`）即可启动。
2. `.gitignore` 已默认锁死所有本地凭据、Cookie、数据库、音视频成品、模型权重与临时缓存——**严禁将个人密钥或大体积媒体文件提交至 Git 历史**。
