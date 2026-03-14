#!/usr/bin/env python3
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
import xml.etree.ElementTree as ET
import os
import sys
import time # Time is still needed for time_to_frames
from collections import defaultdict
from typing import Callable, Tuple, Dict, Any, List 

# --- IMPORTING I/O AND LOGIC FROM data_io.py ---
from data_io import log, read_config_slots, get_file_size, save_xml_data, set_mlt_path, set_xml_work_plan_path
# ---------------------------------------------


def time_to_frames(time_str: str, frame_rate: float) -> int:
    """Converts time (HH:MM:SS.mmm) to frames."""
    if not frame_rate or time_str is None:
        return 0
    try:
        parts = time_str.split(':')
        h = int(parts[0])
        m = int(parts[1])
        s_ms = parts[2].split('.')
        s = int(s_ms[0])
        ms = int(s_ms[1].ljust(3, '0')[:3]) if len(s_ms) > 1 else 0

        total_seconds = h * 3600 + m * 60 + s + ms / 1000.0
        return int(round(total_seconds * frame_rate))
    except Exception as e:
        log(f"ERROR: Failed to convert time '{time_str}' to frames: {e}")
        return 0

def resolve_resource_path(mlt_file_path: str, resource_path: str) -> str:
    """
    Tries to resolve the resource path (which might be relative) to an absolute path.
    This helps get_file_size succeed.
    """
    if os.path.isabs(resource_path) or not os.path.dirname(resource_path):
        # If the path is absolute, or if it is only a filename (assumed relative to MLT)
        mlt_dir = os.path.dirname(os.path.abspath(mlt_file_path))
        potential_abs_path = os.path.join(mlt_dir, resource_path)

        # Only use the absolute path if the file actually exists there
        if os.path.exists(potential_abs_path):
            log(f"INFO: Resolved relative path '{resource_path}' to absolute path: '{potential_abs_path}'")
            return potential_abs_path
            
    # Return the original path if resolution failed, or if it was already a full path.
    return resource_path


def parse_mlt_to_work_plan(file_path: str, max_slots: int, balancer_method: str) -> str:
    """
    Parses the MLT file to extract segments, calculates frame numbers, and
    saves an initial raw work plan XML (all segments assigned to Slot 0).
    
    Returns: The path to the saved initial XML work plan.
    """
    try:
        tree = ET.parse(file_path)
        root = tree.getroot()
    except Exception as e:
        log(f"FATAL ERROR: Could not parse MLT file '{file_path}': {e}")
        sys.exit(1)

    # 1. Project-wide settings from <profile>
    profile = root.find("profile")
    frame_rate_str = profile.attrib.get("frame_rate", "30/1") if profile is not None else "30/1"
    
    profile_width = int(profile.attrib.get("width", "0")) if profile is not None and profile.attrib.get("width", "0").isdigit() else 0
    profile_height = int(profile.attrib.get("height", "0")) if profile is not None and profile.attrib.get("height", "0").isdigit() else 0

    try:
        if '/' in frame_rate_str:
            num, den = map(int, frame_rate_str.split('/'))
            frame_rate = num / den
        else:
            frame_rate = float(frame_rate_str)
    except:
        frame_rate = 30.0
        
    best_settings = {
        "video_codec": "", "audio_codec": "",
        "width": profile_width, "height": profile_height,
        "frame_rate": frame_rate, "colorspace": "", "pix_fmt": "",
        "balancer_method": balancer_method,
        "max_slots": max_slots
    }
    log(f"Project Frame Rate: {frame_rate}")
    log(f"Project Resolution (from MLT Profile): {profile_width}x{profile_height}")


    # 2. Map all chains to their full file name/path and calculate file sizes
    chains_map: Dict[str, str] = {} # Map producer ID to resolved full resource path
    resource_full_paths: Dict[str, str] = {} # Map full path to itself (for size lookup)
    
    # Pass 1: Collect and resolve resource paths
    for chain in root.findall("chain[@id]"):
        chain_id = chain.attrib.get("id")
        resource_prop = chain.find("property[@name='resource']")
        resource_path_raw = resource_prop.text if resource_prop is not None else ""
        
        if resource_path_raw and chain_id:
            # Resolve relative paths
            resource_path_resolved = resolve_resource_path(file_path, resource_path_raw)
            
            # Use the resolved path as the canonical identifier
            chains_map[chain_id] = resource_path_resolved 
            
            if resource_path_resolved not in resource_full_paths:
                resource_full_paths[resource_path_resolved] = resource_path_resolved
                
            # Resolution logic (kept to find highest resolution)
            width_tag = chain.find("property[@name='meta.media.0.codec.width']")
            height_tag = chain.find("property[@name='meta.media.0.codec.height']")
            width = int(width_tag.text) if width_tag is not None and width_tag.text and width_tag.text.isdigit() else 0
            height = int(height_tag.text) if height_tag is not None and height_tag.text and height_tag.text.isdigit() else 0
            
            if width * height > best_settings["width"] * best_settings["height"]:
                best_settings["width"] = width
                best_settings["height"] = height
                
    
    # Pass 2: Calculate File Sizes (uses get_file_size from data_io)
    project_file_sizes: Dict[str, int] = {}
    for full_path in resource_full_paths.keys():
        size = get_file_size(full_path) 
        project_file_sizes[full_path] = size
        log(f"Calculated file size for '{os.path.basename(full_path)}' ({full_path}): {size} bytes.")
    

    # 3. Segment extraction and frame calculation
    global_playlists = {pl.attrib.get("id"): pl for pl in root.findall("playlist[@id]")}
    
    main_tractor = root.find("tractor[@id='tractor0']")
    if main_tractor is None:
        log("ERROR: Could not find the primary timeline (tractor id='tractor0'). Aborting.")
        sys.exit(1)
        
    best_segments: List[Dict[str, Any]] = []
    max_duration = -1
    
    for track in main_tractor.findall("track"):
        playlist_id = track.attrib.get("producer")
        current_track_segments = []
        current_track_duration = 0
        
        if playlist_id and playlist_id in global_playlists:
            playlist = global_playlists[playlist_id]
            
            for entry in playlist.findall("entry"):
                producer_id = entry.attrib.get("producer")
                # resource_path is the fully resolved path
                resource_path = chains_map.get(producer_id) 
                
                if resource_path:
                    raw_in_time = entry.attrib.get("in", "00:00:00.000")
                    raw_out_time = entry.attrib.get("out", "00:00:00.000")
                    
                    raw_in_frame = time_to_frames(raw_in_time, frame_rate)
                    raw_out_frame = time_to_frames(raw_out_time, frame_rate)
                    duration_frames = raw_out_frame - raw_in_frame + 1 
                    
                    render_properties = {property_elem.get('name'): property_elem.text 
                                         for property_elem in entry.findall("property")}
                        
                    if duration_frames > 0:
                        segment_id = f"seg_{len(current_track_segments)}"
                        current_track_segments.append({
                            'id': segment_id,
                            'Resource': resource_path,  # Uses FULLY RESOLVED path
                            'Duration_Frames': duration_frames,
                            'Raw_In_Time': raw_in_time,
                            'Raw_Out_Time': raw_out_time,
                            'Raw_In_Frame': raw_in_frame,
                            'Raw_Out_Frame': raw_out_frame,
                            'Project_Duration_Frames': duration_frames,
                            'Render_Properties': render_properties
                        })
                        current_track_duration += duration_frames
        
        if current_track_duration > max_duration:
            max_duration = current_track_duration
            best_segments = current_track_segments

    all_segments = best_segments
    total_project_frames = max_duration 
    
    if not all_segments:
        log("Error: No valid timeline segments found in any of the primary tracks.")
        sys.exit(1)
        
    log(f"INFO: Successfully parsed MLT, found {len(all_segments)} segments.")
    log(f"Project Duration (Frames): {total_project_frames}")
    
    # 4. Initial Frame Distribution (Raw distribution: all to slot 0)
    initial_distribution = {0: {
        'segments': all_segments,
        'total_frames': total_project_frames, 
        # required_files are the full paths to the files
        'required_files': list(project_file_sizes.keys()) 
    }}
    
    # 5. Save initial raw XML work plan
    best_settings['total_frames'] = total_project_frames
    
    # project_file_sizes (keyed by full paths) is correctly saved in the XML
    xml_work_plan = save_xml_data(file_path, best_settings, initial_distribution, project_file_sizes)
    
    return xml_work_plan


