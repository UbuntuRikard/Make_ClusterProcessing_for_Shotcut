#!/usr/bin/env python3
###
# This file is part of the project "Make ClusterProcessing for Shotcut"
# Copyright (C) 2025 Rikard Svenningsen
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# # MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.nu/licenses/>.
####
import sys
import socket
import ipaddress
import subprocess
import getpass
import os
import json
from concurrent.futures import ThreadPoolExecutor

def check_package_name():
    # Checks if the correct package name (full path) has been provided as an argument.
    if len(sys.argv) != 2:
        print("\n❌ Error: You must specify the full package name (melt-ffmpeg*.deb) as a parameter.")
        print("👉 Example: ./install.py melt-ffmpeg_250329_amd64.deb\n")
        sys.exit(1)
    return sys.argv[1]

def get_local_subnet_and_router():
    # Retrieves the local IP, calculates the subnet, and estimates the router IP.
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
    # Checks if port 22 (SSH) is open on the given IP address.
    try:
        with socket.create_connection((str(ip), port), timeout=timeout):
            return True
    except:
        return False

def scan_for_ssh_hosts(subnet, router_ip):
    # Scans the subnet for hosts with an open SSH port.
    print(f"\n📡 Scanning subnet {subnet}...\n")
    ip_net = ipaddress.ip_network(subnet, strict=False)
    ssh_hosts = []

    with ThreadPoolExecutor(max_workers=100) as executor:
        # Skips the router IP in the scan
        futures = {executor.submit(is_ssh_open, ip): ip for ip in ip_net.hosts() if str(ip) != router_ip}
        for future in futures:
            ip = futures[future]
            if future.result():
                ssh_hosts.append(str(ip))
    return ssh_hosts

def select_hosts(hosts):
    # Allows the user to select which hosts to use.
    print("\n🔧 Found SSH servers:\n")
    for i, ip in enumerate(hosts, 1):
        print(f"[{i}] {ip}")
    print("\n👉 Select which servers to use by typing their numbers separated by spaces (e.g., 1 2 3):")
    selected = input("Your selection: ")
    indices = [int(x) for x in selected.strip().split() if x.isdigit()]
    selected_hosts = [hosts[i - 1] for i in indices if 0 < i <= len(hosts)]
    return selected_hosts

def ensure_sshpass_installed(password):
    # Ensures sshpass is installed, installing it if necessary.
    print("\n🔍 Checking if sshpass is installed...")
    result = subprocess.run("which sshpass", shell=True, stdout=subprocess.PIPE)
    if result.returncode == 0:
        print("✅ sshpass is already installed.")
    else:
        print("➕ Installing sshpass...")
        # Uses the password for sudo to update and install sshpass
        subprocess.run("sudo -S apt update && sudo -S apt install -y sshpass",
                         shell=True, input=password.encode(), check=True)
        print("✅ sshpass was installed.")

def ensure_ssh_key_exists():
    # Ensures an SSH key pair exists, generating a new one if necessary.
    ssh_dir = os.path.expanduser("~/.ssh")
    private_key = os.path.join(ssh_dir, "id_rsa")
    public_key = os.path.join(ssh_dir, "id_rsa.pub")
    if os.path.exists(private_key) and os.path.exists(public_key):
        print("✅ Existing SSH key pair found.")
    else:
        print("➕ Generating new SSH key pair...")
        os.makedirs(ssh_dir, exist_ok=True)
        # Generates a key without a passphrase (-N "")
        subprocess.run(["ssh-keygen", "-t", "rsa", "-b", "4096", "-f", private_key, "-N", ""])
        print("✅ New SSH key pair generated.")

