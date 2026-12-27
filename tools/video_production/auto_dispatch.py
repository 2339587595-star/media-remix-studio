"""无人值守自动派发（普通脚本，不耗 AI 额度）：
盯着提示词目录里的 完成.flag；出现后先跑 check_prompts.py 复核，通过才用 codex queue 把调度文件发给 Codex 影视总管；
不通过就不发，写 自动派发_提醒.md。只发一次（成功后写 已派发.json）。用法：python auto_dispatch.py <提示词目录> [--thread <总管会话ID>]"""
import sys, os, time, json, subprocess, pathlib, datetime
d = pathlib.Path(sys.argv[1])
thread = sys.argv[sys.argv.index('--thread') + 1] if '--thread' in sys.argv else '01a1d54d-dcac-7c12-bc09-772b77a26554'
flag, done, warn = d / '完成.flag', d / '已派发.json', d / '自动派发_提醒.md'
WS = 'D:/Users/Lenovo/Documents/ChatGPT/自媒体'
def log(m): print(datetime.datetime.now().strftime('%H:%M:%S'), m, flush=True)
log('等待 %s' % flag)
while not flag.exists() and not done.exists(): time.sleep(30)
if done.exists(): log('已派发过，退出'); sys.exit(0)
time.sleep(20)
try: info = json.loads(flag.read_text(encoding='utf-8'))
except Exception: info = {}
disp = next(iter(sorted(d.glob('*总管调度*可直接贴.md'))), None)
r = subprocess.run(['python', WS + '/work/_工具/影视制作/check_prompts.py', str(d)], capture_output=True, text=True, encoding='utf-8')
ok = ('结果：通过' in r.stdout) and disp is not None and info.get('自检') != '不通过'
if not ok:
    warn.write_text('# 自动派发未执行\n\n原因：复核未通过或缺少调度文件。\n\n```\n' + r.stdout[-2000:] + '\n```\n\n标记文件：' + json.dumps(info, ensure_ascii=False) + '\n', encoding='utf-8')
    log('复核未通过，未派发，已写提醒'); sys.exit(1)
msg = ('影视总管，用户已预先批准，请接手“抖音原片 50 条”队列并开始执行。先读调度指令（整份就是你的指令，含 50 条完整提示词）：%s 。'
       '要点：1) 序号 1–25 为《今天是太阳雨》、26–50 为《逍遥》，按序号拉起，前 25 条做完再做后 25 条；2) 同时在做的窗口总数最多 5 个（与你手上其他队列的活动窗口合计），有空位才拉起，一个交付释放一个名额，直到 50 条拉完；'
       '3) 每条一个独立窗口，窗口名“影视制作N｜作品名”，提示词原样交给窗口，不改写、不补规则，窗口不再开窗口；4) 用户外出无人值守，不用等用户确认，直接开工；'
       '5) 按手册：派完就结束回合，不阻塞等待；磁盘 E/D 盘剩余低于 15GB 就停止补位并记入接力简报；6) 拉起第一批后请只回一句话。' % disp.as_posix())
r2 = subprocess.run(['codex', 'queue', '--thread', thread, '--message', msg], capture_output=True, text=True, encoding='utf-8', shell=True)
done.write_text(json.dumps({'时间': datetime.datetime.now().isoformat(), '线程': thread, '输出': (r2.stdout + r2.stderr)[-500:], '调度文件': str(disp)}, ensure_ascii=False, indent=1), encoding='utf-8')
log('已派发：' + (r2.stdout + r2.stderr).strip()[:200])
