# Installation Guide — MLT Cluster Render v0.9.0.0

## Overview

This guide covers everything needed to set up the MLT Cluster Render system on a manager machine and one or more remote render nodes.

The system runs on any **Debian-based Linux distribution** — Ubuntu 22.04 and 24.04 are the primary tested platforms, but Debian, Linux Mint, Pop!_OS, and other apt-based distributions are expected to work without modification, as all dependencies are available through standard apt repositories and the `.deb` package is self-contained.

> **Note:** Although the core logic is written in Python, the system is not portable to Windows or macOS. Several components are Linux/Debian-specific: `apt`/`dpkg` for package management, AppImage extraction, GNU `time` (`/usr/bin/time -f`) for render timing, `LD_LIBRARY_PATH` for library isolation, and `zenity` for the folder dialog. These are not available or behave differently on other operating systems.

---

## Prerequisites

### Manager machine (desktop)

The manager must be a **desktop installation** with a graphical environment, as it runs the GUI file watcher and Shotcut. Ubuntu Desktop 22.04 or 24.04 is recommended, but any Debian-based desktop distribution with Python 3.10+ should work.

- **Python 3.10+**
- **python3-tk** (for the GUI file watcher)
- **Shotcut** installed, with the `melt` command available on `$PATH`
- **openssh-client** — for SSH and SCP communication with the render nodes:
  ```bash
  sudo apt install openssh-client sshpass
  ```

### Render nodes (servers)

Render nodes do **not** require a desktop environment. Any Debian-based server distribution is sufficient — Ubuntu Server 22.04 or 24.04 is recommended, but Debian stable and similar distributions work equally well.

Each render node requires:

- **openssh-server** installed and running — this must be done manually before running `install.py`, as the installer itself communicates via SSH:
  ```bash
  sudo apt install openssh-server
  sudo systemctl enable ssh
  sudo systemctl start ssh
  ```
- A user account with the **same username** as on the manager machine
- **Password-based SSH authentication** enabled (the installer uses `sshpass`)

### All machines

- A common **username** across manager and all nodes
- Connected to the same local network

---

## Dependency Reference

The following table summarises what must be present on each type of machine. The installer handles everything except `openssh-server` on the nodes (which must be installed manually before running `install.py`).

| Package | Manager | Nodes | Notes |
|---|---|---|---|
| `melt-ffmpeg` (.deb) | Yes | Yes | Provides the `melt` and `ffmpeg` commands |
| `libsox-fmt-all` | Yes | Yes | Audio codec support required by melt |
| `libopengl0` | Yes | Yes | Required by melt |
| `libegl1` | Yes | Yes | Required by melt |
| `time` (`/usr/bin/time`) | Yes | Yes | Used for render time measurement |
| `python3-watchdog` | Yes | No | Required by the GUI file watcher |
| `python3-tk` | Yes | No | Required by the GUI file watcher |
| `openssh-client` | Yes | No | SSH and SCP communication with nodes |
| `sshpass` | Yes | No | Password-based SSH authentication during install |
| `openssh-server` | No | Yes | Must be installed manually before running `install.py` |
| `dpkg-deb` | Build machine only | — | Required to run `create_deb.sh` |

---

## Building the .deb Package with create_deb.sh

Before running the installer you need a `.deb` package containing the `melt` and `ffmpeg` binaries.

`create_deb.sh` takes a **Shotcut AppImage** as input, extracts `melt`, `ffmpeg`, and all required libraries from it, and packages them into a Debian package suitable for installation on all machines in the cluster.

### Requirements for create_deb.sh

