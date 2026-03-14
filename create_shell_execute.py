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
import sys
import os
print("Hello from the generator")
def create_shell_execute(mlt_name, remote_output, codec_args_str, remote_tmp, script_path="execute.sh"):
    """
    Generates the execute.sh script with the remote rendering command.

    Args:
        mlt_name (str): The name of the MLT file.
        remote_output (str): The name of the output MP4 file.
        codec_args_str (str): The string of melt codec arguments.
        remote_tmp (str): The path to the temporary directory on the remote machine.
        script_path (str): The local path where the script will be created.
    
    Returns:
        str: The local path of the created script.
    """
    
    script_content = f"""#!/bin/sh
# Change to the project directory
cd {remote_tmp}

# Execute melt, using /usr/bin/time to capture elapsed real time (%e).
# The time output is directed to STDERR, which is captured by 2>&1 
# and redirected into render_log.txt along with melt's output.
/usr/bin/time -f '%e' melt {mlt_name} -consumer avformat:{remote_output} {codec_args_str} > render_log.txt 2>&1

# Check if the elapsed real time (a floating-point number) was successfully logged.
# If /usr/bin/time successfully executed, a number will be in the log file.
# grep checks for a float/integer pattern in the log file.
if grep -qE '[0-9]+[.][0-9]*' render_log.txt; then
    # Measurement successful: Overwrite the potentially misleading exit code (like 127) 
    # from melt and return success (0) to the calling Python script.
    exit 0
else
    # Measurement failed (no time logged): This indicates a genuine setup/command failure.
    # Return exit code 1 to ensure the Python script reports an error.
    exit 1
fi
"""
    try:
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(script_content)
        
        # Make the script executable locally for transfer
        os.chmod(script_path, 0o755)
        
        return script_path
        
    except Exception as e:
        # In a real scenario, this would be logged properly
        print(f"FATAL ERROR creating shell script: {e}")
        return None

if __name__ == "__main__":
    if len(sys.argv) < 5 or len(sys.argv) > 6:
        print("Usage: python3 create_shell_execute.py <mlt_name> <remote_output> <codec_args_str> <remote_tmp> [script_path]")
        sys.exit(1)
        
    mlt_name, remote_output, codec_args_str, remote_tmp = sys.argv[1:5]
    script_path = sys.argv[5] if len(sys.argv) == 6 else "execute.sh"
    
    created_path = create_shell_execute(mlt_name, remote_output, codec_args_str, remote_tmp, script_path)
    if created_path:
        print(f"Successfully created executable script: {created_path}")
