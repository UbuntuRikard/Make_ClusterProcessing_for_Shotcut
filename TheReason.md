# 💻 The Least American Computer: RPI Cluster for Desktop Use

## Project Rationale

This project began with an attempt to find a non-American computer (RPI 5 with 8GB or 16GB RAM). While Broadcom (the chip designer) is American, the RPI is based on the English **ARM architecture**. As far as is known, this makes it the **least American computer** currently available for general purchase.

The Raspberry Pi 5 is not as capable as an Intel or AMD machine by itself. My idea is to build a competitive desktop computer by using **multiple RPI 5s** in a cluster configuration.

### The Challenge with Clustering

Setting up a cluster requires the RPIs to work together. The main challenge is that current Linux application software for home use (not the OS itself) does not inherently support clustering.

### Hardware Suggestions

An **RPI 5 with 8 - 16GB** would be able to cover most people's basic needs, such as:
**Text editing**
**Spreadsheets** and
**Web browsing**

*(Note: It is probably not a gaming computer.)*

This concept is merely an idea for an alternative computer setup.

## Video Rendering Cluster Project

My specific project is to create a video using **Shotcut** and then render it across a cluster.

### Recommended Hardware for Rendering

I would recommend an **RPI 5**, preferably with **16GB**, but **8GB** will likely suffice.

Most people have heard of "cluster computing" being used by scientists. However, it is not readily available to ordinary users and programs. This project aims to change that for specific tasks.

> **Note:** This project can also be implemented on powerful Intel or AMD computers to create a monster for video rendering, but the core reason for this project is to explore the RPI alternative.

### Proposed Setup Costs

* **You should be aware that it requires a gigabit connection to be practical. Slower connections will work, but they won’t provide any advantages in rendering speed.**
* **Desktop/Frontend:** An RPI 5 16GB can be bought for approx. 1000,- DKK.
* **Cluster Servers (Rendering Nodes):** You can choose multiple RPI 5s with 4GB RAM. Less can technically work, but I would suggest:
    * RPI 4 with 4GB RAM
    * or maybe even an RPI 3, still with 4GB RAM.

Ultimately, the goal is more important than the specific model. If you have **5 spare RPI units** lying around, that is a great starting point. If you want to simply test the concept with old computers, **2 machines are enough** (more is just more fun!).

## System Requirements and Setup. You will need:
1.  One **Desktop** (or Frontend)
2.  One or more **Servers** (Rendering Nodes)

### My Experiment Setup

I used an **Ubuntu Desktop** and **2 Ubuntu Servers** with a minimum installation.

### Key Installation Steps

* All machines must be on the **same network** (my experiment used virtual machines).
* Ensure **SSH** is installed on the servers (you will be prompted during the Ubuntu Server installation).

### Shotcut and Project Folder

1.  Install **Shotcut** on the Desktop machine only (it can be run as an AppImage).
2.  Create a dedicated **project folder** and place all your video files inside it.
    * *It is recommended to create a new project folder for each video project.*
3.  In Shotcut, assemble your video clips.
4.  Save your Shotcut project file (**MLT file**) into the monitored project folder.

The program I have developed will monitor this folder and wake up when a new `.mlt` file (the Shotcut project file) is detected.

---

**Read the [README.MD](./README.MD) for detailed installation instructions for the program.**
