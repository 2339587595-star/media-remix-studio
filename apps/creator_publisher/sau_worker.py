"""Isolated browser worker using pinned SAU steps, with one final submit."""
import asyncio
import base64
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import types
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

INSTALL = Path('E:/Apps/CreatorPublisher')
SOURCE = INSTALL / 'social-auto-upload'
SESSIONS = INSTALL / 'sessions'
OUT = sys.stdout


def emit(kind, **values):
    OUT.write(json.dumps({'event': kind, **values}, ensure_ascii=False) + '\n')
    OUT.flush()


class WorkflowError(Exception):
    pass


def is_douyin_authenticated(url, cookies):
    location = urlparse(url)
    return (location.scheme == 'https' and location.hostname == 'creator.douyin.com'
            and location.path.startswith('/creator-micro/')
            and any(c.get('name') == 'sessionid' and c.get('value') for c in cookies))


def public_login_asset(url):
    location = urlparse(url)
    host = location.hostname or ''
    static_host = any(host.endswith('.' + suffix) for suffix in (
        'douyinstatic.com','bytegoofy.com','bytetos.com','byted-static.com','yhgfb-cn-static.com'))
    auth_library = host == 'auth.zijieapi.com' and location.path.endswith('/index.umd.production.js')
    return location.scheme == 'https' and location.path.endswith('.js') and (static_host or auth_library)


def fetch_public_login_asset(url):
    if not public_login_asset(url):
        raise WorkflowError('该资源不属于公开登录脚本')
    import requests
    cache = INSTALL / 'public-assets'
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode()).hexdigest()
    body_file = cache / (key + '.js')
    # A hash in the filename identifies immutable public build output. Reuse
    # the identical bytes across days instead of redownloading the login app.
    import re
    immutable = bool(re.search(r'[._-][a-f0-9]{8,64}\.js$', urlparse(url).path, re.I))
    if body_file.exists() and (immutable or time.time() - body_file.stat().st_mtime < 3600):
        return body_file.read_bytes()
    session = requests.Session()
    session.trust_env = False
    response = session.get(url, timeout=15, allow_redirects=False)
    response.raise_for_status()
    if response.status_code != 200 or 'javascript' not in response.headers.get('Content-Type','').lower():
        raise WorkflowError('公开登录脚本响应不正确')
    content = response.content
    temporary = body_file.with_suffix('.' + str(os.getpid()) + '.tmp')
    temporary.write_bytes(content)
    temporary.replace(body_file)
    return content


def load_modules():
    sys.path.insert(0, str(SOURCE))
    config = types.ModuleType('conf')
    config.BASE_DIR = SOURCE
    browsers = sorted((INSTALL / 'browsers').glob('chromium-*/chrome-win64/chrome.exe'))
    config.LOCAL_CHROME_PATH = str(browsers[-1]) if browsers else ''
    edge = Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
    config.DOUYIN_BROWSER_PATH = str(edge) if edge.is_file() else config.LOCAL_CHROME_PATH
    config.LOCAL_CHROME_HEADLESS = True
    config.DEBUG_MODE = False
    config.XHS_SERVER = 'http://127.0.0.1:11901'
    config.YT_PROXY = None
    sys.modules['conf'] = config
    # Upstream logs can include entire responses. Replace its logging module before import.
    class QuietLogger:
        def __getattr__(self, name):
            return lambda *args, **kwargs: None
    logs = types.ModuleType('utils.log')
    logs.tencent_logger = QuietLogger()
    logs.douyin_logger = QuietLogger()
    sys.modules['utils.log'] = logs
    # Use the upstream's real pinned Patchright driver, with no API substitution.
    import patchright.async_api
    # The workbench displays the original QR image. Terminal QR decoding/reprinting
    # (OpenCV + NumPy + Segno) is unnecessary for this interface.
    qr = types.ModuleType('utils.login_qrcode')
    qr.build_login_qrcode_path = lambda account_file, suffix='login': Path(account_file).with_name(suffix + '.png')
    def save_image(data_url, path):
        if not data_url.startswith('data:image/') or ';base64,' not in data_url:
            raise WorkflowError('二维码图片尚未加载')
        Path(path).write_bytes(base64.b64decode(data_url.split(',', 1)[1]))
        return Path(path)
    qr.save_data_url_image = save_image
    qr.decode_qrcode_from_path = lambda path: None
    qr.print_terminal_qrcode = lambda *args, **kwargs: None
    def remove(path):
        if path and Path(path).exists():
            Path(path).unlink()
            return True
        return False
    qr.remove_qrcode_file = remove
    sys.modules['utils.login_qrcode'] = qr
    from uploader.tencent_uploader import main as wx
    from uploader.douyin_uploader import main as dy
    # Avoid injection of the upstream stealth initializer during interactive login.
    async def unchanged(context):
        return context
    wx.set_init_script = unchanged
    dy.set_init_script = unchanged
    # Chromium is the bundled browser, not a separately installed Google Chrome.
    wx._build_launch_kwargs = lambda headless: {'headless':headless,'executable_path':config.LOCAL_CHROME_PATH}
    return wx, dy, config


