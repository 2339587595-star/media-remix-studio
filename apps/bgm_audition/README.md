# BGM 本地试听（yt-dlp）

已安装的本机插件：`bgm-audition@bgm-audition-local`，显示名 **BGM本地试听**。

在支持插件的新对话中选择此插件，再说“用 yt-dlp 下载这几个 B站/YouTube 配乐，直接给我听”。已打开的旧对话可能尚未加载新工具。CLI 已确认 installed=true、enabled=true；本地 MCP 握手、四项工具发现和真实 B站音频下载已验证，未把新工具未在当前对话出现说成已经热加载。

工具：`status`、`inspect`、`search`、`download_audio`。支持单条 Bilibili/YouTube 链接；下载为完整 MP3，保存来源、哈希、媒体时长及完整解码结果。现阶段 B站搜索可能返回 HTTP 412，可用公开搜索补充准确视频链接再下载；不绕过登录或验证码。YouTube 依赖 yt-dlp 实际可访问性，不能保证所有地区或视频可用。

上游：https://github.com/yt-dlp/yt-dlp 。调用已有本地 Python 与 yt-dlp 2026.10.21，不是平台官方 API 授权服务。本机路径在插件源码 `runtime.json` 和 MCP 配置中明确列出；迁移电脑时须更新这些路径。

源码位于 `plugin-marketplace/plugins/bgm-audition`；修改源码后通过 Codex plugin 支持的安装流程重装，不直接改安装缓存。

首次 3 首、扩展 10 首均通过相同 MCP 下载工具执行；`first_batch_mcp_receipt.json` 和 `installed_mcp_check.json` 保留真实结果。技术通过不等于听感确认。
