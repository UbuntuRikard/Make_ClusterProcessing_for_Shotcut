#!/usr/bin/env python3
# -*- coding: utf-8 -*-
###
# This file is part of ClusterProcessing for Shotcut.
# Copyright (C) 2025 Rikard Svenningsen
#
# Designed by Rikard Svenningsen <ubuntu@svenningsen.dk>
# Programmed by AI
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
###
# dynamic_mlt_balancer.py
#
# ClusterProcessing – MLT Work-Plan Dynamic Balancer
# -------------------------------------------------
# 1. Analytically optimal distribution – finds the file boundary that minimises
#    |makespan_local - makespan_remote| based on precise file sizes,
#    render speed and network speed from config.
#    Makespan model:
#      Localhost: frames * render_per_frame * cpu_load_factor
#      Remote:    upload_mb / speed_mbps + frames * render_per_frame
# 2. File-move iterations (systematic neighbour probing) – rotates sources,
#    anti-ping-pong, preserves at least one file per slot, remembers best state,
#    accepts only improvements. Prevents no-op (dst==src).
# -------------------------------------------------

import sys
import os
import json
import math
import copy
from typing import List, Dict, Any, Set, Tuple, Optional

# ----------------------------------------------------------------------
# IMPORT FUNCTIONS FROM data_io
# ----------------------------------------------------------------------
try:
    from data_io import (
        log,
        read_xml_data,
        save_xml_data,
        read_config_slots,
        get_mlt_path,
        get_xml_work_plan_path,
    )
except ImportError as exc:
    print(
        "[FATAL] Could not import data_io – ensure the file is in PYTHONPATH.",
        file=sys.stderr,
    )
    raise

# ----------------------------------------------------------------------
# CONSTANTS (adjust as needed)
# ----------------------------------------------------------------------
MAX_WEIGHT_ITER    = 5           # weight adjustment (F2)
ALPHA              = 0.1         # damping factor for weight adjustment
TIME_PARITY_TH     = 1.0         # stop when max-min <= 1 s (F2)
FILE_MOVE_TH       = 5.0         # only run file-move if max-min > 5 s
MB_TO_B            = 1024 * 1024

def _max_file_move_iter(num_slots: int) -> int:
    return 5 if num_slots < 3 else (num_slots + 5)

# ----------------------------------------------------------------------
# REDUCTION FACTOR – adjusts the measured network speed
# ----------------------------------------------------------------------
def get_dynamic_reduction_factor(factors: Dict[str, Any]) -> float:
    """Uses measured speed directly – no correction factor."""
    host = factors.get("host", "N/A")
    if host.lower() == "localhost":
        log(f"🔧 Network speed for {host}: using measured speed directly (factor 1.0)")
    else:
        speed = float(factors.get("speed_MBps", 0.0))
        log(f"🔧 Network speed for {host}: using measured speed directly (factor 1.0)")
    return 1.0


# ----------------------------------------------------------------------
# INDIVIDUAL CALCULATIONS
# ----------------------------------------------------------------------
def _normalise_cpu_weights(weights: List[float]) -> List[float]:
    mx = max(weights) if weights else 1.0
    return [w / mx for w in weights]

def _compute_initial_distribution(total_frames: int, cpu_weights: List[float]) -> List[int]:
    """F1 – CPU-based distribution of frames (rounded)."""
    wsum = sum(cpu_weights)
    if wsum <= 0:
        rounded = [0] * len(cpu_weights)
        if rounded:
            rounded[0] = total_frames
        return rounded

    raw = [total_frames * w / wsum for w in cpu_weights]
    rounded = [int(round(v)) for v in raw]
    diff = total_frames - sum(rounded)
    if diff != 0 and rounded:
        rounded[-1] += diff
    return rounded

def _calc_render_time(frames: int, fps: float) -> float:
    return frames / fps if fps > 0 else float("inf")

def _calc_copy_time(required_files: Set[str],
                    file_sizes: Dict[str, int],
                    eff_speed_mb: float) -> float:
    """Copy time = total MB / (effective MB/s)."""
    if not required_files or eff_speed_mb <= 0:
        return 0.0
    total_bytes = sum(file_sizes.get(f, 0) for f in required_files)
    total_mb = total_bytes / (1024.0 * 1024.0)
    return total_mb / eff_speed_mb

