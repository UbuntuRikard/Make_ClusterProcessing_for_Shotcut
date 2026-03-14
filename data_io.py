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
# data_io.py

import xml.etree.ElementTree as ET
import os
import time
import json
import sys
from typing import Dict, Any, List, Union, Tuple 

# --- GLOBAL STATE VARIABLES ---
_GLOBAL_MLT_PATH = None
_GLOBAL_XML_PATH = None

# --- GLOBAL GETTER/SETTER FUNCTIONS ---
def set_mlt_path(path: str):
    """Sets the global path for the MLT file."""
    global _GLOBAL_MLT_PATH
    _GLOBAL_MLT_PATH = path

def get_mlt_path() -> str:
    """Gets the global path for the MLT file."""
    if _GLOBAL_MLT_PATH is None:
        raise ValueError("MLT path is not globally set. Check readingMLTFileArrayfordel.py initialization.")
    return _GLOBAL_MLT_PATH

def set_xml_work_plan_path(path: str):
    """Sets the global path for the XML work plan file."""
    global _GLOBAL_XML_PATH
    _GLOBAL_XML_PATH = path

def get_xml_work_plan_path() -> str:
    """Gets the global path for the XML work plan file."""
    if _GLOBAL_XML_PATH is None:
        raise ValueError("XML work plan path is not globally set. Check readingMLTFileArrayfordel.py initialization.")
    return _GLOBAL_XML_PATH

# --- LOGGING CONFIGURATION ---
_LOG_FILE      = "jobhandler.log"
_PERF_LOG_FILE = "performance_test_v2.log"
_MAX_LOG_SIZE  = 1_048_576   # 1 MB per log file before rotation
_MAX_LOG_FILES = 10          # keep at most 10 rotated copies

def _rotate_log(log_file: str) -> None:
    """Rotate log_file when it exceeds _MAX_LOG_SIZE. Keeps up to _MAX_LOG_FILES old copies."""
    try:
        if not os.path.exists(log_file) or os.path.getsize(log_file) < _MAX_LOG_SIZE:
            return
        oldest = f"{log_file}.{_MAX_LOG_FILES}"
        if os.path.exists(oldest):
            os.remove(oldest)
        for i in range(_MAX_LOG_FILES - 1, 0, -1):
            src = f"{log_file}.{i}"
            dst = f"{log_file}.{i + 1}"
            if os.path.exists(src):
                os.rename(src, dst)
        os.rename(log_file, f"{log_file}.1")
    except Exception as e:
        print(f"FATAL LOG ROTATION ERROR: {e}")

def log(message: str) -> None:
    """Writes log messages to both the console and jobhandler.log (with rotation)."""
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    log_message = f"[{timestamp}] {message}"
    print(log_message)
    try:
        _rotate_log(_LOG_FILE)
        with open(_LOG_FILE, "a", encoding="utf-8") as logfile:
            logfile.write(log_message + "\n")
    except Exception as e:
        print(f"FATAL LOGGING ERROR: Could not write to {_LOG_FILE}: {e}")

def log_performance(message: str) -> None:
    """Writes performance test messages to both the console and performance_test_v2.log (with rotation)."""
    from datetime import datetime
    timestamp = datetime.now().strftime("%H:%M:%S")
    log_message = f"[{timestamp}] {message}"
    print(log_message)
    try:
        _rotate_log(_PERF_LOG_FILE)
        with open(_PERF_LOG_FILE, "a", encoding="utf-8") as logfile:
            logfile.write(log_message + "\n")
    except Exception as e:
        print(f"FATAL LOGGING ERROR: Could not write to {_PERF_LOG_FILE}: {e}")

def read_config() -> tuple:
    """Reads the configuration file and returns (username, hosts)."""
    config_path = os.path.expanduser("~/.ssh_autologin_config.json")
    try:
        with open(config_path, "r") as f:
            config = json.load(f)
            hosts = [h.get("host", h) if isinstance(h, dict) else h for h in config.get("hosts", [])]
            return config.get("username"), hosts
    except Exception as e:
        log(f"Could not read the configuration file: {e}")
        return None, []

def read_include_localhost() -> bool:
    """Reads include_localhost from config. Default: True."""
    config_path = os.path.expanduser("~/.ssh_autologin_config.json")
    try:
        with open(config_path, "r") as f:
            config = json.load(f)
            return config.get("include_localhost", True)
    except Exception:
        return True

