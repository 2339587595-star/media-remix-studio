"""Reversible DIRECT routing for this app's dedicated Chromium executable only."""
import datetime
import json
import os
import re
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent
CLASH = Path(os.environ['APPDATA']) / 'io.github.clash-verge-rev.clash-verge-rev'
RUNTIME = CLASH / 'clash-verge.yaml'
BROWSER = Path('E:/Apps/CreatorPublisher/browsers/chromium-1200/chrome-win64/chrome.exe')
AUTH_HOSTS = ['lf-security.bytegoofy.com','lf-c-flwb.bytetos.com','unpkg.byted-static.com',
              'lf1-cdn-tos.bytegoofy.com','security.zijieapi.com','auth.zijieapi.com',
              'mssdk.bytedance.com','ttwid.bytedance.com','mirrors.aliyun.com',
              'lf-ucenter-web.yhgfb-cn-static.com','lf3-static.bytednsdoc.com']


def repair():
    if not BROWSER.is_file():
        raise RuntimeError('专用浏览器不存在，未修改配置')
    raw = RUNTIME.read_text(encoding='utf-8-sig')
    config = yaml.safe_load(raw)
    profiles = yaml.safe_load((CLASH / 'profiles.yaml').read_text(encoding='utf-8-sig'))
    selected = next((p for p in profiles['items'] if p.get('uid') == profiles['current']), None)
    if not selected or not selected.get('file'):
        raise RuntimeError('无法确认当前配置，未修改')
    profile = (CLASH / 'profiles' / selected['file']).resolve()
    if profile.parent != (CLASH / 'profiles').resolve():
        raise RuntimeError('配置路径不正确，未修改')
    original = {RUNTIME: raw, profile: profile.read_text(encoding='utf-8-sig')}
    rule = 'PROCESS-PATH,' + str(BROWSER) + ',DIRECT'
    required = [rule] + ['DOMAIN,' + host + ',DIRECT' for host in AUTH_HOSTS]
    updated = {}
    for path, text in original.items():
        before = yaml.safe_load(text)
        missing = [r for r in required if r not in before.get('rules', [])]
        if not missing:
            updated[path] = text
            continue
        match = re.search(r'(?m)^rules:\s*\n', text)
        if not match:
            raise RuntimeError('规则块不存在，未修改')
        new = text[:match.end()] + ''.join('- ' + item + '\n' for item in missing) + text[match.end():]
        expected = dict(before)
        expected['rules'] = missing + before['rules']
        if yaml.safe_load(new) != expected:
            raise RuntimeError('变更超出指定进程规则，未修改')
        updated[path] = new
    controller = config['external-controller']
    if controller != '127.0.0.1:9097':
        raise RuntimeError('控制器地址变化，未修改')
    session = requests.Session()
    session.trust_env = False
    headers = {'Authorization': 'Bearer ' + str(config.get('secret', ''))}
    def reload_config(text):
        response = session.put('http://' + controller + '/configs?force=true',
                               headers=headers, json={'payload':text}, timeout=10)
        response.raise_for_status()
    if all(updated[p] == original[p] for p in original):
        print('Dedicated browser rule already present; no changes made.')
        return
    backup = ROOT / '.local' / 'diagnostics' / ('publisher-route-backup-' + datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(parents=True, exist_ok=False)
    (backup / 'runtime.yaml').write_text(raw, encoding='utf-8')
    (backup / 'profile.yaml').write_text(original[profile], encoding='utf-8')
    for path in original:
        if path.read_text(encoding='utf-8-sig') != original[path]:
            raise RuntimeError('配置被其他程序修改，本次未写入')
    try:
        for path, text in updated.items():
            path.write_text(text, encoding='utf-8')
        reload_config(updated[RUNTIME])
        response = session.get('http://' + controller + '/rules', headers=headers, timeout=5)
        response.raise_for_status()
        rules = response.json()['rules']
        if not any(r.get('type') == 'ProcessPath' and r.get('payload') == str(BROWSER) and r.get('proxy') == 'DIRECT' for r in rules):
            raise RuntimeError('专用进程直连规则未生效')
        if not all(any(r.get('type') == 'Domain' and r.get('payload') == host and r.get('proxy') == 'DIRECT' for r in rules) for host in AUTH_HOSTS):
            raise RuntimeError('登录资源直连规则未生效')
    except Exception:
        for path, text in original.items():
            path.write_text(text, encoding='utf-8')
        reload_config(raw)
        raise
    (backup / 'receipt.json').write_text(json.dumps({'profile':profile.name,'browser':str(BROWSER),'rule':rule},indent=2),encoding='utf-8')
    print('Dedicated publisher Chromium DIRECT rule applied; other settings preserved.')


if __name__ == '__main__':
    repair()
