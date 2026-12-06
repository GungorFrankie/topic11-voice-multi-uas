#!/usr/bin/env bash
# install_desktop.sh - run once in WSL: creates the Windows desktop icon "Topic 11 Mission Planner".
# The icon starts the control panel in this WSL distribution and opens it as a Chrome app window.
set -e
cd "$(dirname "$0")/.."
if ! command -v powershell.exe >/dev/null; then
    echo "powershell.exe not found: run this inside WSL on Windows (Windows interop must be enabled)." >&2
    exit 1
fi
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w ui/windows/install_shortcut.ps1)" \
    -Distro "${WSL_DISTRO_NAME:-Ubuntu}" -Repo "$(pwd)" -Port 8600