def _aggregate_required_files(segments: List[Dict[str, Any]]) -> Set[str]:
    files: Set[str] = set()
    for seg in segments:
        r = seg.get("Resource")
        if r:
            files.add(r)
    return files

# ----------------------------------------------------------------------
# GROUPING SEGMENTS BY FILE (preserves chronology)
# ----------------------------------------------------------------------
def _group_segments_by_file(segments: List[Dict[str, Any]]) -> Dict[str, List[Tuple[int, int]]]:
    """
    Returns for each file a list of (start_index, end_index) pairs,
    where both indices are inclusive and refer to the position in the
    original segment list. Blocks are in chronological order.
    """
    groups: Dict[str, List[Tuple[int, int]]] = {}
    i = 0
    while i < len(segments):
        seg = segments[i]
        fname = seg.get("Resource")
        start = i
        while i + 1 < len(segments) and segments[i + 1].get("Resource") == fname:
            i += 1
        end = i
        groups.setdefault(fname, []).append((start, end))
        i += 1
    return groups

# ----------------------------------------------------------------------
# HELPERS – TOTALS AND LOGGING
# ----------------------------------------------------------------------
def _total_time_for_slot(
    slot: Dict[str, Any],
    file_sizes: Dict[str, int],
    eff_speed_mb: float,
    cpu_load_factor: float = 1.0,
) -> float:
    """Makespan for ét slot.
    Localhost (eff_speed_mb==0): render * cpu_load_factor
    Remote:                      upload + render
    """
    render = _calc_render_time(slot["total_frames"], slot["fps"])
    if eff_speed_mb <= 0:
        return render * cpu_load_factor
    upload = _calc_copy_time(slot["required_files"], file_sizes, eff_speed_mb)
    return upload + render

def _compute_totals(slot_data: List[Dict[str, Any]],
                    file_sizes: Dict[str, int],
                    eff_speeds: List[float],
                    cpu_load_factor: float = 1.0) -> Tuple[List[float], List[float], List[float], float]:
    render_times = [_calc_render_time(sd["total_frames"], sd["fps"]) for sd in slot_data]
    copy_times   = [_calc_copy_time(sd["required_files"], file_sizes, eff_speeds[i])
                    for i, sd in enumerate(slot_data)]
    # Makespan: localhost = render * cpu_factor, remote = upload + render
    total_times = []
    for i, (r, c) in enumerate(zip(render_times, copy_times)):
        if eff_speeds[i] <= 0:
            total_times.append(r * cpu_load_factor)
        else:
            total_times.append(c + r)
    diff = max(total_times) - min(total_times) if total_times else 0.0
    return render_times, copy_times, total_times, diff

def _log_slot_costs(slot_data: List[Dict[str, Any]],
                    file_sizes: Dict[str, int],
                    eff_speeds: List[float],
                    cpu_load_factor: float = 1.0) -> None:
    r, c, t, _ = _compute_totals(slot_data, file_sizes, eff_speeds, cpu_load_factor)
    for i, sd in enumerate(slot_data):
        host = sd.get("host", f"slot {i}")
        if eff_speeds[i] <= 0:
            log(f"   • Slot {i} [{host}]: render={r[i]:.2f}s (makespan={t[i]:.2f}s), frames={sd['total_frames']}")
        else:
            log(f"   • Slot {i} [{host}]: upload={c[i]:.2f}s + render={r[i]:.2f}s (makespan={t[i]:.2f}s), frames={sd['total_frames']}")

# ----------------------------------------------------------------------
# RANK SLOTS BY TOTAL TIME
# ----------------------------------------------------------------------
def _rank_slots_by_total_time(slot_data: List[Dict[str, Any]],
                              file_sizes: Dict[str, int],
                              eff_speeds: List[float]) -> List[int]:
    totals = [
        _total_time_for_slot(slot_data[i], file_sizes, eff_speeds[i])
        for i in range(len(slot_data))
    ]
    return sorted(range(len(slot_data)), key=lambda i: totals[i], reverse=True)