def setup_autologin(ip, username, password):
    # Sets up key-based autologin on the client using ssh-copy-id and sshpass.
    print(f"\n🔑 Setting up autologin on {ip}...")
    try:
        result = subprocess.run([
            "sshpass", "-p", password,
            "ssh-copy-id", "-o", "StrictHostKeyChecking=no", # Prevents host key check prompt
            f"{username}@{ip}"
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode == 0:
            print(f"✅ Autologin set up on {ip}")
        else:
            print(f"⚠️ Autologin failed on {ip}: {result.stderr.strip()}")
    except Exception as e:
        print(f"❌ Error during autologin setup: {e}")

def install_on_clients(ip, username, password, package_name):
    # Copies the package to the client and installs it remotely.
    print(f"\n📦 Installing on {ip}...")
    try:
        # Copies the package to /tmp on the client
        subprocess.run([
            "sshpass", "-p", password,
            "scp", "-o", "StrictHostKeyChecking=no",
            package_name, f"{username}@{ip}:/tmp/"
        ], check=True)

        # Remote command to update, upgrade, and install the package and dependencies
        remote_cmd = f"""
        echo '{password}' | sudo -S apt update && \
        echo '{password}' | sudo -S apt upgrade -y && \
        echo '{password}' | sudo -S apt install -y /tmp/{package_name} libsox-fmt-all libopengl0 libegl1
        """

        # Executes the remote command via SSH
        subprocess.run([
            "sshpass", "-p", password,
            "ssh", "-o", "StrictHostKeyChecking=no",
            f"{username}@{ip}", remote_cmd
        ], check=True)

        print(f"✅ Installation completed on {ip}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"❌ Error during installation on {ip}: {e}")
        return False

def install_locally(package_name, password):
    # Installs the package and dependencies locally.
    print("\n📦 Installing locally...")
    try:
        # Updates and upgrades the system, then installs the package and local dependencies
        subprocess.run("sudo -S apt update", shell=True, input=password.encode(), check=True)
        subprocess.run("sudo -S apt upgrade -y", shell=True, input=password.encode(), check=True)
        subprocess.run(f"sudo -S apt install -y ./{package_name} libsox-fmt-all python3-tk python3-pip",
                         shell=True, input=password.encode(), check=True)
        # Installs the necessary Python package
        subprocess.run("pip3 install watchdog", shell=True)
        print("✅ Local packages were installed.")
    except subprocess.CalledProcessError as e:
        print(f"❌ Error during local installation: {e}")

if __name__ == "__main__":
    print("\n🔧 Automated SSH Setup and Package Installation\n")

    package_name = check_package_name()

    username = input("Username: ")
    # Password entry and confirmation loop
    while True:
        password1 = getpass.getpass("Password: ")
        password2 = getpass.getpass("Confirm password: ")
        if password1 == password2:
            password = password1
            print("✅ Password confirmed.")
            break
        else:
            print("❌ Passwords do not match. Try again.")

    # Main execution flow
    ensure_sshpass_installed(password)
    ensure_ssh_key_exists()
    install_locally(package_name, password)

    subnet, router_ip = get_local_subnet_and_router()
    print(f"\n📡 Found subnet: {subnet} (router IP: {router_ip})")
    hosts = scan_for_ssh_hosts(subnet, router_ip)

    if not hosts:
        print("⚠️ No SSH servers found.")
        exit()

    selected_hosts = select_hosts(hosts)
    if not selected_hosts:
        print("❌ No servers selected. Exiting.")
        exit()

    install_errors = []

    # Sets up autologin and performs installation on selected hosts
    for ip in selected_hosts:
        setup_autologin(ip, username, password)
        if not install_on_clients(ip, username, password, package_name):
            install_errors.append(ip)

    if install_errors:
        print("\n⚠️ Installation error on the following IPs:")
        for ip in install_errors:
            print(f" - {ip}")

    # Saves configuration to a JSON file
    config_path = os.path.expanduser("~/.ssh_autologin_config.json")
    config_data = {
        "username": username,
        "hosts": selected_hosts
    }

    try:
        with open(config_path, "w") as config_file:
            json.dump(config_data, config_file, indent=4)
        print(f"\n💾 Configuration saved in {config_path}")
    except Exception as e:
        print(f"\n⚠️ Could not save configuration: {e}")

    print("\n✅ Entire process completed!")
