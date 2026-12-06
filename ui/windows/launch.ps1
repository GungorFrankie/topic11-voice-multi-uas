# launch.ps1 - started by the desktop icon "Topic 11 Mission Planner" (created by install_shortcut.ps1).
# Starts the control panel in WSL if it is not running yet (and Ollama if it is not running), then opens it as an
# app window in Chrome. The panel keeps running in a hidden WSL process until "Quit" is pressed in the panel.
param([string]$Distro = "Ubuntu", [string]$Repo, [int]$Port = 8600)

$url = "http://localhost:$Port"

function Test-Panel {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "$url/api/state"
        return $r.StatusCode -eq 200
    } catch { return $false }
}

if (-not (Test-Panel)) {
    $cmd = "mkdir -p ui/logs; " +
           "(curl -s localhost:11434/api/version >/dev/null || nohup ollama serve >> ui/logs/ollama.log 2>&1 &); " +
           "exec python3 ui/panel.py --no-browser --port $Port >> ui/logs/panel.log 2>&1"
    Start-Process -WindowStyle Hidden -FilePath "wsl.exe" -ArgumentList "-d $Distro --cd `"$Repo`" -- bash -lc `"$cmd`""
    for ($i = 0; $i -lt 60 -and -not (Test-Panel); $i++) { Start-Sleep -Milliseconds 500 }
}

$chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
            "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
            "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") |
          Where-Object { Test-Path $_ } | Select-Object -First 1
if ($chrome) {
    Start-Process -FilePath $chrome -ArgumentList "--app=$url --window-size=1500,980"
} else {
    Start-Process $url
}
