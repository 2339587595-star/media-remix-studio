import argparse
import http.server
import json
import mimetypes
import os
import socketserver
import urllib.parse
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(r"E:\优秀博主二创\韩剧UGC新采_20261219")
MANIFEST_PATH = BASE_DIR / "清单.json"
RESULT_PATH = BASE_DIR / "云台选片结果.json"
ACCESS_TOKEN = "yjr2026"
PAGE_TITLE = "韩剧炫技 UGC 二采云台选片台"


def load_items():
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))
    items = data.get("items", data) if isinstance(data, dict) else data
    out = []
    for idx, it in enumerate(items, 1):
        mp4 = Path(it.get("local_mp4", ""))
        if not mp4.exists():
            continue
        out.append({
            "seq": idx,
            "id": str(it.get("id", idx)),
            "title": it.get("title", mp4.stem),
            "author": it.get("author", ""),
            "drama": it.get("drama", ""),
            "likes": str(it.get("likes", "")),
            "likes_num": it.get("likes_num", 0),
            "duration_sec": it.get("duration_sec", ""),
            "resolution": it.get("resolution", ""),
            "size_mb": round(mp4.stat().st_size / 1048576, 2),
            "category": it.get("category", ""),
            "url": it.get("url", ""),
            "local_mp4": str(mp4),
        })
    return out


def load_results():
    if RESULT_PATH.exists():
        try:
            return json.loads(RESULT_PATH.read_text(encoding="utf-8-sig"))
        except Exception:
            pass
    return {"updated_at": "", "selections": {}}


def save_results(res):
    res["updated_at"] = datetime.now().isoformat(timespec="seconds")
    RESULT_PATH.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>韩剧 UGC 参考云台选片台（30条）</title>