# --- CONFIG AND SLOT READING ---
# Return type updated to include List[Dict[str, Any]] for the detailed factors.
def read_config_slots(return_factors: bool = False) -> Union[Tuple[int, str], Tuple[int, str, List[Dict[str, Any]]]]:
    """
    Reads the configuration file. Supports the 'return_factors' argument.
    Reads factors from the new 'factors' key in the JSON and ensures dynamic scaling.
    """
    config_path = os.path.expanduser("~/.ssh_autologin_config.json")
    default_max_slots = 1  # Default: 1 for localhost
    default_method = "frame"
    balancer_method = default_method
    
    # Default factors for localhost (used on error)
    ordered_factors: List[Dict[str, Any]] = [
        {
            "W_CPU_FPS": 1.0, 
            "W_NET_BPS": float('inf'),  # Infinite speed = zero cost
            "speed_MBps": 0.0,
            "host": "localhost"
        }
    ]
    max_slots = default_max_slots

    try:
        with open(config_path, "r") as f:
            config = json.load(f)
            
            # 1. Determine number of slots and host identifiers (localhost + all hosts in the list)
            hosts = config.get("hosts", []) 
            # Use the names found in 'factors' as identifiers:
            factors_data = config.get("factors", {}) 
            host_identifiers = list(factors_data.keys())
            
            # Sorting ensures 'localhost' is always Slot 0, followed by the others (in JSON order)
            # If 'hosts' list is empty, host_identifiers = ['localhost']
            host_identifiers = ["localhost"] + [h for h in hosts if h != "localhost"]
            # Ensures we only have unique identifiers based on the 'hosts' list
            
            max_slots = len(host_identifiers) 
            
            # 2. Read balancing method
            method_key = config.get("balancer_method", default_method).lower()
            balancer_method = method_key if method_key in ["dynamic", "frame"] else default_method
            
            log(f"Dynamic number of slots determined: {max_slots}. Selected Balancer Method: {balancer_method.upper()}")
            
            if return_factors:
                
                # 3. Read detailed factors and convert keys
                ordered_factors = []
                
                for host_id in host_identifiers:
                    host_factors = factors_data.get(host_id, {})
                    
                    # --- VALUE CONVERSION ---
                    
                    # W_CPU (Used as CPU Scaling Weight, W_CPU_FPS)
                    W_CPU_FPS = float(host_factors.get("W_CPU", 1.0))
                    
                    # W_NET (Used as Network Speed BPS, W_NET_BPS). Handles "inf" as string.
                    W_NET_BPS_raw = host_factors.get("W_NET", float('inf'))
                    W_NET_BPS = float('inf')
                    if isinstance(W_NET_BPS_raw, (int, float)):
                        W_NET_BPS = W_NET_BPS_raw
                    elif isinstance(W_NET_BPS_raw, str) and W_NET_BPS_raw.lower() == 'inf':
                         W_NET_BPS = float('inf')
                    
                    # speed_MBps (Reads the raw measurement. Handles 'null' or None)
                    speed_MBps_raw = host_factors.get("speed_MBps")
                    speed_MBps = float(speed_MBps_raw) if speed_MBps_raw is not None else 0.0
                    
                    ordered_factors.append({
                        "W_CPU_FPS": W_CPU_FPS,
                        "W_NET_BPS": W_NET_BPS,
                        "speed_MBps": speed_MBps,
                        "host": host_id
                    })
                    
                # Sanity check: Ensures we have the correct number of factors
                if len(ordered_factors) != max_slots:
                     log(f"ERROR: Mismatch between max_slots ({max_slots}) and generated factors ({len(ordered_factors)}). Falling back to 1 slot.")
                     # Fallback on mismatch
                     ordered_factors = [
                        {
                            "W_CPU_FPS": 1.0, 
                            "W_NET_BPS": float('inf'), 
                            "speed_MBps": 0.0,
                            "host": "localhost"
                        }
                    ]
                     max_slots = 1 
                     

    except Exception as e:
        log(f"Error reading configuration file: {e}. Using default {default_max_slots} slot and '{default_method}' method.")
        # If the file fails, keep default factors (localhost only)
        max_slots = len(ordered_factors)

    
    # Read include_localhost from config (default: True)
    include_localhost = True
    try:
        with open(config_path, "r") as f:
            _cfg = json.load(f)
            include_localhost = _cfg.get("include_localhost", True)
    except Exception:
        pass

    if return_factors:
        return max_slots, balancer_method, ordered_factors, include_localhost

    # Backwards compatibility: returns only 2 values if return_factors=False
    return max_slots, balancer_method

