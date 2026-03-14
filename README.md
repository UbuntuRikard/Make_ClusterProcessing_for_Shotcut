# MLT Cluster Render

Distributed rendering for Shotcut MLT projects across multiple Linux machines.

MLT Cluster Render automatically splits a Shotcut project into segments, distributes them to render nodes over SSH, renders them in parallel, and reassembles the final output — with no manual intervention beyond dropping an MLT file into a watched folder.

**Developed and tested on Ubuntu 22.04 and 24.04.** Expected to work on any Debian-based Linux distribution (Debian, Linux Mint, Pop!_OS, and similar) without modification.

---

## Why this is possible

Shotcut is built on the [MLT (Media Lovin' Toolkit)](https://www.mltframework.org/) open-source multimedia framework. MLT stores projects as plain XML files. Each entry in the timeline references a source video file by path and records in/out timecodes. Because the format is plain text and fully documented, it can be parsed, split, and reassembled programmatically.

This property makes it technically possible to divide a project's timeline at source file boundaries and render each portion independently on a different machine — without any involvement from the Shotcut application itself.

Most video editors — commercial and otherwise — store projects in proprietary binary formats. Those formats cannot be parsed or split without a closed-source SDK, if at all. Distributed rendering is therefore normally confined to scientific computing clusters and professional VFX pipelines, where purpose-built tools cost thousands of dollars.

This project exploits Shotcut/MLT's open architecture to bring cluster-style distributed rendering to an ordinary desktop editing workflow, using only commodity Linux hardware and standard SSH.

---

## How it works

1. **`GUI_Watch_for_mlt_files.py`** monitors a folder for new `.mlt` files
2. When a project is detected, it is parsed and split into a work plan
3. **`dynamic_mlt_balancer.py`** calculates the optimal distribution of source files across available nodes, based on measured render speed and network throughput
4. **`parallel_distributed_mlt_segments.py`** uploads each segment's source files to the appropriate node, renders all segments in parallel, and downloads the results
5. The final segments are concatenated into a single output file

---

## Usage

### Starting the file watcher

```bash
./GUI_Watch_for_mlt_files.py
```

Select the folder containing your Shotcut export folder. When you save or copy an `.mlt` file into that folder, rendering starts automatically.

### Running the performance test

Run the performance test before first use and whenever you add or replace a node:

```bash
./install.py only_test
```

You will be asked at the start of the test whether localhost should act as a **worker** or a **manager**:

- **Worker** — localhost renders its own share of the project alongside the remote nodes. Best when the manager machine has a fast CPU.
- **Manager** — localhost only coordinates: it uploads files, monitors progress, and assembles the result. Use this if the manager machine is slow or you want to keep it free for other work.

The choice is saved and used for all subsequent render jobs until you run the test again.

### Creating a test file

The performance test needs a representative video file to measure render speed accurately. The test file should reflect the codec mix of your actual projects.

Use `melt` to assemble a test file from your source material:

```bash
melt \
  /path/to/source1.AVI \
  /path/to/source2.AVI \
  /path/to/mjpeg_clip.AVI in=0 out=42 \
  -consumer avformat:/path/to/testvideo.avi \
  vcodec=libx264 vb=8000k an=1 s=1920x1080 r=30
```

A test file of 200–250 MB is recommended — large enough to produce a meaningful upload speed measurement, while keeping test duration manageable.

> **Important:** If your project contains h264 material, the test file must also contain h264 material. A MJPEG-only test file will underestimate render times for h264-heavy nodes and produce a poorly balanced distribution.

---

## Hardware requirements

### Manager machine (desktop)

The manager must be a **Debian-based desktop distribution** with a graphical environment, as it hosts the GUI file watcher and Shotcut. Developed and tested on Ubuntu Desktop 22.04 and 24.04 — other Debian-based desktop distributions are expected to work.

- Modern x86_64 CPU
- 8 GB RAM recommended (to run Shotcut alongside the cluster scripts)
- Wired network connection strongly preferred
- `openssh-client` and `sshpass` installed (for SSH communication with nodes)

### Render nodes (servers)

Render nodes do **not** need a desktop environment. **Ubuntu Server** (22.04 or 24.04) is sufficient and recommended — it is lighter and leaves more CPU resources available for rendering.

- x86_64 CPU
- **Dedicated CPU resources** — this is the single most important requirement. Nodes that share CPU time with other workloads will produce unstable render time measurements, leading to poor load balancing. Each node should have exclusive use of its CPU cores during rendering.
- 4 GB RAM minimum
- At least 10 GB of free disk space for temporary render files
- `openssh-server` installed and running
- Wired network connection strongly preferred

> **Virtual machines on a shared host are not recommended for production use.** When multiple VMs share a physical CPU, render times vary significantly between test runs, making reliable calibration impossible. Use physical machines or VMs with pinned, dedicated CPU cores.

---

## Network requirements

### Use a wired (Ethernet) connection

Wireless connections introduce variable latency and throughput that can destabilise upload speed measurements and slow file transfer between nodes. All machines should be connected via Ethernet.

### Recommended network speeds

| Connection | Suitability |
|---|---|
| Gigabit Ethernet (1 Gbit/s) | Ideal — upload time is negligible |
| 100 Mbit/s Ethernet | Good — suitable for most projects |
| Wi-Fi (any standard) | Not recommended |

### Why network stability matters

The balancer models each node's total time as upload time plus render time. If network speed varies between the performance test and actual render jobs, the balancer's predictions will be inaccurate and some nodes may finish much earlier or later than others, wasting potential parallelism.

---

## What happens if requirements are not met

The system's load balancing depends entirely on accurate calibration. If the environment deviates from the assumptions made during the performance test, the distribution will be suboptimal. The following table describes the specific consequences:

| Condition | Effect |
|---|---|
| Nodes running as VMs on a shared physical host | Render times are unstable between runs. The balancer cannot calibrate reliably. Some nodes will finish much earlier or much later than others. |
| Wi-Fi connections | Network throughput varies. The balancer will underestimate or overestimate upload time. Segments may be distributed unevenly. |
| Test file codec does not match project codec | Render speed calibration is inaccurate. For example, a MJPEG-only test file underestimates h264 render times. Segments will be distributed as if all nodes are faster than they actually are for the real project. |
| Fewer than 2 nodes configured | No parallelism is achieved. The system still works correctly, but the entire project renders on a single machine. |
| Other CPU-intensive workloads running on nodes during rendering | Nodes render slower than calibrated. The slowest node determines the total render time, so unexpected load on any node degrades overall performance. |

If you observe poor load distribution — for example, one node finishing significantly earlier than others — re-run the performance test under conditions that match your actual rendering environment, then restart the job.

---

## Performance stability

**Stable, repeatable performance is a prerequisite for effective load balancing.**

The system calibrates itself based on measured render speed and network throughput. If these measurements are unreliable, the balancer cannot distribute work optimally.

Signs of an unstable configuration:

- Large variation in render times between the three test attempts (more than ~15% spread)
- One node consistently finishing much earlier or later than others
- Solo render time varying by more than 10% between runs

If you observe instability, check for:

- Other processes competing for CPU on the render nodes
- Wireless or congested network connections
- Virtual machines sharing a physical host without CPU pinning
- Thermal throttling on the render nodes

Run `./install.py only_test` after resolving any instability issues to recalibrate.

---

## File structure

```
install.py                        — Installer and calibration runner
test_performance.py               — Performance test and calibration
create_shell_execute.py           — Generates remote render scripts
readingMLTFileArrayfordel.py      — MLT parser and work plan generator
dynamic_mlt_balancer.py           — N-slot dynamic load balancer
parallel_distributed_mlt_segments.py  — Parallel SSH render executor
GUI_Watch_for_mlt_files.py        — Folder watcher and job launcher
data_io.py                        — Shared config and XML I/O
```

Configuration is stored at `~/.ssh_autologin_config.json` and updated automatically by the performance test.

---

## License

This project is released under the **GNU General Public License v3.0**.
You are free to use, modify, and redistribute it under the terms of that license.
See <https://www.gnu.org/licenses/> for the full text.

This software is provided **as-is, without any warranty**. Always keep backups of your project files before use.

---

## Limitations

- Linux only — manager requires Ubuntu Desktop 22.04/24.04; render nodes can run Ubuntu Server 22.04/24.04
- Requires a common username and password-based SSH access across all machines
- All source video files must be accessible on the manager machine at render time
- Project files with very few source clips may see limited parallelism, as the balancer distributes work at the file level
