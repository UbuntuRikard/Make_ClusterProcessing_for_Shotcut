#!/usr/bin/env python3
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
VERSION = "0.9.0.0"

import sys
import socket
import ipaddress
import subprocess
import getpass
import os
import json
from concurrent.futures import ThreadPoolExecutor
# NOTE: The imported tool now handles both MLT and Video selection in a single function call.
import file_selector_tool
# NOTE: test_performance is imported inside run_performance_test() to avoid
# issues with sys.argv at module level.

# --- Utility Functions for Enhanced User Interaction ---

def get_input_with_confirmation(prompt, sensitive=False, required_file=False):
    """
    Prompts the user for input and requires confirmation, allowing re-entry.
    Also validates file existence if required_file is True.
    """
    while True:
        if sensitive:
            value = getpass.getpass(prompt)
        else:
            value = input(prompt)
        
        if not value:
            print("🚫 Input cannot be empty. Please try again.")
            continue
            
        if required_file and not os.path.exists(value):
            print(f"❌ Error: File or path '{value}' does not exist. Please check the path and try again.")
            continue

        if sensitive:
            print("✅ Input accepted.")
            return value
        else:
            confirm = input(f"Confirm '{value}' (Y/n)? ").strip().lower()
            if confirm in ('y', ''):
                return value
            elif confirm == 'n':
                print("➡️ Re-entering value.")
            else:
                print("Invalid choice. Re-entering value.")

def check_parameters():
    """
    Checks command line arguments for the package name and execution mode.
    Supports <package_name.deb> [test|no_test] OR [only_test].
    """
    if len(sys.argv) <= 1:
        print("\n❌ Error: Missing required parameters.")
        print("You must specify the package name or the 'only_test' flag.")
        print("👉 Usage: ./install.py <package_name.deb> [test|no_test] OR ./install.py only_test\n")
        sys.exit(1)
        
    # Check for the new 'only_test' mode first
    if sys.argv[1].lower() == "only_test":
        if len(sys.argv) == 2:
            return None, "only_test"
        else:
            print("\n❌ Error: 'only_test' must be the only parameter.")
            sys.exit(1)

    # Standard installation modes (requires package name and explicit mode)
    package_name = sys.argv[1]

    if len(sys.argv) == 2:
        print("\n❌ Error: Mode not specified.")
        print("👉 Usage: ./install.py <package_name.deb> test|no_test\n")
        print("  ./install.py package.deb no_test   — install only")
        print("  ./install.py package.deb test      — install and run performance test")
        print("  ./install.py only_test             — run performance test only\n")
        sys.exit(1)

    elif len(sys.argv) == 3:
        param2 = sys.argv[2].lower()
        if param2 == "test":
            test_mode = "test"
        elif param2 != "no_test":
            print(f"\n⚠️ Warning: Unknown second parameter '{param2}'. Using default mode 'no_test'.")
            
    elif len(sys.argv) > 3:
        print("\n❌ Error: Too many parameters provided.")
        print("👉 Usage: ./install.py <package_name.deb> [test|no_test]\n")
        sys.exit(1)
            
    return package_name, test_mode
def read_saved_config():
    """Reads the configuration from the saved file for 'only_test' mode."""
    config_path = os.path.expanduser("~/.ssh_autologin_config.json")
    try:
        with open(config_path, "r") as config_file:
            config = json.load(config_file)
            username = config.get("username")
            hosts = config.get("hosts", [])
            if not username or not hosts:
                print("❌ Configuration file is missing 'username' or 'hosts'. Cannot run test.")
                sys.exit(1)
            return username, hosts
    except FileNotFoundError:
        print(f"❌ Configuration file not found at {config_path}. Run installation first.")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Error reading configuration file: {e}")
        sys.exit(1)
        
# --- Network and Installation Functions ---
# (These remain the same as the original, but only called in 'install' modes)

