import argparse
import http.server
import json
import os
import socketserver
import urllib.parse
from datetime import datetime
from pathlib import Path

ACCESS_TOKEN = "yjr2026"
BATCH_DIR = Path(r"D:\Users\Lenovo\Documents\ChatGPT\自媒体\AI协作交接\韩剧新流程阶梯降本实测4条_20261220")
ITEMS_PATH = BATCH_DIR / "compare_items.json"
RESULT_PATH = BATCH_DIR / "新流程验收结果.json"

HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>新流程阶梯降本 4 条对照验收台（参考 vs 新版）</title>
<style>
  :root { --bg:#0d1117; --card:#161b22; --border:#30363d; --text:#e6edf3; --muted:#8b949e; --green:#2ea043; --red:#da3633; --blue:#1f6feb; --amber:#d29922; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; }
  .topbar { position:sticky; top:0; z-index:20; background:rgba(13,17,23,.95); backdrop-filter:blur(8px); border-bottom:1px solid var(--border); padding:12px 16px; display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; }
  .title { font-size:16px; font-weight:700; }
  .sub { font-size:12px; color:var(--muted); margin-top:2px; }
  .pill { background:#21262d; color:var(--text); border:1px solid var(--border); border-radius:999px; padding:5px 12px; font-size:12px; cursor:pointer; }
  .pill.active { background:var(--blue); border-color:var(--blue); }
  .wrap { max-width:1400px; margin:0 auto; padding:16px; display:flex; flex-direction:column; gap:18px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px; }
  .card.pass { border-color:var(--green); }
  .card.reject { border-color:var(--red); opacity:.78; }
  .chead { display:flex; flex-wrap:wrap; justify-content:space-between; gap:8px; margin-bottom:10px; }
  .ctitle { font-size:15px; font-weight:700; }
  .cost { font-size:12px; color:#79c0ff; margin-top:3px; }
  .hint { font-size:12px; color:var(--muted); margin-top:2px; }
  .cols { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  @media (max-width: 760px) { .cols { grid-template-columns:1fr; } }
  .vcol { background:#0d1117; border:1px solid var(--border); border-radius:10px; overflow:hidden; }
  .vlabel { padding:6px 10px; font-size:12px; font-weight:600; background:#1c2128; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; }
  .vlabel.new { color:#7ee787; }
  video { width:100%; max-height:360px; background:#000; display:block; }
  .actions { margin-top:12px; display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
  .btn { border:1px solid var(--border); background:#21262d; color:var(--text); padding:7px 14px; border-radius:8px; font-size:13px; font-weight:600; cursor:pointer; }
  .btn.pass.on { background:var(--green); border-color:var(--green); color:#fff; }
  .btn.rej.on { background:var(--red); border-color:var(--red); color:#fff; }
  .note { flex:1; min-width:220px; background:#0d1117; border:1px solid var(--border); color:var(--text); border-radius:8px; padding:7px 10px; font-size:13px; }
</style>
</head>
<body>
<div class="topbar">
  <div>
    <div class="title">🎬 新流程阶梯降本 4 条对照验收台（参考原片 vs 新版成片）</div>
    <div class="sub">本批均值 0.81M 周额度（比旧 B 组 1.37M 降 41%）｜默认 540p 流畅播放，可随时切 1080p 原画</div>
  </div>
  <div style="display:flex;gap:8px;align-items:center;">
    <button class="pill active" id="q540" onclick="setQ('540p')">540p 流畅（云端推荐）</button>
    <button class="pill" id="q1080" onclick="setQ('1080p')">1080p 原画</button>
  </div>
</div>
<div class="wrap" id="list">加载中...</div>
<script>
const TOKEN = new URLSearchParams(location.search).get('token') || '';
let ITEMS = [];
let VERDICTS = {};
let QUALITY = '540p';

function setQ(q) {
  QUALITY = q;
  document.getElementById('q540').classList.toggle('active', q === '540p');
  document.getElementById('q1080').classList.toggle('active', q === '1080p');
  render();
}

async function load() {
  const r = await fetch(`/api/data?token=${encodeURIComponent(TOKEN)}`);
  const d = await r.json();
  ITEMS = d.items || [];
  VERDICTS = d.verdicts || {};
  render();
}

async function save(id, status, note) {
  VERDICTS[id] = { status, note, updated_at: new Date().toISOString() };
  render();
  await fetch(`/api/verdict?token=${encodeURIComponent(TOKEN)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id, status, note })
  });
}

function render() {
  const box = document.getElementById('list');
  box.innerHTML = ITEMS.map(it => {
    const v = VERDICTS[it.id] || {};
    const st = v.status || '';
    const note = v.note || '';
    const refUrl = `/video?id=${encodeURIComponent(it.id)}&kind=ref&q=${QUALITY}&token=${encodeURIComponent(TOKEN)}`;
    const newUrl = `/video?id=${encodeURIComponent(it.id)}&kind=new&q=${QUALITY}&token=${encodeURIComponent(TOKEN)}`;
    return `
      <div class="card ${st}">
        <div class="chead">
          <div>
            <div class="ctitle">${it.title}</div>
            <div class="cost">💰 ${it.cost}</div>
            <div class="hint">🔍 ${it.note_hint}</div>
          </div>
        </div>
        <div class="cols">
          <div class="vcol">
            <div class="vlabel"><span>📌 参考原片</span><span>${QUALITY}</span></div>
            <video controls playsinline preload="metadata" src="${refUrl}"></video>
          </div>
          <div class="vcol">
            <div class="vlabel new"><span>✨ 新流程成片（${it.id}）</span><span>${QUALITY}</span></div>
            <video controls playsinline preload="metadata" src="${newUrl}"></video>
          </div>
        </div>
        <div class="actions">
          <button class="btn pass ${st==='pass'?'on':''}" onclick="save('${it.id}','pass', document.getElementById('n_${it.id}').value)">✅ 通过</button>
          <button class="btn rej ${st==='reject'?'on':''}" onclick="save('${it.id}','reject', document.getElementById('n_${it.id}').value)">❌ 不通过</button>
          <input class="note" id="n_${it.id}" value="${note.replace(/"/g,'&quot;')}" placeholder="写简短评价或返修意见（回车或点按钮保存）"
            onchange="save('${it.id}', '${st}', this.value)">
        </div>
      </div>
    `;
  }).join('');
}
load();
</script>
</body>
</html>
"""

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _auth(self, qs):
        return qs.get("token", [""])[0] == ACCESS_TOKEN

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if not self._auth(qs):
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b"Forbidden: invalid token")
            return
        if parsed.path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/data":
            items = json.loads(ITEMS_PATH.read_text(encoding="utf-8-sig"))
            verdicts = {}
            if RESULT_PATH.exists():
                verdicts = json.loads(RESULT_PATH.read_text(encoding="utf-8-sig")).get("verdicts", {})
            body = json.dumps({"items": items, "verdicts": verdicts}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/video":
            vid = qs.get("id", [""])[0]
            kind = qs.get("kind", ["new"])[0]
            q = qs.get("q", ["540p"])[0]
            items = json.loads(ITEMS_PATH.read_text(encoding="utf-8-sig"))
            target = next((x for x in items if x["id"] == vid), None)
            if not target:
                self.send_error(404)
                return
            key = f"{kind}_proxy" if q == "540p" else kind
            fpath = Path(target.get(key) or target.get(kind, ""))
            if not fpath.exists():
                fpath = Path(target.get(kind, ""))
            if not fpath.exists():
                self.send_error(404)
                return
            self._serve_file(fpath)
            return
        self.send_error(404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if not self._auth(qs):
            self.send_error(403)
            return
        if parsed.path == "/api/verdict":
            n = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(n).decode("utf-8"))
            res = {"updated_at": "", "verdicts": {}}
            if RESULT_PATH.exists():
                try:
                    res = json.loads(RESULT_PATH.read_text(encoding="utf-8-sig"))
                except Exception:
                    pass
            res.setdefault("verdicts", {})[payload["id"]] = {
                "status": payload.get("status", ""),
                "note": payload.get("note", ""),
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            }
            res["updated_at"] = datetime.now().isoformat(timespec="seconds")
            RESULT_PATH.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def _serve_file(self, fpath: Path):
        fsize = fpath.stat().st_size
        rng = self.headers.get("Range")
        start, end = 0, fsize - 1
        code = 200
        if rng and rng.startswith("bytes="):
            parts = rng[6:].split("-")
            if parts[0]:
                start = int(parts[0])
            if len(parts) > 1 and parts[1]:
                end = int(parts[1])
            end = min(end, fsize - 1)
            code = 206
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{fsize}")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        with open(fpath, "rb") as f:
            f.seek(start)
            rem = length
            while rem > 0:
                chunk = f.read(min(262144, rem))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionResetError, BrokenPipeError):
                    break
                rem -= len(chunk)

class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

def main():
    global BATCH_DIR, ITEMS_PATH, RESULT_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--dir", default=str(BATCH_DIR))
    args = ap.parse_args()
    BATCH_DIR = Path(args.dir)
    ITEMS_PATH = BATCH_DIR / "compare_items.json"
    RESULT_PATH = BATCH_DIR / "新流程验收结果.json"
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Ref-vs-New Compare Server ready on http://127.0.0.1:{args.port}/?token={ACCESS_TOKEN}", flush=True)
    srv.serve_forever()

if __name__ == "__main__":
    main()
