#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""提示词批次检查（给影视总管写完一批提示词后跑；只读，不改任何文件）。

用法：
  python check_prompts.py <提示词目录> [--allow-reuse-other-drama] [--strict-tail] [--max-per-blogger 5]
  python check_prompts.py --rebuild-used [输出json路径]     # 从所有批次重新生成已用参考清单

检查项（对应《怎么写提示词》第 7 节）：
  1 对标路径存在且在 E:/优秀博主二创/ 下，不是我们自己的成片/作品页/规格卡
  2 与其他批次的已用参考无重复（--allow-reuse-other-drama：目标剧不同的复用降为警告）
  3 不在参考库清理候选（质量差）里
  4 BGM 行没有点名禁用清单里的曲目
  5 条数：标题数 = 清单.json 条数 = 调度表行数（已否决占位条除外）
  6 本批内做法不重复：对标路径、作品名、看点不重复
  7 单博主不超过 N 条（默认 5）
  8 低清代用片必须有“只学骨架”说明；看点不含“可能/疑似/大概”之类猜测
  9 尾句与《提示词尾句模板.md》一致（默认警告，--strict-tail 变不通过）
  10 有队列回执要求；预览图存在（警告）
退出码：0 通过（可有警告），1 不通过。
"""
import json
import os
import re
import sys
import glob
import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

WORK = "D:/Users/Lenovo/Documents/ChatGPT/自媒体"
HANDOFF = WORK + "/AI协作交接"
REF_ROOT = "E:/优秀博主二创/"
PREVIEW_ROOT = "E:/优秀博主二创/_预览图/"
# 额外认可的参考根目录（2026-11-15 抖音三位作者与收藏；预览图在 <根>/_预览图/<分组>/<视频名>.jpg）
EXTRA_REF_ROOTS = ["E:/VideoMaterials/抖音三位作者与收藏_2026-11-15/"]
BAN_FILE = WORK + "/禁用清单.md"
CLEAN_JSON = HANDOFF + "/参考库清理候选_20261113/清理候选.json"
TAIL_TEMPLATE = "E:/Knowledge/个人知识库/02-我的知识/影视剪辑/提示词尾句模板.md"
OWN_MARKERS = ["/outputs/", "/work/", "/我们的作品/", "/验收成片/", "/待总管审/", "/给用户看/", "规格卡.md", "_归属.json"]
GUESS_WORDS = ["可能", "疑似", "大概", "应该是", "估计", "也许", "似乎"]


def norm(p):
    return p.replace("\\", "/").strip().strip("`").strip()


def batch_files(d):
    """返回该目录里要检查的提示词 md（有“对标：”行；有“可直接贴”的只取它们，避免同内容重复计数）。"""
    mds = [f for f in sorted(glob.glob(os.path.join(d, "*.md")))]
    withref = []
    for f in mds:
        t = open(f, encoding="utf-8", errors="ignore").read()
        if re.search(r"^对标：", t, re.M):
            withref.append(f)
    pick = [f for f in withref if "可直接贴" in os.path.basename(f)]
    return pick or withref


def parse_entries(path):
    """按“## ”标题切条目；返回 [{num, title, body, fields, block}]。"""
    text = open(path, encoding="utf-8", errors="ignore").read()
    parts = re.split(r"^(?=## )", text, flags=re.M)
    out = []
    for p in parts:
        if not p.startswith("## "):
            continue
        title = p.splitlines()[0]
        m = re.search(r"(\d+)", title)
        if not m:
            continue
        num = int(m.group(1))
        fields = {}
        for line in p.splitlines():
            m2 = re.match(r"^(对标|类型|模式|目标剧|看点|内容映射建议|对标说明|BGM|队列回执[^：]*|《[^》]+》专用固定话)：(.*)$", line)
            if m2:
                k = m2.group(1)
                if k.startswith("队列回执"):
                    k = "队列回执"
                if k.endswith("专用固定话"):
                    k = "专用固定话"
                fields.setdefault(k, m2.group(2).strip())
        tail = ""
        for line in p.splitlines():
            if line.startswith("先读 "):
                tail = line.strip()
                break
        out.append({"num": num, "title": title, "body": p, "fields": fields, "tail": tail,
                    "rejected": ("已否决" in p and "对标" not in fields)})
    return out


def ref_paths_of_dir(d):
    """某目录所有 对标 路径（含 清单.json 的“对标原片”）。返回 {path: ['目录#条']}。"""
    res = {}
    name = os.path.basename(d.rstrip("/\\"))
    for f in batch_files(d):
        for e in parse_entries(f):
            p = e["fields"].get("对标")
            if p:
                res.setdefault(norm(p), []).append("%s#%d" % (name, e["num"]))
    return res


def all_batch_dirs():
    return sorted(d for d in glob.glob(HANDOFF + "/提示词_*") if os.path.isdir(d))