def get_local_subnet_and_router():
    """Retrieves the local IP, calculates the subnet, and estimates the router IP."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    finally:
        s.close()
    
    ip_parts = ip.split('.')
    subnet = ".".join(ip_parts[:3]) + ".0/24"
    router_ip = ".".join(ip_parts[:3]) + ".1"
    return subnet, router_ip

def is_ssh_open(ip, port=22, timeout=0.5):
    """Checks if port 22 (SSH) is open on the given IP address."""
    try:
        with socket.create_connection((str(ip), port), timeout=timeout):
            return True
    except:
        return False

def scan_for_ssh_hosts(subnet, router_ip):
    """Scans the subnet for hosts with an open SSH port using multithreading."""
    print(f"\n📡 Scanning subnet {subnet}...\n")
    try:
        ip_net = ipaddress.ip_network(subnet, strict=False)
    except ValueError as e:
        print(f"❌ Error in subnet format: {e}")
        return []

    ssh_hosts = []
    # Using 100 max_workers as in the user's chat version
    with ThreadPoolExecutor(max_workers=100) as executor:
        futures = {executor.submit(is_ssh_open, ip): ip for ip in ip_net.hosts() if str(ip) != router_ip}
        for future in futures:
            ip = futures[future]
            if future.result():
                ssh_hosts.append(str(ip))
    return ssh_hosts

def select_hosts(hosts):
    """Allows the user to select which hosts to use."""
    while True:
        print("\n🔧 Found SSH servers:\n")
        for i, ip in enumerate(hosts, 1):
            print(f"[{i}] {ip}")
        print("\n👉 Select which servers to use by typing their numbers separated by spaces (e.g., 1 2 3):")
        selected = input("Your selection: ")
        
        try:
            indices = [int(x) for x in selected.strip().split() if x.isdigit()]
        except:
            selected_hosts = []
            
        selected_hosts = [hosts[i - 1] for i in indices if 0 < i <= len(hosts)]

        if not selected_hosts:
            print("❌ No valid servers selected.")
            continue

        print(f"\nSelected hosts for installation: {', '.join(selected_hosts)}")
        confirm = input("Proceed with these hosts (Y/n)? ").strip().lower()
        if confirm not in ('y', ''):
            if confirm == 'n':
                print("➡️ Re-selecting hosts.")
            else:
                print("Invalid choice. Re-selecting hosts.")
            continue

        return selected_hosts

def ensure_sshpass_installed(password):
    """Ensures sshpass is installed, installing it if necessary."""
    print("\n🔍 Checking if sshpass is installed...")
    result = subprocess.run("which sshpass", shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode == 0:
        print("✅ sshpass is already installed.")
    else:
        print("➕ Installing sshpass...")
        try:
            subprocess.run("sudo -S apt update && sudo -S apt install -y sshpass",
                            shell=True, input=password.encode(), check=True)
            print("✅ sshpass was installed.")
        except subprocess.CalledProcessError as e:
            print(f"❌ Failed to install sshpass. Make sure your sudo password is correct and apt is configured: {e}")
            sys.exit(1)

def ensure_ssh_key_exists():
    """Ensures an SSH key pair exists, generating a new one if necessary."""
    ssh_dir = os.path.expanduser("~/.ssh")
    private_key = os.path.join(ssh_dir, "id_rsa")
    public_key = os.path.join(ssh_dir, "id_rsa.pub")
    
    if os.path.exists(private_key) and os.path.exists(public_key):
        print("✅ Existing SSH key pair found.")
    else:
        print("➕ Generating new 4096-bit RSA SSH key pair without passphrase...")
        os.makedirs(ssh_dir, exist_ok=True)
        try:
            subprocess.run(["ssh-keygen", "-t", "rsa", "-b", "4096", "-f", private_key, "-N", ""], check=True)
            print("✅ New SSH key pair generated.")
        except subprocess.CalledProcessError as e:
            print(f"❌ Failed to generate SSH key: {e}")
            sys.exit(1)

def setup_autologin(ip, username, password):
    """Sets up key-based autologin on the client using ssh-copy-id and sshpass."""
    print(f"\n🔑 Setting up autologin on {ip}...")
    try:
        result = subprocess.run([
            "sshpass", "-p", password,
            "ssh-copy-id", "-o", "StrictHostKeyChecking=no", 
            f"{username}@{ip}"
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        
        if result.returncode == 0 or "Number of key(s) added:" in result.stdout:
            print(f"✅ Autologin set up on {ip}")
            return True
        else:
            print(f"⚠️ Autologin verification failed on {ip}. Output: {result.stdout.strip()}")
            return True # Allow to proceed despite warning

    except subprocess.CalledProcessError as e:
        print(f"❌ Autologin setup failed on {ip}. Error: {e.stderr.strip()}")
        return False
    except Exception as e:
        print(f"❌ Error during autologin setup: {e}")
        return False

def install_on_clients(ip, username, password, package_name):
    """
    Copies the package to the client and installs it remotely using the single-step apt install method.
    """
    print(f"\n📦 Installing on {ip}...")
    try:
        # 1. Copies the package to /tmp on the client
        print(f"   -> Copying {package_name} to /tmp on {ip}...")
        scp_result = subprocess.run([
            "sshpass", "-p", password,
            "scp", "-o", "StrictHostKeyChecking=no",
            package_name, f"{username}@{ip}:/tmp/"
        ], capture_output=True, text=True)

        if scp_result.returncode != 0:
            print(f"❌ SCP failed on {ip}:")
            if scp_result.stdout.strip():
                print(f"   STDOUT: {scp_result.stdout.strip()}")
            if scp_result.stderr.strip():
                print(f"   STDERR: {scp_result.stderr.strip()}")
            return False

        # 2. Remote installation command – includes watchdog via apt (Ubuntu 24 compatible)
        remote_cmd = f"""
        echo '{password}' | sudo -S apt update && \\
        echo '{password}' | sudo -S apt upgrade -y && \\
        echo '{password}' | sudo -S apt install -y --allow-downgrades /tmp/{package_name} libsox-fmt-all libopengl0 libegl1 python3-watchdog time || \\
        ( echo '{password}' | sudo -S apt install -y --allow-downgrades /tmp/{package_name} libsox-fmt-all libopengl0 libegl1 time && \\
          pip3 install watchdog --break-system-packages )
        """

        print(f"   -> Installing packages on {ip} using apt install /path/to/deb...")
        ssh_result = subprocess.run([
            "sshpass", "-p", password,
            "ssh", "-o", "StrictHostKeyChecking=no",
            f"{username}@{ip}", remote_cmd
        ], capture_output=True, text=True)

        if ssh_result.returncode != 0:
            print(f"❌ Remote installation failed on {ip}:")
            if ssh_result.stdout.strip():
                print(f"   STDOUT: {ssh_result.stdout.strip()}")
            if ssh_result.stderr.strip():
                print(f"   STDERR: {ssh_result.stderr.strip()}")
            return False

        print(f"✅ Installation completed on {ip}")
        return True

    except Exception as e:
        print(f"❌ Unexpected error during installation on {ip}: {e}")
        return False

def install_locally(package_name, password):
    """Installs the package and dependencies locally."""
    print("\n📦 Installing locally...")
    try:
        subprocess.run("sudo -S apt update", shell=True, input=password.encode(), check=True)
        subprocess.run("sudo -S apt upgrade -y", shell=True, input=password.encode(), check=True)

        subprocess.run(f"sudo -S apt install -y --allow-downgrades ./{package_name} libsox-fmt-all python3-tk python3-pip time",
                       shell=True, input=password.encode(), check=True)

        # Install watchdog – try apt first (Ubuntu 24+ does not allow pip directly),
        # fall back to pip with --break-system-packages if apt does not have the package.
        # NOTE: input must be a string when text=True is used (not bytes).
        print("   -> Installing python3-watchdog...")
        result = subprocess.run(
            "sudo -S apt install -y python3-watchdog",
            shell=True, input=password, capture_output=True, text=True
        )
        if result.returncode != 0:
            print("   -> python3-watchdog not found in apt, trying pip...")
            pip_result = subprocess.run(
                "pip3 install watchdog --break-system-packages",
                shell=True, capture_output=True, text=True
            )
            if pip_result.returncode != 0:
                print(f"❌ Could not install watchdog:")
                print(f"   STDOUT: {pip_result.stdout.strip()}")
                print(f"   STDERR: {pip_result.stderr.strip()}")
                sys.exit(1)

        print("✅ Local packages were installed.")
    except subprocess.CalledProcessError as e:
        print(f"❌ Local installation failed: {e}")
        sys.exit(1)

def run_performance_test(mlt_path, test_video_path):
    """Calls the external performance test script via its main entry point."""
    print("\n--- 🚀 Starting Parallel Performance Test (Beta) ---")
    
    try:
        # Import here, not at module level
        import test_performance

        # Save a COPY of sys.argv and always restore it afterwards (finally),
        # even if test_performance.main() raises an exception.
        orig_argv = sys.argv[:]
        try:
            sys.argv = ["test_performance.py", mlt_path, test_video_path]
            test_performance.main()
        finally:
            sys.argv = orig_argv
        
        print("\n✅ Performance test completed. Results are saved in the config file.")
    except SystemExit as e:
        # test_performance.main() calls sys.exit() on failure – catch it here
        print(f"\n❌ Performance test aborted (exit code {e.code}).")
    except Exception as e:
        print(f"\n❌ An unexpected error occurred during the test: {e}")


if __name__ == "__main__":
    print(f"\n--- 🔧 Automated SSH Setup and Cluster Package Installation v{VERSION} ---\n")

    package_name, test_mode = check_parameters()
    print(f"🚀 Execution mode: {test_mode.upper()}")

    mlt_file = ""
    test_video_file = ""
    username = ""
    selected_hosts = []
    
    # --- Mode 'only_test' ---
    if test_mode == "only_test":
        print("\n--- Reading Saved Configuration for Test ---")
        username, saved_hosts = read_saved_config()
        selected_hosts = saved_hosts
        
        print(f"✅ Configuration loaded: User='{username}', Hosts: {', '.join(selected_hosts)}")
        
        print("\n--- Test Configuration ---")
        
        # ONE SINGLE CALL to select both files (MLT and Video)
        mlt_file, test_video_file = file_selector_tool.select_mlt_and_video_interactive()

        if mlt_file is None: 
            sys.exit(0) # Exit if user cancels selection (will be None if first selection is cancelled)
        
        # Go directly to Step 8
        run_performance_test(mlt_file, test_video_file)
        
    # --- Modes 'test' and 'no_test' (Full installation) ---
    else:
        # Get Credentials
        print("\n--- User Credentials ---")
        username = get_input_with_confirmation("Enter your username for the client machines: ")
        
        while True:
            password1 = getpass.getpass("Enter your SUDO/login password: ")
            password2 = getpass.getpass("Confirm password: ")
            if password1 == password2 and password1: 
                password = password1
                print("✅ Password confirmed.")
                break
            else:
                print("❌ Passwords do not match or are empty. Try again.")

        if test_mode == "test":
            print("\n--- Test Configuration ---")
            
            # ONE SINGLE CALL to select both files (MLT and Video)
            mlt_file, test_video_file = file_selector_tool.select_mlt_and_video_interactive()

            if mlt_file is None: 
                sys.exit(0) # Exit if user cancels selection (will be None if first selection is cancelled)

        # STEP 1: Ensure necessary tools are available on the host
        ensure_sshpass_installed(password)
        ensure_ssh_key_exists()

        # STEP 2: Install required packages on the host (Local machine)
        install_locally(package_name, password) 

        # STEP 3: Scan the network
        subnet, router_ip = get_local_subnet_and_router()
        print(f"\n📡 Found local IP and calculated subnet: {subnet} (Router IP: {router_ip})")
        hosts = scan_for_ssh_hosts(subnet, router_ip)

        if not hosts:
            print("⚠️ No SSH servers found in the subnet. Exiting.")
            sys.exit(0)

        # STEP 4: Select hosts for installation (With confirmation/re-entry)
        selected_hosts = select_hosts(hosts)
        if not selected_hosts:
            print("❌ No servers selected. Exiting.")
            sys.exit(0)

        # STEP 5: Set up autologin and perform remote installation
        install_errors = []
        print("\n--- Starting remote setup and installation ---")

        for ip in selected_hosts:
            if setup_autologin(ip, username, password):
                if not install_on_clients(ip, username, password, package_name):
                    install_errors.append(ip)

        # STEP 6: Report results
        if install_errors:
            print("\n⚠️ Installation error on the following IPs:")
            for ip in install_errors:
                print(f" - {ip}")
        else:
            print("\n✅ All remote installations completed successfully.")

        # STEP 7: Save configuration
        config_path = os.path.expanduser("~/.ssh_autologin_config.json")
        config_data = {
            "username": username,
            "hosts": selected_hosts,
            "balancer_method": "dynamic",
            "include_localhost": True
        }

        try:
            with open(config_path, "w") as config_file:
                json.dump(config_data, config_file, indent=4)
            print(f"\n💾 Configuration saved in {config_path} for future use.")
        except Exception as e:
            print(f"\n⚠️ Could not save configuration: {e}")
            
        # STEP 8: Run performance test if requested (LAST STEP)
        if test_mode == "test":
            if not install_errors: 
                run_performance_test(mlt_file, test_video_file)
            else:
                print("\n🛑 Skipping performance test due to remote installation errors.")

    print("\n✅ Entire process completed!")
