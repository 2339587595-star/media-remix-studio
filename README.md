# media-remix-studio

面向影视二创的 AI 辅助剪辑工程管线、确定性视听质检工具集与本地协作应用。

本项目试图解决一个具体的工程问题：**在多模态大语言模型（MLLM）视频理解精度有限、长上下文注意力持续衰减的前提下，如何将 AI 剪辑稳定控制在中等交付水准，并把人工成本压缩到最终的审美验收环节。**

> 本仓库仅包含纯源码、命令行工具脚本与协作规范文档。原剧片源、过程缓存、AI 模型权重、虚拟环境与本地凭据均未纳入版本控制；用于验证管线产出的 3 支代表成片托管在 [GitHub Releases (`v1.0-showcase`)](https://github.com/2339587595-star/media-remix-studio/releases/tag/v1.0-showcase)。

---

## 系统流水线

```text
原剧片源 (16–40集)
  │
  ├─► [离线索引] shotlib.py / embed_lib.py / find_shots.py / find_lines.py
  │       └─ 镜头切分、台词时间戳、视觉特征入库（单剧约 20k–38k 镜头）
  │
  ├─► [参考量化] cuts.py / edges.py / analyze_transitions.py / rhythm_compare.py
  │       └─ 提取参考片切点序列、转场类型、节奏曲线与音频对齐基准
  │
  ├─► [编排与渲染] ae_fx.py / rvm_matte.py / ref_grade.py / render_helpers.py / cinema_craft.py
  │       └─ 按分阶段 SOP 选镜、净声对白、抠像/调色与合成渲染
  │
  ├─► [确定性门禁] process_gate.py / check_delivery.py / frames.py / sheet.py / vsheet.py
  │       └─ 校验画幅比例、音画同步、切点精度与禁用项；不通过则拦截
  │
  ├─► [人工终审] tools/review_deck/ / mobile_review_server.py / ab_compare_server.py
  │       └─ 集中看片并记录 通过 / 返修 / 淘汰
  │
  └─► [多平台发布] apps/creator_publisher/
```

---

## 核心设计决策与依据

### 1. 不把整段视频直接交给多模态模型，而是先降维为确定性信号与静态证据

- **问题**：直接将原始视频或长片段输入多模态模型做选镜、卡点和质检时，模型在 1–3 帧级的动作切点、瞬时微表情、口型对齐和音画微错位上容易出现漏检与幻觉。
- **依据**：[Video-MME (Fu et al., 2024)](https://arxiv.org/abs/2405.21075) 对主流多模态大语言模型的系统评测表明，随着视频时长增长，模型准确率出现显著衰减，且细粒度理解高度依赖字幕与音频等辅助模态，而非纯视觉抽帧。
- **工程实现**：
  - 将原剧离线拆分为可检索的镜头与台词数据库（`tools/video_production/shotlib.py`、`find_shots.py`、`find_lines.py`）；
  - 将参考片的切点间隔、转场边缘、调色分布与节奏曲线全部交由确定性脚本提取（`cuts.py`、`edges.py`、`ref_grade.py`、`rhythm_compare.py`）；
  - 将需要模型目视核验的帧变化压缩为带时间戳的联系表与局部裁切（`frames.py`、`sheet.py`、`vsheet.py`），降低视觉推理误差与 token 消耗。

### 2. 用外部流程门禁与分层上下文替代超长提示词

- **问题**：在多轮制作会话中，随着工具日志、选镜记录和返修反馈不断累积，模型会逐渐遗忘早期约束（如画幅裁切规则、字幕安全区、音频响度或禁用转场），并在自查阶段放松标准。
- **依据**：
  - [Lost in the Middle (Liu et al., TACL 2024)](https://arxiv.org/abs/2307.03172) 证明语言模型对长上下文中段信息的利用呈现明显的 U 型衰减，单纯扩大上下文窗口并不能保证规则被稳定遵守；
  - Anthropic 在 [Effective Context Engineering for AI Agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)、[Building Effective Agents](https://www.anthropic.com/engineering/building-effective-agents) 与 [Effective Harnesses for Long-Running Agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) 中指出，长程运行会产生上下文退化（context rot）与过早宣称完成的问题，生产级系统应采用**确定性代码工作流 + 渐进式披露 + 可验证交付清单**；
  - 完整的设计依据见 [`docs/methods/系统设计依据.md`](docs/methods/系统设计依据.md)。
- **工程实现**：
  - **上下文分层**：将必读约束压缩为极短入口（`docs/00_从这里开始.md`、`docs/禁用清单.md`），67 篇方法卡与操作规范按需检索（`docs/SOP分阶段/`、`docs/methods/`）；
  - **脚本门禁**：开剪前运行 `process_gate.py` 校验任务前置条件，交付前运行 `check_delivery.py` 执行自动化技术检查，将规则检查从“模型记忆”转移到“代码断言”。

### 3. 明确人机分工边界：工程锁定中等下限，人类负责审美终审

- **问题**：二创剪辑包含两类性质完全不同的工作——一类是可量化的工程约束（镜头检索、切点误差、音轨净声、等比裁切、抠像边缘），另一类是高度主观的高阶审美（叙事留白、情绪节奏呼吸、音乐与表演的微妙契合）。
- **观察与取舍**：在多部剧集（单剧 50–80 条规模）的连续批量生产中，上述工程管线可以将 AI 稳定拉齐到**中等剪辑水准**并显著降低技术返工率；但顶级成片所依赖的一阶审美判断仍无法由当前模型稳定替代。
- **工程实现**：
  - 放弃“全自动直出发布”的假设，把交付链路设计为**批量半自动生产 + 极简人工终审**；
  - 构建 `tools/review_deck/`、`mobile_review_server.py` 与 `ab_compare_server.py`，将成片、原参考与版本差异集中到单一界面，人类只需对成品做「通过 / 返修 / 淘汰」决策。

---

## 产出样本（Showcase）

以下 3 支成片均由本仓库工具链产出并经人工终审通过，覆盖抠像特效、HTML 动态叙事与长篇跨集混剪三类典型场景（托管于 [v1.0-showcase Release](https://github.com/2339587595-star/media-remix-studio/releases/tag/v1.0-showcase)）：

| 验证维度 | 剧集 / 作品 | 核心链路与涉及模块 | 时长 / 体积 | 样本 |
|---|---|---|---|---|
| 前景抠像与多层合成 | 《背着善宰跑》· 六镜发丝破画接力 | RVM 前景人像分割 + 多镜破画衔接（`rvm_matte.py`、`ae_fx.py`） | 24.0s / 12.1 MB | [MP4](https://github.com/2339587595-star/media-remix-studio/releases/download/v1.0-showcase/01_lovely-runner_rvm-hair-breakout-a03.mp4) |
| 程序化动效渲染 | 《兰香如故》· 镜中岁月·故人渐远 | HTML/CSS 驱动版式动效与逐帧渲染（`render_helpers.py`） | 27.5s / 8.6 MB | [MP4](https://github.com/2339587595-star/media-remix-studio/releases/download/v1.0-showcase/02_lanxiang-rugu_mirror-of-years-html-v04.mp4) |
| 长时序跨集编排 | 《眼泪女王》· 全季跨集虐甜对照 | 全季镜头检索 + 2 分钟级结构对照与节奏对齐（`shotlib.py`、`rhythm_compare.py`） | 127.8s / 37.5 MB | [MP4](https://github.com/2339587595-star/media-remix-studio/releases/download/v1.0-showcase/03_queen-of-tears_epic-128s-cross-episode.mp4) |

---

## 仓库结构

```text
media-remix-studio/
├── apps/                        # 本地轻量协作应用源码
│   ├── remix_workbench/         # 二创中控工作台（素材、配乐、特效研究与本地渲染）
│   ├── creator_publisher/       # 多平台发布台与插件（纯源码，无本地凭据）
│   ├── creator_desk/            # 零依赖纯前端本地发片台（浏览器打开即用）
│   ├── bgm_audition/            # 配乐试听与批量筛选脚本
│   └── storyboard_previews/     # 分镜预览插件
├── tools/
│   ├── check_env.py             # Python / FFmpeg / 依赖环境自检脚本
│   ├── video_production/        # 40+ 检索、切点、抽帧、抠像、调色、节奏对比与门禁脚本
│   │   ├── S09速切模板/          # 可直接运行的斜角滑入速切模板（JSON -> 1080p MP4）
│   │   ├── 倒放回卷模板/         # 可直接运行的倒带回放模板（自动压拍）
│   │   └── 至少并非孤独过_三层字幕模板/  # 零依赖 CSV -> 动态 ASS 三层字幕模板
│   └── review_deck/             # 轻量看片台生成脚本与静态页面模板
├── docs/
│   ├── 00_从这里开始.md          # 最小必读入口与约束总纲
│   ├── 禁用清单.md               # 已知翻车项硬性约束
│   ├── SOP分阶段/               # 接单、拆参考、小样、成片、自查交付、验收收尾
│   └── methods/                 # 67 篇方法论与实战规范
│       ├── 系统设计依据.md       # 智能体架构设计依据与文献引用
│       ├── 高通过率黄金标准.md    # 质量基线与验收经验
│       ├── 新剧素材库怎么建.md    # 从采集、OCR、向量索引到交付门的建库规范
│       └── 特效与剪辑手法/       # 44 篇可复用特效与剪辑方法卡（含 特效目录.md）
├── QUICKSTART.md                # 开箱即用操作指南（区分零素材可用与需自备库模块）
├── requirements.txt             # 核心轻量依赖
├── requirements-ml.txt          # 可选 GPU/ML 依赖（CLIP 检索 / RVM 抠像 / Whisper）
├── .env.example                 # 可选本地路径环境变量示例
└── .gitignore                   # 排除音视频、模型权重、虚拟环境、缓存与本地凭据
```

---

## 快速上手

详细操作见 [`QUICKSTART.md`](QUICKSTART.md)。最小安装与自检：

```bash
pip install -r requirements.txt
python tools/check_env.py
```

其中**无需自备剧集素材库即可直接运行**的模块包括：三层动态字幕模板（`至少并非孤独过_三层字幕模板`）、`rhythm_compare.py --spec` 参考片量化、`S09速切模板`、`倒放回卷模板`、`process_gate.py core` 以及纯前端本地发片台 `apps/creator_desk/dist/index.html`。

涉及全剧检索与批量生产的模块需先按 [`docs/methods/新剧素材库怎么建.md`](docs/methods/新剧素材库怎么建.md) 准备本地片源与索引，并按 `.env.example` 配置路径。

---

## References

1. Liu, N. F., Lin, K., Hewitt, J., Paranjape, A., Bevilacqua, M., Petroni, F., & Liang, P. (2024). *Lost in the Middle: How Language Models Use Long Contexts*. Transactions of the Association for Computational Linguistics (TACL), Vol. 12. https://arxiv.org/abs/2307.03172
2. Fu, C., Dai, Y., Luo, Y., Li, L., Ren, S., Zhang, R., et al. (2024). *Video-MME: The First-Ever Comprehensive Evaluation Benchmark of Multi-modal LLMs in Video Analysis*. https://arxiv.org/abs/2405.21075
3. Anthropic Engineering. *Building Effective Agents*. https://www.anthropic.com/engineering/building-effective-agents
4. Anthropic Engineering. *Effective Context Engineering for AI Agents*. https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
5. Anthropic Engineering. *Effective Harnesses for Long-Running Agents*. https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents
6. Ng, A. (2024). *Agentic AI* (four agentic design patterns: Reflection, Tool Use, Planning, Multi-Agent). DeepLearning.AI. https://www.deeplearning.ai/short-courses/agentic-ai/
