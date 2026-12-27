#!/usr/bin/env python3
"""
参考转场与镜头运动拆解器 + 成片假晃动/回弹审计器 (analyze_transitions.py)

核心解决两个导致“越做越差、一闪一闪、放大又缩小、切镜乱晃”的工程根因：
1. 从参考片逐切点分离【全局镜头运动（背景光流仿射）】与【画面内主体动作（前景残差）】:
   - 背景静止但人物/刀剑在动 -> 判为 LOCKED_HARD_CUT（严禁加整帧缩放/旋转/摇晃）
   - 全局单向高速平移 -> 判为 WHIP_PAN（精确提取方向、切前/切后帧数、位移占比）
   - 全局单向缩放 -> 判为 ZOOM_CUT（精确区分 push_in / pull_out，严禁放大又缩小回弹）
   - 画面亮度/内容渐变 -> 判为 SOFT_DISSOLVE / DIP_TO_BLACK / LIGHT_BRIDGE
2. 输出机器可读的 transition_template.json，供 render_helpers.apply_cut_transition 直接复用。
3. 支持 --audit 模式：对己方成片做切点后 12 帧的仿射审计，自动检出“缩放回弹、旋转晃动、高频闪白”。

用法：
  # 1) 拆解参考片，生成模板 + 报告 + 逐帧核验条
  python analyze_transitions.py <参考片.mp4> <输出目录> [--max-sec 60]

  # 2) 审计成片是否存在切镜后假晃动 / 放大缩小回弹 / 旋转抖动
  python analyze_transitions.py --audit <成片.mp4> [--out <report.json>] [--max-sec 60]
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path
import cv2
import numpy as np


def open_video_frames(video_path, max_sec=None, target_w=384):
    """解码视频为低分辨率灰度+小尺寸BGR序列用于快速精确光流分析。"""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    w0 = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    h0 = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    if w0 <= 0 or h0 <= 0:
        raise RuntimeError(f"视频尺寸异常: {w0}x{h0}")
    scale = target_w / float(w0)
    tw = target_w
    th = max(2, int(round(h0 * scale)) // 2 * 2)
    max_frames = int(round(max_sec * fps)) if max_sec else total
    if max_frames <= 0:
        max_frames = 100000

    frames_bgr = []
    frames_gray = []
    idx = 0
    while idx < max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        small = cv2.resize(frame, (tw, th), interpolation=cv2.INTER_AREA)
        frames_bgr.append(small)
        frames_gray.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
        idx += 1
    cap.release()
    return {
        "fps": float(fps),
        "orig_w": w0,
        "orig_h": h0,
        "w": tw,
        "h": th,
        "n_frames": len(frames_bgr),
        "duration": len(frames_bgr) / float(fps),
        "bgr": frames_bgr,
        "gray": frames_gray,
    }


def detect_cuts(frames_bgr, frames_gray, fps, min_gap_sec=0.35):
    """结合 HSV 颜色直方图巴氏距离 + 灰度帧差局部峰值检测真实镜头切点。"""
    n = len(frames_gray)
    if n < 5:
        return []
    hists = []
    for f in frames_bgr:
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
        hists.append(hist)

    hist_diffs = np.zeros(n, dtype=np.float32)
    pix_diffs = np.zeros(n, dtype=np.float32)
    luma_means = np.array([float(g.mean()) for g in frames_gray], dtype=np.float32)

    for i in range(1, n):
        hist_diffs[i] = float(cv2.compareHist(hists[i - 1], hists[i], cv2.HISTCMP_BHATTACHARYYA))
        pix_diffs[i] = float(np.abs(frames_gray[i].astype(np.float32) - frames_gray[i - 1].astype(np.float32)).mean())

    # 综合突变分数
    score = hist_diffs * 1.0 + (pix_diffs / 65.0) * 0.45
    min_gap = max(3, int(round(min_gap_sec * fps)))

    # 局部显著峰检测
    cuts = []
    win = max(3, int(round(0.25 * fps)))
    for i in range(2, n - 2):
        lo = max(1, i - win)
        hi = min(n, i + win + 1)
        local_med = float(np.median(score[lo:hi]))
        if score[i] > 0.34 and score[i] > local_med + 0.16 and score[i] == float(np.max(score[max(1, i - 2):min(n, i + 3)])):
            if not cuts or (i - cuts[-1]) >= min_gap:
                cuts.append(i)
            elif score[i] > score[cuts[-1]]:
                cuts[-1] = i
    return cuts, hist_diffs, pix_diffs, luma_means


def estimate_frame_motion(g0, g1):
    """
    估计相邻两帧的全局仿射运动（背景镜头运动）与局部前景残差（人物/物体动作）。
    返回: dict(tx, ty, scale, rot_deg, inlier_ratio, bg_motion, fg_residual, valid)
    """
    h, w = g0.shape[:2]
    pts0 = cv2.goodFeaturesToTrack(g0, maxCorners=160, qualityLevel=0.01, minDistance=12, blockSize=5)
    if pts0 is None or len(pts0) < 10:
        return {
            "tx": 0.0, "ty": 0.0, "scale": 1.0, "rot_deg": 0.0,
            "inlier_ratio": 0.0, "bg_motion": 0.0, "fg_residual": 0.0, "valid": False
        }
    pts1, st, _ = cv2.calcOpticalFlowPyrLK(
        g0, g1, pts0, None,
        winSize=(21, 21), maxLevel=3,
        criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03)
    )
    if pts1 is None or st is None:
        return {
            "tx": 0.0, "ty": 0.0, "scale": 1.0, "rot_deg": 0.0,
            "inlier_ratio": 0.0, "bg_motion": 0.0, "fg_residual": 0.0, "valid": False
        }
    good = st.reshape(-1) == 1
    p0 = pts0[good].reshape(-1, 2)
    p1 = pts1[good].reshape(-1, 2)
    if len(p0) < 8:
        return {
            "tx": 0.0, "ty": 0.0, "scale": 1.0, "rot_deg": 0.0,
            "inlier_ratio": 0.0, "bg_motion": 0.0, "fg_residual": 0.0, "valid": False
        }

    M, inliers = cv2.estimateAffinePartial2D(p0, p1, method=cv2.RANSAC, ransacReprojThreshold=2.5, maxIters=500)
    if M is None or inliers is None:
        return {
            "tx": 0.0, "ty": 0.0, "scale": 1.0, "rot_deg": 0.0,
            "inlier_ratio": 0.0, "bg_motion": 0.0, "fg_residual": 0.0, "valid": False
        }

    a, b, tx = float(M[0, 0]), float(M[0, 1]), float(M[0, 2])
    c, d, ty = float(M[1, 0]), float(M[1, 1]), float(M[1, 2])
    scale = math.hypot(a, c)
    rot_deg = math.degrees(math.atan2(c, a))
    # 计算画面中心处的实际平移（消除旋转/缩放对左上角原点 tx, ty 的耦合）
    cx, cy = w * 0.5, h * 0.5
    cx1 = a * cx + b * cy + tx
    cy1 = c * cx + d * cy + ty
    center_dx = cx1 - cx
    center_dy = cy1 - cy

    inlier_mask = inliers.reshape(-1) > 0
    inlier_ratio = float(inlier_mask.mean())

    # 前景残差：非内点相对全局仿射模型的平均误差（反映人物/刀剑等主体独立运动）
    pred = (p0 @ M[:, :2].T) + M[:, 2]
    errs = np.linalg.norm(p1 - pred, axis=1)
    fg_residual = float(np.mean(errs[~inlier_mask])) if np.any(~inlier_mask) else float(np.mean(errs))
    bg_motion = math.hypot(center_dx, center_dy) / float(max(w, h))

    return {
        "tx": center_dx / float(w),      # 相对画面宽度的水平平移比例
        "ty": center_dy / float(h),      # 相对画面高度的垂直平移比例
        "scale": scale,
        "rot_deg": rot_deg,
        "inlier_ratio": inlier_ratio,
        "bg_motion": bg_motion,
        "fg_residual": fg_residual / float(max(w, h)),
        "valid": True,
    }


def classify_cut(vid, cut_idx, hist_diffs, luma_means):
    """分析单个切点 [-8, +8] 帧窗口，分类并提取可复用参数。"""
    fps = vid["fps"]
    gray = vid["gray"]
    n = vid["n_frames"]
    pre_win = list(range(max(1, cut_idx - 6), cut_idx))
    post_win = list(range(cut_idx + 1, min(n, cut_idx + 8)))

    pre_m = [estimate_frame_motion(gray[i - 1], gray[i]) for i in pre_win]
    post_m = [estimate_frame_motion(gray[i - 1], gray[i]) for i in post_win]
    valid_pre = [m for m in pre_m if m["valid"]]
    valid_post = [m for m in post_m if m["valid"]]

    # 切点前后 3 帧的全局位移/缩放/旋转均值与峰值
    near_pre = [m for m in pre_m[-3:] if m["valid"]]
    near_post = [m for m in post_m[:4] if m["valid"]]
    near_all = near_pre + near_post
    mean_inlier = float(np.mean([m["inlier_ratio"] for m in near_all])) if near_all else 0.0

    sum_tx = sum(m["tx"] for m in near_all)
    sum_ty = sum(m["ty"] for m in near_all)
    max_bg_step = max((m["bg_motion"] for m in near_all), default=0.0)
    max_fg_res = max((m["fg_residual"] for m in near_all), default=0.0)
    cum_scale_pre = float(np.prod([m["scale"] for m in near_pre])) if near_pre else 1.0
    cum_scale_post = float(np.prod([m["scale"] for m in near_post])) if near_post else 1.0
    max_rot = max((abs(m["rot_deg"]) for m in near_all), default=0.0)

    # 亮度谷值/峰值（检测黑场过渡或闪白叠化）
    luma_lo = max(0, cut_idx - 5)
    luma_hi = min(n, cut_idx + 6)
    base_luma = float(np.median(luma_means[max(0, cut_idx - 12):min(n, cut_idx + 12)])) + 1e-5
    min_luma = float(np.min(luma_means[luma_lo:luma_hi]))
    max_luma = float(np.max(luma_means[luma_lo:luma_hi]))

    # 检测渐变叠化（切点附近连续多帧存在中等直方图变化）
    around_hist = hist_diffs[max(1, cut_idx - 4):min(n, cut_idx + 5)]
    dissolve_frames = int(np.sum((around_hist > 0.08) & (around_hist < 0.45)))

    # 清晰度/模糊度变化（拉普拉斯方差）
    lap_vals = [float(cv2.Laplacian(gray[i], cv2.CV_64F).var()) for i in range(max(0, cut_idx - 4), min(n, cut_idx + 5))]
    lap_med = float(np.median(lap_vals)) + 1e-5
    lap_cut = float(cv2.Laplacian(gray[cut_idx], cv2.CV_64F).var())
    blur_drop = 1.0 - (lap_cut / lap_med)

    t_sec = cut_idx / fps

    # === 分类决策树 ===
    # 1. 黑场过渡 (DIP_TO_BLACK)
    if min_luma < 18.0 and (min_luma / base_luma) < 0.35:
        ctype = "DIP_TO_BLACK"
        params = {"duration_frames": 8, "dip_floor": round(max(0.05, min_luma / max(base_luma, 30.0)), 2)}
        reason = f"切点亮度跌至 {min_luma:.1f}（基准 {base_luma:.1f}），为短黑场/压暗过渡"
    # 2. 强方向性全局甩镜 (WHIP_PAN)
    elif (abs(sum_tx) > 0.085 or abs(sum_ty) > 0.085) and max_bg_step > 0.028:
        ctype = "WHIP_PAN"
        if abs(sum_tx) >= abs(sum_ty):
            direction = "left" if sum_tx < 0 else "right"
            travel = min(0.22, max(0.10, abs(sum_tx) * 1.15))
        else:
            direction = "up" if sum_ty < 0 else "down"
            travel = min(0.22, max(0.10, abs(sum_ty) * 1.15))
        params = {
            "direction": direction,
            "duration_frames": 7,
            "travel_ratio": round(travel, 3),
            "blur_max": 13 if blur_drop > 0.15 else 9,
        }
        reason = f"背景全局单向平移 ({direction}, 累计 {max(abs(sum_tx), abs(sum_ty))*100:.1f}%画幅)，真甩镜过门"
    # 3. 明显全局缩放过门 (ZOOM_CUT) —— 仅在光流内点率高 (>=0.55) 且非强模糊噪声时判定，避免把甩镜模糊误判为缩放
    elif mean_inlier >= 0.55 and (abs(cum_scale_pre - 1.0) > 0.055 or abs(cum_scale_post - 1.0) > 0.055):
        ctype = "ZOOM_CUT"
        push = (cum_scale_pre > 1.02) or (cum_scale_post > 1.02)
        params = {
            "mode": "push_in" if push else "pull_out",
            "duration_frames": 5,
            "zoom_amount": round(min(0.14, max(0.07, max(abs(cum_scale_pre - 1.0), abs(cum_scale_post - 1.0)) * 1.1)), 3),
            "blur_max": 7,
        }
        reason = f"背景全局缩放 (inlier={mean_inlier:.2f}, 切前 {cum_scale_pre:.3f}, 切后 {cum_scale_post:.3f})，单向推拉过门"
    # 4. 柔光叠化 / 亮光过门 (LIGHT_BRIDGE / SOFT_DISSOLVE)
    elif (max_luma > 205.0 and (max_luma / base_luma) > 1.45):
        ctype = "LIGHT_BRIDGE"
        params = {"duration_frames": 7, "glow": 0.28}
        reason = f"切点亮度抬升至 {max_luma:.1f}（基准 {base_luma:.1f}），柔光过渡"
    elif dissolve_frames >= 3 and hist_diffs[cut_idx] < 0.55:
        ctype = "SOFT_DISSOLVE"
        params = {"duration_frames": max(5, min(10, dissolve_frames + 2)), "glow": 0.0}
        reason = f"切点连续 {dissolve_frames} 帧渐变叠化，无镜头晃动"
    # 5. 默认：固定画幅硬切（动作切/情绪切）—— 严禁加假晃动！
    else:
        ctype = "LOCKED_HARD_CUT"
        params = {"duration_frames": 0}
        if max_fg_res > 0.025:
            reason = f"背景固定 (bg={max_bg_step*100:.1f}%) 但主体动作明显 (fg={max_fg_res*100:.1f}%) -> 动作硬切，严禁加整帧晃动/缩放"
        else:
            reason = f"背景平稳 (bg={max_bg_step*100:.1f}%) -> 干净硬切，严禁加整帧晃动/缩放"

    return {
        "cut_index": int(cut_idx),
        "time_sec": round(t_sec, 3),
        "type": ctype,
        "forbid_camera_shake": ctype in ("LOCKED_HARD_CUT", "SOFT_DISSOLVE", "DIP_TO_BLACK", "LIGHT_BRIDGE"),
        "params": params,
        "metrics": {
            "sum_tx": round(sum_tx, 4),
            "sum_ty": round(sum_ty, 4),
            "max_bg_step": round(max_bg_step, 4),
            "max_fg_res": round(max_fg_res, 4),
            "cum_scale_pre": round(cum_scale_pre, 4),
            "cum_scale_post": round(cum_scale_post, 4),
            "max_rot_deg": round(max_rot, 2),
            "blur_drop": round(blur_drop, 3),
            "min_luma": round(min_luma, 1),
            "max_luma": round(max_luma, 1),
        },
        "reason": reason,
    }


def build_cut_strips(video_path, cuts_info, out_jpg, max_cuts=12):
    """为前 max_cuts 个切点生成 7 帧 (-3..+3) 逐帧核验接触表 JPG。"""
    if not cuts_info:
        return
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return
    offsets = [-3, -2, -1, 0, 1, 2, 3]
    selected = cuts_info[:max_cuts]
    needed = set()
    for c in selected:
        for d in offsets:
            needed.add(max(0, c["cut_index"] + d))

    cache = {}
    max_f = max(needed)
    tw, th = 160, 284
    # 按实际视频纵横比计算单格尺寸
    w0 = cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1080
    h0 = cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1920
    if w0 > h0:
        tw, th = 224, int(round(224 * h0 / w0))
    else:
        tw, th = 156, int(round(156 * h0 / w0))

    idx = 0
    while idx <= max_f:
        ok, frame = cap.read()
        if not ok:
            break
        if idx in needed:
            cache[idx] = cv2.resize(frame, (tw, th), interpolation=cv2.INTER_AREA)
        idx += 1
    cap.release()

    rows = []
    for k, c in enumerate(selected, 1):
        cols = []
        for d in offsets:
            fidx = max(0, c["cut_index"] + d)
            img = cache.get(fidx)
            if img is None:
                img = np.zeros((th, tw, 3), dtype=np.uint8)
            else:
                img = img.copy()
            color = (0, 255, 255) if d == 0 else (230, 230, 230)
            cv2.rectangle(img, (0, 0), (tw - 1, 24), (20, 20, 20), -1)
            label = f"#{k} {c['time_sec']:.2f}s {d:+d}f" if d == 0 else f"{d:+d}f"
            cv2.putText(img, label, (4, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)
            if d == 0:
                cv2.putText(img, c["type"][:14], (4, th - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (80, 255, 160), 1, cv2.LINE_AA)
                cv2.rectangle(img, (0, 0), (tw - 1, th - 1), (0, 220, 255), 2)
            cols.append(img)
        rows.append(np.hstack(cols))
    grid = np.vstack(rows)
    cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tofile(str(out_jpg))


def audit_video_stability(video_path, max_sec=None):
    """
    审计成片是否存在“切镜后放大又缩小回弹”、“旋转晃动”、“高频白闪”三大毒瘤。
    返回结构化审计结果 dict。
    """
    vid = open_video_frames(video_path, max_sec=max_sec, target_w=384)
    cuts, hist_diffs, pix_diffs, luma_means = detect_cuts(vid["bgr"], vid["gray"], vid["fps"])
    gray = vid["gray"]
    fps = vid["fps"]
    n = vid["n_frames"]

    # 逐帧计算全局仿射运动
    frame_motions = [None] * n
    for i in range(1, n):
        frame_motions[i] = estimate_frame_motion(gray[i - 1], gray[i])

    issues = []
    bounce_cuts = 0
    wobble_cuts = 0
    flash_cuts = 0

    for ci in cuts:
        t = ci / fps
        # 检查切点后 1..12 帧的运动轨迹（正常定格镜头应平稳或单向减速，绝不应先放大再缩小、或出现明显旋转）
        post_idx = list(range(ci + 1, min(n, ci + 13)))
        scales = []
        rots = []
        dxs = []
        for idx in post_idx:
            m = frame_motions[idx]
            if m and m["valid"] and m["inlier_ratio"] >= 0.45:
                scales.append(m["scale"] - 1.0)
                rots.append(m["rot_deg"])
                dxs.append(m["tx"])

        # 1) 缩放回弹检测：存在正负两个方向的显著缩放（放大后又缩小，或切后突然大幅回缩）
        max_pos_s = max([s for s in scales if s > 0], default=0.0)
        max_neg_s = abs(min([s for s in scales if s < 0], default=0.0))
        cum_neg_s = abs(sum(s for s in scales[:6] if s < -0.004))
        has_bounce = (max_pos_s > 0.012 and max_neg_s > 0.012) or (cum_neg_s > 0.045)

        # 2) 旋转晃动检测：切点后单帧旋转 > 0.45° 或累计正负摆动 > 0.8°
        max_rot = max((abs(r) for r in rots), default=0.0)
        rot_swing = (max(rots, default=0.0) - min(rots, default=0.0)) if rots else 0.0
        has_wobble = (max_rot > 0.45) or (rot_swing > 0.85)

        # 3) 白闪脉冲检测：切点前后 3 帧突然暴亮超过周边基线 +42 亮度值且迅速回落
        lo = max(0, ci - 3)
        hi = min(n, ci + 5)
        base_l = float(np.median(luma_means[max(0, ci - 15):min(n, ci + 15)]))
        peak_l = float(np.max(luma_means[lo:hi]))
        has_flash = (peak_l - base_l) > 42.0 and peak_l > 165.0

        flags = []
        if has_bounce:
            bounce_cuts += 1
            flags.append(f"ZOOM_BOUNCE(+{max_pos_s*100:.1f}%/-{max_neg_s*100:.1f}%, 回缩{cum_neg_s*100:.1f}%)")
        if has_wobble:
            wobble_cuts += 1
            flags.append(f"ROT_WOBBLE(max={max_rot:.2f}°, swing={rot_swing:.2f}°)")
        if has_flash:
            flash_cuts += 1
            flags.append(f"WHITE_FLASH(peak={peak_l:.0f} vs base={base_l:.0f})")

        if flags:
            issues.append({
                "cut_index": int(ci),
                "time_sec": round(t, 3),
                "flags": flags,
            })

    # 同时统计全片中“无切点段”是否存在人工周期晃动/旋转（如 optical() / envelope() 注入）
    cut_set = set()
    for ci in cuts:
        for d in range(-4, 5):
            cut_set.add(ci + d)
    mid_rot_spikes = 0
    mid_scale_spikes = 0
    for i in range(1, n):
        if i in cut_set:
            continue
        m = frame_motions[i]
        if m and m["valid"] and m["inlier_ratio"] >= 0.55:
            if abs(m["rot_deg"]) > 0.45:
                mid_rot_spikes += 1
            if abs(m["scale"] - 1.0) > 0.018:
                mid_scale_spikes += 1

    max_allowed_wobble = max(1, int(len(cuts) * 0.05))
    max_allowed_mid_rot = max(3, int(n * 0.005))
    return {
        "video": str(video_path),
        "fps": round(fps, 3),
        "duration_sec": round(vid["duration"], 3),
        "total_cuts": len(cuts),
        "bounce_cuts": bounce_cuts,
        "wobble_cuts": wobble_cuts,
        "flash_cuts": flash_cuts,
        "mid_shot_rot_spikes": mid_rot_spikes,
        "mid_shot_scale_spikes": mid_scale_spikes,
        "clean_pass": (bounce_cuts == 0 and wobble_cuts <= max_allowed_wobble and mid_rot_spikes <= max_allowed_mid_rot),
        "issues": issues,
    }


def run_analyze(video_path, out_dir, max_sec=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    vid = open_video_frames(video_path, max_sec=max_sec, target_w=384)
    cuts, hist_diffs, pix_diffs, luma_means = detect_cuts(vid["bgr"], vid["gray"], vid["fps"])

    cuts_info = [classify_cut(vid, ci, hist_diffs, luma_means) for ci in cuts]
    counts = {}
    for c in cuts_info:
        counts[c["type"]] = counts.get(c["type"], 0) + 1

    template = {
        "source_video": str(video_path),
        "fps": round(vid["fps"], 3),
        "resolution": [vid["orig_w"], vid["orig_h"]],
        "duration_sec": round(vid["duration"], 3),
        "total_cuts": len(cuts_info),
        "type_summary": counts,
        "cuts": cuts_info,
    }

    tpl_path = out_dir / "transition_template.json"
    tpl_path.write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")

    # 写人类可读报告
    lines = [
        f"# 参考片转场与镜头运动拆解报告",
        "",
        f"- 参考片：`{video_path}`",
        f"- 帧率 / 时长：`{vid['fps']:.2f} fps` / `{vid['duration']:.2f}s`",
        f"- 检出切点数：`{len(cuts_info)}`",
        f"- 类型分布：`{json.dumps(counts, ensure_ascii=False)}`",
        "",
        "| # | 切点时间 | 帧号 | 转场类型 | 禁假晃 | 推荐参数 | 判定依据 |",
        "|---:|---:|---:|---|:---:|---|---|",
    ]
    for i, c in enumerate(cuts_info, 1):
        forbid = "是" if c["forbid_camera_shake"] else "否"
        pstr = json.dumps(c["params"], ensure_ascii=False)
        lines.append(f"| {i} | {c['time_sec']:.2f}s | {c['cut_index']} | `{c['type']}` | {forbid} | `{pstr}` | {c['reason']} |")

    rep_path = out_dir / "transition_report.md"
    rep_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    strip_path = out_dir / "transition_strips.jpg"
    build_cut_strips(video_path, cuts_info, strip_path, max_cuts=12)

    print(f"[OK] 参考转场拆解完成: {len(cuts_info)} 个切点 | 分布: {counts}")
    print(f"     模板: {tpl_path}")
    print(f"     报告: {rep_path}")
    print(f"     逐帧条: {strip_path}")
    return template


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="参考片转场拆解器 & 成片假晃动/回弹审计器")
    ap.add_argument("--audit", action="store_true", help="审计模式：检测成片切镜回弹/旋转晃动/闪白")
    ap.add_argument("--out", default="", help="审计模式下可选输出 JSON 路径")
    ap.add_argument("--max-sec", type=float, default=None, help="最多分析前 N 秒")
    ap.add_argument("video", help="输入视频路径")
    ap.add_argument("out_dir", nargs="?", default="", help="拆解模式下的输出目录")
    args = ap.parse_args()

    if args.audit:
        res = audit_video_stability(args.video, max_sec=args.max_sec)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0)
    else:
        if not args.out_dir:
            ap.error("拆解模式需要提供 out_dir")
        run_analyze(args.video, args.out_dir, max_sec=args.max_sec)


if __name__ == "__main__":
    main()
