#!/usr/bin/env bash
# start_panel.sh - run inside WSL by the desktop icon (launch.ps1); can also be run by hand.
# Starts Ollama if it is not answering, then the control panel without a browser. Output: ui/logs/panel.log
cd "$(dirname "$0")/../.." || exit 1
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
exec python3 ui/panel.py --no-browser --port "$PORT" >> ui/logs/panel.log 2>&1
