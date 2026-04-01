# Distributed MLT Rendering Project

This project is developed based on my idea (Rikard Svenningsen) and should be seen as a "proof of concept." The project is designed for Debian-based distributions, such as Ubuntu or Mint.

I did not write the code myself; it was created with Google Gemini AI as the executing programmer. I did not write a single line of code. The AI generated the code based on my guidance—from the initial idea to instructions on how each part should function.

The program is run from the terminal. It handles setup and installation of necessary files and can be used on multiple computers, provided they are on the same network. It has been tested with one master computer (Desktop) and two slave computers set up as headless servers.

## Requirements for Setup
For the setup to work, all machines must:

- Have the same username and password.
- Have SSH installed and the SSH server running.
- Be configured for auto-login to avoid the need for passwords during operation.

🛡️ **SSH Security Clarification for Setup**

The install.py script correctly and securely utilizes SSH key-based authentication (ssh-copy-id) to establish passwordless access between the master and slave machines.
Therefore, the requirement for auto-login mentioned in the documentation refers to the automated, secure connection provided by SSH keys, NOT the permanent operating system (OS) auto-login.
You do not need to enable OS-level auto-login for security reasons, as the key-based SSH setup handles all necessary password-free operations for the cluster. This is the industry-standard and recommended method for automating processes in a secure cluster environment.

## Installation
Run `install.py`, which requires `melt-ffmpeg_250329_amd64.deb` to distribute the necessary program files to remote machines. Both files must be in the same directory. The programs in this `.deb` package are derived from `shotcut.AppImage`. The technique for creating this package is not described here.

```bash
./install.py
melt-ffmpeg_250329_amd64.deb
```

After installation, the program can be run. Although it is executed from the command line, it is not a command-line tool in the traditional sense.

```bash
./GUI_Watch_for_mlt_files.py
```

## How It Works
Once started, the program monitors a user-selected folder. It could have been designed to run in the background, but its primary purpose is to demonstrate whether distributed rendering is feasible—and this project proves that it is. Raw video files for the project must be placed in the monitored folder.

For production use, some modifications would be needed to enable background operation, but that is not the goal here.

## Project Files
1. **`melt-ffmpeg_250329_amd64.deb`**: A `.deb` package derived from `shotcut.AppImage`, allowing for standard installation and uninstallation.
2. **`install.py`**: Installs the `.deb` package and all dependencies. It also sets up remote machines and the desktop, creating a list on the desktop containing the username and remote IPs for distributed processing.
3. **`GUI_Watch_for_mlt_files.py`**: The main program. It can be placed anywhere. It monitors the selected project folder for new `.mlt` project files. It must run on the desktop, and files 4 and 5 must be in the same location as the main program.
4. **`readingMLTFileArrayfordel.py`**: Reads the `.mlt` project file and distributes the project tasks evenly among all clients (remote and desktop) so they finish at approximately the same time.
5. **`parallel_distributed_mlt_segments.py`**: Handles the project and parallel distribution (based on point 4) to all machines. It concludes by combining all segments into a single video file that can be played with, e.g., VLC.

## Log Files
Two log files are created in the directory from which the program is run:
- `jobhandler.log`
- `mlt_render_log.txt`

These files are not overwritten on subsequent runs.
---
# ⚠️ Project Migration Notice

This repository has been permanently moved to Codeberg.org and will no longer receive updates or maintenance on GitHub.

**New Location:** [[Codeberg.org](https://codeberg.org)](https://codeberg.org/ubunturikard/Make_ClusterProcessing_for_Shotcut)

**Important:**
- All future development will continue on Codeberg
- This GitHub repository is now archived and read-only
- No pull requests or issues will be monitored here
- Please report issues and contribute to the project on Codeberg

Thank you for your understanding and continued support!

---
### Note
It is not certain whether this method will handle all advanced projects from Shotcut. The tested project files include raw video files and standard timeline edits as one would do in Shotcut. Some combinations may not work, but the project has been tested with a cluster of 3 computers and 16 AVI video files. It has not been tested with other file types, but there is no reason to believe it wouldn’t work if it functions in Shotcut.
