"""User-run restart helper. Never touches other services or Windows execution policy."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
SERVER = ROOT / 'server.py'
SUPPORT = Path('E:/Apps/CreatorPublisher/support')
sys.path.insert(0, str(SUPPORT))


def find_owned_listener():
    import psutil
    # Some Windows builds report a bound/listening socket as NONE. Match the
    # local port owner, then require the exact Python script before any restart.
    listeners = {c.pid for c in psutil.net_connections(kind='tcp')
                 if c.laddr.port == 13228 and c.pid not in (None, 0)}
    if not listeners:
        return None
    if len(listeners) != 1 or None in listeners:
        raise RuntimeError('端口所属进程不唯一，未停止任何程序。')
    process = psutil.Process(listeners.pop())
    arguments = process.cmdline()
    if len(arguments) != 2 or Path(arguments[1]).resolve() != SERVER:
        raise RuntimeError('端口不属于这个发片台，未停止任何程序。')
    if Path(process.exe()).name.lower() not in ('python.exe', 'pythonw.exe'):
        raise RuntimeError('端口程序类型不符，未停止任何程序。')
    return process


def restart():
    try:
        state = requests.get('http://127.0.0.1:13228/api/state', timeout=3).json()
        if any(j['state'] in ('publishing', 'preparing') for j in state['jobs']):
            raise RuntimeError('有执行中的任务，未停止服务，请等任务结束。')
    except requests.ConnectionError:
        pass
    # Native process inspection avoids the unavailable PowerShell subprocess.
    process = find_owned_listener()
    if process:
        process.terminate()
        process.wait(timeout=5)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with socket.socket() as check:
            if check.connect_ex(('127.0.0.1', 13228)) != 0:
                break
        time.sleep(.1)
    else:
        raise RuntimeError('旧服务尚未退出，没有启动第二个实例。')
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    subprocess.Popen([str(pythonw), str(SERVER)], cwd=ROOT,
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    print('发片台已更新： http://127.0.0.1:13228')
    print('请打开连接页，点击微信扫码连接或抖音扫码连接。')


if __name__ == '__main__':
    try:
        restart()
    except Exception as exc:
        print('未完成：' + str(exc))
        sys.exit(1)
