#!/usr/bin/env bash
# start_panel.sh - starts Ollama (if it is not answering) and the control panel without a browser window.
# The desktop icon runs it in the background (Windows: ui/windows/launch.ps1, Linux: ui/linux/launch.sh).
# Run it by hand to see why the panel does not start:  bash ui/start_panel.sh   Output: ui/logs/panel.log
cd "$(dirname "$0")/.." || exit 1
PORT="${1:-8600}"
mkdir -p ui/logs
{
    echo "=== $(date '+%F %T') start_panel.sh (port $PORT, $(pwd))"
    if curl -s -m 2 "localhost:11434/api/version" >/dev/null 2>&1; then
        echo "Ollama is running."
    elif command -v ollama >/dev/null; then
        echo "Starting Ollama (log: ui/logs/ollama.log)."
        nohup ollama serve >> ui/logs/ollama.log 2>&1 &
    else
        echo "Ollama is not running and the ollama command was not found; planning will fail."
    fi
} >> ui/logs/panel.log 2>&1
exec python3 ui/panel.py --no-browser --exit-when-closed --port "$PORT" >> ui/logs/panel.log 2>&1