async def strict_collection(page, name, platform, timeout=8000):
    if not name:
        return
    if platform == 'wx':
        label = page.get_by_text('添加到合集', exact=True).first
        await label.wait_for(state='visible', timeout=8000)
        trigger = label.locator('xpath=following-sibling::div').first
        await trigger.click(timeout=8000)
        options = trigger.locator('.option-list-wrap .option-item').filter(has=page.get_by_text(name, exact=True))
    else:
        trigger = page.locator('[class*="select-collection-"]').first
        await trigger.click(timeout=8000)
        options = page.locator('.semi-select-option.collection-option').filter(has=page.get_by_text(name, exact=True))
    option = options.first
    await option.wait_for(state='visible', timeout=timeout)
    await option.scroll_into_view_if_needed()
    await option.click(timeout=8000)
    # Verify the selected display, rather than relying on an option-click log.
    await trigger.filter(has_text=name).wait_for(state='visible', timeout=timeout)
    if name not in await trigger.inner_text():
        raise WorkflowError('合集未确认选中，已停止，未发表')


async def strict_dy_cover(page, cover):
    area = page.locator('[class*="cover-"]').filter(has=page.locator('img')).first
    await area.hover(timeout=8000)
    buttons = page.get_by_text('编辑封面', exact=True).or_(page.get_by_text('选择封面', exact=True)).or_(page.get_by_text('设置封面', exact=True))
    await buttons.first.click(timeout=8000)
    dialog = page.locator('div.dy-creator-content-modal').first
    await dialog.wait_for(state='visible', timeout=10000)
    tab = dialog.get_by_text('设置竖封面', exact=True).first
    if await tab.count():
        await tab.click(timeout=5000)
    upload = dialog.locator('.semi-upload:has(.semi-upload-drag-area-main-text) input.semi-upload-hidden-input').first
    await upload.set_input_files(cover, timeout=10000)
    finish = dialog.get_by_role('button', name='完成', exact=True).first
    await finish.wait_for(state='visible', timeout=20000)
    await finish.click(timeout=30000)
    await dialog.wait_for(state='hidden', timeout=20000)


async def no_activity(page):
    # A fresh form defaults to no activity; never select an event on the user's behalf.
    activity = page.get_by_text('不参与活动', exact=True)
    if await page.get_by_text('活动', exact=True).count() and not await activity.count():
        raise WorkflowError('活动设置无法确认为不参与，已停止，未发表')


async def optional_original_declaration(page):
    """Enable an explicit originality control when present; absence is nonfatal."""
    import re
    exact = re.compile(r'^\s*(声明原创|原创声明|视频原创)\s*$')
    control = page.get_by_role('checkbox', name=exact).first
    label = None
    if not await control.count():
        label = page.locator('label').filter(has_text=exact).first
        if await label.count():
            control = label.locator('input[type="checkbox"], [role="checkbox"]').first
    if not await control.count():
        return '无可识别原创声明入口，按用户要求跳过'
    try:
        if not await control.is_enabled():
            return '原创声明当前不可用，按用户要求跳过'
        if not await control.is_checked():
            if label is not None:
                await label.click(timeout=4000)
            else:
                await control.check(timeout=4000)
        # Some platforms open a qualification/type dialog. Do not select a
        # false authorship category or accept unrelated commercial terms.
        dialog = page.get_by_role('dialog').filter(has_text=re.compile('原创声明|声明原创')).first
        if await dialog.count() and await dialog.is_visible():
            cancel = dialog.get_by_role('button', name=re.compile('取消|暂不')).first
            if await cancel.count():
                await cancel.click(timeout=3000)
            else:
                await page.keyboard.press('Escape')
            return '原创声明需额外资格或类型确认，本次未开启，按用户要求继续'
        return '已开启原创声明' if await control.is_checked() else '未能确认原创声明开启，按用户要求继续'
    except Exception:
        return '原创声明当前无法开启，按用户要求继续'