def rebuild_used(out):
    src = {}
    for d in all_batch_dirs():
        for p, who in ref_paths_of_dir(d).items():
            src.setdefault(p, []).extend(who)
    # 排除我们自己的成片（不应作为参考出现）
    data = {"已用参考": sorted(src), "来源": {p: src[p] for p in sorted(src)},
            "生成时间": datetime.datetime.now().isoformat(timespec="seconds"),
            "说明": "由 check_prompts.py --rebuild-used 从 提示词_*/ 批次的“对标：”行汇总；不含对象是我方成品的旧批次。"}
    json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("已写入 %s：%d 条已用参考，来自 %d 个批次目录" % (out, len(src), len(all_batch_dirs())))
    old = sorted(glob.glob(HANDOFF + "/提示词_参考已用清单_*.json"))
    old = [o for o in old if norm(o) != norm(out)]
    if old:
        try:
            ol = set(norm(x) for x in json.load(open(old[-1], encoding="utf-8"))["已用参考"])
            nl = set(src)
            print("对比旧清单 %s：旧有新无 %d，新有旧无 %d（旧清单可能还含其他来源，如已验收作品的参考）"
                  % (os.path.basename(old[-1]), len(ol - nl), len(nl - ol)))
        except Exception as ex:
            print("旧清单读取失败：", ex)


def banned_titles():
    ts = []
    try:
        for line in open(BAN_FILE, encoding="utf-8"):
            if line.startswith("|") and "《" in line:
                cell = line.split("|")[1]
                m = re.search(r"《([^》]+)》", cell)
                if m:
                    t = re.sub(r"[（(].*?[）)]", "", m.group(1)).strip()
                    if t:
                        ts.append(t)
    except Exception:
        pass
    return ts


def tail_from_template():
    try:
        t = open(TAIL_TEMPLATE, encoding="utf-8").read()
        m = re.search(r"<!--TAIL_START-->\s*(.*?)\s*<!--TAIL_END-->", t, re.S)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return None


