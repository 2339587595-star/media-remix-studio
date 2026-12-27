import http.server
import socketserver
import urllib.parse
import json
import os
import re
import mimetypes
import argparse
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(r"D:\Users\Lenovo\Documents\ChatGPT\自媒体")
HANDOFF_DIR = BASE_DIR / "AI协作交接"
PENDING_ROOT = HANDOFF_DIR / "待总管审"
OUTPUTS_ROOT = BASE_DIR / "outputs"
RESULT_PATH = HANDOFF_DIR / "手机云端验收结果.json"
PROXY_CACHE_DIR = BASE_DIR / "work" / "_工具" / "影视制作" / "_mobile_proxy_cache"

BATCHES = [
    {
        "key": "ultra2",
        "show": "好100倍续作5条(NeonMed)",
        "prefix": "ultra",
        "batch_dir": HANDOFF_DIR / "韩剧三部曲_好100倍续作5条_20261218",
        "manifest_file": "清单_好100倍续作5条.json",
        "state_file": "好100倍续作5条_NeonMed_Token记录.json",
    },
    {
        "key": "ultra",
        "show": "好100倍双引擎10条(NeonMed)",
        "prefix": "ultra",
        "batch_dir": HANDOFF_DIR / "韩剧三部曲_好100倍提示词研发_20261216",
        "manifest_file": "清单_好100倍提示词10条.json",
        "state_file": "好100倍10条_NeonMed_Token记录.json",
    },
    {
        "key": "hard",
        "show": "高难度硬核炫技5条(NeonMed)",
        "prefix": "hard",
        "batch_dir": HANDOFF_DIR / "韩剧三部曲_高难度硬核炫技5条_20261216",
        "manifest_file": "清单_高难度硬核炫技5条.json",
        "state_file": "高难度硬核炫技5条_NeonMed_Token记录.json",
    },
    {
        "key": "card",
        "show": "Codex王牌卡渐进式复用5条(NeonMed)",
        "prefix": "card",
        "batch_dir": HANDOFF_DIR / "韩剧三部曲_Codex王牌卡渐进式复用5条_20261215",
        "manifest_file": "清单_Codex王牌卡渐进式复用5条.json",
        "state_file": "Codex王牌卡渐进式复用5条_NeonMed_Token记录.json",
    },
    {
        "key": "leap",
        "show": "100倍跃迁破局测试5条(NeonMed)",
        "prefix": "leap",
        "batch_dir": HANDOFF_DIR / "韩剧三部曲_100倍跃迁破局测试5条_20261215",
        "manifest_file": "清单_100倍跃迁测试5条.json",
        "state_file": "韩剧三部曲_100倍跃迁测试5条_NeonMed_Token记录.json",
    },
    {
        "key": "adv",
        "show": "韩剧高阶视听10条(NeonHigh)",
        "prefix": "adv",
        "batch_dir": HANDOFF_DIR / "韩剧三部曲_高阶视听原创10条_20261215",
        "manifest_file": "清单_韩剧三部曲高阶原创10条.json",
        "state_file": "韩剧三部曲_高阶视听原创10条_NeonHigh_Token记录.json",
    },
    {
        "key": "orig",
        "show": "韩剧三部曲纯原创",
        "prefix": "orig",
        "batch_dir": HANDOFF_DIR / "韩剧三部曲_纯原创10条_20261215",
        "manifest_file": "清单_韩剧三部曲纯原创10条.json",
        "state_file": "纯原创10条_Token记录.json",
    },
    {
        "key": "xg",
        "show": "闪烁的西瓜",
        "prefix": "xg",
        "batch_dir": HANDOFF_DIR / "提示词_闪烁的西瓜_韩剧二创_20261206",
        "state_file": "第3批精选26条_Token记录.json",
    },
    {
        "key": "ylnw",
        "show": "眼泪女王",
        "prefix": "ylnw",
        "batch_dir": HANDOFF_DIR / "提示词_眼泪女王_韩剧二创_20261206",
        "state_file": "并行队列状态.json",
    },
    {
        "key": "szp",
        "show": "背着善宰跑",
        "prefix": "szp",
        "batch_dir": HANDOFF_DIR / "提示词_背着善宰跑_韩剧二创_20261206",
        "state_file": "并行队列状态.json",
    },
    {
        "key": "yjr",
        "show": "以家人之名",
        "prefix": "yjr",
        "batch_dir": HANDOFF_DIR / "提示词_以家人之名_成功案例击穿复用_20261204",
        "state_file": "yjr15_并行队列状态.json",
    },
]

