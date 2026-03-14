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
import time
import subprocess
import tkinter as tk
from tkinter import filedialog
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from data_io import log

VERSION = "0.9.0.0"

def wait_for_file_ready(file_path):
    """Wait until the file is no longer locked."""
    while True:
        try:
            with open(file_path, "rb"):
                break
        except IOError:
            log(f"⏳ Waiting for file to be ready: {file_path}")
            time.sleep(1)

class MLTHandler(FileSystemEventHandler):
    """Monitors the creation of .mlt files."""
    def __init__(self, callback):
        self.callback = callback

    def on_created(self, event):
        if event.src_path.endswith(".mlt"):
            wait_for_file_ready(event.src_path)
            log(f"[+] MLT project detected: {event.src_path}")
            self.callback(event.src_path)

def choose_project_folder():
    """Let the user choose a folder to monitor.

    Tries the native zenity dialog first (full double-click support on Linux/GNOME).
    Falls back to the Tkinter dialog if zenity is not available.
    """
    # Native GNOME dialog — double-click navigation works correctly
    try:
        result = subprocess.run(
            ["zenity", "--file-selection", "--directory",
             "--title", f"Select Project Folder (V. {VERSION})"],
            capture_output=True, text=True
        )
        folder = result.stdout.strip()
        if folder:
            return folder
        if result.returncode == 0:
            log("❌ No folder selected.")
        return None
    except FileNotFoundError:
        pass  # zenity not installed — fall through to Tkinter

    # Fallback: Tkinter dialog (double-click may not work on all Linux setups)
    root = tk.Tk()
    root.withdraw()
    folder = filedialog.askdirectory(title=f"Select Project Folder (V. {VERSION})")
    root.destroy()
    if not folder:
        log("❌ No folder selected.")
        return None
    return folder

def on_mlt_detected(mlt_path):
    """Process a discovered .mlt file sequentially."""
    try:
        log(f"🔍 Starting processing of: {mlt_path}")

        # Find the directory where this script is located
        script_dir = os.path.dirname(os.path.abspath(__file__))

        # Use exactly the same Python version that is running this script
        python_exe = sys.executable

        # Find sub-programs in the same directory
        reading_script = os.path.join(script_dir, "readingMLTFileArrayfordel.py")

        # 1. Run readingMLTFileArrayfordel.py with the MLT path as argument
        log(f"▶️ Running: {reading_script} {mlt_path}")
        subprocess.run([python_exe, reading_script, mlt_path], check=True)
        log("✅ readingMLTFileArrayfordel.py finished.")

        log(f"🏁 Full processing of {mlt_path} completed.")

    except subprocess.CalledProcessError as e:
        log(f"❌ Error during sub-program execution: {e}")
    except Exception as e:
        log(f"❌ Unexpected error: {e}")

def main():
    """Starts folder monitoring and runs the workflow."""
    project_folder = choose_project_folder()
    if not project_folder:
        return

    observer = Observer()
    observer.schedule(MLTHandler(on_mlt_detected), path=project_folder, recursive=False)
    observer.start()
    log(f"👀 Monitoring started in folder: {project_folder}")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log("🛑 Monitoring stopped by the user.")
        observer.stop()
    observer.join()

if __name__ == "__main__":
    main()