<style>
  :root { --bg:#0d1117; --card:#161b22; --border:#30363d; --text:#e6edf3; --muted:#8b949e; --green:#2ea043; --red:#da3633; --blue:#1f6feb; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; }
  .topbar { position:sticky; top:0; z-index:20; background:rgba(13,17,23,.95); backdrop-filter:blur(8px); border-bottom:1px solid var(--border); padding:12px 16px; display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; }
  .title { font-size:16px; font-weight:700; }
  .stats { font-size:13px; color:var(--muted); display:flex; gap:12px; align-items:center; }
  .stats b { color:var(--text); }
  .filters { display:flex; gap:8px; flex-wrap:wrap; }
  .pill { background:#21262d; color:var(--text); border:1px solid var(--border); border-radius:999px; padding:5px 12px; font-size:13px; cursor:pointer; }
  .pill.active { background:var(--blue); border-color:var(--blue); }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(360px,1fr)); gap:16px; padding:16px; max-width:1600px; margin:0 auto; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; overflow:hidden; display:flex; flex-direction:column; transition:border-color .15s; }
  .card.selected { border-color:var(--green); box-shadow:0 0 0 1px var(--green); }
  .card.rejected { opacity:.52; border-color:#444; }
  .head { padding:10px 12px 6px; display:flex; justify-content:space-between; align-items:flex-start; gap:8px; }
  .seq { font-size:12px; color:var(--muted); font-family:monospace; }
  .badges { display:flex; gap:6px; flex-wrap:wrap; margin-top:4px; }
  .badge { font-size:11px; padding:2px 7px; border-radius:6px; background:#21262d; color:#c9d1d9; }
  .badge.likes { background:#3b1f2b; color:#ff7b9c; font-weight:600; }
  .badge.drama { background:#1c2d42; color:#79c0ff; }
  .vtitle { font-size:14px; font-weight:600; line-height:1.4; margin:4px 12px 8px; }
  .vwrap { background:#000; width:100%; aspect-ratio:16/9; display:flex; align-items:center; justify-content:center; }
  video { width:100%; height:100%; max-height:320px; object-fit:contain; background:#000; }
  .controls { padding:10px 12px 12px; display:flex; flex-direction:column; gap:8px; }
  .btns { display:flex; gap:8px; }
  .btn { flex:1; border:1px solid var(--border); background:#21262d; color:var(--text); padding:8px 10px; border-radius:8px; font-size:13px; font-weight:600; cursor:pointer; }
  .btn.sel.on { background:var(--green); border-color:var(--green); color:#fff; }
  .btn.rej.on { background:var(--red); border-color:var(--red); color:#fff; }
  .note { width:100%; background:#0d1117; border:1px solid var(--border); color:var(--text); border-radius:6px; padding:6px 8px; font-size:12px; }
</style>
</head>
<body>
<div class="topbar">
  <div>
    <div class="title">🎬 韩剧 UGC 参考云台选片台（A/B 实验参考池）</div>
    <div class="stats" id="stats">加载中...</div>
  </div>
  <div class="filters" id="filters">
    <button class="pill active" onclick="setFilter('all',this)">全部</button>
    <button class="pill" onclick="setFilter('pending',this)">待选</button>
    <button class="pill" onclick="setFilter('select',this)">✅ 已选中</button>
    <button class="pill" onclick="setFilter('reject',this)">❌ 已淘汰</button>
  </div>
</div>
<div class="grid" id="grid"></div>
<script>
const TOKEN = new URLSearchParams(location.search).get('token') || '';
let ITEMS = [];
let SELECTIONS = {};
let FILTER = 'all';

async function init() {
  const r = await fetch(`/api/list?token=${encodeURIComponent(TOKEN)}`);
  const d = await r.json();
  ITEMS = d.items || [];
  SELECTIONS = d.selections || {};
  render();
}

function setFilter(f, btn) {
  FILTER = f;
  document.querySelectorAll('.pill').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  render();
}

function updateStats() {
  let sel = 0, rej = 0;
  ITEMS.forEach(it => {
    const s = (SELECTIONS[it.id] || {}).status;
    if (s === 'select') sel++;
    else if (s === 'reject') rej++;
  });
  document.getElementById('stats').innerHTML =
    `共 <b>${ITEMS.length}</b> 条 · ✅ 已选中 <b style="color:#3fb950">${sel}</b> 条 · ❌ 已淘汰 <b>${rej}</b> 条 · 待选 <b>${ITEMS.length - sel - rej}</b> 条`;
}

async function setStatus(id, status) {
  const cur = SELECTIONS[id] || {};
  const nextStatus = cur.status === status ? '' : status;
  const noteEl = document.getElementById('note-' + id);
  const note = noteEl ? noteEl.value : (cur.note || '');
  SELECTIONS[id] = { status: nextStatus, note };
  await fetch(`/api/select?token=${encodeURIComponent(TOKEN)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id, status: nextStatus, note })
  });
  updateStats();
  const card = document.getElementById('card-' + id);
  if (card) {
    card.classList.toggle('selected', nextStatus === 'select');
    card.classList.toggle('rejected', nextStatus === 'reject');
    card.querySelector('.btn.sel').classList.toggle('on', nextStatus === 'select');
    card.querySelector('.btn.rej').classList.toggle('on', nextStatus === 'reject');
  }
}

async function saveNote(id) {
  const cur = SELECTIONS[id] || { status: '' };
  const note = document.getElementById('note-' + id).value;
  SELECTIONS[id] = { status: cur.status || '', note };
  await fetch(`/api/select?token=${encodeURIComponent(TOKEN)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id, status: cur.status || '', note })
  });
}

function render() {
  updateStats();
  const grid = document.getElementById('grid');
  grid.innerHTML = '';
  ITEMS.forEach(it => {
    const rec = SELECTIONS[it.id] || {};
    const st = rec.status || '';
    if (FILTER === 'select' && st !== 'select') return;
    if (FILTER === 'reject' && st !== 'reject') return;
    if (FILTER === 'pending' && st !== '') return;
    const card = document.createElement('div');
    card.id = 'card-' + it.id;
    card.className = 'card' + (st === 'select' ? ' selected' : '') + (st === 'reject' ? ' rejected' : '');
    const vurl = `/video?id=${encodeURIComponent(it.id)}&token=${encodeURIComponent(TOKEN)}`;
    card.innerHTML = `
      <div class="head">
        <div class="seq">#${String(it.seq).padStart(2,'0')} · ${it.author || '未知作者'}</div>
        <div class="badges">
          ${it.likes ? `<span class="badge likes">♥ ${it.likes}</span>` : ''}
          ${it.drama ? `<span class="badge drama">${it.drama}</span>` : ''}
          ${it.category ? `<span class="badge">${it.category}</span>` : ''}
          <span class="badge">${it.duration_sec ? it.duration_sec + 's' : ''} · ${it.size_mb}MB</span>
        </div>
      </div>
      <div class="vtitle">${it.title}</div>
      <div class="vwrap">
        <video controls playsinline preload="metadata" src="${vurl}"></video>
      </div>
      <div class="controls">
        <div class="btns">
          <button class="btn sel ${st==='select'?'on':''}" onclick="setStatus('${it.id}','select')">✅ 选中做 A/B</button>
          <button class="btn rej ${st==='reject'?'on':''}" onclick="setStatus('${it.id}','reject')">❌ 淘汰</button>
        </div>
        <input class="note" id="note-${it.id}" placeholder="备注（如：想模仿它的转场/音乐/某部目标剧）" value="${(rec.note||'').replace(/"/g,'&quot;')}" onchange="saveNote('${it.id}')">
      </div>
    `;
    grid.appendChild(card);
  });
}

init();
</script>
</body>
</html>
"""


class PickerHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _auth(self, qs):
        tok = (qs.get("token") or [""])[0]
        if ACCESS_TOKEN and tok != ACCESS_TOKEN:
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b"Forbidden")
            return False
        return True

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if not self._auth(qs):
            return
        if parsed.path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/api/list":
            items = load_items()
            res = load_results()
            body = json.dumps({"items": items, "selections": res.get("selections", {})}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/video":
            vid = (qs.get("id") or [""])[0]
            items = {it["id"]: it for it in load_items()}
            it = items.get(vid)
            if not it or not Path(it["local_mp4"]).exists():
                self.send_response(404)
                self.end_headers()
                return
            self._serve_file(Path(it["local_mp4"]))
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if not self._auth(qs):
            return
        if parsed.path == "/api/select":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8"))
            vid = str(payload.get("id", ""))
            status = payload.get("status", "")
            note = payload.get("note", "")
            items = {it["id"]: it for it in load_items()}
            res = load_results()
            sel = res.setdefault("selections", {})
            if not status and not note:
                sel.pop(vid, None)
            else:
                it = items.get(vid, {})
                sel[vid] = {
                    "status": status,
                    "note": note,
                    "title": it.get("title", ""),
                    "author": it.get("author", ""),
                    "drama": it.get("drama", ""),
                    "likes": it.get("likes", ""),
                    "local_mp4": it.get("local_mp4", ""),
                    "updated_at": datetime.now().isoformat(timespec="seconds"),
                }
            save_results(res)
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def _serve_file(self, fpath: Path):
        fsize = fpath.stat().st_size
        ctype = mimetypes.guess_type(str(fpath))[0] or "video/mp4"
        rng = self.headers.get("Range")
        start, end = 0, fsize - 1
        code = 200
        if rng and rng.startswith("bytes="):
            parts = rng.replace("bytes=", "").split("-")
            if parts[0]:
                start = int(parts[0])
            if len(parts) > 1 and parts[1]:
                end = min(int(parts[1]), fsize - 1)
            code = 206
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", ctype)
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
    global BASE_DIR, MANIFEST_PATH, RESULT_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--dir", default=str(BASE_DIR))
    args = ap.parse_args()
    BASE_DIR = Path(args.dir)
    MANIFEST_PATH = BASE_DIR / "清单.json"
    RESULT_PATH = BASE_DIR / "云台选片结果.json"
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), PickerHandler)
    print(f"UGC Picker Server ready on http://127.0.0.1:{args.port}/?token={ACCESS_TOKEN} (dir={BASE_DIR})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
