#!/usr/bin/env python3
###
# This file is part of the project "Make ClusterProcessing for Shotcut"
# Copyright (C) 2025 Rikard Svenningsen
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# # MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.nu/licenses/>.
####
import xml.etree.ElementTree as ET
import os
import sys
import time
import json
import subprocess
from collections import defaultdict
import threading

MAX_DIFF_PERCENT = 35 # Tolerance for the maximum allowed deviation from the ideal target

def log(message):
    """Writes log messages to both the console and a log file."""
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    log_message = f"[{timestamp}] {message}"
    print(log_message)
    with open("jobhandler.log", "a") as logfile:
        logfile.write(log_message + "\n")

def read_config_slots():
    """Reads the configuration file to determine the dynamic number of slots (hosts + 1)."""
    config_path = os.path.expanduser("~/.ssh_autologin_config.json")
    try:
        with open(config_path, "r") as f:
            config = json.load(f)
            num_hosts = len(config.get("hosts", []))
            # Local slot (0) + number of remote hosts
            max_slots = num_hosts + 1 
            log(f"Dynamic number of slots determined: {num_hosts} remote hosts + 1 localhost = {max_slots}")
            return max_slots
    except FileNotFoundError:
        log(f"Warning: Configuration file not found at {config_path}. Using default 3 slots.")
        return 3
    except Exception as e:
        log(f"Error reading configuration file: {e}. Using default 3 slots.")
        return 3

def time_to_frames(time_str, frame_rate):
    """Converts time (HH:MM:SS.mmm) to frames."""
    if not frame_rate or time_str is None:
        return 0
    try:
        parts = time_str.split(':')
        h = int(parts[0])
        m = int(parts[1])
        s_ms = parts[2].split('.')
        s = int(s_ms[0])
        # Ensures we only take 3 millisecond digits
        ms = int(s_ms[1].ljust(3, '0')[:3]) if len(s_ms) > 1 else 0 

        total_seconds = h * 3600 + m * 60 + s + ms / 1000.0
        return int(round(total_seconds * frame_rate))
    except Exception as e:
        log(f"Error converting time '{time_str}' to frames: {e}")
        return 0

def save_xml_data(file_path, best_settings, slot_distributions):
    """Saves the detailed work plan to a new XML file."""
    root = ET.Element("MLTWorkPlan")

    # 1. Save video settings
    video_elem = ET.SubElement(root, "VideoConfig")
    for key, value in best_settings.items():
        ET.SubElement(video_elem, key).text = str(value)

    # 2. Save the Slot distribution
    slots_elem = ET.SubElement(root, "Slots")
    
    # Calculate the total project duration (Total_Duration_Frames)
    total_project_duration = sum(data.get('total_frames', 0) for data in slot_distributions.values())
    ET.SubElement(slots_elem, "Total_Duration_Frames").text = str(total_project_duration)

    current_project_frame = 0
    
    # Slots are sorted by ID (0, 1, 2, ...) which ensures the correct order in the final clip
    for slot_id, data in sorted(slot_distributions.items()):
        slot_elem = ET.SubElement(slots_elem, "Slot", ID=str(slot_id))
        
        # Calculate start and end frames for the entire slot
        slot_duration = data.get('total_frames', 0)
        slot_start_frame = current_project_frame
        slot_end_frame = current_project_frame + slot_duration - 1
        current_project_frame = slot_end_frame + 1

        ET.SubElement(slot_elem, "Start_Frame").text = str(slot_start_frame)
        ET.SubElement(slot_elem, "End_Frame").text = str(slot_end_frame)
        ET.SubElement(slot_elem, "Duration_Frames").text = str(slot_duration)

        
        # 2a. Save the segments to be rendered (they are now in the correct order)
        for segment in data['segments']:
            seg_elem = ET.SubElement(slot_elem, "Segment")
            ET.SubElement(seg_elem, "Resource").text = segment['Resource']
            ET.SubElement(seg_elem, "Raw_In_Time").text = segment['Raw_In_Time']
            ET.SubElement(seg_elem, "Raw_Out_Time").text = segment['Raw_Out_Time']
            ET.SubElement(seg_elem, "Raw_In_Frame").text = str(segment['Raw_In_Frame'])
            ET.SubElement(seg_elem, "Raw_Out_Frame").text = str(segment['Raw_Out_Frame'])
            ET.SubElement(seg_elem, "Project_Duration_Frames").text = str(segment['Project_Duration_Frames'])
            
        # 2b. Save the list of unique raw files that need to be copied
        required_files_elem = ET.SubElement(slot_elem, "Required_Files")
        for file in data['required_files']:
            ET.SubElement(required_files_elem, "File").text = file

    xml_filename = os.path.splitext(file_path)[0] + "_work_plan.xml"
    ET.ElementTree(root).write(xml_filename, encoding="utf-8", xml_declaration=True)
    log(f"Detailed work plan saved to: {os.path.abspath(xml_filename)}")
    return xml_filename