# ----------------------------------------------------------------------
# SELECT SRC/DST WITH ROTATION – prevents no-op (dst==src)
# ----------------------------------------------------------------------
def _choose_src_dst_indices(sorted_by_slow: List[int],
                            last_src_idx: Optional[int],
                            direction: str,
                            num_slots: int) -> Optional[Tuple[int, int]]:
    """
    Rotate over slowest slots to bring more slots into play.
    Select the first candidate that is not last_src_idx and has a valid neighbour dst.
    Prevents dst==src (no-op).
    """
    for cand_src in sorted_by_slow:
        if cand_src == last_src_idx:
            continue

        if direction == "up":
            dst = cand_src + 1
            if dst >= num_slots:
                continue
        else:  # down
            dst = cand_src - 1
            if dst < 0:
                continue

        if dst == cand_src:
            continue

        return cand_src, dst

    return None

# ----------------------------------------------------------------------
# FILE-MOVE ITERATION (UP/DOWN CHAIN) – ONE FILE, PRESERVE ORDER, ANTI PING-PONG
# ----------------------------------------------------------------------
def _select_candidate_file(src_idx: int,
                           direction: str,
                           num_slots: int,
                           src_segments: List[Dict[str, Any]]) -> Optional[str]:
    """
    Select filename to move from src-slot based on edge rules:
    - 'up' → normally last file; if src==last slot, use second-to-last if possible
    - 'down' → normally first file; if src==slot 0, use second if possible
    Returns filename or None if no valid candidate.
    """
    if not src_segments:
        return None

    if direction == "up":
        if src_idx == num_slots - 1:
            if len(src_segments) >= 2:
                return src_segments[-2]["Resource"]
            return None
        return src_segments[-1]["Resource"]
    else:
        if src_idx == 0:
            if len(src_segments) >= 2:
                return src_segments[1]["Resource"]
            return None
        return src_segments[0]["Resource"]

def _move_one_file_between_slots(
    slot_data: List[Dict[str, Any]],
    file_sizes: Dict[str, int],
    eff_speeds: List[float],
    direction: str,
    last_moved: Optional[Tuple[str, int, int]],
    last_src_idx: Optional[int],
) -> Tuple[List[Dict[str, Any]], Optional[Tuple[str, int, int]], Optional[int], bool]:
    """
    Moves one file either "up" (to higher slot number) or "down"
    (to lower slot number) in the chain.
    - Preserves chronology by moving whole file blocks together
    - Avoids ping-pong by remembering last move (file, src, dst)
    - Rotates source slot based on total time
    - Preserves at least one file per slot
    - Prevents no-op (dst==src) in src/dst selection
    """
    num_slots = len(slot_data)

    # Rank slowest first
    sorted_by_slow = _rank_slots_by_total_time(slot_data, file_sizes, eff_speeds)

    sel = _choose_src_dst_indices(sorted_by_slow, last_src_idx, direction, num_slots)
    if sel is None:
        log("⚠️ No valid src/dst found for file-move in this direction.")
        return slot_data, last_moved, last_src_idx, False

    src_idx, dst_idx = sel
    src = slot_data[src_idx]
    dst = slot_data[dst_idx]

    # Preserve at least one file per slot – reject if src would be emptied
    if len(src["segments"]) <= 1:
        log(f"⏭️ Skipping: move would empty slot {src_idx}, preserving at least one file.")
        return slot_data, last_moved, src_idx, False

    # Select candidate file considering edge rules
    file_to_move = _select_candidate_file(src_idx, direction, num_slots, src["segments"])
    if not file_to_move:
        log(f"⏭️ No valid candidate file to move from slot {src_idx} ({direction}).")
        return slot_data, last_moved, src_idx, False

    # Anti-ping-pong (direct reversal of last move)
    if last_moved is not None:
        last_file, last_src, last_dst = last_moved
        if last_file == file_to_move and last_src == dst_idx and last_dst == src_idx:
            log(f"⏭️ Skipping move of '{file_to_move}' to avoid ping-pong between {src_idx} and {dst_idx}.")
            return slot_data, last_moved, src_idx, False

    # Find contiguous blocks for the file in src – move all blocks together
    src_blocks = _group_segments_by_file(src["segments"])
    if file_to_move not in src_blocks:
        log(f"⚠️ File '{file_to_move}' not found in source slot {src_idx}.")
        return slot_data, last_moved, src_idx, False

    moved_segments: List[Dict[str, Any]] = []
    for start, end in reversed(src_blocks[file_to_move]):
        moved_segments = src["segments"][start : end + 1] + moved_segments
        del src["segments"][start : end + 1]

    # Insert in destination (up = prepend, down = append) – preserves local chronology
    if direction == "up":
        dst["segments"] = moved_segments + dst["segments"]
    else:
        dst["segments"].extend(moved_segments)

    # Update frame counters
    frames_moved = sum(s.get("Project_Duration_Frames", 0) for s in moved_segments)
    src["total_frames"] -= frames_moved
    dst["total_frames"] += frames_moved

    # Update file sets
    src["required_files"].discard(file_to_move)
    dst["required_files"].add(file_to_move)

    log(f"📦 Moved file '{file_to_move}' from slot {src_idx} to slot {dst_idx} ({direction} chain).")
    return slot_data, (file_to_move, src_idx, dst_idx), src_idx, True