# --- FILE SIZE READING ---
def get_file_size(resource_full_path):
    """Attempts to get the size of the file in bytes. Returns 0 if not found or error."""
    try:
        return os.path.getsize(resource_full_path)
    except OSError as e:
        log(f"Warning: Could not get file size for '{resource_full_path}' (OSError). Assuming size is 0 bytes.")
        return 0
    except Exception as e:
        log(f"Warning: Could not get file size for '{resource_full_path}' (Unknown Error: {e}). Assuming size is 0 bytes.")
        return 0

# --- XML WRITING (WORK PLAN) ---
def save_xml_data(file_path, best_settings, slot_distributions, project_file_sizes):
    """Saves the detailed work plan to a new XML file."""
    root = ET.Element("MLTWorkPlan")

    video_elem = ET.SubElement(root, "VideoConfig")
    for key, value in best_settings.items():
        ET.SubElement(video_elem, key).text = str(value)
        
    sizes_elem = ET.Element("FileSizes")
    for filename, size in project_file_sizes.items():
        ET.SubElement(sizes_elem, "File", Name=filename).text = str(size)
    root.append(sizes_elem)

    slots_elem = ET.Element("Slots")
    root.append(slots_elem)
    
    total_project_duration = sum(data.get('total_frames', 0) for data in slot_distributions.values())
    ET.SubElement(slots_elem, "Total_Duration_Frames").text = str(total_project_duration)

    current_project_frame = 0
    
    for slot_id, data in sorted(slot_distributions.items()):
        slot_elem = ET.SubElement(slots_elem, "Slot", ID=str(slot_id))
        
        slot_duration = data.get('total_frames', 0)
        slot_start_frame = current_project_frame
        slot_end_frame = current_project_frame + slot_duration - 1
        
        if slot_duration > 0:
            current_project_frame = slot_end_frame + 1

        ET.SubElement(slot_elem, "Start_Frame").text = str(slot_start_frame)
        ET.SubElement(slot_elem, "End_Frame").text = str(slot_end_frame)
        ET.SubElement(slot_elem, "Duration_Frames").text = str(slot_duration)

        
        for segment in data['segments']:
            seg_elem = ET.SubElement(slot_elem, "Segment")
            ET.SubElement(seg_elem, "Resource").text = segment.get('Resource', 'N/A')
            ET.SubElement(seg_elem, "Raw_In_Time").text = segment['Raw_In_Time']
            ET.SubElement(seg_elem, "Raw_Out_Time").text = segment['Raw_Out_Time']
            ET.SubElement(seg_elem, "Raw_In_Frame").text = str(segment['Raw_In_Frame'])
            ET.SubElement(seg_elem, "Raw_Out_Frame").text = str(segment['Raw_Out_Frame'])
            ET.SubElement(seg_elem, "Duration_Frames").text = str(segment.get('Duration_Frames', 0)) 
            ET.SubElement(seg_elem, "Project_Duration_Frames").text = str(segment['Project_Duration_Frames'])
            
        required_files_elem = ET.SubElement(slot_elem, "Required_Files")
        for file in data.get('required_files', []):
            ET.SubElement(required_files_elem, "File").text = file

    xml_filename = os.path.splitext(file_path)[0] + "_work_plan.xml"
    
    tree = ET.ElementTree(root)
    tree.write(xml_filename, encoding="utf-8", xml_declaration=True)

    if len(slot_distributions) == 1 and 0 in slot_distributions:
        log(f"Initial raw work plan saved to: {os.path.abspath(xml_filename)}. Ready for balancing.")
    else:
        log(f"Final balanced work plan saved to: {os.path.abspath(xml_filename)}.")
        
    return xml_filename

