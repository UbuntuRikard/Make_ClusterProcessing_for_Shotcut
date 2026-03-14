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
import os
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
import time
from typing import List, Dict, Any, Tuple

# --- IMPORT CENTRALIZED UTILITIES ---
try:
    from data_io import (
        log,
        read_xml_data,
        get_mlt_path,
        get_xml_work_plan_path,
        read_config,
        read_include_localhost,
    )
except ImportError:
    def log(message):
        print(f"[ERROR: EXECUTOR] data_io import failed: {message}", file=sys.stderr)
    log("FATAL: Could not import data_io.py. Check file location and permissions.")
    raise

# Global variable for thread synchronisation (Barrier)
barrier = None

# ----------------------------------------------------
# --- CONNECTION LOGIC ---
# ----------------------------------------------------

def test_all_connections(clients, username):
    """Tests the connection to all remote hosts and returns only those that work."""
    if not username:
        log("Warning: Username is not configured. Only localhost will be used.")
        return []
        
    log("Testing connections to all remote machines...")
    failed_hosts = []
    
    # Run test only for remote hosts
    remote_clients = [c for c in clients if not is_localhost(c)]
    
    for client in remote_clients: 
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
            
    working_clients = [c for c in remote_clients if c not in failed_hosts]
    
    if failed_hosts:
        log(f"The following remote machines COULD NOT connect: {', '.join(failed_hosts)}. Continuing with the rest.")
    
    return working_clients

def is_localhost(client):
    """Checks if the client is localhost."""
    return client in ["localhost", "127.0.0.1"] or client == os.uname().nodename


# ----------------------------------------------------
# --- RENDERING AND I/O LOGIC ---
# ----------------------------------------------------

def get_codec_args(config):
    """Generates melt codec arguments."""
    try:
        # Safely convert frame_rate (it is a string/int/float in the config dict)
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
    vcodec = video_map.get(config.get("video_codec"), "libx264")
    acodec = audio_map.get(config.get("audio_codec"), "aac")
    
    width = config.get("width", "1920") 
    height = config.get("height", "1080")

    return [
        f"vcodec={vcodec}",
        f"acodec={acodec}",
        "vb=4000k", "ab=128k", "movflags=+faststart", f"r={frame_rate}",
        f"width={width}", f"height={height}"
    ]

def distribute_required_files(project_path, mlt_path, required_files, client_host, username):
    """Copies only the necessary MLT file and raw video files to the remote host."""
    remote_base = f"{username}@{client_host}:~/mlt_project/"
    mlt_name = os.path.basename(mlt_path)
    log(f"Preparing to copy necessary files to {client_host}")

    try:
        # 1. Create remote folder and delete old content
        # Uses a single SSH command to reduce overhead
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
                subprocess.run(["scp", local_path, remote_base], check=True)  
            else:
                error_msg = f"FATAL ERROR: Required file '{file_name}' was NOT found locally in {project_path}. Cannot proceed."
                log(error_msg)
                raise FileNotFoundError(error_msg)  
        return True
    except subprocess.CalledProcessError as e:
        log(f"Error during SSH/SCP to {client_host} (Exit code: {e.returncode}). Rendering cannot proceed.")
        return False
    except FileNotFoundError as e:
        log(f"Error during file preparation for {client_host}: {e}")
        return False
    except Exception as e:
        log(f"Unexpected error during file transfer to {client_host}: {e}")
        return False

def retrieve_log(client_host, username, segment_name, local_dir):
    """Retrieves the log file from the remote host."""
    remote_log = f"{username}@{client_host}:~/mlt_project/render_log_{segment_name}.txt"
    local_log = os.path.join(local_dir, f"render_log_{segment_name}.txt")
    try:
        subprocess.run(["scp", remote_log, local_log], check=False) # check=False, as the log may not exist
        log(f"Log file for {segment_name} retrieved from {client_host} to {local_log}.")
    except Exception as e:
        log(f"Error retrieving log from {client_host}: {e}")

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
        # shell=True is necessary as we run a compound string via SSH
        subprocess.run(melt_command, shell=True, check=True) 
        log(f"Rendering of {segment_name} on {client_host} completed.")
    except Exception as e:
        log(f"Error during rendering of {segment_name} on {client_host}. Retrieving log file for troubleshooting.")
        retrieve_log(client_host, username, segment_name, os.getcwd())  
        raise  # Re-raise so the thread fails