async def submit_once(page, platform):
    label = '发表' if platform == 'wx' else '发布'
    button = page.get_by_role('button', name=label, exact=True).first
    await button.wait_for(state='visible', timeout=10000)
    if not await button.is_enabled():
        raise WorkflowError('发布按钮不可用，请完成平台要求，未发表')
    receipt = {}

    async def capture(response):
        # Observe only the actual final request's receipt. Never replay it as an HTTP call.
        from urllib.parse import urlparse
        parsed = urlparse(response.url)
        is_final = (parsed.hostname == 'channels.weixin.qq.com' and parsed.path.endswith('/post/post_create')) if platform == 'wx' else (
            parsed.hostname == 'creator.douyin.com' and '/web/api/media/aweme/create/' in parsed.path)
        if not is_final or response.request.method != 'POST':
            return
        try:
            data = await response.json()
            code = data.get('errCode') if platform == 'wx' else data.get('status_code')
            if str(code) == '0':
                receipt.update(accepted=True, http_status=response.status)
            else:
                receipt.update(rejected=True, code=str(code))
        except Exception:
            pass

    page.on('response', capture)
    emit('commit_started', message='正在提交本条作品；结果不明时不会重试')
    # Exactly one click. An exception after this boundary is always uncertain.
    await button.click(timeout=15000)
    for _ in range(30):
        if receipt.get('accepted'):
            return receipt
        if receipt.get('rejected'):
            raise WorkflowError('平台未接受提交，错误码 ' + receipt['code'])
        # URL navigation alone is not proof of acceptance. Keep the result unverified.
        await asyncio.sleep(1)
    raise WorkflowError('未取得明确提交回执，请在平台作品管理查看；不会重复发表')