# ----------------------------------------------------------------------
# SYSTEMATIC PROBING OF ALL NEIGHBOUR MOVES – accepts only improvements
# ----------------------------------------------------------------------
def _try_all_neighbor_moves(slot_data: List[Dict[str, Any]],
                            file_sizes: Dict[str, int],
                            eff_speeds: List[float],
                            ordered_factors: List[Dict[str, Any]],
                            last_moved: Optional[Tuple[str, int, int]],
                            last_src_idx: Optional[int]) -> Tuple[float, Optional[List[Dict[str, Any]]], Optional[Tuple[str, int, int]], Optional[int], str]:
    """
    Try all neighbour-moves (down and up) from all possible src slots.
    Return best improving trial (lowest diff). Only apply if it improves diff.
    """
    # Baseline diff
    _, _, _, base_diff = _compute_totals(slot_data, file_sizes, eff_speeds)

    best_diff = base_diff
    best_trial = None
    best_last_moved = None
    best_last_src = None
    best_desc = ""

    # Try down moves: src in [1..n-1] → dst=src-1 (incl. into slot 0)
    for _ in range(len(slot_data)):  # rotation via _move_one_file_between_slots egen rangering
        trial = copy.deepcopy(slot_data)
        trial, lm, used_src, did = _move_one_file_between_slots(
            trial, file_sizes, eff_speeds, direction="down",
            last_moved=last_moved, last_src_idx=last_src_idx
        )
        if not did:
            break
        _, _, _, d = _compute_totals(trial, file_sizes, eff_speeds)
        if d < best_diff:
            best_diff = d
            best_trial = trial
            best_last_moved = lm
            best_last_src = used_src
            best_desc = "down (neighbour)"

        # Bias: if equally good, prefer trial where lowest total is dst==0 (not easy to detect here, so strict improvement only)

    # Try up moves: src in [0..n-2] → dst=src+1
    for _ in range(len(slot_data)):
        trial = copy.deepcopy(slot_data)
        trial, lm, used_src, did = _move_one_file_between_slots(
            trial, file_sizes, eff_speeds, direction="up",
            last_moved=last_moved, last_src_idx=last_src_idx
        )
        if not did:
            break
        _, _, _, d = _compute_totals(trial, file_sizes, eff_speeds)
        if d < best_diff:
            best_diff = d
            best_trial = trial
            best_last_moved = lm
            best_last_src = used_src
            best_desc = "up (neighbour)"

    return best_diff, best_trial, best_last_moved, best_last_src, best_desc

