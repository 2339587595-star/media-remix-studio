import json
from pathlib import Path
BASE=Path(__file__).resolve().parent
MARKET=BASE/'plugin-marketplace'
P=MARKET/'plugins/bgm-audition'
W=BASE.parents[1]
def write(path,obj):
 path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
interface={'displayName':'BGM本地试听','shortDescription':'B站与YouTube找歌、下载、直接试听','defaultPrompt':['找几首宏大递进纯音乐，下载后直接在聊天里让我听。']}
write(P/'plugin.json',{'$schema':'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json','name':'bgm-audition','version':'0.1.0','description':'用现有yt-dlp查B站与YouTube曲目信息，下载完整音轨并校验，少量分批供人工试听。','extensions':{'com.openai':{'interface':interface}}})
write(P/'.codex-plugin/plugin.json',{'name':'bgm-audition','version':'0.1.0','description':'yt-dlp本地配乐查找与试听','skills':'./skills/','mcpServers':'./.mcp.json','interface':interface})
py='C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/work/video-env/Scripts/python.exe'
server={'command':py,'args':['${PLUGIN_ROOT}/server.py'],'env':{'PYTHONIOENCODING':'utf-8'}}
write(P/'.mcp.json',{'mcpServers':{'bgm-audition':server}})
write(P/'mcp.json',{'$schema':'https://agent-plugins.org/schemas/1.0.0/mcp.schema.json','mcpServers':{'bgm-audition':{'type':'stdio',**server}}})
write(P/'runtime.json',{'yt_dlp_path':str(W/'work/_agents/codex-window-seasons-01a167d7/yt_dlp_runtime'),'ffmpeg_dir':'E:/ffmpeg/ffmpeg-8.1-essentials_build/bin','output_dir':str(W/'outputs/2026-10-23/配乐查找/本地试听')})
skill=P/'skills/listen/SKILL.md';skill.parent.mkdir(parents=True,exist_ok=True)
skill.write_text('''---
name: listen
description: 用户要在B站或YouTube找配乐、下载歌曲、直接在聊天里试听，或要求使用yt-dlp时使用。每批少量候选，保留版本及来源。
---

# BGM 本地试听

先调用 status 检查运行环境，复用已有清单、元数据及本地下载记录。
默认每批只挑 3 首。近期热门的依据记来源和日期，老曲近期上榜与新发行分开。不用热歌月榜代替纯音乐榜。
用户授权找歌并下载试听后，直接下载选中的候选，不反复请批。下载、试听不授权发布或发送给别人。
用 search 搜索候选，用 inspect 核对曲名、作者、版本、时长。搜索报412/验证码则如实记录，可用已授权网页/搜索工具补链接；不得绕过验证，不把同名曲冒充同版本原曲。
download_audio 下载单条完整音轨，自动保存来源和检查回执、跳过已校验重复文件。曲目仍是试听候选，不冒称官方发行母带。
收到 audio_path 后直接用 Markdown 图片语法呈现本地音频：![曲名](绝对路径.mp3)。用户不需要打开网站。
不要在用户选歌前一次下载整个榜单，不改速度/调性/截掉开头，不自动播放多个音频。用户可自行拖动试听。
AI负责元数据、完整性及解码检查；听感和是否目标曲由用户判断，listening_verified 保持 false 直到有对应的真实听审记录。
保留来源链接及版本，不绕过付费、DRM、登录或验证码限制。

源码依赖：https://github.com/yt-dlp/yt-dlp 。这是本地提取器插件，不是B站或YouTube官方API授权服务。
''',encoding='utf-8')
write(MARKET/'.agents/plugins/marketplace.json',{'name':'bgm-audition-local','interface':{'displayName':'本地配乐工具'},'plugins':[{'name':'bgm-audition','source':{'source':'local','path':'./plugins/bgm-audition'},'policy':{'installation':'AVAILABLE','authentication':'ON_INSTALL'},'category':'Productivity'}]})
print(P)