- A Shotcut AppImage (e.g. `Shotcut-231210-x86_64.AppImage`) — download from [shotcut.org](https://www.shotcut.org/)
- `dpkg-deb` must be available: `sudo apt install dpkg`
- The script must be run on the same architecture (x86_64) as the target machines

### Usage

```bash
chmod +x create_deb.sh
./create_deb.sh Shotcut-231210-x86_64.AppImage
```

The script:
1. Extracts the AppImage into a temporary `squashfs-root/` directory
2. Reads the version from the AppImage's embedded `appdata.xml` (falls back to the filename, then prompts)
3. Creates wrapper scripts in `/usr/bin` so that `melt` and `ffmpeg` are available as ordinary system commands
4. Builds a file named `melt-ffmpeg_<version>_amd64.deb` in the current directory
5. Cleans up all temporary files

The resulting `.deb` file is the package you pass to `install.py`.

### Library isolation — how it works

The package installs `melt` and `ffmpeg` to `/opt/melt-ffmpeg/` — not to the standard system locations. Two wrapper scripts are placed in `/usr/bin/`:

```bash
#!/bin/bash
export LD_LIBRARY_PATH=/opt/melt-ffmpeg/usr/lib:$LD_LIBRARY_PATH
exec /opt/melt-ffmpeg/usr/bin/melt "$@"
```

The wrapper sets `LD_LIBRARY_PATH` to point to Shotcut's own bundled libraries **every time `melt` or `ffmpeg` is called** — not once at install time. This has several important consequences:

- The binaries always use Shotcut's own libraries, never the system's — no conflicts with other installed packages, regardless of what else is on the machine
- No environment variables are set permanently on the system. Nothing needs to be configured after installation, and nothing is lost after a reboot
- The same `.deb` works on any Debian/Ubuntu-based system — the bundled libraries make it self-contained
- During the **performance test** (`install.py test`) and during **normal render jobs**, the behaviour is identical — the wrapper is always invoked transparently when `melt` is called

This means the cluster render engine can coexist safely with any other version of `melt`, `ffmpeg`, or multimedia libraries that may already be installed on the same machine.

---

## Getting the Project Files

Clone the repository on the manager machine:

```bash
git clone https://codeberg.org/ubunturikard/Make_ClusterProcessing_for_Shotcut
cd Make_ClusterProcessing_for_Shotcut
chmod +x *.py *.sh
```

The `chmod +x` step makes all scripts directly executable. All Python files already contain a `#!/usr/bin/env python3` shebang, so after this step you can run them as `./install.py` instead of `python3 install.py`.

If `git` is not installed:

```bash
sudo apt install git
```

---

## Running the Installer

Place the `.deb` package in the project directory, then run:

```bash
./install.py <package_name.deb> test|no_test
```

### Modes

| Command | What it does |
|---|---|
| `./install.py melt-ffmpeg_26.2.26_amd64.deb no_test` | Install without performance test |
| `./install.py melt-ffmpeg_26.2.26_amd64.deb test` | Install and run full performance test |
| `./install.py only_test` | Run performance test only (requires existing config) |

### What the installer does

1. Scans the local network for reachable SSH hosts
2. Prompts you to select which machines to include as render nodes
3. Asks for the shared SSH username and password
4. Generates an SSH key pair (if one does not already exist) and copies the public key to each node using `ssh-copy-id` — after this step, no password is needed for SSH connections
5. Installs the `.deb` package and all dependencies on the manager and all selected nodes:
   - `melt-ffmpeg` (the render engine)
   - `libsox-fmt-all`, `libopengl0`, `libegl1` (melt dependencies)
   - `python3-watchdog` (for the file watcher — tried via `apt` first, falls back to `pip3 install watchdog --break-system-packages` on Ubuntu 24+)
   - `time` (`/usr/bin/time`, required for render timing)
6. Saves a configuration file at `~/.ssh_autologin_config.json`
7. Optionally runs the performance test

The installer handles package downgrades automatically — if a newer version of `melt-ffmpeg` is already installed on a node, it will be replaced without error.

---

## Performance Test

The performance test measures render speed and network throughput for each node and calibrates the load balancer. It must be run before the cluster can distribute work efficiently.

```bash
./install.py only_test
```

Or pass `test` during installation:

```bash
./install.py melt-ffmpeg_26.2.26_amd64.deb test
```

### Test file requirements

The test requires a representative video file. It should reflect the codec mix of your actual projects — if your projects contain both h264 and MJPEG material, the test file should contain both. A test file that only contains one codec type will produce inaccurate calibration for the other.

See the README for guidance on creating a suitable test file using `melt`.

### Localhost role

At the start of each test run you will be asked whether localhost should act as a **worker** (renders its share of the project) or a **manager** (coordinates only). This choice is saved to config and used for all subsequent render jobs until you run the test again.

---

## Configuration File

After installation, configuration is stored at:

```
~/.ssh_autologin_config.json
```

This file contains the list of render nodes, measured performance factors, network speeds, and the localhost role. It is updated automatically each time the performance test runs.

---

## Project Files

All project files must be kept in the same directory. After cloning the repository, they are already in place — no manual copying is needed:

```
install.py
test_performance.py
create_shell_execute.py
readingMLTFileArrayfordel.py
dynamic_mlt_balancer.py
parallel_distributed_mlt_segments.py
GUI_Watch_for_mlt_files.py
data_io.py
```

---

## Firewall

If a firewall is active, ensure that **port 22 (SSH)** is open on all render nodes:

```bash
sudo ufw allow ssh
```

---

## Known Issues and Limitations

### 1. Performance test codec is hardcoded to 1080p h264

The codec arguments used in `test_performance.py` are hardcoded:

```
vcodec=libx264 vb=8000k acodec=aac ab=128k movflags=+faststart s=1920x1080
```

This assumes 1080p h264 output. If your actual projects use a different resolution or output codec, the render speed measured during the test will not accurately reflect real-world rendering times, and the load balancer will distribute work unevenly. Always create a test file that matches the codec and resolution of your actual projects.

### 2. Barrier timeout of 120 seconds

In `parallel_distributed_mlt_segments.py`, all render threads synchronise at a barrier before starting. The barrier timeout is 120 seconds. If any node takes more than 120 seconds to become ready — for example, due to a slow file transfer on a congested network — the barrier will break and the entire render job will fail with a `BrokenBarrierError`. On fast Gigabit networks this is not a problem, but on slow or congested links the timeout may need to be increased manually in the source.

### 3. Analytical balancer complexity

The analytical search in `dynamic_mlt_balancer.py` tries all combinations of file-boundary split points across N slots. The complexity is O(G^(N-1)) where G is the number of distinct source files and N is the number of slots. This is fast for projects with under ~40 source files and clusters of fewer than 8 nodes, but may slow down noticeably beyond those limits. Very large projects with many source files and many nodes may see a noticeable delay during the balancing step.

### 4. Remote render commands use shell=True

The `render_remote_segment` function in `parallel_distributed_mlt_segments.py` constructs SSH commands as shell strings and executes them with `shell=True`. This is required by the current design (compound SSH+cd command). Passwords are never included in these strings — authentication relies entirely on key-based SSH auth, which is set up automatically by the installer. There is no security concern in normal use, but the pattern is noted here for auditing purposes.

### 5. MLT parser assumes tractor id='tractor0'

The MLT parser in `readingMLTFileArrayfordel.py` locates the main timeline by looking for `<tractor id='tractor0'>`. All MLT files exported from Shotcut use this structure. However, MLT files generated by other tools (or by hand) may use a different tractor ID. If the parser cannot find `tractor0`, it will log an error and abort. There is no workaround other than editing the MLT file to rename the main tractor.

### 6. Active debug log line in data_io.py

A debug log line is present and active in `data_io.py`:

```python
log(f"DEBUG: Slot {slot_id} successfully loaded {len(slot_data['segments'])} segments.")
```

This line runs during every render job and produces output in `jobhandler.log` and on the console. It does not affect correctness. It will be removed in a future release.

### 7. create_deb.sh requires a Shotcut AppImage

`create_deb.sh` takes a complete Shotcut AppImage as its only input. It does not work with pre-extracted binaries or an existing Shotcut installation. You must have a Shotcut AppImage file (e.g. `Shotcut-231210-x86_64.AppImage`) available locally before running the script. The AppImage is extracted in a temporary `squashfs-root/` directory and cleaned up automatically after the `.deb` is built.

### 8. python3-watchdog installation on Ubuntu 24+

On Ubuntu 24.04, `python3-watchdog` is not always available in the standard apt repositories. The installer tries `apt` first and falls back to `pip3 install watchdog --break-system-packages` if apt fails. The `--break-system-packages` flag is required on Ubuntu 24+ because pip is restricted by default. This fallback is handled automatically, but if both methods fail (for example, due to proxy restrictions or a locked pip environment), the installation will abort with an error.

### 9. SSH key-based authentication is set up automatically

The installer uses `ssh-keygen` to create a 4096-bit RSA key pair (if one does not already exist) and `ssh-copy-id` to push the public key to each node. This requires that password-based SSH authentication is enabled on the nodes at the time of installation. After the key is installed, all subsequent SSH connections (including all render-time file transfers) use key-based authentication only. The password is never stored or transmitted by the render scripts.

### 10. All source files must be present on the manager machine

At render time, the manager copies only the source video files needed for each node's assigned segment. All source files referenced in the MLT project must therefore be accessible on the manager machine at the paths recorded in the MLT file. Files that are missing or have been moved since the project was saved will cause the render job to abort with a `FileNotFoundError`.
