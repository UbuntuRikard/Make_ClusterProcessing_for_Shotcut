#!/usr/bin/env python3
# -*- coding: utf-8 -*-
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
import os
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
import time

barrier = None

def log(msg):
    """Writes log messages to both the console and a log file."""
    from datetime import datetime
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    message = f"[{timestamp}] {msg}"
    try:
        print(message)
    except UnicodeEncodeError:
        print(message.encode("ascii", errors="ignore").decode())
    with open("mlt_render_log.txt", "a", encoding="utf-8") as f:
        f.write(message + "\n")

def read_config():
    """Reads configuration and returns the username and remote hosts."""
    config_path = os.path.expanduser("~/.ssh_autologin_config.json")
    try:
        with open(config_path, "r") as f:
            config = json.load(f)
            return config.get("username"), config.get("hosts", [])
    except Exception as e:
        log(f"Could not read the configuration file: {e}")
        # We don't exit here, as we can continue with localhost only
        return None, []

def test_all_connections(clients, username):
    """Tests the connection to all remote hosts and returns only those that work."""
    if not username:
        log("Warning: Username is not configured. Only localhost will be used.")
        return []
        
    log("Testing connections to all remote machines...")
    failed_hosts = []
    for client in clients: 
        try:
            log(f"Testing connection to {client}...")
            # check=True and timeout ensures a robust test
            subprocess.run(["ssh", f"{username}@{client}", "echo Connection successful"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=5)
            log(f"Connection to {client} confirmed.")
        except subprocess.TimeoutExpired:
            log(f"Timeout during connection test to {client}. Removing from the list.")
            failed_hosts.append(client)
        except Exception as e:
            log(f"Error during connection test to {client}: {e}. Removing from the list.")
            failed_hosts.append(client)
    
    working_clients = [c for c in clients if c not in failed_hosts]
    
    if failed_hosts:
        log(f"The following remote machines COULD NOT connect: {', '.join(failed_hosts)}. Continuing with the rest.")
    
    return working_clients

def parse_work_plan(xml_path):
    """Reads the new detailed XML work plan."""
    try:
        tree = ET.parse(xml_path)
    except Exception as e:
        log(f"ERROR: Could not parse the XML work plan {xml_path}: {e}")
        return None, None

    root = tree.getroot()

    video_config = {}
    vk = root.find("VideoConfig")
    if vk is not None:
        for tag in vk:
            video_config[tag.tag] = tag.text

    slot_data = {}
    slots_elem = root.find("Slots")
    if slots_elem is not None:
        for slot_elem in slots_elem.findall("Slot"):
            slot_id = int(slot_elem.attrib.get("ID"))
            
            start_frame_elem = slot_elem.find("Start_Frame")
            end_frame_elem = slot_elem.find("End_Frame")
            
            start_frame = int(start_frame_elem.text) if start_frame_elem is not None else 0
            end_frame = int(end_frame_elem.text) if end_frame_elem is not None else 0
            
            required_files_elem = slot_elem.find("Required_Files")
            required_files = [f.text for f in required_files_elem.findall("File")] if required_files_elem is not None else []

            slot_data[slot_id] = {
                "start_frame": start_frame,
                "end_frame": end_frame,
                "required_files": required_files,
            }

    return video_config, slot_data

def get_codec_args(config):
    """Generates melt codec arguments."""
    try:
        frame_rate = int(float(config.get("frame_rate", "30")))
    except:
        frame_rate = 30
        
    video_map = {
        "h264": "libx264",
        "hevc": "libx265"
    }
    audio_map = {
        "aac": "aac",
        "mp3": "libmp3lame"
    }
    # Use default values as fallback
    vcodec = video_map.get(config.get("video_codec"), "libx264")
    acodec = audio_map.get(config.get("audio_codec"), "aac")
    
    # Retrieve width and height from VideoConfig (which are the dynamically read values from MLT <profile>)
    width = config.get("width", "1920") 
    height = config.get("height", "1080")

    return [
        f"vcodec={vcodec}",
        f"acodec={acodec}",
        "vb=4000k", "ab=128k", "movflags=+faststart", f"r={frame_rate}",
        f"width={width}", f"height={height}" # Ensures correct output resolution
    ]

def distribute_required_files(project_path, mlt_path, required_files, client_host, username):
    """Copies only the necessary MLT file and raw video files to the remote host."""
    remote_base = f"{username}@{client_host}:~/mlt_project/"
    mlt_name = os.path.basename(mlt_path)
    log(f"Preparing to copy necessary files to {client_host}")

    try:
        # 1. Create remote folder and delete old content
        subprocess.run(["ssh", f"{username}@{client_host}", "rm -rf ~/mlt_project && mkdir -p ~/mlt_project"], check=True)
        log(f"Remote folder created on {client_host}")
        
        # 2. Copy the MLT file (it is ALWAYS necessary)
        subprocess.run(["scp", mlt_path, remote_base], check=True)
        log(f"Copied MLT file: {mlt_name}")

        # 3. Copy the REQUIRED raw files
        for file_name in required_files:
            local_path = os.path.join(project_path, file_name)
            if os.path.isfile(local_path):
                log(f"Copying REQUIRED raw file: {file_name}")
                # check=True ensures we get an error if the scp command fails (Corrected for robustness)
                subprocess.run(["scp", local_path, remote_base], check=True) 
            else:
                error_msg = f"FATAL ERROR: Required file '{file_name}' was NOT found locally in {project_path}. Cannot proceed."
                log(error_msg)
                # Raise an error to stop the thread, so the slot fails.
                raise FileNotFoundError(error_msg) 
        return True
    except subprocess.CalledProcessError as e:
        log(f"Error during SSH/SCP to {client_host} (Exit code: {e.returncode}). Rendering cannot proceed.")
        # Return False so process_slot can handle cleanup
        return False
    except FileNotFoundError as e:
        log(f"Error during file preparation for {client_host}: {e}")
        return False
    except Exception as e:
        log(f"Unexpected error during file transfer to {client_host}: {e}")
        return False

def render_remote_segment(client_host, username, mlt_name, start_frame, end_frame, segment_name, config):
    """Performs rendering on a remote host."""
    remote_tmp = "$HOME/mlt_project"
    segment_output_file = f"{segment_name}.mp4"
    remote_log = f"{remote_tmp}/render_log_{segment_name}.txt"
    codec_args_str = " ".join(get_codec_args(config)) 

    # Uses 'sh -c' to ensure cd and melt are run sequentially on the remote
    melt_command = (
        f"ssh {username}@{client_host} \"cd {remote_tmp} && melt {mlt_name} "
        f"in={start_frame} out={end_frame} -consumer avformat:{segment_output_file} {codec_args_str} > {remote_log} 2>&1\""
    )

    log(f"Remote melt command ({segment_name}) to {client_host}")
    try:
        subprocess.run(melt_command, shell=True, check=True)
        log(f"Rendering of {segment_name} on {client_host} completed.")
    except Exception as e:
        log(f"Error during rendering of {segment_name} on {client_host}. Retrieving log file for troubleshooting.")
        retrieve_log(client_host, username, segment_name, os.getcwd()) 
        raise # Raises error so the process_slot thread fails

def retrieve_log(client_host, username, segment_name, local_dir):
    """Retrieves the log file from the remote host."""
    remote_log = f"{username}@{client_host}:~/mlt_project/render_log_{segment_name}.txt"
    local_log = os.path.join(local_dir, f"render_log_{segment_name}.txt")
    try:
        subprocess.run(["scp", remote_log, local_log], check=True)
        log(f"Log file for {segment_name} retrieved from {client_host} to {local_log}.")
    except Exception as e:
        log(f"Error retrieving log from {client_host}: {e}")

def retrieve_segment(client_host, username, segment_name, local_dir):
    """Retrieves the finished segment from the remote host."""
    remote_file = f"{username}@{client_host}:~/mlt_project/{segment_name}.mp4"
    local_file = os.path.join(local_dir, f"{segment_name}.mp4")

    # Checks if the file exists BEFORE scp
    test_cmd = ["ssh", f"{username}@{client_host}", f"test -f ~/mlt_project/{segment_name}.mp4"]
    test_result = subprocess.run(test_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    
    # Retrieve the log REGARDLESS
    retrieve_log(client_host, username, segment_name, local_dir)
    
    if test_result.returncode != 0:
        log(f"Warning: {segment_name}.mp4 was NOT found on {client_host} after rendering. Check the log file.")
        return None

    try:
        subprocess.run(["scp", remote_file, local_file], check=True)
        log(f"Segment {segment_name} retrieved from {client_host}.")
    except Exception as e:
        log(f"Error retrieving segment from {client_host}: {e}")
        return None

    return local_file

def cleanup_remote(client_host, username):
    """Cleans up the remote host."""
    try:
        subprocess.run(f"ssh {username}@{client_host} rm -rf ~/mlt_project", shell=True, check=True)
        log(f"Cleanup completed on {client_host}.")
    except Exception as e:
        log(f"Error during cleanup on {client_host}: {e}")

def is_localhost(client):
    """Checks if the client is localhost."""
    return client in ["localhost", "127.0.0.1"] or client == os.uname().nodename

def render_local_segment(mlt_path, start_frame, end_frame, segment_name, config, output_dir):
    """Performs rendering locally."""
    codec_args_str = " ".join(get_codec_args(config)) 
    output_file = os.path.join(output_dir, f"{segment_name}.mp4")
    log_file = os.path.join(output_dir, f"render_log_{segment_name}.txt")

    melt_command = (
        f"melt {mlt_path} in={start_frame} out={end_frame} "
        f"-consumer avformat:{output_file} {codec_args_str} > {log_file} 2>&1"
    )
    log(f"Local melt command ({segment_name})")
    try:
        subprocess.run(melt_command, shell=True, check=True)
        log(f"Local rendering of {segment_name} completed.")
    except Exception as e:
        log(f"Error during local rendering of {segment_name}. See {log_file} for details.")
        raise # Raises error so the process_slot thread fails

def concat_segments(segment_files, output_file):
    """Concatenates the finished segments in the correct order."""
    
    if not segment_files:
        log("No segments to concatenate. Aborting.")
        return
        
    try:
        # The segments are named segment_0.mp4, segment_1.mp4, etc. Sorting ensures chronological order.
        segment_files.sort(key=lambda x: int(os.path.basename(x).split('_')[1].split('.')[0]))
    except Exception as e:
        log(f"Error during sorting of segments: {e}. Continuing with unsorted list.")

    list_file = output_file + "_list.txt"
    with open(list_file, "w") as f:
        for seg in segment_files:
            f.write(f"file '{os.path.abspath(seg)}'\n") 
    
    log(f"Concatenating {len(segment_files)} segments to {output_file}...")
    cmd = [
        "ffmpeg", "-loglevel", "warning", "-f", "concat", "-safe", "0",
        "-i", list_file, "-c", "copy", "-y", output_file 
    ]
    
    try:
        subprocess.run(cmd, check=True)
        os.remove(list_file)
        log("Concatenation completed.")
    except Exception as e:
        log(f"FATAL ERROR during concatenation with FFmpeg: {e}")

def process_segments_from_xml(mlt_path, xml_path, project_path, clients, username):
    video_config, slot_data = parse_work_plan(xml_path)
    
    if video_config is None or slot_data is None:
        log("Could not process work plan. Aborting.")
        return
        
    slot_ids = sorted(slot_data.keys())
    num_slots = len(slot_ids)
    
    if num_slots == 0:
        log("The work plan contains no slots. Aborting.")
        return

    global barrier
    # The barrier ensures that all hosts are ready BEFORE rendering starts on any of them
    barrier = threading.Barrier(num_slots, timeout=30) 

    working_clients = test_all_connections(clients, username)
    # Adds localhost as the first available slot (slot 0)
    all_clients = ["localhost"] + working_clients
    
    # Maps slots to available hosts using modulo
    slot_client_map = {slot_id: all_clients[slot_id % len(all_clients)] for slot_id in slot_ids}
    
    log(f"Mapping {num_slots} slots to {len(all_clients)} available resources: {all_clients}")


    def process_slot(slot_id, client):
        segment_name = f"segment_{slot_id}"
        slot_info = slot_data[slot_id]
        start, end = slot_info['start_frame'], slot_info['end_frame']
        required_files = slot_info['required_files']
        
        log(f"Slot {slot_id} ({start}-{end}) is assigned to {client}.")
        local_file = None
        
        try:
            log(f"Slot {slot_id} is waiting for all threads to be ready...")
            barrier.wait() 

            if is_localhost(client):
                log(f"Running rendering LOCALLY for slot {slot_id}. Skipping file copying.")
                render_local_segment(mlt_path, start, end, segment_name, video_config, project_path)
                local_file = os.path.join(project_path, f"{segment_name}.mp4")
            else:
                log(f"Running rendering REMOTELY for slot {slot_id} on {client}.")
                
                # If file distribution fails, the function returns False, and we go to the 'except' block
                if not distribute_required_files(project_path, mlt_path, required_files, client, username):
                    raise RuntimeError("File distribution failed, cancelling rendering.")

                render_remote_segment(client, username, os.path.basename(mlt_path), start, end, segment_name, video_config)
                local_file = retrieve_segment(client, username, segment_name, project_path)
                cleanup_remote(client, username)

            return local_file
        except threading.BrokenBarrierError:
            log(f"Slot {slot_id} could not wait for the other threads (timeout). Shutting down.")
            return None
        except Exception as e:
            log(f"FATAL ERROR in slot {slot_id} on {client}: {e}")
            if not is_localhost(client):
                cleanup_remote(client, username)
            return None # Return None, indicating a failed slot

    segment_files = []
    # We use max_workers = num_slots, as we only want one thread per assigned slot.
    with ThreadPoolExecutor(max_workers=num_slots) as executor:
        futures = []
        for slot_id in slot_ids:
            client = slot_client_map[slot_id]
            futures.append(executor.submit(process_slot, slot_id, client))

        for future in futures:
            result = future.result()
            if result:
                segment_files.append(result)

    if len(segment_files) == num_slots:
        output_file = os.path.join(project_path, "final_output.mp4")
        log("All segments finished. Starting concatenation...")
        concat_segments(segment_files, output_file)
        log(f"Success! Final file saved to: {os.path.abspath(output_file)}")
    else:
        log(f"Rendering failed for {num_slots - len(segment_files)} out of {num_slots} slots. Concatenation is not possible.")

def main():
    args = sys.argv[1:]
    # Argument 1: MLT file, Argument 2: XML work plan
    if len(args) != 2:
        print("Usage: python3 parallel_distributed_mlt_segments.py <mlt_file> <xml_work_plan>")
        exit(1)

    mlt_path, xml_path = args[0], args[1]

    if not os.path.exists(mlt_path) or not os.path.exists(xml_path):
        log("One or more specified files do not exist.")
        exit(1)

    project_path = os.path.abspath(os.path.dirname(mlt_path))
    if not os.path.isdir(project_path):
        log(f"Error: Project folder '{project_path}' does not exist.")
        exit(1)

    username, clients = read_config()

    log(f"Starting distributed processing of: {mlt_path} based on XML: {xml_path}")
    process_segments_from_xml(mlt_path, xml_path, project_path, clients, username)

if __name__ == "__main__":
    main()
