# Release Notes: Distributed MLT Rendering - Version 0.8.0.0 (Proof of Concept)
This software is designed to demonstrate that it is possible to create or adapt certain types of software to utilize cluster computing.

## Requirements for Cluster Computing
For this to work, the software that will benefit from clustering must be structured like **Shotcut**. It must allow the project file to be read (e.g., XML format).

The type of program is secondary, as long as it has a structure that:
- Allows the final result to be initiated from a readable project file.
- Can be executed from a command prompt.
- Uses a command-line tool that can read the project file.

In most cases, this will require the program to be **open-source and well-documented**, so that artificial intelligence can explain how the "main program" handles generating the final output.

For example, **OpenShot** is not well-suited for this approach because it handles everything internally, without calling external command-line tools (unlike Shotcut, which uses `melt` and `ffmpeg`).

## Key Requirement
The program must use external tools (e.g., `melt` and `ffmpeg` or other relevant tools for the task). The exact type of program is not specified, but it will likely involve resource-intensive video processing.

## Purpose of This Software
This program serves as an example of how to implement an external handler for an existing program. It creates a link between the main program and installed command-line tools, using a readable project file. It dynamically divides the project and distributes tasks to connected computers.

This is achieved **without traditional cluster setup**, as most programs are not designed for cluster computing.

## Scope and Testing
This software is specifically designed for **Shotcut video editing**. It has only been tested with basic cutting and a single video track. No effects or advanced features have been tested, so their functionality is not covered by this project.

Testing included:
- More than 10 clips ranging from a few seconds to several seconds.
- More than 15 raw video clips, each 20 seconds long, edited down to a total video length of 48 seconds.

## Example Project
There is currently no example project available for distribution. Users will need to create their own video projects by cutting and assembling clips into a single project.
