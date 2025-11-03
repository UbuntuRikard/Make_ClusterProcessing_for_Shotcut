### Discovered Issues and Solutions for the Current Version:

1. On a local computer, you may need to install:
   `pip3 install watchdog`

2. On remote machines, an issue may occur during the installation of `melt`. This problem has been observed on computers with a desktop environment but not on servers. The issue can be resolved as follows:
   - Check if `melt` is installed by typing `melt`.
   - If `melt` is not found, an error will occur. The solution is to run:
     `sudo apt install melt`
     
**When running the program, you might see this line:**
XML file not found: "some file path and file name"

Ignore the warning: Since the rendering is working, you can choose to ignore the warning, as it does not affect the final result.