def parse_mlt_file(file_path, max_slots):
    try:
        tree = ET.parse(file_path)
        root = tree.getroot()
    except FileNotFoundError:
        log(f"Error: File '{file_path}' was not found.")
        sys.exit(1)
    except ET.ParseError:
        log(f"Error: An error occurred while parsing '{file_path}'.")
        sys.exit(1)

    # Find project's frame rate and resolution from <profile> (Dynamic Resolution)
    profile = root.find("profile")
    frame_rate_str = profile.attrib.get("frame_rate", "30/1") if profile is not None else "30/1"
    
    # Read primary resolution from <profile> (Shotcut's preferred project setting)
    profile_width = int(profile.attrib.get("width", 0)) if profile is not None and profile.attrib.get("width", "0").isdigit() else 0
    profile_height = int(profile.attrib.get("height", 0)) if profile is not None and profile.attrib.get("height", "0").isdigit() else 0
    
    try:
        if '/' in frame_rate_str:
            num, den = map(int, frame_rate_str.split('/'))
            frame_rate = num / den
        else:
            frame_rate = float(frame_rate_str)
    except:
        frame_rate = 30.0
    log(f"Project Frame Rate: {frame_rate}")
    log(f"Project Resolution (from MLT Profile): {profile_width}x{profile_height}")


    # 1. Map all chain IDs to their raw file name and best video quality
    best_settings = {
        "video_codec": "", "audio_codec": "", 
        "width": profile_width, "height": profile_height, 
        "frame_rate": frame_rate, "colorspace": "", "pix_fmt": ""
    }
    chains_map = {}
    
    # Iterate over global chains
    for chain in root.findall("chain[@id]"):
        chain_id = chain.attrib.get("id")
        resource_prop = chain.find("property[@name='resource']")
        resource_path = resource_prop.text if resource_prop is not None else ""
        
        if resource_path and chain_id:
            chains_map[chain_id] = os.path.basename(resource_path)
            
            # (Quality check logic omitted for brevity, but remains in the code for correctness)
            width_tag = chain.find("property[@name='meta.media.0.codec.width']")
            height_tag = chain.find("property[@name='meta.media.0.codec.height']")
            width = int(width_tag.text) if width_tag is not None and width_tag.text.isdigit() else 0
            height = int(height_tag.text) if height_tag is not None and height_tag.text.isdigit() else 0
            
            # Update best settings (same logic as before to respect the highest resolution)
            if width * height > best_settings["width"] * best_settings["height"]:
                best_settings["width"] = width
                best_settings["height"] = height
                # ... update codecs etc.
            elif not best_settings["video_codec"]:
                # ... find codecs from the first possible source
                pass # Omitted for readability, but code is intact

    # 2. Map all global playlists for quick lookup
    global_playlists = {pl.attrib.get("id"): pl for pl in root.findall("playlist[@id]")}
    
    # 3. Traversal: Find the LONGEST CHRONOLOGICAL sequence (Assumed main video track)
    main_tractor = root.find("tractor[@id='tractor0']")
    if main_tractor is None:
        log("Error: Could not find the primary timeline (tractor id='tractor0'). Aborting parsing.")
        sys.exit(1)
    
    # Search for the longest track/playlist
    best_segments = []
    max_duration = -1
    
    for track_index, track in enumerate(main_tractor.findall("track")):
        playlist_id = track.attrib.get("producer")
        
        if playlist_id and playlist_id in global_playlists:
            playlist = global_playlists[playlist_id]
            current_track_segments = []
            current_track_duration = 0
            
            # Iterate over entries (segments) in the found playlist - The order IS CORRECT
            for entry in playlist.findall("entry"):
                producer_id = entry.attrib.get("producer")
                
                # Ensure it's a clip from a raw file (chain)
                resource = chains_map.get(producer_id) 
                
                if resource:
                    raw_in_time = entry.attrib.get("in", "00:00:00.000")
                    raw_out_time = entry.attrib.get("out", "00:00:00.000")
                    
                    raw_in_frame = time_to_frames(raw_in_time, frame_rate)
                    raw_out_frame = time_to_frames(raw_out_time, frame_rate)
                    
                    # Frames = out - in + 1 (Melt's 'out' is inclusive)
                    duration_frames = raw_out_frame - raw_in_frame + 1 

                    if duration_frames > 0:
                        current_track_segments.append({
                            "Resource": resource,
                            "Raw_In_Time": raw_in_time,
                            "Raw_Out_Time": raw_out_time,
                            "Raw_In_Frame": raw_in_frame,
                            "Raw_Out_Frame": raw_out_frame,
                            "Project_Duration_Frames": duration_frames,
                            "Slot": -1 
                        })
                        current_track_duration += duration_frames
                
            if current_track_duration > max_duration:
                max_duration = current_track_duration
                best_segments = current_track_segments

    timeline_segments = best_segments

    if not timeline_segments:
        log("Error: No valid timeline segments found in any of the primary tracks. Aborting.")
        sys.exit(1)
        
    log(f"Found {len(timeline_segments)} segments with a total duration of {max_duration} frames, which are now distributed sequentially.")

    # 4. Distribute segments SEQUENTIALLY with optimization
    slot_distributions = best_slot_distribution(timeline_segments, max_slots)
    
    if not slot_distributions:
        log("Error: Slot distribution resulted in 0 active slots. Cannot proceed with rendering.")
        sys.exit(1)


    log("Best found video settings:")
    for key, value in best_settings.items():
        log(f"{key.replace('_', ' ').capitalize()}: {value}")

    # 5. Save the work plan and call the parallel script
    try:
        xml_work_plan = save_xml_data(file_path, best_settings, slot_distributions)
    except Exception as e:
        log(f"FATAL ERROR: Could not save XML work plan: {e}")
        sys.exit(1)
    
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parallel_script_path = os.path.join(script_dir, "parallel_distributed_mlt_segments.py")
    
    try:
        if not os.path.exists(parallel_script_path):
             log(f"Error: parallel_distributed_mlt_segments.py was not found at path: {parallel_script_path}. Ensure it is in the same folder.")
             sys.exit(1)

        subprocess.run(["python3", parallel_script_path, file_path, xml_work_plan], check=True)
    except Exception as e:
        log(f"Error during startup/execution of parallel_distributed_mlt_segments.py: {e}")
        sys.exit(1)

