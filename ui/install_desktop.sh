#!/usr/bin/env bash
# install_desktop.sh - creates the desktop icon "Topic 11 Mission Planner". Run it once from the repository:
#     bash ui/install_desktop.sh
# Windows (WSL): an icon on the Windows desktop and in the Start menu. It starts the panel in this WSL
#                distribution and opens it as a Chrome app window (files in ui/windows/).
# Linux:         an entry in the applications menu and an icon on the desktop (files in ui/linux/).
# Run it again after moving the repository or updating it.
set -e
cd "$(dirname "$0")/.."
REPO="$(pwd)"
PORT=8600
chmod +x ui/start_panel.sh ui/linux/launch.sh

if grep -qi microsoft /proc/version 2>/dev/null; then
    if ! command -v powershell.exe >/dev/null; then
        echo "powershell.exe not found: Windows interop seems to be switched off in WSL." >&2
        exit 1
    fi
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w ui/windows/install_shortcut.ps1)" \
        -Distro "${WSL_DISTRO_NAME:-Ubuntu}" -Repo "$REPO" -Port $PORT
    exit 0
fi

apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
cat > "$apps/topic11-mission-planner.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Topic 11 Mission Planner
Comment=Voice-driven multi-UAS mission planning: control panel
Exec=bash "$REPO/ui/linux/launch.sh" $PORT
Icon=$REPO/ui/linux/topic11.png
Terminal=false
Categories=Science;Education;
EOF
chmod +x "$apps/topic11-mission-planner.desktop"
echo "Created: $apps/topic11-mission-planner.desktop (applications menu)"

desk="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [ -d "$desk" ]; then
    cp "$apps/topic11-mission-planner.desktop" "$desk/"
    chmod +x "$desk/topic11-mission-planner.desktop"
    gio set "$desk/topic11-mission-planner.desktop" metadata::trusted true 2>/dev/null || true
    echo "Created: $desk/topic11-mission-planner.desktop"
    echo "         (if the desktop shows it as a file, right-click it and choose 'Allow Launching')"
fi
