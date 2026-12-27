import argparse
import json
import os
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ADDR = os.environ["ANTIGRAVITY_LS_ADDRESS"]
CSRF = os.environ["ANTIGRAVITY_CSRF_TOKEN"]
PROJECT_ID = os.environ.get("ANTIGRAVITY_PROJECT_ID", "")

MODEL_ID = "gemini-4-neon-medium"
MAX_PARALLEL = 5
POLL_SEC = 30
MAX_RETRY_PER_ITEM = 6
STALE_IDLE_SEC = 480  # 处于 IDLE 且无回执并静止超过 8 分钟，判定被静默中断自动归档重排

BATCH_DIR = Path(r"D:\Users\Lenovo\Documents\ChatGPT\自媒体\AI协作交接\提示词_闪烁的西瓜_韩剧二创_20261206")
LIST_P = BATCH_DIR / "清单.json"
RCPT_DIR = BATCH_DIR / "回执"
BRAIN_ROOT = Path(r"C:\Users\39516\.gemini\antigravity\brain")


def api_call(method: str, body: dict):
    req = urllib.request.Request(
        f"http://{ADDR}/product.v1.ConversationService/{method}",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": CSRF,
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_run_state(cid: str):
    try:
        c = api_call("GetConversation", {"conversationId": cid})
        st = c.get("state", {})
        return st.get("runState", ""), st.get("updateTime", "")
    except Exception as e:
        return f"ERR:{e}", ""


def parse_iso_age_sec(ts: str) -> float:
    if not ts:
        return 0.0
    try:
        # 去掉纳秒小数并按 UTC 解析
        clean = ts.split(".")[0].rstrip("Z")
        dt = datetime.fromisoformat(clean)
        return max(0.0, (datetime.utcnow() - dt).total_seconds())
    except Exception:
        return 0.0


def archive_conv(cid: str):
    if not cid:
        return
    try:
        api_call("UpdateConversation", {"conversationId": cid, "annotations": {"archived": True}})
    except Exception:
        pass


def inspect_transcript(cid: str) -> dict:
    tp = BRAIN_ROOT / cid / ".system_generated" / "logs" / "transcript.jsonl"
    if not tp.exists():
        return {
            "calls": 0, "input_tokens": 0, "cache_read_tokens": 0, "output_tokens": 0,
            "total_tokens": 0, "eq_1_01_6": 0, "dead_error": "", "first_at": "", "last_at": "",
        }
    calls = in_tok = cache_tok = out_tok = 0
    first_at = last_at = ""
    last_obj = None
    for ln in tp.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
        except Exception:
            continue
        last_obj = obj
        ts = obj.get("created_at", "")
        if ts and not first_at:
            first_at = ts
        if ts:
            last_at = ts
        if obj.get("type") == "PLANNER_RESPONSE":
            calls += 1
            in_tok += int(obj.get("input_tokens") or 0)
            cache_tok += int(obj.get("cache_read_tokens") or 0)
            out_tok += int(obj.get("output_tokens") or 0)

    dead_error = ""
    if last_obj:
        lt = last_obj.get("type", "")
        ls = last_obj.get("status", "")
        err = str(last_obj.get("error") or "")
        resp = str(last_obj.get("response") or last_obj.get("content") or "")
        if lt == "ERROR_MESSAGE" or ls in ("ERROR", "CANCELED", "CANCELLED") or "User cancelled" in resp:
            dead_error = err or f"{lt}/{ls} (cancelled)"

    total = in_tok + cache_tok + out_tok
    eq = round(in_tok * 1.0 + cache_tok * 0.1 + out_tok * 6.0)
    return {
        "calls": calls,
        "input_tokens": in_tok,
        "cache_read_tokens": cache_tok,
        "output_tokens": out_tok,
        "total_tokens": total,
        "eq_1_01_6": eq,
        "dead_error": dead_error,
        "first_at": first_at,
        "last_at": last_at,
    }


def save_state_and_report(state: dict, target_owners: list, state_p: Path, report_p: Path, batch_name: str):
    state_p.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    n = len(target_owners)
    lines = [
        f"# 《闪烁的西瓜》{batch_name}（Neon 中 · 严格 {MAX_PARALLEL} 并行）Token 复验记录",
        "",
        f"- 更新时间：{datetime.now().isoformat(timespec='seconds')}",
        f"- 模型：`{MODEL_ID}`｜并发上限：`{MAX_PARALLEL}`｜目标：`{target_owners[0]}` ～ `{target_owners[-1]}`（共 {n} 条）",
        "",
        f"## 1. 当前 {n} 条主表（最终有效轮次）",
        "",
        "| 编号 | 题目 | 状态 | 回执 | 重试 | 调用 | 新增输入 | 缓存读取 | 输出(含思考) | 裸总Token | 等效计费(1:0.1:6) | 窗口 ID |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    tot_in = tot_ca = tot_out = tot_eq = done_cnt = 0
    for owner in target_owners:
        rec = state["items"][owner]
        tk = rec.get("tokens") or {}
        st = rec.get("status", "pending")
        if st == "done":
            done_cnt += 1
        in_t = tk.get("input_tokens", 0)
        ca_t = tk.get("cache_read_tokens", 0)
        ou_t = tk.get("output_tokens", 0)
        tt_t = tk.get("total_tokens", 0)
        eq_t = tk.get("eq_1_01_6", 0)
        if st == "done":
            tot_in += in_t
            tot_ca += ca_t
            tot_out += ou_t
            tot_eq += eq_t
        rcpt_ok = "YES" if rec.get("receipt_exists") else "NO"
        cid = rec.get("conversation_id", "")
        retries = len(rec.get("failed_attempts") or [])
        lines.append(
            f"| {owner} | {rec['title']} | {st} | {rcpt_ok} | {retries} | {tk.get('calls', 0)} | "
            f"{in_t:,} | {ca_t:,} | {ou_t:,} | {tt_t:,} | {eq_t:,} | `{cid}` |"
        )
    lines.append("")
    lines.append(
        f"**已完成 {done_cnt}/{n} 合计（有效成片）**：新增输入 `{tot_in:,}`｜缓存读取 `{tot_ca:,}`｜输出 `{tot_out:,}`｜等效计费 `{tot_eq/1e6:.2f}M`"
    )
    if done_cnt > 0:
        lines.append(f"**单条均值（按已完成 {done_cnt} 条）**：输出 `{tot_out/done_cnt/1e3:.1f}K`｜等效计费 `{tot_eq/done_cnt/1e6:.2f}M`")

    failed_rows = []
    fail_eq_sum = 0
    for owner in target_owners:
        for fa in (state["items"][owner].get("failed_attempts") or []):
            tk = fa.get("tokens") or {}
            fail_eq_sum += tk.get("eq_1_01_6", 0)
            failed_rows.append(
                f"| {owner} | `{fa.get('conversation_id','')}` | {tk.get('calls',0)} | {tk.get('input_tokens',0):,} | "
                f"{tk.get('cache_read_tokens',0):,} | {tk.get('output_tokens',0):,} | {tk.get('eq_1_01_6',0):,} | {fa.get('reason','')[:60]} |"
            )
    if failed_rows:
        lines.extend([
            "",
            "## 2. 断网/API EOF 残缺窗口损耗明细（已归档重排，单独记账）",
            "",
            "| 编号 | 已归档窗口 ID | 调用 | 新增输入 | 缓存读取 | 输出 | 等效计费 | 原因 |",
            "|---|---|---:|---:|---:|---:|---:|---|",
            *failed_rows,
            "",
            f"**断网残缺窗口累计损耗**：等效计费 `{fail_eq_sum/1e6:.2f}M`",
        ])

    report_p.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    global LIST_P, RCPT_DIR, MODEL_ID, MAX_PARALLEL, STALE_IDLE_SEC
    ap = argparse.ArgumentParser()
    ap.add_argument("--owners", required=True, help="Comma-separated owners, e.g. xg-013,xg-014,...")
    ap.add_argument("--batch-name", required=True, help="Batch name for files and titles")
    ap.add_argument("--list-file", default="清单.json", help="Manifest JSON filename inside BATCH_DIR")
    ap.add_argument("--batch-dir", default=str(BATCH_DIR), help="Batch directory path")
    ap.add_argument("--model", default=MODEL_ID, help="Model ID, e.g. gemini-4-neon-medium or gemini-4-neon-high")
    ap.add_argument("--max-parallel", type=int, default=MAX_PARALLEL, help="Max concurrent production windows")
    ap.add_argument("--stale-idle-sec", type=int, default=STALE_IDLE_SEC, help="Seconds of IDLE before requeue (set higher for subagent workflows)")
    args = ap.parse_args()

    MODEL_ID = args.model
    MAX_PARALLEL = args.max_parallel
    STALE_IDLE_SEC = args.stale_idle_sec
    cur_batch_dir = Path(args.batch_dir)
    LIST_P = cur_batch_dir / args.list_file
    RCPT_DIR = cur_batch_dir / "回执"

    target_owners = [x.strip() for x in args.owners.split(",") if x.strip()]
    batch_name = args.batch_name
    state_p = cur_batch_dir / f"{batch_name}_Token记录.json"
    report_p = cur_batch_dir / f"{batch_name}_Token报告.md"

    RCPT_DIR.mkdir(parents=True, exist_ok=True)
    items_by_owner = {it["owner"]: it for it in json.loads(LIST_P.read_text(encoding="utf-8-sig"))["items"]}

    if state_p.exists():
        state = json.loads(state_p.read_text(encoding="utf-8-sig"))
    else:
        state = {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "batch_name": batch_name,
            "model": MODEL_ID,
            "max_parallel": MAX_PARALLEL,
            "items": {
                o: {
                    "owner": o,
                    "title": items_by_owner[o]["title"],
                    "duration_sec": items_by_owner[o].get("duration_sec", 0),
                    "ref_path": items_by_owner[o].get("ref_path") or items_by_owner[o].get("bgm_path", ""),
                    "status": "pending",
                    "conversation_id": "",
                    "receipt_exists": False,
                    "tokens": {},
                    "failed_attempts": [],
                }
                for o in target_owners
            },
        }

    def launch_one(owner: str):
        fresh_items = {it["owner"]: it for it in json.loads(LIST_P.read_text(encoding="utf-8-sig"))["items"]}
        it = fresh_items[owner]
        rec = state["items"][owner]
        attempt = len(rec.get("failed_attempts") or []) + 1
        suffix = "" if attempt == 1 else f"（重试{attempt-1}）"
        short_title = it["title"][:16]
        show_tag = it.get("show", "闪烁的西瓜")
        win_title = f"{show_tag}｜{owner}·{short_title}{suffix}"
        model_tag = "Neon高" if "high" in MODEL_ID else "Neon中"
        body = {
            "title": win_title,
            "model": MODEL_ID,
            "tags": ["影视二创", show_tag, model_tag, batch_name],
            "prompt": [{"text": it["prompt"]}],
        }
        if PROJECT_ID:
            body["projectId"] = PROJECT_ID
        res = api_call("CreateConversation", body)
        cid = res.get("conversation", {}).get("id", "")
        rec["conversation_id"] = cid
        rec["window_title"] = win_title
        rec["status"] = "running"
        rec["started_at"] = datetime.now().isoformat(timespec="seconds")
        rec["tokens"] = {}
        print(f"[{datetime.now().strftime('%H:%M:%S')}] LAUNCHED {owner} (attempt {attempt}) -> {cid} | {win_title}", flush=True)

    while True:
        running = []
        pending = []
        done = []

        for owner in target_owners:
            rec = state["items"][owner]
            rec.setdefault("failed_attempts", [])
            if rec["status"] == "running":
                cid = rec["conversation_id"]
                rs, upd_ts = get_run_state(cid)
                rcpt_p = RCPT_DIR / f"{owner}_交付.json"
                rec["receipt_exists"] = rcpt_p.exists()
                tk = inspect_transcript(cid)
                rec["tokens"] = {k: v for k, v in tk.items() if k != "dead_error"}
                idle_age = parse_iso_age_sec(upd_ts)
                stale_reason = ""
                if rs == "RUN_STATE_IDLE" and not rec["receipt_exists"]:
                    if tk["dead_error"]:
                        stale_reason = tk["dead_error"]
                    elif idle_age >= STALE_IDLE_SEC:
                        stale_reason = f"STALE_IDLE ({int(idle_age)}s no activity)"

                if rec["receipt_exists"] and rs == "RUN_STATE_IDLE":
                    rec["status"] = "done"
                    rec["finished_at"] = datetime.now().isoformat(timespec="seconds")
                    print(
                        f"[{datetime.now().strftime('%H:%M:%S')}] DONE {owner} | "
                        f"in={tk['input_tokens']:,} cache={tk['cache_read_tokens']:,} "
                        f"out={tk['output_tokens']:,} eq={tk['eq_1_01_6']/1e6:.2f}M",
                        flush=True,
                    )
                    done.append(owner)
                elif stale_reason:
                    archive_conv(cid)
                    rec["failed_attempts"].append({
                        "conversation_id": cid,
                        "archived_at": datetime.now().isoformat(timespec="seconds"),
                        "reason": stale_reason,
                        "tokens": rec["tokens"],
                    })
                    print(
                        f"[{datetime.now().strftime('%H:%M:%S')}] DEAD_REQUEUE {owner} -> archived {cid} ({stale_reason[:55]})",
                        flush=True,
                    )
                    if len(rec["failed_attempts"]) <= MAX_RETRY_PER_ITEM:
                        rec["status"] = "pending"
                        rec["conversation_id"] = ""
                        rec["tokens"] = {}
                        pending.append(owner)
                    else:
                        rec["status"] = "failed"
                        done.append(owner)
                else:
                    running.append(owner)
            elif rec["status"] == "pending":
                pending.append(owner)
            else:
                done.append(owner)

        while len(running) < MAX_PARALLEL and pending:
            nxt = pending.pop(0)
            launch_one(nxt)
            running.append(nxt)
            time.sleep(2)

        save_state_and_report(state, target_owners, state_p, report_p, batch_name)

        if not running and not pending:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] ALL {len(target_owners)} FINISHED! Report saved to {report_p}", flush=True)
            break

        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