ACCESS_TOKEN = "yjr2026"

def find_mp4_in_dir(d: Path):
    if not d or not d.exists():
        return None, None
    mp4s = sorted(d.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    final_mp4 = None
    ref_mp4 = None
    for p in mp4s:
        n = p.name
        if "参考" in n:
            if not ref_mp4:
                ref_mp4 = p
        elif "并排" in n or "对照" in n:
            continue
        else:
            if not final_mp4:
                final_mp4 = p
    if not final_mp4 and mp4s:
        final_mp4 = mp4s[0]
    return final_mp4, ref_mp4

def extract_path_from_rcpt(rcpt_p: Path):
    if not rcpt_p or not rcpt_p.exists():
        return None, None
    try:
        obj = json.loads(rcpt_p.read_text(encoding="utf-8-sig", errors="replace"))
    except Exception:
        return None, None
    final_p, ref_p = None, None
    def walk(v):
        nonlocal final_p, ref_p
        if isinstance(v, str):
            if v.lower().endswith(".mp4") and Path(v).exists():
                p = Path(v)
                if "参考" in p.name or "优秀博主二创" in v or "VideoMaterials" in v:
                    if not ref_p:
                        ref_p = p
                elif "并排" not in p.name and "对照" not in p.name:
                    if not final_p:
                        final_p = p
        elif isinstance(v, dict):
            for k, val in v.items():
                if k in ("final_video", "output_video", "video_path", "成片", "成片路径", "mp4") and isinstance(val, str) and Path(val).exists():
                    final_p = Path(val)
                elif k in ("ref_video", "ref_path", "参考原片", "参考路径") and isinstance(val, str) and Path(val).exists():
                    ref_p = Path(val)
                else:
                    walk(val)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(obj)
    return final_p, ref_p

def build_catalog():
    items = []
    # Pre-index 待总管审 dirs
    pend_map = {}
    if PENDING_ROOT.exists():
        for d in PENDING_ROOT.iterdir():
            if d.is_dir():
                m = re.search(r"(ylnw|szp|yjr|xg|orig|adv|leap|card|hard|ultra)-(\d+)", d.name, re.I)
                if m:
                    pend_map[(m.group(1).lower(), int(m.group(2)))] = d

    # Pre-index outputs dirs by owner_id
    out_map = {}
    if OUTPUTS_ROOT.exists():
        for d in OUTPUTS_ROOT.rglob("*"):
            if d.is_dir():
                m = re.search(r"(ylnw|szp|yjr|xg|orig|adv|leap|card|hard|ultra)-(\d+)", d.name, re.I)
                if m:
                    key = (m.group(1).lower(), int(m.group(2)))
                    # prefer latest modified
                    if key not in out_map or d.stat().st_mtime > out_map[key].stat().st_mtime:
                        out_map[key] = d

    for b in BATCHES:
        bdir = b["batch_dir"]
        prefix = b["prefix"]
        manifest_p = bdir / b.get("manifest_file", "清单.json")
        if not manifest_p.exists():
            continue
        mdata = json.loads(manifest_p.read_text(encoding="utf-8-sig"))
        mitems = mdata if isinstance(mdata, list) else mdata.get("items", [])
        mmap = {it.get("seq", i + 1): it for i, it in enumerate(mitems)}

        # State file for conversationId
        cid_map = {}
        stp = bdir / b["state_file"]
        if stp.exists():
            st = json.loads(stp.read_text(encoding="utf-8-sig"))
            for t in st.get("tasks", []):
                cid_map[t.get("seq")] = t.get("conversationId", "")

        rcpt_dir = bdir / "回执"
        delivered = {}
        decided = set()
        if rcpt_dir.exists():
            for p in rcpt_dir.glob("*.json"):
                m = re.search(rf"{prefix}-(\d+)", p.name, re.I)
                if not m:
                    continue
                seq = int(m.group(1))
                if "验收通过" in p.name or "不通过" in p.name:
                    decided.add(seq)
                elif "交付" in p.name:
                    delivered[seq] = p

        all_seqs = sorted(set(delivered.keys()) | {s for (pr, s) in pend_map.keys() if pr == prefix})
        for seq in all_seqs:
            if seq in decided:
                continue
            it = mmap.get(seq, {})
            owner = f"{prefix}-{seq:03d}"
            pdir = pend_map.get((prefix, seq))
            f_mp4, r_mp4 = find_mp4_in_dir(pdir) if pdir else (None, None)
            if not f_mp4 and seq in delivered:
                f2, r2 = extract_path_from_rcpt(delivered[seq])
                f_mp4 = f_mp4 or f2
                r_mp4 = r_mp4 or r2
            if not f_mp4 and (prefix, seq) in out_map:
                f3, r3 = find_mp4_in_dir(out_map[(prefix, seq)])
                f_mp4 = f_mp4 or f3
                r_mp4 = r_mp4 or r3
            if not r_mp4:
                rp = it.get("ref_path") or ""
                if rp and Path(rp).exists():
                    r_mp4 = Path(rp)
                else:
                    # Try parse 对标原参考：... from prompt
                    pr_txt = it.get("prompt", "")
                    m_ref = re.search(r"对标原参考[：:]\s*([^\r\n]+\.mp4)", pr_txt)
                    if m_ref and Path(m_ref.group(1).strip()).exists():
                        r_mp4 = Path(m_ref.group(1).strip())
            if not f_mp4 or not f_mp4.exists():
                continue

            if prefix == "ylnw":
                group = "ylnw"
                group_label = "眼泪女王"
            elif prefix == "szp":
                group = "szp"
                group_label = "背着善宰跑"
            elif seq >= 50:
                group = "yjr_late"
                group_label = "以家人之名·后半段"
            else:
                group = "yjr_early"
                group_label = "以家人之名·早期未记回执"

            proxy_p = PROXY_CACHE_DIR / f"{owner}_540p.mp4"
            poster_p = PROXY_CACHE_DIR / f"{owner}_poster.jpg"
            items.append({
                "id": owner,
                "show": b["show"],
                "prefix": prefix,
                "seq": seq,
                "group": group,
                "group_label": group_label,
                "tier": it.get("tier", ""),
                "title": it.get("title", f"第{seq:02d}条"),
                "duration_sec": it.get("duration_sec", ""),
                "conversationId": cid_map.get(seq, ""),
                "final_mp4": str(f_mp4),
                "final_mb": round(f_mp4.stat().st_size / 1048576, 1),
                "proxy_mp4": str(proxy_p) if proxy_p.exists() else "",
                "proxy_mb": round(proxy_p.stat().st_size / 1048576, 1) if proxy_p.exists() else 0,
                "has_poster": poster_p.exists(),
                "ref_mp4": str(r_mp4) if r_mp4 and r_mp4.exists() else "",
                "pending_dir": str(pdir) if pdir else "",
                "batch_dir": str(bdir),
            })
    return items

def load_decisions():
    if RESULT_PATH.exists():
        try:
            return json.loads(RESULT_PATH.read_text(encoding="utf-8-sig"))
        except Exception:
            pass
    return {"updated_at": "", "decisions": {}}

def save_decision(item_id: str, status: str, note: str, meta: dict):
    data = load_decisions()
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    data["decisions"][item_id] = {
        "status": status,   # pass | revise | reject | ""
        "note": note,
        "updated_at": data["updated_at"],
        "show": meta.get("show", ""),
        "seq": meta.get("seq", 0),
        "title": meta.get("title", ""),
        "conversationId": meta.get("conversationId", ""),
        "final_mp4": meta.get("final_mp4", ""),
        "pending_dir": meta.get("pending_dir", ""),
        "batch_dir": meta.get("batch_dir", ""),
    }
    tmp = RESULT_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, RESULT_PATH)
    return data["decisions"][item_id]

