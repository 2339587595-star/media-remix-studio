"""双剧台词秒位检索工具：1秒搜出《兰香如故》或《逍遥》任意台词的精确集数、起止秒与上下文。
用法：
  python find_lines.py --lib lanxiang "绝不负你|信任|嫁" --limit 15 --context 1
  python find_lines.py --lib xiaoyao "真心|喜欢你|棋子" --ep 1-25 --limit 15
"""
import argparse, json, re, sys
from pathlib import Path

LIBS = {
    "beizheshanzaipao": Path(__file__).resolve().parents[2] / "视觉检索/lib/beizheshanzaipao/lines.jsonl",
    "shanshuodexigua": Path(__file__).resolve().parents[2] / "视觉检索/lib/shanshuodexigua/lines.jsonl",
    "yijiaren": Path(__file__).resolve().parents[2] / "视觉检索/lib/yijiaren/lines.jsonl",
    "yanleinvwang": Path(__file__).resolve().parents[2] / "视觉检索/lib/yanleinvwang/lines.jsonl",
    "lanxiang": Path(r"E:/Knowledge/个人知识库/03-资料/影视素材/兰香如故/台词/台词索引.jsonl"),
    "xiaoyao": Path(r"E:/Knowledge/个人知识库/03-资料/影视素材/逍遥/台词/台词索引.jsonl"),
}


def parse_ep_range(spec: str):
    if not spec:
        return None
    eps = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            eps.update(range(int(a), int(b) + 1))
        elif part.isdigit():
            eps.add(int(part))
    return eps


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="双剧台词秒位快速检索")
    ap.add_argument("--lib", required=True, choices=list(LIBS.keys()), help="lanxiang 或 xiaoyao")
    ap.add_argument("query", help="关键词或正则（如 '绝不负你|信任|嫁'）")
    ap.add_argument("--ep", default="", help="可选集数范围，如 1-20 或 5,8,12")
    ap.add_argument("--speaker", default="", help="可选说话人过滤")
    ap.add_argument("--limit", type=int, default=20, help="最多返回条数（默认20）")
    ap.add_argument("--context", type=int, default=1, help="附带前后几句上下文（默认1）")
    args = ap.parse_args()

    idx_path = LIBS[args.lib]
    if not idx_path.exists():
        print(f"索引不存在：{idx_path}", file=sys.stderr)
        sys.exit(1)

    ep_filter = parse_ep_range(args.ep)
    pat = re.compile(args.query, re.I)

    rows = []
    with idx_path.open("r", encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if ln:
                rows.append(json.loads(ln))

    hits = []
    for i, r in enumerate(rows):
        if ep_filter and r["ep"] not in ep_filter:
            continue
        if args.speaker and args.speaker not in (r.get("speaker") or ""):
            continue
        if pat.search(r.get("text", "")):
            hits.append(i)

    print(f"[{args.lib}] 关键词 `{args.query}` 命中 {len(hits)} 条（展示前 {min(len(hits), args.limit)} 条）：\n")
    for idx in hits[: args.limit]:
        r = rows[idx]
        spk = r.get("speaker") or "未核"
        print(f"● EP{r['ep']:02d}  {r['start']:7.2f}s–{r['end']:7.2f}s  ({r['dur']:4.2f}s)  [{spk}]  {r['text']}")
        if args.context > 0:
            for off in range(-args.context, args.context + 1):
                j = idx + off
                if off == 0 or j < 0 or j >= len(rows) or rows[j]["ep"] != r["ep"]:
                    continue
                tag = "  上句" if off < 0 else "  下句"
                c = rows[j]
                print(f"    {tag} {c['start']:7.2f}s–{c['end']:7.2f}s: {c['text']}")


if __name__ == "__main__":
    main()