def retrieve_segment(client_host, username, segment_name, local_dir):
    """Retrieves the finished segment from the remote host."""
    remote_file = f"{username}@{client_host}:~/mlt_project/{segment_name}.mp4"
    local_file = os.path.join(local_dir, f"{segment_name}.mp4")

    # Check if the file exists, and retrieve the log REGARDLESS
    retrieve_log(client_host, username, segment_name, local_dir)
    
    # Check if the file exists BEFORE scp
    test_cmd = ["ssh", f"{username}@{client_host}", f"test -f ~/mlt_project/{segment_name}.mp4"]
    test_result = subprocess.run(test_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    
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
        subprocess.run(f"ssh {username}@{client_host} rm -rf ~/mlt_project", shell=True, check=False)
        log(f"Cleanup completed on {client_host}.")
    except Exception as e:
        log(f"Error during cleanup on {client_host}: {e}")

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
        raise  # Re-raise so the thread fails

# ----------------------------------------------------
# --- SLOT JOB PROCESSOR (process_slot_job) ---
# ----------------------------------------------------

def process_slot_job(
    job_data: Dict[str, Any], 
    project_dir: str, 
    mlt_path: str, 
    xml_path: str, 
    client: str, 
    username: str, 
    video_config: Dict[str, Any],
    slot_barrier: threading.Barrier
) -> Tuple[bool, str]:
    """
    Handles the execution of a single slot's rendering job, now fully implemented
    with the necessary logic from the original code.
    """
    slot_id = job_data.get('slot_id')
    segments_data = job_data['segments']
    required_files = job_data.get('required_files', [])
    
    if not segments_data:
        log(f"WARNING: Slot {slot_id} has no segments to process.")
        return (False, "No segments in slot.")

    # Get the overall start/end frames for the slot
    start_frame = job_data['start_frame']
    end_frame = job_data['end_frame']
    segment_name = f"segment_{slot_id}"
    local_file = None

    log(f"Slot {slot_id} ({start_frame}-{end_frame}) is assigned to {client}.")

    try:
        # Wait for all threads to be ready
        log(f"Slot {slot_id} is waiting for all threads to be ready...")
        slot_barrier.wait() 

        if is_localhost(client):
            log(f"Running rendering LOCALLY for slot {slot_id}. Skipping file copying.")
            # Use project_dir as output_dir
            render_local_segment(mlt_path, start_frame, end_frame, segment_name, video_config, project_dir)
            local_file = os.path.join(project_dir, f"{segment_name}.mp4")
        else:
            log(f"Running rendering REMOTELY for slot {slot_id} on {client}.")
            
            # 1. Distribute files
            if not distribute_required_files(project_dir, mlt_path, required_files, client, username):
                raise RuntimeError("File distribution failed, cancelling rendering.")

            # 2. Render remotely
            render_remote_segment(client, username, os.path.basename(mlt_path), start_frame, end_frame, segment_name, video_config)
            
            # 3. Retrieve segment
            local_file = retrieve_segment(client, username, segment_name, project_dir)
            
            # 4. Clean up
            cleanup_remote(client, username)

        if local_file and os.path.exists(local_file):
            return (True, local_file)
        else:
            log(f"ERROR: Rendering for slot {slot_id} failed, or output file was not found.")
            return (False, "Output file not found after rendering.")

    except threading.BrokenBarrierError:
        log(f"Slot {slot_id} could not wait for the other threads (timeout). Shutting down.")
        return (False, "Barrier timeout.")
    except Exception as e:
        log(f"FATAL ERROR in slot {slot_id} on {client}: {e}")
        if not is_localhost(client):
            cleanup_remote(client, username)
        return (False, f"Processing failed due to unhandled exception: {e}")


# ----------------------------------------------------
# --- ENTRY POINT (execute_work_plan) ---
# ----------------------------------------------------

def execute_work_plan():
    """
    Module entry point. Reads the balanced work plan and orchestrates the
    parallel processing of segments across all available slots (local and remote).
    """
    global barrier
    
    # 1. GET GLOBAL PATHS AND VALIDATE
    try:
        mlt_path = get_mlt_path()
        xml_path = get_xml_work_plan_path()
    except Exception as e:
        log(f"FATAL ERROR: Could not retrieve MLT or XML paths using data_io global functions: {e}.")
        raise

    log(f"INFO: Starting parallel execution from module mode. XML plan: {xml_path}")

    if not mlt_path or not xml_path or not os.path.exists(mlt_path) or not os.path.exists(xml_path):
        log("FATAL ERROR: One or more required paths are missing or files do not exist.")
        raise FileNotFoundError("MLT or XML work plan file path not set or file not found.")

    # 2. READ BALANCED DATA FROM XML
    try:
        work_plan_data = read_xml_data(xml_path)
    except Exception as e:
        log(f"FATAL ERROR: Could not read XML work plan: {e}")
        raise

    if not work_plan_data or not work_plan_data.get('slot_distributions'):
        log("FATAL ERROR: Work plan data is empty or missing slot distributions.")
        raise ValueError("Invalid or empty work plan data.")

    # Get VideoConfig, needed for melt calls
    video_config = work_plan_data.get('config', {})
    
    # 3. JOB PREPARATION AND EXECUTION
    slot_distributions = work_plan_data['slot_distributions']
    
    slot_jobs = []
    # Sort slots by ID and construct the job list with start/end frames
    for slot_id, data in sorted(slot_distributions.items()):
        if data.get('duration_frames', 0) > 0:
             slot_jobs.append({
                 'slot_id': slot_id,
                 'segments': data['segments'],
                 'required_files': data['required_files'],
                 # Add frames directly from XML reading, as they are the overall start/end for the slot
                 'start_frame': data['start_frame'],
                 'end_frame': data['end_frame'],
             })
        else:
             log(f"WARNING: Slot {slot_id} is empty and will be skipped.")
             
    num_active_jobs = len(slot_jobs)
    log(f"INFO: Prepared {num_active_jobs} active slots for parallel processing.")

    if num_active_jobs == 0:
        log("INFO: No active slots to process. Exiting gracefully.")
        return

    # --- Client/host handling ---
    username, configured_hosts = read_config()
    working_clients = test_all_connections(configured_hosts, username)
    
    # Add localhost as first slot – unless it is manager only
    include_localhost = read_include_localhost()
    if include_localhost:
        all_clients = ["localhost"] + working_clients
    else:
        all_clients = working_clients
        log("🖥️  Localhost is running as manager – excluded from rendering.")
    
    # Map slots to available hosts using modulo
    slot_client_map = {job['slot_id']: all_clients[job['slot_id'] % len(all_clients)] for job in slot_jobs}
    log(f"Mapping {num_active_jobs} slots to {len(all_clients)} available resources: {all_clients}")
    
    # Create the Barrier. The number of waiting threads must equal the number of active jobs.
    barrier = threading.Barrier(num_active_jobs, timeout=120) 

    # List to hold the paths to the final rendered segment files
    segment_files = []
    project_dir = os.path.abspath(os.path.dirname(mlt_path))
    
    # Use ThreadPoolExecutor for concurrent job submission
    with ThreadPoolExecutor(max_workers=num_active_jobs) as executor:
        futures = [
            executor.submit(
                process_slot_job, 
                job, 
                project_dir, 
                mlt_path, 
                xml_path,
                slot_client_map[job['slot_id']], 
                username, 
                video_config,
                barrier
            ) 
            for job in slot_jobs
        ]
        
        for future in futures:
            success, result = future.result()
            if success:
                segment_files.append(result)

    # 4. FINAL CONCATENATION
    # Ensure segment_files is sorted by Slot ID before concatenation
    try:
        segment_files.sort(key=lambda x: int(os.path.basename(x).split('_')[1].split('.')[0]))
    except Exception as e:
        log(f"WARNING: Could not reliably sort segment files before concatenation: {e}")
        
    
    if len(segment_files) == num_active_jobs: 
        output_file = os.path.join(project_dir, "final_output.mp4")
        log("INFO: All segments finished. Starting concatenation...")
        # Assumes concat_segments is defined in this file or imported/available
        # Ensure it is present.
        try:
            concat_segments(segment_files, output_file)
            log(f"SUCCESS: Final file saved to: {os.path.abspath(output_file)}")
        except NameError:
             log(f"FATAL ERROR: Concatenation function (concat_segments) is missing!")
             raise
        except Exception as e:
            log(f"FATAL ERROR during concatenation: {e}")
            raise
    else:
        log(f"ERROR: Rendering failed for {num_active_jobs - len(segment_files)} out of {num_active_jobs} slots. Concatenation is not possible.")
        raise RuntimeError("Parallel execution failed on one or more slots.")

# --- concat_segments (Concatenates finished segments using FFmpeg) ---
# Ensure the FFmpeg concatenation function is present.
def concat_segments(segment_files, output_file):
    """Concatenates the finished segments in the correct order using FFmpeg."""
    if not segment_files:
        log("No segments to concatenate. Aborting.")
        return
        
    list_file = output_file + "_list.txt"
    try:
        with open(list_file, "w") as f:
            for seg in segment_files:
                f.write(f"file '{os.path.abspath(seg)}'\n")  
        
        log(f"Concatenating {len(segment_files)} segments to {output_file}...")
        cmd = [
            "ffmpeg", "-loglevel", "warning", "-f", "concat", "-safe", "0",
            "-i", list_file, "-c", "copy", "-y", output_file  
        ]
        
        subprocess.run(cmd, check=True)
        os.remove(list_file)
        log("Concatenation completed.")
    except subprocess.CalledProcessError as e:
        log(f"FATAL ERROR during concatenation with FFmpeg (Exit code: {e.returncode}).")
        raise
    except Exception as e:
        log(f"FATAL ERROR during concatenation: {e}")
        raise
        
# --- if __name__ == "__main__": block is intentionally removed for module usage ---
