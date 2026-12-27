import argparse
import http.server
import json
import mimetypes
import os
import socketserver
import urllib.parse
from datetime import datetime
from pathlib import Path

BATCH_DIR = Path(r"D:\Users\Lenovo\Documents\ChatGPT\自媒体\AI协作交接\韩剧三部曲_AB三明治对照实验10条_20261219")
MANIFEST_P = BATCH_DIR / "清单_AB三明治对照10条.json"
RCPT_DIR = BATCH_DIR / "回执"
RESULT_P = BATCH_DIR / "AB对照验收结果.json"
ACCESS_TOKEN = "yjr2026"

STATS = {
    "ab1-a": "Neon 1.19M",
    "ab1-b": "Neon 0.95M + Helium 3.55M",
    "ab2-a": "Neon 2.24M",
    "ab2-b": "Neon 0.69M + Helium 3.17M",
    "ab3-a": "Neon 1.50M",
    "ab3-b": "Neon 0.42M + Helium 3.14M",
    "ab4-a": "Neon 1.06M",
    "ab4-b": "Neon 0.35M + Helium 3.26M",
    "ab5-a": "Neon 1.35M",
    "ab5-b": "Neon 0.54M + Helium 2.47M",
}


def find_mp4(oid):
    rp = RCPT_DIR / f"{oid}_交付.json"
    if not rp.exists():
        return ""
    d = json.loads(rp.read_text(encoding="utf-8-sig"))
    for k in ("final_mp4", "output_mp4", "mp4_path"):
        v = d.get(k, "")
        if isinstance(v, str) and v.lower().endswith(".mp4") and os.path.exists(v):
            return v
    found = []
    def walk(v):
        if isinstance(v, str) and v.lower().endswith(".mp4") and os.path.exists(v) and "优秀博主二创" not in v and "并排" not in v:
            found.append(v)
        elif isinstance(v, dict):
            for x in v.values(): walk(x)
        elif isinstance(v, list):
            for x in v: walk(x)
    walk(d)
    return found[0] if found else ""


def build_pairs():
    man = json.loads(MANIFEST_P.read_text(encoding="utf-8-sig"))
    by_pair = {}
    for it in man.get("items", []):
        p = it["pair"]
        arm = it["arm"]
        oid = it["owner"]
        rec = by_pair.setdefault(p, {
            "pair": p,
            "show": it["show"],
            "title": it["title"].split("（")[0],
            "duration_sec": it["duration_sec"],
            "ref_mp4": it["ref_path"],
            "a": {},
            "b": {},
        })
        mp4 = find_mp4(oid)
        rec[arm] = {
            "owner": oid,
            "mp4": mp4,
            "mb": round(os.path.getsize(mp4) / 1048576, 1) if (mp4 and os.path.exists(mp4)) else 0,
            "stat": STATS.get(oid, ""),
        }
    return [by_pair[k] for k in sorted(by_pair.keys())]


PAIRS = build_pairs()
FILE_MAP = {}
for p in PAIRS:
    FILE_MAP[f"{p['pair']}-ref"] = p["ref_mp4"]
    FILE_MAP[f"{p['pair']}-a"] = p["a"]["mp4"]
    FILE_MAP[f"{p['pair']}-b"] = p["b"]["mp4"]


def load_res():
    if RESULT_P.exists():
        try:
            return json.loads(RESULT_P.read_text(encoding="utf-8-sig"))
        except Exception:
            pass
    return {"updated_at": "", "verdicts": {}}


def save_res(r):
    r["updated_at"] = datetime.now().isoformat(timespec="seconds")
    RESULT_P.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")


HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>A/B 三明治实验对照台（纯 Neon vs Neon+Helium）</title>
<style>
  :root { --bg:#0d1117; --card:#161b22; --border:#30363d; --text:#e6edf3; --muted:#8b949e; --green:#2ea043; --blue:#1f6feb; --purple:#8957e5; --red:#da3633; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; }
  .top { position:sticky; top:0; z-index:20; background:rgba(13,17,23,.95); backdrop-filter:blur(8px); border-bottom:1px solid var(--border); padding:12px 20px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; }
  .wrap { max-width:1700px; margin:0 auto; padding:16px; display:flex; flex-direction:column; gap:20px; }
  .pair { background:var(--card); border:1px solid var(--border); border-radius:14px; padding:14px; }
  .phead { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px; }
  .ptitle { font-size:16px; font-weight:700; }
  .cols { display:grid; grid-template-columns:repeat(3,1fr); gap:12px; }
  @media (max-width:1000px) { .cols { grid-template-columns:1fr; } }
  .col { background:#0d1117; border:1px solid var(--border); border-radius:10px; overflow:hidden; display:flex; flex-direction:column; }
  .colhead { padding:8px 10px; font-size:13px; font-weight:600; display:flex; justify-content:space-between; border-bottom:1px solid var(--border); }
  .col.a .colhead { color:#79c0ff; }
  .col.b .colhead { color:#d2a8ff; }
  .col.ref .colhead { color:#f0883e; }
  video { width:100%; aspect-ratio:16/9; background:#000; object-fit:contain; }
  .bar { margin-top:12px; display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
  .btn { border:1px solid var(--border); background:#21262d; color:var(--text); padding:7px 14px; border-radius:8px; font-size:13px; font-weight:600; cursor:pointer; }
  .btn.on-a { background:var(--blue); border-color:var(--blue); }
  .btn.on-b { background:var(--purple); border-color:var(--purple); }
  .btn.on-tie { background:var(--green); border-color:var(--green); }
  .btn.on-none { background:var(--red); border-color:var(--red); }
  .note { flex:1; min-width:220px; background:#0d1117; border:1px solid var(--border); color:var(--text); border-radius:8px; padding:7px 10px; font-size:13px; }
</style>
</head>
<body>
<div class="top">
  <div style="font-size:16px;font-weight:700">⚔️ A/B 三明治实验逐组对照台（A组: 纯Neon Medium vs B组: Neon+3×Helium High）</div>
  <div id="sum" style="font-size:13px;color:#8b949e">加载中...</div>
</div>
<div class="wrap" id="wrap"></div>
<script>
const TOKEN = new URLSearchParams(location.search).get('token') || '';
let DATA = [];
let VERDICTS = {};

async function init() {
  const r = await fetch(`/api/data?token=${encodeURIComponent(TOKEN)}`);
  const d = await r.json();
  DATA = d.pairs || [];
  VERDICTS = d.verdicts || {};
  render();
}

function updateSum() {
  let a=0, b=0, tie=0, none=0;
  Object.values(VERDICTS).forEach(v => {
    if (v.winner==='a') a++;
    else if (v.winner==='b') b++;
    else if (v.winner==='tie') tie++;
    else if (v.winner==='none') none++;
  });
  document.getElementById('sum').innerHTML =
    `已评 <b>${a+b+tie+none}/${DATA.length}</b> · 🏆 A组胜 <b style="color:#79c0ff">${a}</b> · 🏆 B组胜 <b style="color:#d2a8ff">${b}</b> · 🤝 差不多 <b style="color:#3fb950">${tie}</b> · ❌ 都不行 <b>${none}</b>`;
}

async function vote(pair, winner) {
  const note = document.getElementById('note-' + pair).value;
  VERDICTS[pair] = { winner, note };
  await fetch(`/api/vote?token=${encodeURIComponent(TOKEN)}`, {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({ pair, winner, note })
  });
  render();
}

async function saveNote(pair) {
  const cur = VERDICTS[pair] || { winner:'' };
  const note = document.getElementById('note-' + pair).value;
  VERDICTS[pair] = { winner: cur.winner || '', note };
  await fetch(`/api/vote?token=${encodeURIComponent(TOKEN)}`, {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({ pair, winner: cur.winner || '', note })
  });
}

function render() {
  updateSum();
  const wrap = document.getElementById('wrap');
  wrap.innerHTML = '';
  DATA.forEach(p => {
    const v = VERDICTS[p.pair] || {};
    const w = v.winner || '';
    const el = document.createElement('div');
    el.className = 'pair';
    const q = `token=${encodeURIComponent(TOKEN)}`;
    el.innerHTML = `
      <div class="phead">
        <div class="ptitle">${p.pair.toUpperCase()}｜《${p.show}》· ${p.title}（${p.duration_sec}s）</div>
        <div style="font-size:12px;color:#8b949e">三列并排原画直连 · 点任意播放器独立播放对比</div>
      </div>
      <div class="cols">
        <div class="col ref">
          <div class="colhead"><span>🎯 对标参考原片</span><span>原片</span></div>
          <video controls playsinline preload="metadata" src="/video?key=${p.pair}-ref&${q}"></video>
        </div>
        <div class="col a">
          <div class="colhead"><span>🅰️ A组 · 纯 Neon Medium</span><span>${p.a.stat} · ${p.a.mb}MB</span></div>
          <video controls playsinline preload="metadata" src="/video?key=${p.pair}-a&${q}"></video>
        </div>
        <div class="col b">
          <div class="colhead"><span>🅱️ B组 · 三明治 (Neon+Helium)</span><span>${p.b.stat} · ${p.b.mb}MB</span></div>
          <video controls playsinline preload="metadata" src="/video?key=${p.pair}-b&${q}"></video>
        </div>
      </div>
      <div class="bar">
        <button class="btn ${w==='a'?'on-a':''}" onclick="vote('${p.pair}','a')">🏆 A组更好（纯Neon）</button>
        <button class="btn ${w==='b'?'on-b':''}" onclick="vote('${p.pair}','b')">🏆 B组更好（三明治）</button>
        <button class="btn ${w==='tie'?'on-tie':''}" onclick="vote('${p.pair}','tie')">🤝 差不多（都行）</button>
        <button class="btn ${w==='none'?'on-none':''}" onclick="vote('${p.pair}','none')">❌ 都不行（回收）</button>
        <input class="note" id="note-${p.pair}" placeholder="写一句体感对比（比如：A卡点更准 / B抠像更好 / 某条保留）" value="${(v.note||'').replace(/"/g,'&quot;')}" onchange="saveNote('${p.pair}')">
      </div>
    `;
    wrap.appendChild(el);
  });
}
init();
</script>
</body>
</html>
"""


class ABHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _auth(self, qs):
        if ACCESS_TOKEN and (qs.get("token") or [""])[0] != ACCESS_TOKEN:
            self.send_response(403); self.end_headers(); return False
        return True

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if not self._auth(qs): return
        if parsed.path in ("/", "/index.html"):
            b = HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers(); self.wfile.write(b)
        elif parsed.path == "/api/data":
            res = load_res()
            b = json.dumps({"pairs": PAIRS, "verdicts": res.get("verdicts", {})}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers(); self.wfile.write(b)
        elif parsed.path == "/video":
            key = (qs.get("key") or [""])[0]
            fp = Path(FILE_MAP.get(key, ""))
            if not fp.exists():
                self.send_response(404); self.end_headers(); return
            self._serve(fp)
        else:
            self.send_response(404); self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if not self._auth(qs): return
        if parsed.path == "/api/vote":
            n = int(self.headers.get("Content-Length", "0"))
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            res = load_res()
            res.setdefault("verdicts", {})[d["pair"]] = {
                "winner": d.get("winner", ""),
                "note": d.get("note", ""),
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            }
            save_res(res)
            b = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers(); self.wfile.write(b)
        else:
            self.send_response(404); self.end_headers()

    def _serve(self, fpath: Path):
        fsize = fpath.stat().st_size
        ctype = mimetypes.guess_type(str(fpath))[0] or "video/mp4"
        rng = self.headers.get("Range")
        start, end = 0, fsize - 1
        code = 200
        if rng and rng.startswith("bytes="):
            parts = rng.replace("bytes=", "").split("-")
            if parts[0]: start = int(parts[0])
            if len(parts) > 1 and parts[1]: end = min(int(parts[1]), fsize - 1)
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
                if not chunk: break
                try: self.wfile.write(chunk)
                except (ConnectionResetError, BrokenPipeError): break
                rem -= len(chunk)


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), ABHandler)
    print(f"AB Compare Server ready on http://127.0.0.1:{args.port}/?token={ACCESS_TOKEN} ({len(PAIRS)} pairs)", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