# --- XML READING (WORK PLAN) - ROBUST PARSING WITH DEBUG LOG ---
def read_xml_data(xml_file_path) -> Dict[str, Any]:
    """Reads the MLT work plan XML file and ensures all numerical fields are cast correctly using robust methods."""
    if not os.path.exists(xml_file_path):
        log(f"Error: Work plan XML file not found at '{xml_file_path}'.")
        return {}
        
    try:
        tree = ET.parse(xml_file_path)
        root = tree.getroot()
    except ET.ParseError as e:
        log(f"Error parsing XML work plan '{xml_file_path}': {e}")
        return {}
        
    data = {
        "config": {},
        "file_sizes": {},
        "total_duration_frames": 0,
        "slot_distributions": {}
    }

    # Helper function for safe integer reading
    def get_int_value(elem, tag):
        node = elem.find(tag)
        if node is not None and node.text:
            try:
                text = node.text.strip()
                if text:
                    return int(text)
            except ValueError:
                pass 
        return 0

    # 1. Read Video Configuration
    config_elem = root.find("VideoConfig")
    if config_elem is not None:
        for prop in config_elem:
            text_value = prop.text
            tag = prop.tag
            
            if tag in ["width", "height", "max_slots", "total_frames"]: 
                data["config"][tag] = get_int_value(config_elem, tag)
            elif tag == "frame_rate":
                node = config_elem.find(tag)
                try:
                    data["config"][tag] = float(node.text.strip()) if node is not None and node.text else 30.0
                except (ValueError, AttributeError):
                    data["config"][tag] = 30.0
            else:
                data["config"][tag] = text_value
    
    # 2. Read Project File Sizes
    sizes_elem = root.find("FileSizes")
    if sizes_elem is not None:
        for file_elem in sizes_elem.findall("File"):
            filename = file_elem.attrib.get("Name")
            size = get_int_value(file_elem, ".") 
            data["file_sizes"][filename] = size
                
    # 3. Read Slot Distributions
    slots_elem = root.find("Slots")
    if slots_elem is not None:
        data["total_duration_frames"] = get_int_value(slots_elem, "Total_Duration_Frames")
        
        for slot_elem in slots_elem.findall("Slot"):
            slot_id_str = slot_elem.attrib.get("ID")
            try:
                slot_id = int(slot_id_str)
            except (ValueError, TypeError):
                continue

            # Slot frame data
            slot_data: Dict[str, Any] = {
                "start_frame": get_int_value(slot_elem, "Start_Frame"),
                "end_frame": get_int_value(slot_elem, "End_Frame"),
                "duration_frames": get_int_value(slot_elem, "Duration_Frames"),
                "segments": [],
                "required_files": []
            }

            # Segment data
            for seg_elem in slot_elem.findall("Segment"):
                try:
                    segment = {
                        "Resource": seg_elem.find("Resource").text if seg_elem.find("Resource") is not None else 'N/A',
                        "Raw_In_Time": seg_elem.find("Raw_In_Time").text,
                        "Raw_Out_Time": seg_elem.find("Raw_Out_Time").text,
                        "Raw_In_Frame": get_int_value(seg_elem, "Raw_In_Frame"),
                        "Raw_Out_Frame": get_int_value(seg_elem, "Raw_Out_Frame"),
                        "Duration_Frames": get_int_value(seg_elem, "Duration_Frames"), 
                        "Project_Duration_Frames": get_int_value(seg_elem, "Project_Duration_Frames"),
                    }
                    if segment["Project_Duration_Frames"] > 0:
                        slot_data["segments"].append(segment)
                    else:
                        log(f"Warning: Skipping segment in Slot {slot_id} with 0 Project_Duration_Frames.")
                except Exception as e:
                    log(f"Warning: Skipping corrupt segment in Slot {slot_id} due to processing error: {e}")
                    
            required_files_elem = slot_elem.find("Required_Files")
            if required_files_elem is not None:
                slot_data["required_files"] = [f.text for f in required_files_elem.findall("File") if f.text]

            data["slot_distributions"][slot_id] = slot_data
            
            # --- DEBUG LOG: COUNT LOADED SEGMENTS ---
            log(f"DEBUG: Slot {slot_id} successfully loaded {len(slot_data['segments'])} segments.")
            # ---------------------------------------------------
            
    log(f"Successfully read and parsed XML work plan from: {os.path.abspath(xml_file_path)}")
    return data
