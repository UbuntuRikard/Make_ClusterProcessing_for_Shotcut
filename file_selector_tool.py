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
import sys

# Define common video extensions for filtering (case-insensitive check is done later)
VIDEO_EXTENSIONS = [
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".ts", ".flv", ".wmv"
]

def _select_single_file_interactive(prompt, required_extensions):
    """
    Internal function for interactive text-based file selector for a single file.
    
    Args:
        prompt (str): Description of the file being selected.
        required_extensions (list or str): List of file extensions to look for.
                                          Only files matching these extensions 
                                          (case-insensitively) will be selectable.

    Returns:
        str: The full path to the selected file, or None if cancelled.
    """
    
    current_path = os.path.expanduser("~")
    
    # Pre-process the required extensions into a lowercase list once.
    # 1. Ensure the input is treated as a list.
    if isinstance(required_extensions, str):
        required_extensions = [required_extensions]
        
    # 2. Filter out empty or None values and convert to lowercase.
    required_extensions_lower = [ext.lower() for ext in required_extensions if ext]
    
    # NOTE: The previous workaround logic for ['.mp4'] is removed, allowing 
    #       proper filtering using the provided required_extensions_lower list.
        
    # Flag to determine if we need to check extensions at all.
    check_extensions = bool(required_extensions_lower)
        
    print(f"\n--- 🖱️ Interactive File Selector ---")
    print(f"**Target File**: {prompt}")
    
    # Display ALL if no extensions are required, otherwise list the required ones.
    ext_display = ", ".join(required_extensions_lower) if required_extensions_lower else "ALL FILES (No filter)"
    print(f"**Required Extensions**: {ext_display}")

    while True:
        try:
            # 1. List directory contents and filter
            contents = sorted(os.listdir(current_path))
            
            dirs = []
            files = []
            other_files = []
            
            # Iterate and categorize files
            for c in contents:
                # Skip hidden files
                if c.startswith('.'):
                    continue
                
                # IMPORTANT: Use the full path for os.path operations
                full_path = os.path.join(current_path, c)
                
                if os.path.isdir(full_path):
                    dirs.append(c)
                elif os.path.isfile(full_path):
                    is_match = False
                    
                    if not check_extensions:
                        # If no extensions are required, ALL files are selectable.
                        is_match = True
                    else:
                        # If extensions ARE required, check for a case-insensitive match.
                        filename_lower = c.lower()
                        # This check handles both uppercase and lowercase file extensions
                        if any(filename_lower.endswith(required_ext) for required_ext in required_extensions_lower):
                            is_match = True
                            
                    if is_match:
                        files.append(c)
                    else:
                        other_files.append(c)
            
            # 2. Build Selection Menu
            menu = []
            menu.append(("..", "DIR", "Go up a directory")) 
            
            for d in dirs:
                menu.append((d, "DIR", ""))
            
            for f in files:
                menu.append((f, "FILE", "✅ Selectable"))
            
            # Only show 'Wrong type' files if extensions were actually required
            if check_extensions:
                for o in other_files:
                    menu.append((o, "OTHER", "❌ Wrong type"))

            print(f"\n➡️ Current Directory: {current_path}")
            
            if len(menu) == 1:
                print("🚫 Directory is empty. Type '0' or 'up' to go back.")
            
            # 3. Print Menu
            for i, (name, type, status) in enumerate(menu):
                if name == "..":
                    print(f" [0] {name}/")
                elif type == "DIR":
                    print(f" [{i}] {name}/")
                elif type == "FILE":
                    print(f" [{i}] {name} {status}")
                else: 
                    # This only happens if check_extensions is True
                    print(f" [-] {name} {status}")

            # 4. Get User Input
            user_input = input("\nEnter number to navigate/select, 'up', or 'q' to quit: ").strip().lower()

            if user_input in ('q', 'quit'):
                print("Selection cancelled.")
                return None
            
            if user_input in ('up', '0'):
                new_path = os.path.abspath(os.path.join(current_path, '..'))
                if new_path != current_path:
                    current_path = new_path
                continue

            # 5. Process numbered selection
            try:
                index = int(user_input)
                
                if index == 0:
                    new_path = os.path.abspath(os.path.join(current_path, '..'))
                    if new_path != current_path:
                        current_path = new_path
                    continue
                    
                if index < 1 or index >= len(menu):
                    print("❌ Invalid number. Please choose from the list.")
                    continue
                
                selected_name, selected_type, _ = menu[index]
                selected_path = os.path.join(current_path, selected_name)

                if selected_type == "DIR":
                    current_path = selected_path
                elif selected_type == "FILE":
                    # Confirmation/Final Selection
                    confirm = input(f"Confirm selection '{selected_path}' (Y/n)? ").strip().lower()
                    if confirm in ('y', ''):
                        return selected_path
                    else:
                        print("Selection cancelled. Stay in current directory.")
                elif selected_type == "OTHER":
                    # This message is only possible if check_extensions was True
                    print(f"❌ '{selected_name}' cannot be selected. It is not a required file type.")

            except ValueError:
                print("❌ Invalid input. Please enter a number or command ('up', 'q').")

        except FileNotFoundError:
            print(f"❌ Directory not found: {current_path}. Returning to home directory.")
            current_path = os.path.expanduser("~")
        except Exception as e:
            print(f"An unexpected error occurred: {e}")
            return None


def select_mlt_and_video_interactive():
    """
    Public entry point. Guides the user through selecting the MLT file and then the video file
    with one unified function call sequence.
    
    Returns:
        tuple: (mlt_path, video_path) or (None, None) if the user cancels.
    """
    
    # 1. MLT file selection (requires .mlt extension)
    mlt_path = _select_single_file_interactive(
        "MLT test project file", [".mlt"]
    )
    if mlt_path is None:
        return None, None
        
    # 2. Video file selection (now uses the comprehensive list of video extensions)
    print("\n---------------------------------------------------------")
    print("Now selecting the Video file (Only common video types are allowed).")
    print("---------------------------------------------------------")
    video_path = _select_single_file_interactive(
        "Test Video file used in the MLT", VIDEO_EXTENSIONS
    )
    if video_path is None:
        return None, None
        
    return mlt_path, video_path