def main():
    args = sys.argv[1:]
    if "--rebuild-used" in args:
        i = args.index("--rebuild-used")
        out = args[i + 1] if i + 1 < len(args) and not args[i + 1].startswith("--") else \
            HANDOFF + "/提示词_参考已用清单_%s.json" % datetime.date.today().strftime("%Y%m%d")
        rebuild_used(out)
        return 0
    if not args or args[0].startswith("--"):
        print(__doc__)
        return 2
    d = os.path.abspath(args[0]).replace("\\", "/").rstrip("/")
    allow_other = "--allow-reuse-other-drama" in args
    strict_tail = "--strict-tail" in args
    maxb = 5
    if "--max-per-blogger" in args:
        maxb = int(args[args.index("--max-per-blogger") + 1])
    errs, warns = [], []
    files = batch_files(d)
    if not files:
        print("不通过：目录里没有含“对标：”行的提示词 md（旧批次的对象是我方成品的也会这样）。")
        return 1
    entries = []
    for f in files:
        entries += parse_entries(f)
    entries.sort(key=lambda e: e["num"])
    live = [e for e in entries if not e["rejected"] and "对标" in e["fields"]]
    print("检查目录：%s；提示词文件：%s；条目 %d（有对标 %d，已否决占位 %d）"
          % (d, [os.path.basename(f) for f in files], len(entries), len(live), len([e for e in entries if e["rejected"]])))

    # 已用：其他批次
    others = {}
    for od in all_batch_dirs():
        if norm(od) == norm(d):
            continue
        for p, who in ref_paths_of_dir(od).items():
            others.setdefault(p, []).extend(who)
    try:
        clean = json.load(open(CLEAN_JSON, encoding="utf-8"))
        bad = {norm(x["视频路径"]): x.get("原因", "") for lst in clean.values() if isinstance(lst, list) for x in lst
               if isinstance(x, dict) and "视频路径" in x and lst is clean.get("差")}
    except Exception:
        bad = {}
    bans = banned_titles()
    tail_tpl = tail_from_template()
    if tail_tpl is None:
        warns.append("读不到尾句模板（%s）" % TAIL_TEMPLATE)

    seen_ref, seen_name, seen_look, per_blogger = {}, {}, {}, {}
    for e in live:
        n, F = e["num"], e["fields"]
        ref = norm(F["对标"])
        tag = "第%d条" % n
        # 1 路径
        root_of = next((r for r in [REF_ROOT] + EXTRA_REF_ROOTS if ref.startswith(r)), None)
        if root_of is None:
            errs.append("%s 对标不在 %s 下（可能是我们自己的成品）：%s" % (tag, REF_ROOT, ref))
        if any(m in ref for m in OWN_MARKERS):
            errs.append("%s 对标路径像我们自己的成品/规格卡：%s" % (tag, ref))
        if not os.path.exists(ref):
            errs.append("%s 对标路径不存在：%s" % (tag, ref))
        else:
            rel = ref[len(root_of):] if root_of else ""
            if "/" in rel:
                blogger, name = rel.split("/", 1)
                pv = (root_of + "_预览图/") + blogger + "/" + os.path.splitext(name)[0] + ".jpg"
                if not os.path.exists(pv):
                    warns.append("%s 没找到预览图：%s" % (tag, pv))
                per_blogger.setdefault(blogger, []).append(n)
        # 2 已用
        if ref in others:
            msg = "%s 参考已被其他批次用过（%s）：%s" % (tag, "、".join(others[ref][:3]), ref)
            (warns if allow_other else errs).append(msg + ("（目标剧不同的复用，已降为警告）" if allow_other else ""))
        # 3 质量差
        if ref in bad:
            errs.append("%s 参考在“参考库清理候选”被判差：%s（%s）" % (tag, ref, bad[ref]))
        # 4 禁 BGM
        bgm = F.get("BGM", "")
        for t in bans:
            if t and t in bgm and not re.search(r"禁用.{0,6}" + re.escape(t), bgm):
                errs.append("%s BGM 行点名了禁用曲目《%s》" % (tag, t))
        if "对标" in F and ref in seen_ref:
            errs.append("%s 与第%d条用了同一个对标" % (tag, seen_ref[ref]))
        seen_ref.setdefault(ref, n)
        # 6 作品名/看点重复
        m = re.search(r"\|\s*([^|｜]+?)\s*\|[^|]*$", "")
        title_parts = [x.strip() for x in e["title"].lstrip("# ").split("｜")]
        work = title_parts[-3] if (len(title_parts) >= 5 and "队列第" in title_parts[0]) else ""
        if work:
            if work in seen_name:
                errs.append("%s 作品名“%s”与第%d条重复" % (tag, work, seen_name[work]))
            seen_name.setdefault(work, n)
        look = F.get("看点", "")
        if look:
            core = re.sub(r"^\d+(\.\d+)?秒；", "", look)
            if core in seen_look:
                errs.append("%s 看点与第%d条完全相同" % (tag, seen_look[core]))
            seen_look.setdefault(core, n)
        else:
            errs.append("%s 缺“看点：”" % tag)
        # 8 低清、猜测
        if "低清代用片" in ref and "只学骨架" not in e["body"]:
            errs.append("%s 对标是低清代用片，但没写“只学骨架”" % tag)
        for g in GUESS_WORDS:
            if g in look:
                warns.append("%s 看点里有猜测词“%s”（看点只写预览图实际看到的；看不出写“待窗口按规格卡判断”）" % (tag, g))
        for k in ("类型", "模式", "目标剧"):
            if k not in F:
                errs.append("%s 缺“%s：”" % (tag, k))
        if "内容映射建议" not in F:
            warns.append("%s 缺“内容映射建议：”（新格式必写；第五批及更早的旧格式没有）" % tag)
        # 9 尾句
        if tail_tpl and e["tail"] and e["tail"] != tail_tpl:
            (errs if strict_tail else warns).append("%s 通用尾句与模板不一致（%s…）" % (tag, e["tail"][:20]))
        if tail_tpl and not e["tail"]:
            (errs if strict_tail else warns).append("%s 找不到以“先读 ”开头的通用尾句" % tag)
        if "队列回执" not in F:
            warns.append("%s 没有“队列回执”行（非队列批次可忽略）" % tag)

    # 7 单博主
    for b, ns in per_blogger.items():
        if len(ns) > maxb:
            warns.append("博主“%s”用了 %d 条（仅提示，不要求；用户 2026-11-15 说“单博主≤5”不必坚持）：第 %s 条" % (b, len(ns), "、".join(map(str, ns))))
    # 5 条数
    nums = [e["num"] for e in entries]
    if len(nums) != len(set(nums)):
        errs.append("标题序号有重复")
    jf = os.path.join(d, "清单.json")
    if os.path.exists(jf):
        try:
            j = json.load(open(jf, encoding="utf-8"))
            jl = j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list)), [])
            if len(jl) != len(entries):
                errs.append("清单.json 有 %d 条，但提示词标题有 %d 条" % (len(jl), len(entries)))
        except Exception as ex:
            warns.append("清单.json 读不了：%s" % ex)
    else:
        warns.append("没有 清单.json（建议每批都写，供脚本核对条数）")
    for f in files:
        t = open(f, encoding="utf-8", errors="ignore").read()
        rows = re.findall(r"^\|\s*(\d+)\s*\|", t, re.M)
        if rows and len(rows) != len(entries):
            errs.append("%s 调度表有 %d 行，提示词标题有 %d 条" % (os.path.basename(f), len(rows), len(entries)))
        if "素材库" in t and not re.search(r"建好前不要派发|没建好|未建好", t):
            warns.append("%s 提到素材库，但没写“库建好前不要派发”" % os.path.basename(f))

    print()
    for w in warns:
        print("警告：" + w)
    for x in errs:
        print("问题：" + x)
    print()
    if errs:
        print("结果：不通过（%d 个问题，%d 个警告）" % (len(errs), len(warns)))
        return 1
    print("结果：通过（%d 个警告）" % len(warns))
    return 0


if __name__ == "__main__":
    sys.exit(main())