def balance_and_execute(file_path: str, xml_work_plan: str, balancer_method: str):
    """
    Coordinates the balancing and parallel execution steps using imported modules.
    """
    
    # --- 1. Dynamic Import of Balancer ---
    balancer_func: Callable[[], Any] 
    
    try:
        from dynamic_mlt_balancer import balance_work_plan as balancer_func
        log("INFO: Successfully loaded dynamic_mlt_balancer module.")
    except ImportError:
        log("FATAL ERROR: Could not import dynamic_mlt_balancer. Check the file name and path.")
        sys.exit(1)
            
    # --- 2. Call the Balancer Module (Direct Call) ---
    log(f"Calling imported balancer: {balancer_method} to modify work plan...")
    try:
        balancer_func() 
        log("Balancer module execution completed successfully. Work plan updated.")
    except Exception as e:
        log(f"FATAL ERROR during execution of imported balancer module: {e}")
        sys.exit(1)

    # --- 3. Call the Parallel Distributed Execution Module (Direct Call) ---
    
    try:
        from parallel_distributed_mlt_segments import execute_work_plan
    except ImportError:
        log("FATAL ERROR: Could not import parallel_distributed_mlt_segments. Check the file name and path.")
        sys.exit(1)
        
    log("Calling imported parallel execution module to start processing...")
    try:
        execute_work_plan()
        
        log("Parallel execution module completed successfully.")
    except Exception as e:
        log(f"FATAL ERROR during execution of parallel module: {e}")
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python3 readingMLTFileArrayfordel.py /full/path/to/file.mlt")
        log("Usage: python3 readingMLTFileArrayfordel.py <mlt_file_path>")
        sys.exit(1)

    # 1. Read config and get desired method (using function from data_io)
    max_slots, _ = read_config_slots()  # Always dynamic balancing
    balancer_method = "dynamic"
    
    # 2. Proceed with parsing and execution
    file_path = sys.argv[1]
    
    # 3. Generate initial work plan (creates/saves the XML)
    log(f"Starting MLT parsing and initial work plan generation for: {file_path}")
    xml_work_plan = parse_mlt_to_work_plan(file_path, max_slots, balancer_method)
    
    # --- NEW GLOBAL STATE SETUP ---
    # Set the fundamental variables globally in data_io.py for the other modules
    set_mlt_path(file_path)
    set_xml_work_plan_path(xml_work_plan)
    # ------------------------------
    
    # 4. Balance and Execute the job
    log(f"Initial work plan saved to: {xml_work_plan}. Starting balance and execution steps.")
    balance_and_execute(file_path, xml_work_plan, balancer_method) 

    log("PROCESS COMPLETE.")
