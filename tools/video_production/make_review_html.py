"""极简三视频看片对照 HTML 一键生成工具（兼可选轻量 Range HTTP 服务）

默认一行用法（在交付包目录下秒级生成 打开_看片对照.html）：
  python D:/Users/Lenovo/Documents/ChatGPT/自媒体/work/_工具/影视制作/make_review_html.py "<交付包目录>"

可选参数：
  --title "自定义标题"
  --out "输出HTML路径或文件名（默认写入交付包内 打开_看片对照.html）"
  --final / --ref / --sbs  显式指定三支视频路径（不走目录自动识别时使用）
  --serve                  生成后顺便启动支持 HTTP 206 Range 拖拽的本地预览服务
  --port 18707             --serve 起始端口（默认 18707，占用时自动顺延）
"""
from __future__ import annotations

import argparse
import html
import http.server
import mimetypes
import os
import re
import socketserver
import sys
import urllib.parse
from pathlib import Path
from typing import Iterable, List, Optional

VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
DOC_NAMES = ["自查记录.md", "选镜编排板.md", "节奏对照表.md", "规格卡.md", "交付检查.md"]

EXTRA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".md": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".csv": "text/plain; charset=utf-8",
}


def _to_web_ref(target: Path, base_dir: Path) -> str:
    try:
        rel = os.path.relpath(target.resolve(), base_dir.resolve())
        return rel.replace("\\", "/")
    except ValueError:
        return target.resolve().as_uri()


def _pick_first(candidates: Iterable[Path], root: Path) -> Optional[Path]:
    items = sorted(
        candidates,
        key=lambda p: (0 if p.parent.resolve() == root.resolve() else 1, len(str(p)), p.name),
    )
    return items[0] if items else None


