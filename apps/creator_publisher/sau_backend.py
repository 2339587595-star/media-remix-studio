"""Manage isolated SAU workers and encrypt their user-authorized login state."""
import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from platforms import PlatformError

INSTALL = Path('E:/Apps/CreatorPublisher')
WORKER = Path(__file__).resolve().with_name('sau_worker.py')
PYTHON = Path(sys.executable)


class BeforeSubmitError(PlatformError):
    pass


class SauManager:
    def __init__(self, vault):
        self.vault = vault
        self.lock = threading.RLock()
        self.states = {}
        self.busy = set()

    def available(self):
        return PYTHON.is_file() and (INSTALL / 'runtime-ready.json').is_file()

    def status(self, platform):
        with self.lock:
            state = dict(self.states.get(platform, {}))
        config = self.vault.get('sau_' + platform)
        return {'connected': bool(config.get('storage')), 'nickname': config.get('nickname', ''),
                'kind': 'Social Auto Upload · 后台浏览器', 'runtime_ready': self.available(), **state}

    def run(self, payload, callback, timeout=1250):
        if not self.available():
            raise BeforeSubmitError('发布运行环境尚未安装完成')
        platform = payload['platform']
        with self.lock:
            if platform in self.busy:
                raise BeforeSubmitError('该平台正在登录或发布，请等待当前操作完成')
            self.busy.add(platform)
        process = None
        try:
            env = os.environ.copy()
            env.update(PLAYWRIGHT_BROWSERS_PATH=str(INSTALL / 'browsers'),
                       TEMP=str(INSTALL / 'temp'), TMP=str(INSTALL / 'temp'),
                       PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1')
            process = subprocess.Popen([str(PYTHON), str(WORKER)], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       encoding='utf-8', env=env, cwd=INSTALL,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            process.stdin.write(json.dumps(payload, ensure_ascii=False) + '\n')
            process.stdin.flush()
            process.stdin.close()
            events = queue.Queue()
            def reader():
                try:
                    for line in process.stdout:
                        try:
                            events.put(json.loads(line))
                        except (ValueError, TypeError):
                            pass
                finally:
                    events.put(None)
            thread = threading.Thread(target=reader, daemon=True)
            thread.start()
            deadline = time.monotonic() + timeout
            last = None
            while time.monotonic() < deadline:
                try:
                    event = events.get(timeout=1)
                except queue.Empty:
                    continue
                if event is None:
                    break
                last = event
                callback(event)
            else:
                raise PlatformError('后台运行超时，已停止；提交状态请查看队列')
            process.wait(timeout=10)
            if not last or last.get('event') not in ('connected', 'submitted'):
                raise PlatformError((last or {}).get('message', '后台流程未完成，请重新连接账号'))
            return last
        finally:
            if process:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                if process.stdout:
                    process.stdout.close()
            with self.lock:
                self.busy.discard(platform)

    def start_login(self, platform):
        if platform not in ('wx', 'dy'):
            raise PlatformError('请选择视频号或抖音')
        if not self.available():
            raise PlatformError('后台运行环境正在安装，完成后即可扫码')
        with self.lock:
            if platform in self.busy or self.states.get(platform, {}).get('login') in ('starting', 'waiting'):
                raise PlatformError('该平台正在登录或发布')
            self.states[platform] = {'login': 'starting', 'message': '正在准备扫码页面', 'qrcode': ''}
        threading.Thread(target=self._login, args=(platform,), daemon=True).start()

    def _login(self, platform):
        def update(event):
            with self.lock:
                if event['event'] == 'qrcode':
                    self.states[platform] = {'login':'waiting','message':event['message'],'qrcode':event['image']}
                elif event['event'] == 'connected':
                    storage = event['storage']
                    # Identify this login generation without exposing cookie/account values.
                    generation = hashlib.sha256(json.dumps(storage, sort_keys=True).encode()).hexdigest()
                    self.vault.set('sau_' + platform, {'storage':storage,'generation':generation,
                                                     'nickname':'扫码账号','connected_at':time.time()})
                    self.states[platform] = {'login':'connected','message':'扫码成功，登录状态已在本机加密保存','qrcode':''}
        try:
            self.run({'mode':'login','platform':platform}, update, timeout=390)
        except Exception as exc:
            with self.lock:
                self.states[platform] = {'login':'failed','message':str(exc) if isinstance(exc, PlatformError) else '扫码登录未完成，请重试','qrcode':''}


class BrowserPublisher:
    def __init__(self, manager, platform):
        self.manager = manager
        self.platform = platform
        self.config = manager.vault.get('sau_' + platform)
        self.account = self.config.get('generation', '')
        self.progress = lambda msg: None

    def prepare(self, manifest, progress):
        if not self.account or not self.manager.available():
            raise PlatformError('请先完成对应平台的扫码登录')
        # Preparation is local; the approved job uploads when its scheduled time arrives.
        return {'engine':'social-auto-upload','generation':self.account}

    def publish(self, manifest, prepared):
        committed = False
        result = {}
        def event(data):
            nonlocal committed
            kind = data['event']
            if kind == 'progress':
                self.progress(data['message'])
            elif kind == 'commit_started':
                committed = True
                self.progress(data['message'])
            elif kind == 'submitted':
                result.update(data.get('receipt', {}))
                if data.get('storage'):
                    config = self.manager.vault.get('sau_' + self.platform)
                    config['storage'] = data['storage']
                    self.manager.vault.set('sau_' + self.platform, config)
        try:
            self.manager.run({'mode':'publish','platform':self.platform,'manifest':manifest,
                              'storage':self.config['storage']}, event)
            return result
        except Exception as exc:
            message = str(exc) if isinstance(exc, PlatformError) else '后台发布未完成'
            if not committed:
                raise BeforeSubmitError(message) from None
            raise PlatformError(message) from None
