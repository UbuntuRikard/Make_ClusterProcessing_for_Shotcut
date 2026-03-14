# Release Notes — MLT Cluster Render v0.9.0.0

**Release date:** March 2026
**Status:** Beta — suitable for testing and evaluation. Not recommended for production use without thorough testing on your specific hardware and project material.

---

## About this release

Version 0.9.0.0 is the second public beta of the MLT Cluster Render system. It provides automated distributed rendering of Shotcut MLT projects across multiple Linux machines over a local network, with dynamic load balancing based on measured hardware performance.

The system has been developed and tested on real projects and demonstrates consistent performance gains of 80–90% over single-machine rendering when nodes are appropriately configured. This release focuses on proving the concept and establishing a stable, well-calibrated pipeline.

---

## What's new in 0.9.0.0

### Core functionality
- Automated splitting of MLT projects into segments and distribution across render nodes
- Dynamic N-slot load balancer using analytical search over all possible file split combinations, giving near-optimal frame distribution for any number of nodes
- Parallel segment rendering via SSH with automatic file transfer and reassembly

### Performance testing and calibration
- Full performance test with configurable tolerance checking and multi-attempt averaging for both network speed and render time
- Separate step 1 (solo render baseline) and step 2 (full parallel test) — previous redundant step 2 (loaded render) removed, with `cpu_load_factor` now derived directly from step 1 and step 2 measurements
- Test results are averaged across all attempts, not just the last passing attempt, for greater reliability

### Localhost worker/manager mode
- Localhost can now be configured as either a **worker** (participates in rendering) or a **manager** (coordinates only, does not render)
- The choice is made interactively at the start of each performance test run and saved to config
- All components (balancer, parallel executor, performance test) respect this setting consistently

### Self-contained .deb package with library isolation
- `melt` and `ffmpeg` are installed to `/opt/melt-ffmpeg/` with wrapper scripts in `/usr/bin/` that set `LD_LIBRARY_PATH` to Shotcut's own bundled libraries at every invocation
- No environment variables are set permanently — the isolation is transparent and survives reboots without any configuration
- The package does not conflict with other versions of `melt`, `ffmpeg`, or multimedia libraries that may already be installed on the same machine
- The same `.deb` works on any Debian/Ubuntu-based system, making it suitable for deployment on heterogeneous clusters

### Installer improvements
- `--allow-downgrades` added to all apt install commands, preventing failures when installing over a newer package version
- `time` package (`/usr/bin/time`) added to the dependency list — absence of this package was a silent failure point on fresh installations
- Default `include_localhost: true` set at install time; role selection moved to the performance test

### Scalability
- System scales from 2 to N nodes without code changes — all slot counts, balancer combinations, and thread pools are derived dynamically from config
- Tested with 2 and 3 remote nodes on both physical and virtual machines

---

## System requirements

- **Manager machine:** Any Debian-based desktop distribution with Python 3.10+ and a graphical environment — Ubuntu Desktop 22.04 or 24.04 recommended
- **Render nodes:** Any Debian-based server distribution — Ubuntu Server 22.04/24.04, Debian stable, or similar; no desktop environment needed
- `openssh-client` + `sshpass` on the manager; `openssh-server` on all nodes
- All dependencies are available through standard `apt` repositories on any Debian-based distribution

---

## Known limitations

- **Performance stability depends on dedicated hardware.** Virtual machines sharing a physical host will produce unstable render time measurements, leading to inaccurate balancer calibration. See README for hardware recommendations.
- **Test file codec mix matters.** If your project contains h264 material but your test file is MJPEG-only, render times for h264-heavy nodes will be significantly underestimated. Always create a test file that matches your project's codec distribution.
- **Network speed variability.** On some configurations, network throughput measurements vary between test attempts. The tolerance-and-averaging logic reduces but does not eliminate this effect.
- **No GUI for cluster management.** Configuration and calibration are performed via command line. The GUI component (`GUI_Watch_for_mlt_files.py`) handles project detection only.
- **Single project type tested.** Development and testing has been performed on a specific Shotcut project. Behaviour with other project structures, frame rates, or codecs may vary.
- **Debian-based Linux only.** Although the core logic is written in Python, several dependencies are Linux/Debian-specific: the `.deb` package format, `apt`/`dpkg`, AppImage extraction, GNU `time` (`/usr/bin/time -f`), `LD_LIBRARY_PATH` library isolation, and `zenity`. Windows and macOS are not supported and would require significant rework of the installation and runtime infrastructure.

---

## Tested configurations

All results show cluster render time vs. solo render time on the manager machine alone. **Speedup** is how many times faster the cluster completed the job.

| Configuration | Nodes | Solo | Cluster | Time saved | Speedup |
|---|---|---|---|---|---|
| Physical machines, wired LAN | 3 remotes + manager only | ~59s | ~45s | −24% | 1.3× |
| Physical machines, wired LAN | 3 remotes + localhost worker | ~414s | ~50s | −88% | 8.3× |
| Virtual machines (shared host) | 2 remotes + localhost worker | ~658s | ~113s | −83% | 5.8× |

---

## Upgrade from 0.8.0.0

Version 0.9.0.0 is not backwards compatible with 0.8.0.0 configuration files. Re-run `install.py` with `test` mode to generate a fresh calibrated configuration.

The following changes were made between 0.8.0.0 and 0.9.0.0:

- **All user-facing text and code comments translated to English.** Version 0.8.0.0 contained Danish text in GUI dialogs, log messages, and code comments. All text is now in English.
- **Version constant added.** `VERSION = "0.9.0.0"` is now defined in both `GUI_Watch_for_mlt_files.py` and `install.py` and displayed in the GUI dialog title and the installer header.
- **Ubuntu 24+ watchdog installation fixed.** The installer now tries `apt install python3-watchdog` first. If apt fails (as it can on Ubuntu 24.04), it falls back to `pip3 install watchdog --break-system-packages`. Version 0.8.0.0 did not handle this fallback, causing silent failures on fresh Ubuntu 24 installations.
- **Analytical load balancer introduced.** The balancer now performs a brute-force search over all possible file-boundary split points (O(G^(N-1))) to find the distribution that minimises the difference in predicted makespan between nodes. Version 0.8.0.0 used a simpler frame-count-based distribution.
- **Localhost worker/manager mode introduced.** The localhost machine can now be configured as either a rendering worker or a manager-only coordinator. This choice is made interactively during the performance test and persisted to config. Version 0.8.0.0 always included localhost as a worker.
- **Full GNU GPL 3.0 license header added to all scripts.** All Python and shell scripts now carry the complete GPL 3.0 license header.

---

## License and disclaimer

This project is released under the **GNU General Public License v3.0**.
See <https://www.gnu.org/licenses/> for the full text.

This software is distributed in the hope that it will be useful, but **without any warranty** — without even the implied warranty of merchantability or fitness for a particular purpose. Use at your own risk. Always keep backups of your project files.

---

## Upgrade notes

Re-run the installer from scratch:

```bash
./install.py melt-ffmpeg_<version>_amd64.deb test
```

This will overwrite the existing configuration file and produce a fresh calibrated set of performance factors. There is no partial upgrade path from 0.8.0.0.