def _detect_videos(pkg_dir: Path) -> tuple[Optional[Path], Optional[Path], Optional[Path]]:
    vids = [p for p in pkg_dir.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
    final = _pick_first(
        (
            p
            for p in vids
            if re.search(r"成片|v\d|final", p.name, re.I)
            and not re.search(r"参考|对照|并排|reference|试听|ref", p.name, re.I)
        ),
        pkg_dir,
    )
    ref = _pick_first(
        (
            p
            for p in vids
            if re.search(r"参考|reference|ref", p.name, re.I)
            and not re.search(r"对照|并排", p.name)
        ),
        pkg_dir,
    )
    sbs = _pick_first(
        (p for p in vids if re.search(r"并排|对照", p.name)),
        pkg_dir,
    )
    return final, ref, sbs


def _collect_docs_and_images(pkg_dir: Path) -> tuple[List[Path], List[Path]]:
    docs: List[Path] = []
    for name in DOC_NAMES:
        p = pkg_dir / name
        if p.is_file() and p.stat().st_size > 0:
            docs.append(p)

    imgs: List[Path] = []
    seen = set()
    preferred = [pkg_dir / "节奏对照图.png"]
    ev_dir = pkg_dir / "证据"
    if ev_dir.is_dir():
        preferred.extend(sorted(p for p in ev_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS))
    for p in preferred + sorted(p for p in pkg_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS):
        rp = p.resolve()
        if rp not in seen and p.is_file() and p.stat().st_size > 0:
            seen.add(rp)
            imgs.append(p)
    return docs, imgs


def _extract_meta_tags(pkg_dir: Path) -> List[str]:
    tags: List[str] = []
    rt = pkg_dir / "节奏对照表.md"
    if rt.is_file():
        txt = rt.read_text(encoding="utf-8", errors="ignore")
        m_cuts = re.search(r"参考切点在成片[^|]*\|\s*—\s*\|\s*(\d+\s*/\s*\d+)", txt)
        m_mot = re.search(r"\|\s*平均运动强度\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|", txt)
        m_sync = re.search(r"音轨包络同步[^|]*\|\s*—\s*\|\s*([^\n|]+)", txt)
        if m_cuts:
            tags.append(f"切点对应 {m_cuts.group(1).replace(' ', '')}")
        if m_mot and float(m_mot.group(1)) > 0:
            pct = float(m_mot.group(2)) / float(m_mot.group(1)) * 100
            tags.append(f"运动强度 {m_mot.group(2)} ({pct:.1f}%)")
        if m_sync:
            tags.append(f"音频 {m_sync.group(1).strip()}")
    zc = pkg_dir / "自查记录.md"
    if zc.is_file():
        ztxt = zc.read_text(encoding="utf-8", errors="ignore")
        m_owner = re.search(r"(?:自查人\s*owner|owner)[：:]\s*`?([a-z0-9_-]+)`?", ztxt, re.I)
        if m_owner:
            tags.append(f"owner: {m_owner.group(1)}")
    return tags


def build_html(
    title: str,
    final_p: Optional[Path],
    ref_p: Optional[Path],
    sbs_p: Optional[Path],
    docs: List[Path],
    imgs: List[Path],
    tags: List[str],
    out_dir: Path,
) -> str:
    esc_title = html.escape(title)
    tag_html = "".join(f'<span class="tag">{html.escape(t)}</span>' for t in tags)

    sbs_ref = _to_web_ref(sbs_p, out_dir) if sbs_p else ""
    fin_ref = _to_web_ref(final_p, out_dir) if final_p else ""
    ref_ref = _to_web_ref(ref_p, out_dir) if ref_p else ""

    sbs_section = ""
    if sbs_ref:
        es = html.escape(sbs_ref)
        sbs_section = f"""
  <h2>一、1× 同时间轴并排对照（左：参考原片 ｜ 右：成片）</h2>
  <section class="card">
    <video id="vSbs" controls preload="metadata" src="{es}"></video>
    <div class="bar">
      <button class="rate-btn active" onclick="setSbsRate(1,this)">1× 原速</button>
      <button class="rate-btn" onclick="setSbsRate(0.5,this)">0.5× 慢放</button>
      <button class="rate-btn" onclick="setSbsRate(0.25,this)">0.25× 逐帧</button>
      <button onclick="stepSbs(-1)">-1帧</button>
      <button onclick="stepSbs(1)">+1帧</button>
      <button id="loopBtn" onclick="toggleLoop()">循环：关</button>
      <span class="note right"><a href="{es}" target="_blank">直接打开原视频文件</a></span>
    </div>
  </section>"""

    pair_cards = []
    if fin_ref:
        ef = html.escape(fin_ref)
        pair_cards.append(f"""
    <article class="card">
      <h3>成片（{html.escape(final_p.name)}）</h3>
      <video id="vFinal" controls preload="metadata" src="{ef}"></video>
      <p class="note"><a href="{ef}" target="_blank">直接打开原视频文件</a></p>
    </article>""")
    if ref_ref:
        er = html.escape(ref_ref)
        pair_cards.append(f"""
    <article class="card">
      <h3>参考原片（{html.escape(ref_p.name)}）</h3>
      <video id="vRef" controls preload="metadata" src="{er}"></video>
      <p class="note"><a href="{er}" target="_blank">直接打开原视频文件</a></p>
    </article>""")

    sync_bar = ""
    if fin_ref and ref_ref:
        sync_bar = """
  <div class="bar card compact">
    <button onclick="syncPlay(1)">1倍同步播放</button>
    <button onclick="syncPlay(0.5)">0.5倍同步播放</button>
    <button onclick="syncPlay(0.25)">0.25倍同步播放</button>
    <button onclick="syncPause()">同步暂停</button>
    <button onclick="syncReset()">同步回0秒</button>
    <button onclick="setAudioMode('final')">静音参考（只听成片）</button>
    <button onclick="setAudioMode('ref')">静音成片（只听参考）</button>
    <span id="syncStatus" class="note right">独立点播自动防串音</span>
  </div>"""

    pair_section = ""
    if pair_cards:
        pair_section = f"""
  <h2>二、成片与参考原片（直接点开 / 同步对照）</h2>{sync_bar}
  <div class="pair">{"".join(pair_cards)}
  </div>"""

    docs_html = ""
    if docs:
        dlinks = " · ".join(
            f'<a href="{html.escape(_to_web_ref(d, out_dir))}" target="_blank">{html.escape(d.name)}</a>'
            for d in docs
        )
        docs_html = f'<div class="doclinks"><span>交付文档：</span>{dlinks}</div>'

    imgs_html = ""
    if imgs:
        cards = []
        for im in imgs:
            ir = html.escape(_to_web_ref(im, out_dir))
            nm = html.escape(im.stem)
            cards.append(
                f'<article class="card"><img src="{ir}" alt="{nm}" onclick="openLightbox(this.src)"><div class="cap">{nm}</div></article>'
            )
        imgs_html = f'<div class="grid3">{"".join(cards)}</div>'

    extra_section = ""
    if docs_html or imgs_html:
        extra_section = f"""
  <h2>三、交付文档与自查图册（点击放大）</h2>
  {docs_html}
  {imgs_html}"""

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc_title}</title>
<style>
  :root{{color-scheme:dark;--bg:#15161a;--card:#202229;--card2:#1a1c22;--border:#353844;--text:#eef1f6;--muted:#b2bac7;--accent:#7cc4fa;--tag:#293947;--btn:#2a2e39;--btn-hover:#383e4d;--active:#2b5b84}}
  *{{box-sizing:border-box}}
  body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.6 system-ui,-apple-system,"Microsoft YaHei",sans-serif}}
  main{{max-width:1440px;margin:auto;padding:22px 20px 48px}}
  h1{{font-size:24px;margin:0 0 8px;font-weight:700}}
  h2{{font-size:19px;margin:26px 0 10px;border-left:4px solid var(--accent);padding-left:10px}}
  h3{{font-size:15px;margin:0 0 8px}}
  a{{color:var(--accent);text-decoration:none}}
  a:hover{{text-decoration:underline}}
  .tags{{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 12px}}
  .tag{{display:inline-block;background:var(--tag);color:#d7ecff;padding:2px 9px;border-radius:6px;font-size:13px;border:1px solid #3c5468}}
  .card{{padding:14px;background:var(--card);border:1px solid var(--border);border-radius:12px;min-width:0}}
  .card.compact{{padding:10px 14px;margin-bottom:12px}}
  .pair{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
  .grid3{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}
  video{{width:100%;background:#000;border-radius:8px;display:block;max-height:74vh}}
  img{{width:100%;background:#000;border-radius:8px;display:block;cursor:zoom-in;border:1px solid #2f333f}}
  .bar{{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:10px}}
  button{{background:var(--btn);color:var(--text);border:1px solid #44495a;border-radius:7px;padding:6px 12px;cursor:pointer;font-size:13px}}
  button:hover{{background:var(--btn-hover)}}
  button.active{{background:var(--active);border-color:var(--accent);color:#fff}}
  .note{{color:var(--muted);font-size:13px;margin:6px 0 0}}
  .right{{margin-left:auto}}
  .doclinks{{display:flex;flex-wrap:wrap;gap:10px;margin:8px 0 14px;padding:10px 14px;background:var(--card2);border:1px solid var(--border);border-radius:10px;font-size:14px}}
  .cap{{font-size:13px;color:var(--muted);margin-top:6px}}
  .lightbox{{position:fixed;inset:0;background:rgba(0,0,0,.9);display:none;align-items:center;justify-content:center;padding:24px;z-index:9999;cursor:zoom-out}}
  .lightbox.open{{display:flex}}
  .lightbox img{{max-width:96vw;max-height:94vh;width:auto;height:auto;border:1px solid #555}}
  @media(max-width:960px){{.pair,.grid3{{grid-template-columns:1fr}}}}
</style>
</head>
<body>
<main>
  <h1>{esc_title}</h1>
  <div class="tags">{tag_html}<span class="tag">听感：待用户听</span></div>
{sbs_section}
{pair_section}
{extra_section}
</main>
<div id="lightbox" class="lightbox" onclick="closeLightbox()"><img id="lightboxImg" src="" alt=""></div>
<script>
const vSbs=document.getElementById('vSbs'),vFinal=document.getElementById('vFinal'),vRef=document.getElementById('vRef');
const allVideos=[vSbs,vFinal,vRef].filter(Boolean);
let isSyncing=false,syncTimer=null;
function clearSync(){{if(syncTimer){{clearInterval(syncTimer);syncTimer=null}}}}
allVideos.forEach(v=>v.addEventListener('play',()=>{{if(isSyncing)return;clearSync();allVideos.forEach(o=>{{if(o!==v&&!o.paused)o.pause()}})}}));
function setSbsRate(r,b){{if(!vSbs)return;vSbs.playbackRate=r;document.querySelectorAll('.rate-btn').forEach(x=>x.classList.remove('active'));if(b)b.classList.add('active')}}
function stepSbs(d){{if(!vSbs)return;vSbs.pause();const m=Number.isFinite(vSbs.duration)?vSbs.duration:999;vSbs.currentTime=Math.max(0,Math.min(m,vSbs.currentTime+d/30))}}
function toggleLoop(){{if(!vSbs)return;vSbs.loop=!vSbs.loop;document.getElementById('loopBtn').textContent=vSbs.loop?'循环：开':'循环：关'}}
async function waitMeta(v){{if(v.readyState>=1)return;await new Promise(r=>v.addEventListener('loadedmetadata',r,{{once:true}}))}}
async function seekExact(v,t){{if(Math.abs(v.currentTime-t)<0.005&&v.readyState>=2)return;await new Promise(r=>{{v.addEventListener('seeked',r,{{once:true}});setTimeout(r,350);v.currentTime=t}})}}
async function syncPlay(rate){{
  if(!vFinal||!vRef)return;
  isSyncing=true;clearSync();if(vSbs)vSbs.pause();vFinal.pause();vRef.pause();
  await Promise.all([waitMeta(vFinal),waitMeta(vRef)]);
  let t=vFinal.currentTime||0;if(t>=Math.min(vFinal.duration||999,vRef.duration||999)-0.1)t=0;
  await Promise.all([seekExact(vFinal,t),seekExact(vRef,t)]);
  vFinal.playbackRate=rate;vRef.playbackRate=rate;
  if(vFinal.muted&&vRef.muted)vFinal.muted=false;
  if(!vFinal.muted&&!vRef.muted)vRef.muted=true;
  await Promise.all([vFinal.play().catch(()=>{{}}),vRef.play().catch(()=>{{}})]);
  const st=document.getElementById('syncStatus');if(st)st.textContent=`${{rate}}× 同步播放（${{vRef.muted?'仅听成片':'仅听参考'}}）`;
  syncTimer=setInterval(()=>{{if(vFinal.paused||vRef.paused)return;if(Math.abs(vFinal.currentTime-vRef.currentTime)>0.12)vRef.currentTime=vFinal.currentTime}},250);
  setTimeout(()=>{{isSyncing=false}},120);
}}
function syncPause(){{clearSync();if(vFinal)vFinal.pause();if(vRef)vRef.pause()}}
async function syncReset(){{syncPause();if(vFinal&&vRef)await Promise.all([seekExact(vFinal,0),seekExact(vRef,0)])}}
function setAudioMode(m){{if(!vFinal||!vRef)return;vRef.muted=(m==='final');vFinal.muted=(m==='ref');const st=document.getElementById('syncStatus');if(st)st.textContent=(m==='final'?'当前：只听成片':'当前：只听参考')}}
function openLightbox(s){{document.getElementById('lightboxImg').src=s;document.getElementById('lightbox').classList.add('open')}}
function closeLightbox(){{document.getElementById('lightbox').classList.remove('open')}}
document.addEventListener('keydown',e=>{{if(e.key==='Escape')closeLightbox()}});
</script>
</body>
</html>
"""


def serve_dir(root: Path, html_name: str, start_port: int = 18707):
    root_resolved = root.resolve()

    class RangeHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _target(self) -> Optional[Path]:
            raw = self.path.split("?", 1)[0].split("#", 1)[0]
            rel = urllib.parse.unquote(raw).lstrip("/") or html_name
            p = (root_resolved / rel).resolve()
            try:
                p.relative_to(root_resolved)
            except ValueError:
                return None
            return p if p.is_file() else None

        def do_HEAD(self):
            self._serve(False)

        def do_GET(self):
            self._serve(True)

        def _serve(self, send_body: bool):
            target = self._target()
            if target is None:
                self.send_response(404)
                self.send_header("Content-Length", "9")
                self.end_headers()
                if send_body:
                    self.wfile.write(b"Not Found")
                return
            size = target.stat().st_size
            ctype = EXTRA_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            rhdr = self.headers.get("Range")
            start, end, status = 0, max(0, size - 1), 200
            if rhdr and size > 0:
                m = re.match(r"bytes=(\d*)-(\d*)", rhdr.strip())
                if not m or (not m.group(1) and not m.group(2)):
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if not m.group(1):
                    start, end = max(0, size - int(m.group(2))), size - 1
                else:
                    start = int(m.group(1))
                    end = min(size - 1, int(m.group(2))) if m.group(2) else size - 1
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
            length = (end - start + 1) if size > 0 else 0
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if not send_body or length == 0:
                return
            try:
                with target.open("rb") as f:
                    f.seek(start)
                    rem = length
                    while rem > 0:
                        chunk = f.read(min(262144, rem))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        rem -= len(chunk)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    class ThreadingHTTP(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    srv = None
    bound = None
    for port in range(start_port, start_port + 20):
        try:
            srv = ThreadingHTTP(("127.0.0.1", port), RangeHandler)
            bound = port
            break
        except OSError:
            continue
    if srv is None:
        raise RuntimeError(f"Ports {start_port}-{start_port + 19} unavailable")
    print(f"READY http://127.0.0.1:{bound}/{urllib.parse.quote(html_name)}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="极简三视频看片对照 HTML 一键生成工具")
    ap.add_argument("package_dir", nargs="?", help="交付包目录（自动识别成片、参考、1×并排与证据图）")
    ap.add_argument("--final", help="显式指定成片视频路径")
    ap.add_argument("--ref", help="显式指定参考原片路径")
    ap.add_argument("--sbs", help="显式指定1×并排视频路径")
    ap.add_argument("--title", help="页面标题")
    ap.add_argument("--out", help="输出HTML路径或文件名（默认 <交付包>/打开_看片对照.html）")
    ap.add_argument("--serve", action="store_true", help="生成后启动本地 Range 预览服务")
    ap.add_argument("--port", type=int, default=18707, help="--serve 起始端口（默认 18707）")
    args = ap.parse_args()

    pkg_dir = Path(args.package_dir).resolve() if args.package_dir else None
    if pkg_dir and not pkg_dir.is_dir():
        print(f"FAIL 目录不存在: {pkg_dir}", file=sys.stderr)
        sys.exit(1)

    det_f, det_r, det_s = _detect_videos(pkg_dir) if pkg_dir else (None, None, None)
    final_p = Path(args.final).resolve() if args.final else det_f
    ref_p = Path(args.ref).resolve() if args.ref else det_r
    sbs_p = Path(args.sbs).resolve() if args.sbs else det_s

    if not any([final_p, ref_p, sbs_p]):
        print("FAIL 未找到成片/参考/并排视频，请检查目录或传入 --final/--ref/--sbs", file=sys.stderr)
        sys.exit(2)

    if args.out:
        out_p = Path(args.out)
        if not out_p.is_absolute():
            out_p = (pkg_dir or Path.cwd()) / out_p
    else:
        out_p = (pkg_dir or (final_p or sbs_p or ref_p).parent) / "打开_看片对照.html"
    out_p.parent.mkdir(parents=True, exist_ok=True)

    docs, imgs = _collect_docs_and_images(pkg_dir) if pkg_dir else ([], [])
    tags = _extract_meta_tags(pkg_dir) if pkg_dir else []
    title = args.title or (f"{pkg_dir.name}｜看片对照" if pkg_dir else "三视频看片对照")

    content = build_html(title, final_p, ref_p, sbs_p, docs, imgs, tags, out_p.parent)
    out_p.write_text(content, encoding="utf-8")
    print(f"OK {out_p} (final={bool(final_p)}, ref={bool(ref_p)}, sbs={bool(sbs_p)}, docs={len(docs)}, imgs={len(imgs)})")

    if args.serve:
        serve_dir(out_p.parent, out_p.name, start_port=args.port)


if __name__ == "__main__":
    main()