# ----------------------------------------------------------------------
# MAIN FUNCTION – BALANCE AND SAVE
# ----------------------------------------------------------------------
def balance_work_plan() -> None:
    """Read, balance and save the new work plan."""
    log("⚙️ Starting dynamic balancing (version 0.9.0.0).")

    # --------------------------------------------------------------
    # 0. Read configuration and factors
    # --------------------------------------------------------------
    try:
        num_slots, balancer_method, ordered_factors, include_localhost = read_config_slots(
            return_factors=True
        )
        # If localhost should not render, remove it from ordered_factors and num_slots
        if not include_localhost:
            ordered_factors = [f for f in ordered_factors if f.get("host", "") != "localhost"]
            num_slots = len(ordered_factors)
            log("🖥️  Localhost is running as manager – excluded from rendering.")
    except Exception as exc:
        log(f"FATAL: Could not read configuration – {exc}")
        raise

    # --------------------------------------------------------------
    # 1. Get paths to MLT file and XML plan
    # --------------------------------------------------------------
    try:
        xml_path = get_xml_work_plan_path()
        mlt_path = get_mlt_path()
    except Exception as exc:
        log(f"FATAL: Could not retrieve file paths – {exc}")
        raise

    # --------------------------------------------------------------
    # 2. Read the original work plan
    # --------------------------------------------------------------
    try:
        wp_data = read_xml_data(xml_path)
    except Exception as exc:
        log(f"FATAL: Could not read XML plan – {exc}")
        raise

    total_frames = wp_data["config"].get("total_frames", 0)
    project_fps  = float(wp_data["config"].get("frame_rate", 30.0))
    project_file_sizes = wp_data["file_sizes"]
    raw_slot = wp_data["slot_distributions"].get(0, {})
    all_segments = raw_slot.get("segments", [])

    log(f"🎬 Project FPS from XML: {project_fps}")

    if total_frames <= 0 or not all_segments:
        log("⚠️ No frames or segments found – aborting.")
        return

    # --------------------------------------------------------------
    # 3. Read cpu_load_factor and network speeds from config
    # --------------------------------------------------------------
    try:
        cfg_path = os.path.expanduser("~/.ssh_autologin_config.json")
        with open(cfg_path) as _f:
            cfg = json.load(_f)
        cpu_load_factor = float(cfg.get("cpu_load_factor", 1.0))
    except Exception:
        cfg = {}
        cpu_load_factor = 1.0

    log(f"⚙️  CPU load factor for localhost: {cpu_load_factor:.4f}")

    # Get render_time_sec and speed_MBps directly from config factors
    for f in ordered_factors:
        host = f.get("host", "")
        host_cfg = cfg.get("factors", {}).get(host, {})
        render_sec = float(host_cfg.get("render_time_sec", 23.0))
        speed      = host_cfg.get("speed_MBps")
        f["render_time_sec"] = render_sec
        f["speed_MBps"]      = float(speed) if speed else 0.0
        f.setdefault("FPS", project_fps)
        red = get_dynamic_reduction_factor(f)
        f["REDUCTION"]    = red
        f["EFF_SPEED_MB"] = f["speed_MBps"] * red
        # W_CPU_FPS is set based on render_time_sec (solo baseline)
        f["W_CPU_FPS"]    = render_sec   # used only for _calc_render_time via fps

    eff_speeds = [f["EFF_SPEED_MB"] for f in ordered_factors]

    # --------------------------------------------------------------
    # 4. Analytically optimal distribution
    #    Build file groups chronologically, try all file boundaries,
    #    select the one with minimal |makespan_local - makespan_remote|
    # --------------------------------------------------------------
    # render_per_frame for each slot
    rpf = [f["render_time_sec"] / total_frames for f in ordered_factors]

    # Build file groups: list of {file, frames, segments}
    file_groups: List[Dict[str, Any]] = []
    current_file = None
    for seg in all_segments:
        resource = seg.get("Resource")
        if resource != current_file:
            file_groups.append({"file": resource, "frames": 0, "segments": []})
            current_file = resource
        file_groups[-1]["frames"] += seg.get("Project_Duration_Frames", 0)
        file_groups[-1]["segments"].append(seg)

    total_mb = sum(project_file_sizes.get(g["file"], 0) for g in file_groups) / (1024.0 * 1024.0)
    log(f"📁 {len(file_groups)} files, {total_mb:.1f} MB total")

    # Find optimal split points analytically (brute-force over file boundaries)
    # Works for N slots. Complexity: O(G^(N-1)) – fast for <40 files and <8 hosts.
    # Makespan: localhost = frames * rpf * cpu_factor
    #           remote    = upload_mb / speed + frames * rpf
    G = len(file_groups)

    def slot_makespan(slot_idx, grp_start, grp_end):
        """Calculates makespan for one slot given file-group interval [grp_start, grp_end)."""
        frames = sum(g["frames"] for g in file_groups[grp_start:grp_end])
        mb     = sum(project_file_sizes.get(g["file"], 0)
                     for g in file_groups[grp_start:grp_end]) / (1024.0 * 1024.0)
        speed  = eff_speeds[slot_idx]
        if speed <= 0:
            return frames * rpf[slot_idx] * cpu_load_factor
        return mb / speed + frames * rpf[slot_idx]

    log(f"🔍 Analytical search for optimal file boundaries ({num_slots} slots, {G} files):")

    if num_slots == 2:
        # Logged table as before
        log(f"   {'Split efter':>20} {'Local f':>8} {'Remote f':>9} {'Local ms':>10} {'Remote ms':>11} {'Diff':>7}")
        log("   " + "-" * 70)
        best_diff_split = float('inf')
        best_splits = [G - 1, G]
        cum_f, cum_mb = 0, 0.0
        for i, g in enumerate(file_groups):
            cum_f  += g["frames"]
            cum_mb += project_file_sizes.get(g["file"], 0) / (1024.0 * 1024.0)
            if total_frames - cum_f <= 0:
                continue
            ms0 = slot_makespan(0, 0,   i + 1)
            ms1 = slot_makespan(1, i + 1, G)
            diff_split = abs(ms0 - ms1)
            fname  = g["file"].split("/")[-1]
            marker = ""
            if diff_split < best_diff_split:
                best_diff_split = diff_split
                best_splits = [i + 1, G]
                marker = " ◄"
            log(f"   {fname:>20} {cum_f:>8} {total_frames-cum_f:>9} {ms0:>9.2f}s {ms1:>10.2f}s {diff_split:>6.2f}s{marker}")
        log(f"✅ Optimal split: after '{file_groups[best_splits[0]-1]['file'].split('/')[-1]}'")

    else:
        # N slots: brute-force all combinations of N-1 split points
        import itertools
        best_diff_split = float('inf')
        best_splits = list(range(1, num_slots)) + [G]  # fallback

        # Generate all combinations of N-1 split points
        for splits in itertools.combinations(range(1, G), num_slots - 1):
            boundaries = list(splits) + [G]
            times = [slot_makespan(sid, ([0] + list(splits))[sid], boundaries[sid])
                     for sid in range(num_slots)]
            # All slots must have at least one file
            if any(([0] + list(splits))[sid] >= boundaries[sid] for sid in range(num_slots)):
                continue
            diff_split = max(times) - min(times)
            if diff_split < best_diff_split:
                best_diff_split = diff_split
                best_splits = list(boundaries)

        # Log the result
        prev = 0
        for sid, split_end in enumerate(best_splits):
            host  = ordered_factors[sid].get("host", f"slot {sid}")
            ms    = slot_makespan(sid, prev, split_end)
            frames = sum(g["frames"] for g in file_groups[prev:split_end])
            f_start = file_groups[prev]["file"].split("/")[-1]
            f_end   = file_groups[split_end-1]["file"].split("/")[-1]
            log(f"   • Slot {sid} [{host}]: {f_start}–{f_end}, {frames} frames, makespan={ms:.2f}s")
            prev = split_end
        log(f"✅ Best combination found (diff={best_diff_split:.2f}s)")

    # Build slot_data from best_splits
    slot_data: List[Dict[str, Any]] = []
    prev = 0
    for sid, split_end in enumerate(best_splits):
        groups = file_groups[prev:split_end]
        segs   = [s for g in groups for s in g["segments"]]
        frames = sum(g["frames"] for g in groups)
        slot_data.append({"segments": segs, "total_frames": frames,
                           "required_files": _aggregate_required_files(segs),
                           "fps": ordered_factors[sid]["FPS"],
                           "host": ordered_factors[sid].get("host", "")})
        prev = split_end

    # --------------------------------------------------------------
    # 5. Log initial distribution and set best_diff
    # --------------------------------------------------------------
    render_times, copy_times, total_times, best_diff = _compute_totals(
        slot_data, project_file_sizes, eff_speeds, cpu_load_factor)
    best_slot_data = copy.deepcopy(slot_data)

    log(f"\n📊 Initial analytical distribution:")
    for i, sd in enumerate(slot_data):
        host = ordered_factors[i].get("host", f"slot {i}")
        r    = render_times[i]
        c    = copy_times[i]
        t    = total_times[i]
        if eff_speeds[i] <= 0:
            log(f"   • Slot {i} [{host}]: render={r:.2f}s (makespan={t:.2f}s), frames={sd['total_frames']}")
        else:
            log(f"   • Slot {i} [{host}]: upload={c:.2f}s + render={r:.2f}s (makespan={t:.2f}s), frames={sd['total_frames']}")

    # --------------------------------------------------------------
    # 7. File-move iterations – systematic neighbour probing, anti-ping-pong, remember best
    # --------------------------------------------------------------
    render_times, copy_times, total_times, diff = _compute_totals(slot_data, project_file_sizes, eff_speeds, cpu_load_factor)
    max_t = max(total_times) if total_times else 0.0
    min_t = min(total_times) if total_times else 0.0

    if diff > FILE_MOVE_TH:
        max_file_move_iter = _max_file_move_iter(num_slots)
        log(f"⚡ Time difference {diff:.2f}s (> {FILE_MOVE_TH}s) – starting up to {max_file_move_iter} file-move iterations.")
        _log_slot_costs(slot_data, project_file_sizes, eff_speeds, cpu_load_factor)

        last_moved: Optional[Tuple[str, int, int]] = None
        last_src_idx: Optional[int] = None

        for fm_it in range(1, max_file_move_iter + 1):
            # Try all neighbour-moves and select only improving ones
            best_d, trial_data, lm, used_src, desc = _try_all_neighbor_moves(
                slot_data, project_file_sizes, eff_speeds, ordered_factors,
                last_moved, last_src_idx
            )

            # No improvement → stop
            if trial_data is None or best_d >= diff - 1e-9:
                log("⏭️ No improving neighbour-move found in this iteration.")
                break

            # Accept the improvement
            slot_data = trial_data
            last_moved = lm
            last_src_idx = used_src

            render_times, copy_times, total_times, diff = _compute_totals(slot_data, project_file_sizes, eff_speeds, cpu_load_factor)
            max_t = max(total_times) if total_times else 0.0
            min_t = min(total_times) if total_times else 0.0
            log(f"🔁 Best neighbour-move {fm_it}/{max_file_move_iter} ({desc}) – max={max_t:.2f}s, min={min_t:.2f}s, diff={diff:.2f}s")
            _log_slot_costs(slot_data, project_file_sizes, eff_speeds, cpu_load_factor)

            if diff < best_diff:
                best_diff = diff
                best_slot_data = copy.deepcopy(slot_data)

            if diff <= FILE_MOVE_TH:
                log("✅ Time difference below threshold – stopping file-move.")
                break
    else:
        log(f"✅ After weight adjustment the time difference is {diff:.2f}s (≤ {FILE_MOVE_TH}s) – no file-move necessary.")
        _log_slot_costs(slot_data, project_file_sizes, eff_speeds, cpu_load_factor)

    # --------------------------------------------------------------
    # 8. SAVE THE MOST OPTIMAL STATE (not necessarily the last one)
    # --------------------------------------------------------------
    final_output: Dict[int, Dict[str, Any]] = {}
    for sid in range(num_slots):
        slot = best_slot_data[sid]
        final_output[sid] = {
            "segments": slot["segments"],
            "total_frames": slot["total_frames"],
            "required_files": list(slot["required_files"]),
            "final_cost_sec": _calc_render_time(slot["total_frames"], slot["fps"])
                               + _calc_copy_time(
                                   slot["required_files"],
                                   project_file_sizes,
                                   ordered_factors[sid]["EFF_SPEED_MB"],
                               ),
            "W_EFF_used": ordered_factors[sid].get("W_EFF", 1.0),
        }

    try:
        save_xml_data(mlt_path, wp_data["config"], final_output, project_file_sizes)
        log("💾 Balanced work plan (best state) saved successfully.")
    except Exception as exc:
        log(f"FATAL: Could not save the balanced XML – {exc}")
        raise

    log("🚀 Dynamic balancing completed (version 0.9.0.0).")

# ----------------------------------------------------------------------
# Module entry point – only runs on direct execution
# ----------------------------------------------------------------------
if __name__ == "__main__":
    print(
        "This module is intended to be imported and called via "
        "'balance_work_plan()'. Call 'balance_work_plan()' from your main "
        "workflow to perform the balancing."
    )
