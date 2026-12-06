#!/usr/bin/env bash
# launch.sh - started by the "Topic 11 Mission Planner" icon on Linux (created by ui/install_desktop.sh).
# Starts the control panel if it is not answering, then opens it as an app window in Chrome or Chromium
# (otherwise in the default browser). The panel keeps running until "Quit" is pressed in the panel.
cd "$(dirname "$0")/../.." || exit 1
PORT="${1:-8600}"
URL="http://127.0.0.1:$PORT"
up() { curl -s -m 1 -o /dev/null "$URL/api/state"; }

say() {
    if command -v zenity >/dev/null; then zenity --error --title "Topic 11 Mission Planner" --text "$1" 2>/dev/null
    elif command -v notify-send >/dev/null; then notify-send "Topic 11 Mission Planner" "$1"
    else echo "$1" >&2; fi
}

if ! up; then
    # flock: a second click while the panel is still starting does not start it twice
    exec 9>"/tmp/topic11-panel-$PORT.lock"
    if flock -n 9; then
        setsid bash ui/start_panel.sh "$PORT" >/dev/null 2>&1 < /dev/null 9>&- &
    fi
    for _ in $(seq 1 90); do up && break; sleep 0.5; done
    exec 9>&-
    if ! up; then
        say "The control panel did not start within 45 s.

End of ui/logs/panel.log:
$(tail -n 12 ui/logs/panel.log 2>/dev/null)

Start it by hand to see the error:  bash ui/start_panel.sh"
        exit 1
    fi
fi

for b in google-chrome google-chrome-stable chromium chromium-browser; do
    if command -v "$b" >/dev/null; then
        exec "$b" --app="$URL" --window-size=1500,980 >/dev/null 2>&1
    fi
done
exec xdg-open "$URL"