CATALOG = []
CATALOG_MAP = {}

HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>手机云端看片验收台</title>
<style>
  :root {
    --bg: #0f1115; --card: #181c24; --border: #282e3b;
    --text: #eef1f7; --muted: #9aa3b2;
    --pass: #16a34a; --revise: #d97706; --reject: #dc2626; --accent: #3b82f6;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); padding-bottom: 80px; }
  header { position: sticky; top: 0; z-index: 20; background: rgba(15,17,21,0.94); backdrop-filter: blur(10px); border-bottom: 1px solid var(--border); padding: 10px 12px; }
  .top-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .brand { font-size: 16px; font-weight: 700; }
  .stats { font-size: 12px; color: var(--muted); }
  .stats b { color: #fff; }
  .tabs { display: flex; gap: 6px; overflow-x: auto; padding: 8px 0 2px; scrollbar-width: none; }
  .tabs::-webkit-scrollbar { display: none; }
  .tab { flex: 0 0 auto; padding: 6px 11px; border-radius: 999px; font-size: 12px; border: 1px solid var(--border); background: #141820; color: var(--muted); cursor: pointer; }
  .tab.active { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
  .pager { display: flex; justify-content: space-between; align-items: center; padding: 10px 12px; gap: 8px; }
  .pager button { padding: 8px 14px; border-radius: 8px; border: 1px solid var(--border); background: var(--card); color: #fff; font-size: 13px; font-weight: 600; }
  .pager button:disabled { opacity: 0.35; }
  .pager .page-info { font-size: 13px; color: var(--muted); }
  .list { display: flex; flex-direction: column; gap: 14px; padding: 0 10px; max-width: 720px; margin: 0 auto; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 14px; overflow: hidden; }
  .card.st-pass { border-color: var(--pass); }
  .card.st-revise { border-color: var(--revise); }
  .card.st-reject { border-color: var(--reject); }
  .card-hd { padding: 10px 12px; display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; border-bottom: 1px solid var(--border); }
  .card-title { font-size: 14px; font-weight: 700; line-height: 1.35; }
  .card-meta { font-size: 11px; color: var(--muted); margin-top: 3px; }
  .badge { flex: 0 0 auto; font-size: 11px; padding: 3px 8px; border-radius: 999px; font-weight: 600; background: #262c3a; color: var(--muted); }
  .badge.pass { background: rgba(22,163,74,0.22); color: #4ade80; }
  .badge.revise { background: rgba(217,119,6,0.22); color: #fbbf24; }
  .badge.reject { background: rgba(220,38,38,0.22); color: #f87171; }
  .video-wrap { position: relative; background: #000; display: flex; justify-content: center; align-items: center; }
  video { width: 100%; max-height: 62vh; background: #000; display: block; }
  .src-switch { display: flex; gap: 6px; padding: 8px 12px 0; }
  .src-btn { flex: 1; padding: 6px 8px; border-radius: 8px; border: 1px solid var(--border); background: #12151c; color: var(--muted); font-size: 12px; }
  .src-btn.active { background: #26324a; border-color: var(--accent); color: #fff; font-weight: 600; }
  .actions { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; padding: 10px 12px 8px; }
  .act { padding: 10px 6px; border-radius: 10px; border: 1.5px solid var(--border); background: #12151c; color: #dbe2ef; font-size: 13px; font-weight: 700; cursor: pointer; }
  .act.pass.active { background: var(--pass); border-color: var(--pass); color: #fff; }
  .act.revise.active { background: var(--revise); border-color: var(--revise); color: #fff; }
  .act.reject.active { background: var(--reject); border-color: var(--reject); color: #fff; }
  .note-box { padding: 0 12px 12px; }
  .chips { display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 6px; }
  .chip { font-size: 11px; padding: 4px 8px; border-radius: 999px; background: #222836; color: #c4ccdc; border: 0; }
  textarea { width: 100%; min-height: 54px; border-radius: 9px; border: 1px solid var(--border); background: #101319; color: #fff; padding: 8px 10px; font-size: 13px; resize: vertical; font-family: inherit; }
  .save-row { display: flex; justify-content: space-between; align-items: center; margin-top: 6px; font-size: 11px; color: var(--muted); }
  .save-btn { padding: 5px 12px; border-radius: 7px; border: 0; background: var(--accent); color: #fff; font-size: 12px; font-weight: 600; }
  .toast { position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%); background: rgba(22,163,74,0.95); color: #fff; padding: 8px 16px; border-radius: 999px; font-size: 13px; font-weight: 600; opacity: 0; pointer-events: none; transition: opacity .2s; z-index: 50; }
  .toast.show { opacity: 1; }
  .empty { text-align: center; padding: 50px 16px; color: var(--muted); }
</style>
</head>
<body>
<header>
  <div class="top-row">
    <div class="brand">🎬 手机云端看片验收台</div>
    <div class="stats" id="stats">加载中...</div>
  </div>
  <div class="tabs" id="tabs"></div>
</header>

<div class="pager" id="pagerTop"></div>
<div class="list" id="list"></div>
<div class="pager" id="pagerBottom"></div>
<div class="toast" id="toast">已同步到电脑 ✓</div>

<script>
const PAGE_SIZE = 3;
const PRESETS = ["节奏偏慢", "字幕遮挡/错字", "音乐不搭", "画面偏糊/选镜不对", "结尾太急", "直接返修"];
const params = new URLSearchParams(location.search);
let TOKEN = params.get("token") || localStorage.getItem("review_token") || "";
if (TOKEN) localStorage.setItem("review_token", TOKEN);

let ALL_ITEMS = [];
let DECISIONS = {};
let ACTIVE_TAB = "all";
let PAGE = 1;

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window._tTimer);
  window._tTimer = setTimeout(() => el.classList.remove("show"), 1600);
}

async function loadData() {
  const r = await fetch(`/api/items?token=${encodeURIComponent(TOKEN)}`);
  if (r.status === 401) {
    const t = prompt("请输入访问口令：");
    if (t) { TOKEN = t.trim(); localStorage.setItem("review_token", TOKEN); return loadData(); }
    document.getElementById("list").innerHTML = '<div class="empty">口令无效，请刷新重试</div>';
    return;
  }
  const d = await r.json();
  ALL_ITEMS = d.items || [];
  DECISIONS = d.decisions || {};
  renderAll();
}

function getFiltered() {
  return ALL_ITEMS.filter(it => {
    const dec = DECISIONS[it.id]?.status || "";
    if (ACTIVE_TAB === "unreviewed") return !dec;
    if (ACTIVE_TAB === "ylnw") return it.group === "ylnw";
    if (ACTIVE_TAB === "szp") return it.group === "szp";
    if (ACTIVE_TAB === "yjr_late") return it.group === "yjr_late";
    if (ACTIVE_TAB === "yjr_early") return it.group === "yjr_early";
    if (ACTIVE_TAB === "done") return !!dec;
    return true;
  });
}

function renderTabs() {
  const cnt = {
    all: ALL_ITEMS.length,
    unreviewed: ALL_ITEMS.filter(i => !(DECISIONS[i.id]?.status)).length,
    ylnw: ALL_ITEMS.filter(i => i.group === "ylnw").length,
    szp: ALL_ITEMS.filter(i => i.group === "szp").length,
    done: ALL_ITEMS.filter(i => !!(DECISIONS[i.id]?.status)).length,
  };
  const defs = [
    ["all", `全部 (${cnt.all})`],
    ["unreviewed", `待审 (${cnt.unreviewed})`],
    ["ylnw", `眼泪女王 (${cnt.ylnw})`],
    ...(cnt.szp ? [["szp", `背着善宰跑 (${cnt.szp})`]] : []),
    ["done", `已评 (${cnt.done})`],
  ];
  document.getElementById("tabs").innerHTML = defs.map(([k, label]) =>
    `<button class="tab ${ACTIVE_TAB===k?'active':''}" onclick="setTab('${k}')">${label}</button>`
  ).join("");

  let p=0, rev=0, rej=0;
  for (const it of ALL_ITEMS) {
    const s = DECISIONS[it.id]?.status;
    if (s==="pass") p++; else if (s==="revise") rev++; else if (s==="reject") rej++;
  }
  document.getElementById("stats").innerHTML = `已评 <b>${p+rev+rej}</b>/${ALL_ITEMS.length} · ✅${p} 🛠️${rev} ❌${rej}`;
}

function setTab(k) { ACTIVE_TAB = k; PAGE = 1; renderAll(); window.scrollTo(0, 0); }

function renderPager(total) {
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (PAGE > pages) PAGE = pages;
  const html = `
    <button ${PAGE<=1?'disabled':''} onclick="goPage(${PAGE-1})">← 上一页</button>
    <div class="page-info">第 <b>${PAGE}</b> / ${pages} 页（每页 ${PAGE_SIZE} 条，共 ${total} 条）</div>
    <button ${PAGE>=pages?'disabled':''} onclick="goPage(${PAGE+1})">下一页 →</button>
  `;
  document.getElementById("pagerTop").innerHTML = html;
  document.getElementById("pagerBottom").innerHTML = html;
}

function goPage(p) { PAGE = p; renderAll(); window.scrollTo(0, 0); }

function renderAll() {
  renderTabs();
  const list = getFiltered();
  renderPager(list.length);
  const start = (PAGE - 1) * PAGE_SIZE;
  const slice = list.slice(start, start + PAGE_SIZE);
  const box = document.getElementById("list");
  if (!slice.length) {
    box.innerHTML = '<div class="empty">这一栏暂时没有视频啦 🎉</div>';
    return;
  }
  box.innerHTML = slice.map(it => {
    const dec = DECISIONS[it.id] || {status: "", note: ""};
    const st = dec.status || "";
    const badgeMap = {pass: "✅ 通过", revise: "🛠️ 需修改", reject: "❌ 不通过", "": "未审"};
    const proxyUrl = `/video?id=${encodeURIComponent(it.id)}&kind=proxy&token=${encodeURIComponent(TOKEN)}`;
    const finalUrl = `/video?id=${encodeURIComponent(it.id)}&kind=final&token=${encodeURIComponent(TOKEN)}`;
    const refUrl = `/video?id=${encodeURIComponent(it.id)}&kind=ref&token=${encodeURIComponent(TOKEN)}`;
    const posterAttr = it.has_poster ? `poster="/poster?id=${encodeURIComponent(it.id)}&token=${encodeURIComponent(TOKEN)}"` : "";
    const defaultUrl = it.proxy_mp4 ? proxyUrl : finalUrl;
    const sizeLabel = it.proxy_mp4 ? `流畅 ${it.proxy_mb}MB / 原画 ${it.final_mb}MB` : `${it.final_mb} MB`;
    return `
      <div class="card ${st ? 'st-'+st : ''}" id="card-${it.id}">
        <div class="card-hd">
          <div>
            <div class="card-title">${it.show} #${String(it.seq).padStart(2,'0')} · ${it.title}</div>
            <div class="card-meta">${it.id} ${it.tier ? '· '+it.tier : ''} · ${sizeLabel}</div>
          </div>
          <span class="badge ${st}" id="badge-${it.id}">${badgeMap[st]}</span>
        </div>
        <div class="src-switch">
          ${it.proxy_mp4 ? `<button class="src-btn active" id="sw-proxy-${it.id}" onclick="switchSrc('${it.id}','proxy','${proxyUrl}')">⚡ 流畅秒播</button>` : ''}
          <button class="src-btn ${it.proxy_mp4?'':'active'}" id="sw-final-${it.id}" onclick="switchSrc('${it.id}','final','${finalUrl}')">🎬 1080p原画</button>
          ${it.ref_mp4 ? `<button class="src-btn" id="sw-ref-${it.id}" onclick="switchSrc('${it.id}','ref','${refUrl}')">🎞️ 原参考片</button>` : ''}
        </div>
        <div class="video-wrap">
          <video id="vid-${it.id}" controls playsinline preload="none" ${posterAttr} src="${defaultUrl}" onplay="pauseOthers('${it.id}')"></video>
        </div>
        <div class="actions">
          <button class="act pass ${st==='pass'?'active':''}" onclick="setDecision('${it.id}','pass')">✅ 通过</button>
          <button class="act revise ${st==='revise'?'active':''}" onclick="setDecision('${it.id}','revise')">🛠️ 需修改</button>
          <button class="act reject ${st==='reject'?'active':''}" onclick="setDecision('${it.id}','reject')">❌ 不通过</button>
        </div>
        <div class="note-box">
          <div class="chips">
            ${PRESETS.map(p => `<button class="chip" onclick="appendChip('${it.id}','${p}')">+ ${p}</button>`).join('')}
          </div>
          <textarea id="note-${it.id}" placeholder="写修改建议或备注（点按钮或点保存即实时传回电脑）..." onblur="saveNote('${it.id}')">${(dec.note||'').replace(/</g,'&lt;')}</textarea>
          <div class="save-row">
            <span id="sync-${it.id}">${dec.updated_at ? '已保存 ' + dec.updated_at.slice(11,16) : '尚未保存'}</span>
            <button class="save-btn" onclick="saveNote('${it.id}', true)">保存建议</button>
          </div>
        </div>
      </div>
    `;
  }).join("");
}

function pauseOthers(activeId) {
  document.querySelectorAll("video").forEach(v => {
    if (v.id !== "vid-" + activeId && !v.paused) v.pause();
  });
}

function switchSrc(id, kind, url) {
  const v = document.getElementById("vid-" + id);
  v.pause();
  v.src = url;
  v.load();
  ["proxy", "final", "ref"].forEach(k => {
    const btn = document.getElementById("sw-" + k + "-" + id);
    if (btn) btn.classList.toggle("active", k === kind);
  });
}

function appendChip(id, txt) {
  const ta = document.getElementById("note-" + id);
  ta.value = ta.value ? (ta.value.trim() + "；" + txt) : txt;
  saveNote(id, true);
}

async function persist(id, status, note, showPop) {
  const r = await fetch(`/api/decision?token=${encodeURIComponent(TOKEN)}`, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({id, status, note}),
  });
  if (!r.ok) { showToast("保存失败，请检查网络"); return; }
  const res = await r.json();
  DECISIONS[id] = res.decision;
  // Update card visual immediately without resetting video playback
  const card = document.getElementById("card-" + id);
  if (card) {
    card.className = "card " + (status ? "st-" + status : "");
    const badgeMap = {pass: "✅ 通过", revise: "🛠️ 需修改", reject: "❌ 不通过", "": "未审"};
    const b = document.getElementById("badge-" + id);
    if (b) { b.className = "badge " + status; b.textContent = badgeMap[status]; }
    card.querySelectorAll(".act").forEach(btn => {
      btn.classList.toggle("active", status && btn.classList.contains(status));
    });
    const sy = document.getElementById("sync-" + id);
    if (sy) sy.textContent = "已实时同步 " + res.decision.updated_at.slice(11, 16);
  }
  renderTabs();
  if (showPop) showToast("已同步到电脑 ✓");
}

function setDecision(id, status) {
  const note = document.getElementById("note-" + id)?.value || "";
  persist(id, status, note, true);
}

function saveNote(id, showPop=false) {
  const note = document.getElementById("note-" + id)?.value || "";
  const curStatus = DECISIONS[id]?.status || (note.trim() ? "revise" : "");
  if (!curStatus && !note.trim()) return;
  persist(id, curStatus, note, showPop);
}

loadData();
</script>
</body>
</html>
"""

class RangeHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _check_token(self, qs):
        tok = (qs.get("token") or [""])[0]
        if ACCESS_TOKEN and tok != ACCESS_TOKEN:
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b"Unauthorized")
            return False
        return True

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if parsed.path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/items":
            if not self._check_token(qs):
                return
            global CATALOG, CATALOG_MAP
            if not CATALOG or (qs.get("refresh") or [""])[0] == "1":
                CATALOG = build_catalog()
                CATALOG_MAP = {it["id"]: it for it in CATALOG}
            decs = load_decisions().get("decisions", {})
            payload = json.dumps({"items": CATALOG, "decisions": decs}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)
            return

        if parsed.path == "/poster":
            if not self._check_token(qs):
                return
            vid_id = (qs.get("id") or [""])[0]
            pp = PROXY_CACHE_DIR / f"{vid_id}_poster.jpg"
            if not pp.exists():
                self.send_error(404)
                return
            data = pp.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path == "/video":
            if not self._check_token(qs):
                return
            vid_id = (qs.get("id") or [""])[0]
            kind = (qs.get("kind") or ["proxy"])[0]
            it = CATALOG_MAP.get(vid_id)
            if not it:
                self.send_error(404)
                return
            if kind == "ref":
                fpath = Path(it["ref_mp4"])
            elif kind == "proxy" and it.get("proxy_mp4") and Path(it["proxy_mp4"]).exists():
                fpath = Path(it["proxy_mp4"])
            else:
                fpath = Path(it["final_mp4"])
            if not fpath.exists():
                self.send_error(404)
                return
            self._serve_file_range(fpath)
            return

        self.send_error(404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if parsed.path == "/api/decision":
            if not self._check_token(qs):
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            item_id = body.get("id", "")
            status = body.get("status", "")
            note = body.get("note", "")
            meta = CATALOG_MAP.get(item_id, {})
            dec = save_decision(item_id, status, note, meta)
            payload = json.dumps({"ok": True, "decision": dec}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self.send_error(404)

    def _serve_file_range(self, fpath: Path):
        fsize = fpath.stat().st_size
        ctype = mimetypes.guess_type(str(fpath))[0] or "video/mp4"
        rng = self.headers.get("Range")
        start, end = 0, fsize - 1
        status = 200
        if rng and rng.startswith("bytes="):
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), fsize - 1)
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "public, max-age=3600")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{fsize}")
        self.end_headers()
        try:
            with fpath.open("rb") as f:
                f.seek(start)
                rem = length
                while rem > 0:
                    chunk = f.read(min(262144, rem))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    rem -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18923)
    ap.add_argument("--token", type=str, default="yjr2026")
    args = ap.parse_args()
    ACCESS_TOKEN = args.token
    CATALOG = build_catalog()
    CATALOG_MAP = {it["id"]: it for it in CATALOG}
    print(f"MOBILE_REVIEW_READY port={args.port} items={len(CATALOG)} result_file={RESULT_PATH}", flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), RangeHandler)
    srv.serve_forever()
