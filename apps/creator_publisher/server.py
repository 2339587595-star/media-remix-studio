"""Loopback-only publishing companion. Start with python server.py."""
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from service import Service, safe_error

PORT = 13228
ORIGIN = f'http://127.0.0.1:{PORT}'
CSRF = secrets.token_urlsafe(32)
APP = None
HERE = Path(__file__).resolve().parent


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Query strings and OAuth codes must never enter access logs.

    def reply(self, data, status=200, content_type='application/json; charset=utf-8'):
        body = json.dumps(data, ensure_ascii=False).encode() if content_type.startswith('application/json') else data
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get('Host') == f'127.0.0.1:{PORT}'

    def do_GET(self):
        if not self.valid_host():
            return self.reply({'error': '仅允许本机访问'}, 403)
        path = urlparse(self.path).path
        if path == '/api/state':
            return self.reply({'csrf': CSRF, 'connections': APP.connections(), 'jobs': APP.jobs()})
        if path in ('/', '/app.js', '/style.css'):
            filename = 'index.html' if path == '/' else path[1:]
            mime = {'index.html': 'text/html', 'app.js': 'application/javascript', 'style.css': 'text/css'}[filename]
            return self.reply((HERE / 'static' / filename).read_bytes(), content_type=mime + '; charset=utf-8')
        if path.startswith('/preview/'):
            parts = path.split('/')
            try:
                if len(parts) != 4 or parts[3] not in ('video', 'cover'):
                    raise ValueError()
                job = APP.job(parts[2])
                media = Path(job['manifest'][parts[3]])
                # Range support lets browsers seek without loading a complete MP4.
                size = media.stat().st_size
                start, end = 0, size - 1
                request_range = self.headers.get('Range', '')
                if request_range:
                    import re
                    match = re.fullmatch(r'bytes=(\d+)-(\d*)', request_range)
                    if not match:
                        return self.reply({'error': 'Range 无效'}, 416)
                    start = int(match[1])
                    end = min(int(match[2]) if match[2] else size - 1, size - 1)
                    if start > end:
                        return self.reply({'error': 'Range 超出范围'}, 416)
                self.send_response(206 if request_range else 200)
                self.send_header('Content-Type', 'video/mp4' if parts[3] == 'video' else ('image/png' if media.suffix.lower() == '.png' else 'image/jpeg'))
                self.send_header('Content-Length', str(end - start + 1))
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                if request_range:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
                self.end_headers()
                with media.open('rb') as stream:
                    stream.seek(start)
                    left = end - start + 1
                    while left:
                        chunk = stream.read(min(left, 65536))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
                return
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                return self.reply({'error': '预览文件不可用'}, 404)
        return self.reply({'error': '找不到页面'}, 404)

    def do_POST(self):
        if (not self.valid_host() or self.headers.get('Origin') != ORIGIN or
                not secrets.compare_digest(self.headers.get('X-CSRF', ''), CSRF)):
            return self.reply({'error': '本机请求验证失败'}, 403)
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
            return self.reply({'error': '需要 JSON'}, 415)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0 or size > 65536:
                raise ValueError()
            data = json.loads(self.rfile.read(size))
            path = urlparse(self.path).path
            result = {}
            if path == '/api/login':
                APP.sau.start_login(data.get('platform'))
            elif path == '/api/connect/wx':
                result = APP.connect_wx(data.get('cookie', ''))
            elif path == '/api/connect/dy':
                APP.configure_dy(data)
            elif path == '/api/dy/authorize':
                result = {'url': APP.oauth_start()}
            elif path == '/api/dy/finish':
                APP.oauth_finish(data.get('url', ''))
            elif path == '/api/jobs':
                result = {'id': APP.create(data)}
            elif path == '/api/jobs/prepare':
                APP.prepare(data['id'])
            elif path == '/api/jobs/approve':
                APP.approve(data['id'], data.get('run_at', 0))
            elif path == '/api/jobs/cancel':
                APP.cancel(data['id'])
            else:
                return self.reply({'error': '接口不存在'}, 404)
            return self.reply({'ok': True, **result})
        except Exception as exc:
            return self.reply({'error': safe_error(exc)}, 400)


if __name__ == '__main__':
    # Bind before reading the queue to prevent a second process altering an active job.
    server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    APP = Service()
    threading.Thread(target=APP.worker, daemon=True).start()
    print(f'Creator Publisher: {ORIGIN}', flush=True)
    try:
        server.serve_forever()
    finally:
        APP.stop.set()
        server.server_close()
