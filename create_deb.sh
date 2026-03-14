#!/bin/bash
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
# ==============================================================================
# create_deb.sh – Part of the project: Make_ClusterProcessing_for_Shotcut
# https://codeberg.org/ubunturikard/Make_ClusterProcessing_for_Shotcut
#
# Purpose:
#   This script extracts a Shotcut AppImage and packages melt and ffmpeg
#   (along with their required libraries) into a Debian package (.deb).
#   The package installs the binaries in /opt/melt-ffmpeg and creates
#   wrapper scripts in /usr/bin so they are available as system commands.
#
#   The package is generated locally on the user's machine.
#   Credit for melt, ffmpeg and the bundled libraries belongs to the
#   Shotcut project (Meltytech) and the FFmpeg project.
#
# Usage: ./create_deb.sh <shotcut-version.AppImage>
# ==============================================================================

set -e

# === Check that dpkg-deb is available ===
if ! command -v dpkg-deb &> /dev/null; then
  echo "[!] Error: 'dpkg-deb' was not found. Install it with:"
  echo "    sudo apt install dpkg"
  exit 1
fi

# === Check AppImage parameter ===
if [ -z "$1" ]; then
  echo "Usage: $0 shotcut-version.AppImage"
  exit 1
fi

APPIMAGE="$1"

# === Check that the file exists ===
if [ ! -f "$APPIMAGE" ]; then
  echo "[!] Error: File '$APPIMAGE' was not found!"
  exit 1
fi

# === Check that the file is an AppImage ===
if [[ "$APPIMAGE" != *.AppImage ]]; then
  echo "[!] Error: File does not appear to be an AppImage (expected .AppImage extension)"
  exit 1
fi

# === Extract AppImage ===
echo "[*] Extracting AppImage..."
rm -rf squashfs-root
chmod +x "$APPIMAGE"
"./$APPIMAGE" --appimage-extract

# === Extract version from appdata.xml (authoritative source) ===
APPDATA="squashfs-root/usr/share/metainfo/org.shotcut.Shotcut.appdata.xml"
VERSION=""

if [ -f "$APPDATA" ]; then
  echo "[*] Reading version from appdata.xml..."
  VERSION=$(grep -oP '(?<=<release version=")[^"]+' "$APPDATA" | head -1 || true)
fi

# === Fallback: extract version from filename ===
if [ -z "$VERSION" ]; then
  echo "[*] appdata.xml not found or unreadable, falling back to filename..."
  BASENAME=$(basename "$APPIMAGE" .AppImage)
  VERSION=$(echo "$BASENAME" | grep -oP '\d+\.\d+\.\d+$' || echo "$BASENAME" | grep -oP '\d{6}$' || true)
fi

# === Ask user if version could not be determined ===
if [ -z "$VERSION" ]; then
  echo "[!] Could not determine version from appdata.xml or filename."
  read -rp "    Please enter a version number (e.g. 26.2.26 or 240901), or press Enter to abort: " VERSION
  if [ -z "$VERSION" ]; then
    echo "[!] No version provided. Aborting."
    rm -rf squashfs-root
    exit 1
  fi
  if ! echo "$VERSION" | grep -qP '^\d+[\.\d]*\d+$'; then
    echo "[!] '$VERSION' does not look like a valid version number. Aborting."
    rm -rf squashfs-root
    exit 1
  fi
fi

echo "[*] Using version: $VERSION"

# === Set up variables ===
PKG="melt-ffmpeg"
ARCH="amd64"
BUILD_DIR="${PKG}-deb"
DEB="${PKG}_${VERSION}_${ARCH}.deb"

echo "[*] Preparing directory structure..."
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/DEBIAN"
mkdir -p "$BUILD_DIR/opt/$PKG"
mkdir -p "$BUILD_DIR/usr/bin"
mkdir -p "$BUILD_DIR/usr/share/doc/$PKG"

# === Copy squashfs-root to /opt ===
cp -r squashfs-root/* "$BUILD_DIR/opt/$PKG/"

# === Wrapper scripts ===
echo "[*] Creating wrapper scripts..."
cat << EOF > "$BUILD_DIR/usr/bin/melt"
#!/bin/bash
export LD_LIBRARY_PATH=/opt/$PKG/usr/lib:\$LD_LIBRARY_PATH
exec /opt/$PKG/usr/bin/melt "\$@"
EOF

cat << EOF > "$BUILD_DIR/usr/bin/ffmpeg"
#!/bin/bash
export LD_LIBRARY_PATH=/opt/$PKG/usr/lib:\$LD_LIBRARY_PATH
exec /opt/$PKG/usr/bin/ffmpeg "\$@"
EOF

chmod +x "$BUILD_DIR/usr/bin/"*

# === Debian control file ===
cat << EOF > "$BUILD_DIR/DEBIAN/control"
Package: $PKG
Version: $VERSION
Section: video
Priority: optional
Architecture: $ARCH
Maintainer: $(whoami)@$(hostname)
Homepage: https://www.shotcut.org/
Description: melt and ffmpeg extracted from Shotcut AppImage version $VERSION.
 Binaries and required libraries are bundled from the Shotcut AppImage.
 Part of the Make_ClusterProcessing_for_Shotcut project.
 Credit: Meltytech (Shotcut/melt) and the FFmpeg project.
EOF

# === README.txt ===
echo "[*] Adding README.txt..."
cat << EOF > "$BUILD_DIR/usr/share/doc/$PKG/README.txt"
This Debian package contains:

  - melt  (MLT command-line tool by Meltytech / Shotcut project)
  - ffmpeg (multimedia tool by the FFmpeg project)

The binaries and required libraries were extracted from:
  $APPIMAGE

This package was generated as part of the project:
  Make_ClusterProcessing_for_Shotcut
  https://codeberg.org/ubunturikard/Make_ClusterProcessing_for_Shotcut

License:
  The programs in this package are released under the GNU GPL or LGPL.
  See: https://www.gnu.org/licenses/

Credit:
  melt and the bundled libraries: Meltytech / Shotcut project (https://www.shotcut.org/)
  ffmpeg: The FFmpeg project (https://ffmpeg.org/)

Purpose:
  Make melt and ffmpeg available as system commands with all required libraries,
  based on Shotcut version: $VERSION.
EOF

# === Build the package ===
echo "[*] Building .deb package..."
dpkg-deb --build "$BUILD_DIR" "$DEB"

# === Clean up temporary files ===
echo "[*] Cleaning up..."
rm -rf squashfs-root
rm -rf "$BUILD_DIR"

# === Done ===
DEB_SIZE=$(du -sh "$DEB" | cut -f1)
echo ""
echo "[✔] Done!"
echo "    Package ready : $DEB"
echo "    Package size  : $DEB_SIZE"
echo "    Install with  : sudo apt install ./$DEB"
