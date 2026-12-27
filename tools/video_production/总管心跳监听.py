# 总管心跳监听：盯 AI协作交接/ 的新增和修改，合并后输出；连续 IDLE_MIN 分钟无变化就退出（用户要求）。
# 等待期间只是本地脚本轮询文件时间，不耗模型额度；只有输出一行才会唤醒总管。
import os, sys, time

try:
    sys.stdout.reconfigure(encoding="utf-8")  # 避免中文在通知里乱码
except Exception:
    pass

ROOT = "D:/Users/Lenovo/Documents/ChatGPT/自媒体/AI协作交接"
IGNORE = ("_监听", "_任务", "__pycache__", ".tmp", "状态牌_总管.md")  # 总管自己写的状态牌不算更新
SCAN_SEC = 30      # 扫描间隔
FLUSH_SEC = 600    # 合并输出间隔 10 分钟（省额度：每次唤醒总管都会消耗）
KEY = ("Codex到Claude", "状态牌_大管家", "索引.md", "r1_制作脚本", "拆解交付", "小样")  # 只关心这些路径的变化
IDLE_MIN = int(sys.argv[1]) if len(sys.argv) > 1 else 60


def snapshot():
    snap = {}
    for dp, dn, fn in os.walk(ROOT):
        if any(k in dp for k in IGNORE[:3]):
            continue
        for f in fn:
            if f.endswith(IGNORE[3]) or f == IGNORE[4]:
                continue
            p = os.path.join(dp, f)
            try:
                snap[p] = os.path.getmtime(p)
            except OSError:
                pass
    return snap


STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "总管心跳_最后变化.txt")
prev = snapshot()
last_change = time.time()
try:  # 续上上次的计时（监听被重新启动也不重置 1 小时）
    t = float(open(STATE).read().strip())
    if time.time() - t < IDLE_MIN * 60:
        last_change = t
except Exception:
    pass
pending = []
last_flush = time.time()
print(f"心跳监听已启动：盯 {ROOT}，{IDLE_MIN} 分钟无变化将自动退出", flush=True)
while True:
    time.sleep(SCAN_SEC)
    cur = snapshot()
    changed = [p for p, t in cur.items() if prev.get(p) != t and any(k in p for k in KEY)]
    if changed:
        last_change = time.time()
        try:
            open(STATE, "w").write(str(last_change))
        except Exception:
            pass
        pending += [p.replace(ROOT, "").replace("\\", "/") for p in changed]
    prev = cur
    if pending and time.time() - last_flush >= FLUSH_SEC:
        uniq = sorted(set(pending))
        print(f"更新 {len(uniq)} 个文件：" + "；".join(uniq[:8]) + (" …" if len(uniq) > 8 else ""), flush=True)
        pending = []
        last_flush = time.time()
    if time.time() - last_change >= IDLE_MIN * 60:
        print(f"心跳停止：{IDLE_MIN} 分钟无更新（用户规则，两边同时取消）", flush=True)
        break