async def login(platform, wx, dy, config, account_file):
    async def qr(payload):
        image = payload.get('image_data_url', '')
        if not image.startswith('data:image/') and payload.get('image_path'):
            image = 'data:image/png;base64,' + base64.b64encode(Path(payload['image_path']).read_bytes()).decode()
        if image.startswith('data:image/'):
            emit('qrcode', image=image, message='请用微信扫码' if platform == 'wx' else '请用抖音 App 扫码')
    if platform == 'wx':
        result = await wx.tencent_cookie_gen(str(account_file), qrcode_callback=qr,
                                             headless=True, poll_interval=2, max_checks=150)
    else:
        # The upstream function selects channel="chromium", which requires its
        # exact bundled revision. Use the installed executable, as video号 does.
        from patchright.async_api import async_playwright
        async with async_playwright() as runtime:
            browser = await runtime.chromium.launch(headless=False, executable_path=config.DOUYIN_BROWSER_PATH,
                                                   args=['--disable-http2', '--disable-quic'])
            context = await browser.new_context(viewport={'width':1440,'height':1000})
            try:
                page = await context.new_page()
                async def static_asset(route):
                    if not public_login_asset(route.request.url):
                        await route.continue_()
                        return
                    try:
                        body = await asyncio.to_thread(fetch_public_login_asset, route.request.url)
                        await route.fulfill(status=200, content_type='application/javascript', body=body,
                                            headers={'Access-Control-Allow-Origin':'*'})
                    except Exception:
                        await route.continue_()
                await page.route('**/*.js*', static_asset)
                started = time.monotonic()
                pending = {}
                failures = []
                diag = Path(__file__).resolve().parent / '.local' / 'diagnostics' / 'douyin-live.json'
                def report():
                    diag.parent.mkdir(parents=True, exist_ok=True)
                    data = {'elapsed':round(time.monotonic()-started,1),
                            'pending':list(pending.values())[-30:], 'failures':failures[-12:]}
                    diag.write_text(json.dumps(data, ensure_ascii=False),encoding='utf-8')
                def requesting(request):
                    u = urlparse(request.url)
                    pending[request] = {'host':u.hostname,'file':u.path.rstrip('/').rsplit('/',1)[-1][:90]}
                    report()
                def completed(request):
                    pending.pop(request,None)
                    report()
                def failed(request):
                    entry = pending.pop(request,{})
                    failures.append({**entry,'error':request.failure})
                    report()
                page.on('request',requesting)
                page.on('requestfinished',completed)
                page.on('requestfailed',failed)
                emit('qrcode', image='', message='已打开独立抖音登录窗口，请在窗口内扫码；验证也在该窗口完成，无需重启工作台')
                await page.goto('https://creator.douyin.com/creator-micro/content/upload', wait_until='commit', timeout=30000)
                deadline = asyncio.get_running_loop().time() + 330
                last_qrcode = ''
                result = {'success':False}
                login_clicked = False
                while asyncio.get_running_loop().time() < deadline:
                    if page.is_closed():
                        raise WorkflowError('抖音登录窗口已关闭，未保存登录状态')
                    cookies = await context.cookies('https://creator.douyin.com/')
                    if is_douyin_authenticated(page.url, cookies):
                        await context.storage_state(path=str(account_file))
                        result = {'success':True}
                        break
                    if not login_clicked:
                        entry = page.get_by_role('button', name='登录', exact=True).first
                        if await entry.count() and await entry.is_visible():
                            await entry.click(timeout=5000)
                            login_clicked = True
                    for frame in page.frames:
                        images = frame.locator('#animate_qrcode_container img, #animate_qrcode_container canvas, [class*="scan_qrcode"] img, [class*="qrcode"] img, [class*="qrcode"] canvas, img[aria-label="二维码"]')
                        for index in range(min(await images.count(), 5)):
                            image = images.nth(index)
                            source = await image.get_attribute('src')
                            bounds = await image.bounding_box()
                            if bounds and bounds['width'] >= 100 and bounds['height'] >= 100:
                                if not source or not source.startswith('data:image/'):
                                    source = 'data:image/png;base64,' + base64.b64encode(await image.screenshot(timeout=3000)).decode()
                            else:
                                continue
                            if source != last_qrcode:
                                if not last_qrcode:
                                    deadline = asyncio.get_running_loop().time() + 300
                                await qr({'image_data_url':source})
                                last_qrcode = source
                    await asyncio.sleep(2)
                if not result['success']:
                    raise WorkflowError('等待抖音登录超时，已停止；下次连接只需完成一次扫码')
            finally:
                await context.close()
                await browser.close()
    if not result.get('success') or not account_file.exists():
        raise WorkflowError('扫码未完成或平台要求验证，请重新扫码；没有发布作品')
    state = json.loads(account_file.read_text(encoding='utf-8'))
    if not state.get('cookies'):
        raise WorkflowError('未取得登录状态，请重新扫码')
    emit('connected', storage=state)