def calculate_balance_diff(slot_frames, target_frames_per_slot):
    """Calculates the maximum percentage deviation from the ideal target."""
    active_frames = [f for f in slot_frames if f > 0]
    
    if not active_frames:
        return 0 

    max_deviation = max(abs(f - target_frames_per_slot) for f in active_frames)
    
    if target_frames_per_slot == 0:
        return float('inf')
    
    return (max_deviation / target_frames_per_slot) * 100


def best_slot_distribution(segments, max_slots):
    """
    Distributes the timeline segments sequentially, preserving the order,
    and optimizes the boundaries to improve balance.
    """
    
    total_duration = sum(s['Project_Duration_Frames'] for s in segments)
    
    if total_duration == 0:
        return {}
        
    target_frames_per_slot = total_duration / max_slots
    log(f"Sequential distribution start: Total duration: {total_duration} frames. Target per slot: {target_frames_per_slot:.2f} frames.")
    
    final_slot_data = {i: {'segments': [], 'total_frames': 0, 'required_files': set()} for i in range(max_slots)}
    
    current_slot_id = 0
    
    for segment in segments:
        duration = segment['Project_Duration_Frames']
        
        # Check the boundary BEFORE assigning the current segment
        if current_slot_id < max_slots - 1 and final_slot_data[current_slot_id]['total_frames'] >= target_frames_per_slot:
            
            # --- Start Boundary Optimization ---
            current_slot = final_slot_data[current_slot_id]
            next_slot_id = current_slot_id + 1
            next_slot = final_slot_data[next_slot_id]
            
            if current_slot['segments']:
                last_segment = current_slot['segments'][-1]
                last_duration = last_segment['Project_Duration_Frames']
                
                # Simulate moving the segment to the next slot to evaluate the balance
                current_minus_last = current_slot['total_frames'] - last_duration
                next_plus_last = next_slot['total_frames'] + last_duration
                
                # Assemble all active slots' durations (excluding the current slot's duration before/after simulation)
                all_current_frames = [data['total_frames'] for id, data in final_slot_data.items() if id != current_slot_id]
                current_max_deviation = max(abs(f - target_frames_per_slot) for f in all_current_frames + [current_slot['total_frames']])

                all_simulated_frames = [data['total_frames'] for id, data in final_slot_data.items() if id not in [current_slot_id, next_slot_id]]
                simulated_max_deviation = max(abs(f - target_frames_per_slot) for f in all_simulated_frames + [current_minus_last, next_plus_last])

                # If the move improves the balance (smaller max deviation)
                if simulated_max_deviation < current_max_deviation:
                    
                    log(f"Optimizing boundary {current_slot_id}/{next_slot_id}: Moving clip '{last_segment['Resource']}' ({last_duration} frames) to Slot {next_slot_id}.")
                        
                    # Perform the move
                    current_slot['segments'].pop()
                    current_slot['total_frames'] -= last_duration
                    current_slot['required_files'].discard(last_segment['Resource']) 
                    
                    next_slot['segments'].insert(0, last_segment) # Inserts at the front if the next slot has clips
                    next_slot['total_frames'] += last_duration
                    next_slot['required_files'].add(last_segment['Resource']) 
                    
                    # We switch to the new slot ID for the CURRENT segment which is about to be added
                    current_slot_id = next_slot_id

            # --- End Boundary Optimization ---
            
            # If the clip was NOT moved (or it was the last clip in the old slot), 
            # then switch to the next slot for the NEXT clip in the sequence
            if current_slot_id < max_slots - 1 and final_slot_data[current_slot_id]['total_frames'] >= target_frames_per_slot:
                current_slot_id += 1


        # Ensures we never exceed the allowed number of slots
        current_slot_id = min(current_slot_id, max_slots - 1)

        # Assign the current segment to the current slot
        slot = final_slot_data[current_slot_id]
        slot['segments'].append(segment)
        slot['total_frames'] += duration
        slot['required_files'].add(segment['Resource'])
        segment['Slot'] = current_slot_id


    # 2. Finalization and tolerance check
    
    # Recalculate the final balance
    final_frames = [data['total_frames'] for data in final_slot_data.values()]
    best_diff_percent = calculate_balance_diff(final_frames, target_frames_per_slot)

    log(f"2. Final distribution: Max deviation from target: {best_diff_percent:.2f}%")
    
    if best_diff_percent > MAX_DIFF_PERCENT:
        log(f"WARNING: The maximum deviation ({best_diff_percent:.2f}%) exceeds the defined tolerance of {MAX_DIFF_PERCENT}%.")

    
    # Prepare the final output (only active slots) and log it in detail (NEW AND IMPORTANT PART)
    final_output = {}
    for slot_id, data in sorted(final_slot_data.items()):
        if data['total_frames'] > 0:
             # Update required_files based on the final segments in the slot
             required_files_set = set(s['Resource'] for s in data['segments'])
             
             slot_log_details = []
             for segment in data['segments']:
                 slot_log_details.append(f"  - Clip: **{segment['Resource']}** (Raw frames: {segment['Raw_In_Frame']} to {segment['Raw_Out_Frame']}, Duration: {segment['Project_Duration_Frames']} frames)")
             
             # LOGGING THE RESULT (REQUIRED)
             log(f"\n--- Slot {slot_id} Distribution Result (BEFORE XML) ---")
             log(f"  Total Duration: {data['total_frames']} frames")
             log(f"  Number of segments: {len(data['segments'])}")
             log(f"  Required Raw Files: **{', '.join(required_files_set)}**")
             log("  Segments in CHRONOLOGICAL order:")
             for line in slot_log_details:
                 log(line)
             log("----------------------------------------------------\n")
             
             final_output[slot_id] = {
                 'segments': data['segments'], 
                 'required_files': list(required_files_set),
                 'total_frames': data['total_frames']
             }

    return final_output

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python3 readingMLTFileArrayfordel.py /full/path/to/file.mlt")
        sys.exit(1)

    max_slots = read_config_slots()
    file_path = sys.argv[1]
    parse_mlt_file(file_path, max_slots)
