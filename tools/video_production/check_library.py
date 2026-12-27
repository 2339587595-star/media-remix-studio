"""Check the staged 《今天是太阳雨》 library against its delivery criteria."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import re
import sys

import numpy as np
from PIL import Image
from shotlib import LIBS, WS, VR


NAME = "今天是太阳雨"
LIB = "taiyangyu"
ROOT = Path(f"E:/自媒体原剧素材/{NAME}")
KNOWLEDGE = Path("E:/Knowledge/个人知识库")
MATERIALS = KNOWLEDGE / "03-资料/影视素材"
DRAMAS = KNOWLEDGE / "01-项目/影视二创/剧集"
OWNER = WS / "work/_agents/codex-taiyangyu-01a1db83"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def overlaps(start, end, windows):
    return any(start < window["end"] and end > window["start"] for window in windows)


def check(args):
    errors = []
    def prove(condition, description):
        if not condition:
            errors.append(description)
            print("FAIL", description)
    preview = LIBS[LIB]["root"]
    kb = MATERIALS / NAME
    clips = VR / "lib" / LIB
    work = OWNER
    base = preview.parent
    validate = lambda p: p.read_text(encoding="utf-8-sig")
    episode_ids = set(range(1, args.through+1))
    source = read(base / "来源与核查清单.json")
    files = {row["episode"]: row for row in source["files"]}
    prove(set(files) == episode_ids, "来源清单覆盖授权集数")
    prove(source["full_decode_passed_count"] == len(episode_ids) and not source["errors"], "正片全部解码通过")
    prove("第三方来源，非官方" in read(work / "OWNER.json")["scope"], "OWNER 明确第三方来源")
    prove(validate(ROOT / "进度.md").count("# 《今天是太阳雨》素材库进度") == 1, "进度单一时间线")
    rows = jsonl(LIBS[LIB]["jsonl"])
    ids = [row["shot_id"] for row in rows]
    vectors = np.load(clips / "vec.npy", mmap_mode="r")
    quality = read(clips / "quality.json")
    prove(len(rows) == len(vectors) == len(quality) and ids == read(clips / "ids.json"), "镜头、向量、评分顺序对齐")
    prove(len(set(ids)) == len(ids), "镜头 ID 唯一")
    prove({row["ep"] for row in rows} == episode_ids, "镜头索引集数齐全")
    prove(sum(row["shot_size"] not in ("", "未核") for row in rows) >= len(rows) / 2, "景别有效字段至少 50%")
    prove(sum(isinstance(row["clean"]["subtitle_burned"], bool) for row in rows) >= len(rows) / 2, "烧录字幕有效字段至少 50%")
    prove(all(isinstance(row.get("dialogue_text"), str) for row in rows), "每个镜头有可搜索台词字段")
    preferred = [row for row in rows if quality[row["shot_id"]]["pref"]]
    preferred_ids = {row["shot_id"] for row in preferred}
    publish = jsonl(kb / "镜头" / "优选镜头库.jsonl")
    prove({row["shot_id"] for row in publish} == preferred_ids and len(publish) == len(preferred), "知识库优选层对齐")
    verification = read(work / "优选核验.json")
    prove(set(verification["viewed"]) == preferred_ids, "逐张优选缩略图有复核记录")
    count = sum(bool(row["persons"]) and row["persons_verified"] != "unverified" for row in preferred)
    prove(count >= 300, f"优选身份核实达到 300，现有 {count}")
    prove(not any("疑似" in name for row in rows for name in row["persons"]), "人物无猜测标签")
    groups = Counter(row["ep"] for row in preferred)
    prev = {}
    for row in preferred:
        ep = row["ep"]
        prove(row["t_in"] - prev.get(ep, -999) >= 4.999, f"{row['shot_id']} 优选间隔至少 5 秒")
        prev[ep] = row["t_in"]
        for field in ("thumbnail_start_hd", "thumbnail_mid_hd"):
            with Image.open(preview / row[field]) as image:
                prove(image.width == 960, f"{row['shot_id']} {field} 宽 960")
    ad = work / "广告与包装"
    seeds = np.load(ad / "广告种子向量.npy")
    sims = vectors.astype(np.float32) @ seeds.T
    prove(float(sims.max()) < .9, f"已确认广告相似度≥0.9 剩余为零，最高 {sims.max():.4f}")
    directory = validate(kb / "台词目录.md")
    ad_terms = re.compile(r"澳门新[葡蒲]京|百家乐|六合彩|老虎机|赌场|送彩金|娱乐城|博彩|充值返利")
    for ep, row in sorted(files.items()):
        key = f"EP{ep:02d}"
        prove(re.fullmatch(r"[a-f0-9]{64}", row["sha256"]) and row["resolution"] and
              Fraction(row["fps"]) > 0 and row["aspect_ratio"] and row["bitrate_mbps"] > 0 and
              row["duration_s"] > 0 and row["full_decode"] and Path(row["file"]).stat().st_size == row["bytes"],
              f"{key} 来源、解码和正片元数据")
        scan = read(ad / f"{key}.json")
        visual = ad / f"{key}_CLIP.npz"
        prove(scan["sha256"] == row["sha256"] and scan["coverage"] == "全时段每秒一帧" and scan["decode_errors"] == 0
              and scan["sample_count"] >= row["duration_s"] - 2 and visual.exists(), f"{key} 全集广告检测")
        windows = read(ad / f"{key}_排除窗.json")
        with np.load(visual) as bundle:
            sampled_sim = bundle["vec"].astype(np.float32) @ seeds.T
            exposed = [float(t) for t in np.flatnonzero(sampled_sim.max(axis=1) >= .9)
                       if not any(w["kind"] == "第三方广告" and w["start"] <= t < w["end"] for w in windows)]
        prove(not exposed, f"{key} 全时段广告种子命中均落在核查窗，外溢 {len(exposed)} 秒")
        prove(not any(overlaps(r["t_in"], r["t_out"], windows) for r in preferred if r["ep"] == ep),
              f"{key} 优选层无广告/片头片尾")
        prove(40 <= groups[ep] <= 60, f"{key} 优选 40–60 个，现有 {groups[ep]}")
        dialogue = read(base / "台词" / f"{key}.json")
        prove(all(not overlaps(r["start"], r["end"], windows) and not ad_terms.search(r["text"])
                  for r in dialogue["lines"]), f"{key} 台词无已识别广告")
        md = validate(kb / "台词" / f"{key}.md")
        prove("来源：OCR/ASR" in md and "suspect" in md, f"{key} 台词格式及统计")
        prove(re.search(rf"\| {key} \| [^|\n]+ \| [^|\n]+ \|", directory), f"{key} 台词目录大意和重点句")
    for file in (kb / "镜头禁用与回避清单.md", kb / "增量补集说明.md", ROOT / "add_episodes.py"):
        prove(file.is_file(), f"存在 {file.name}")
    for file in (MATERIALS / "剧集素材总目录.md", DRAMAS / "剧集总目录.md",
                 DRAMAS / NAME / f"{NAME}·创作工作台.md",
                 WS / "AI协作交接/视觉检索/使用说明.md"):
        prove(NAME in validate(file), f"{file.name} 接入新库")
    searches = read(work / "检索验收.json")
    prove(len(searches) == 5 and all(item["candidates"] and item["source_checked"] for item in searches),
          "五条文字检索返回真实候选并回片")
    audit = read(work / "台词抽验.json")
    prove(len(audit["samples"]) == 20 and all("text_match" in row and "timing_match" in row
                                             for row in audit["samples"]), "20 句回片抽查")
    acceptance = validate(kb / "验收记录.md")
    prove("整句一致率" in acceptance and "时间点一致率" in acceptance and "增量试跑" in acceptance,
          "验收记录含 OCR 与增量试跑")
    trial = read(work / "增量试跑.json")
    prove(trial["result"] == "单集隔离重跑通过", "增量试跑重新完成切分、OCR 与优选双帧")
    print("RESULT FAIL" if errors else "RESULT PASS")
    return bool(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--through", type=int, default=17)
    args = parser.parse_args()
    try:
        result = check(args)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        print("FAIL", exc)
        print("RESULT FAIL")
        result = 1
    sys.exit(result)