async def publish(payload, wx, dy, config, account_file):
    from patchright.async_api import async_playwright
    m, platform = payload['manifest'], payload['platform']
    # Check immediately before upload as well as in the parent service.
    for key in ('video', 'cover'):
        with open(m[key], 'rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != m[key + '_sha256']:
                raise WorkflowError('素材已变化，未发表')
    async with async_playwright() as playwright:
        executable = config.DOUYIN_BROWSER_PATH if platform == 'dy' else config.LOCAL_CHROME_PATH
        browser = await playwright.chromium.launch(headless=True, executable_path=executable or None,
                                                   args=['--disable-http2', '--disable-quic'])
        context = await browser.new_context(storage_state=str(account_file), viewport={'width':1440,'height':1000})
        try:
            page = await context.new_page()
            page.set_default_timeout(10000)
            if platform == 'dy':
                async def public_script(route):
                    if not public_login_asset(route.request.url):
                        return await route.continue_()
                    try:
                        body = await asyncio.to_thread(fetch_public_login_asset, route.request.url)
                        await route.fulfill(status=200, content_type='application/javascript', body=body,
                                            headers={'Access-Control-Allow-Origin':'*'})
                    except Exception:
                        await route.continue_()
                await page.route('**/*.js*', public_script)
            emit('progress', message='正在后台上传视频')
            if platform == 'wx':
                class Uploader(wx.TencentVideo):
                    async def set_single_thumbnail(self, page, thumbnail_path, selectors, dialog_titles, label):
                        dialog = await self.open_thumbnail_dialog(page, selectors, dialog_titles)
                        if dialog is None:
                            raise WorkflowError('未打开指定封面编辑入口，已停止，未发表')
                        await self.upload_thumbnail_in_dialog(page, dialog, thumbnail_path)
                        await dialog.wait_for(state='hidden', timeout=15000)
                upload = Uploader(m['title'], m['video'], [], 0, str(account_file), desc=m['description'],
                                  thumbnail_portrait_path=m['cover'], short_title=m['title'], debug=False,
                                  headless=True, collection_name=m.get('collection'))
                await upload.open_upload_page(page)
                if '/login' in page.url:
                    raise WorkflowError('视频号登录已失效，请重新扫码')
                await upload.upload_video_file(page, m['video'])
                await upload.prepare_video_for_publish(page)
                await upload.wait_for_upload_complete(page, timeout_seconds=900, max_retries=0)
                emit('progress', message='正在设置说明、指定封面和合集')
                await strict_collection(page, m.get('collection'), platform)
                await upload.set_thumbnail(page)
                await upload.set_short_title(page, m['title'], m['title'])
                await no_activity(page)
            else:
                upload = dy.DouYinVideo(m['title'], m['video'], [], 0, str(account_file),
                                       thumbnail_portrait_path=m['cover'], desc=m['description'], debug=False,
                                       headless=True, collection_name=m.get('collection'))
                await page.goto('https://creator.douyin.com/creator-micro/content/upload', wait_until='domcontentloaded', timeout=60000)
                file_input = page.locator('input.upload-btn-input, input[type="file"][accept*="video"]').first
                await file_input.set_input_files(m['video'], timeout=30000)
                await page.wait_for_url('**/content/**', timeout=60000)
                await page.locator('[class^="long-card"]').filter(has_text='重新上传').first.wait_for(state='visible', timeout=900000)
                emit('progress', message='正在设置标题、说明、指定封面和合集')
                await upload.fill_title_and_description(page, m['title'], m['description'], [])
                await strict_collection(page, m.get('collection'), platform)
                await strict_dy_cover(page, m['cover'])
                # No default AI declaration, product linking or activity selection.
                if await page.locator('input[placeholder*="验证码"]:visible').count():
                    raise WorkflowError('抖音要求本人验证，已停止，未发表；请在平台完成后重新连接')
            originality = await optional_original_declaration(page) if m.get('original_declaration') else '未请求原创声明'
            emit('progress', message=originality)
            emit('progress', message='封面、说明与合集已填写，准备提交')
            receipt = await submit_once(page, platform)
            receipt['original_declaration'] = originality
            state = await context.storage_state()
            emit('submitted', receipt=receipt, storage=state)
        finally:
            await context.close()
            await browser.close()


async def main(payload):
    wx, dy, config = load_modules()
    SESSIONS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sau-', dir=SESSIONS) as directory:
        work = Path(directory).resolve()
        if work.parent != SESSIONS.resolve():
            raise WorkflowError('临时会话目录不正确')
        account_file = work / 'account.json'
        if payload.get('storage'):
            account_file.write_text(json.dumps(payload['storage']), encoding='utf-8')
        if payload['mode'] == 'login':
            await asyncio.wait_for(login(payload['platform'], wx, dy, config, account_file), timeout=360)
        else:
            await asyncio.wait_for(publish(payload, wx, dy, config, account_file), timeout=1200)


if __name__ == '__main__':
    native = INSTALL / '.venv' / 'Scripts' / 'python.exe'
    if (INSTALL / 'native-ready.json').is_file() and Path(sys.executable).resolve() != native.resolve():
        result = subprocess.run([str(native), str(Path(__file__).resolve())],
                                stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        sys.exit(result.returncode)
    os.environ['PLAYWRIGHT_BROWSERS_PATH'] = str(INSTALL / 'browsers')
    payload = json.loads(sys.stdin.readline())
    try:
        # SAU also prints QR art and raw failure details. Only emit our structured events.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            asyncio.run(main(payload))
    except Exception as exc:
        message = str(exc) if isinstance(exc, WorkflowError) else ('操作超时，已停止' if isinstance(exc, TimeoutError) else '后台流程未完成（' + type(exc).__name__ + '），请查看本机连接状态')
        emit('error', message=message)
        sys.exit(1)
