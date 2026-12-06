# launch.ps1 - started by the desktop icon "Topic 11 Mission Planner" (created by install_shortcut.ps1).
# Starts the control panel in WSL (ui/windows/start_panel.sh) if it is not answering, then opens it as an app window
# in Chrome. If the panel does not answer within 45 s, a message box shows the end of ui/logs/panel.log.
# Its own log: %LOCALAPPDATA%\Topic11Panel\launch.log
param([string]$Distro = "Ubuntu", [string]$Repo, [int]$Port = 8600)

$logFile = Join-Path $env:LOCALAPPDATA "Topic11Panel\launch.log"
function Log([string]$m) { Add-Content -Path $logFile -Value ("{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $m) }
function Show-Error([string]$m) {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show($m, "Topic 11 Mission Planner", "OK", "Error") | Out-Null
}

$url = "http://localhost:$Port"
function Test-Panel {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "$url/api/state"
        return $r.StatusCode -eq 200
    } catch { return $false }
}

try {
    Log "launch: distro=$Distro repo=$Repo port=$Port"
    if (-not (Test-Panel)) {
        Log "panel not answering; starting it in WSL"
        $wslArgs = @("-d", $Distro, "--cd", $Repo, "--exec", "bash", "ui/windows/start_panel.sh", "$Port")
        Start-Process -WindowStyle Hidden -FilePath "wsl.exe" -ArgumentList $wslArgs
        $clock = [Diagnostics.Stopwatch]::StartNew()
        while (-not (Test-Panel)) {
            if ($clock.Elapsed.TotalSeconds -gt 45) {
                $tail = (& wsl.exe -d $Distro --cd $Repo --exec tail -n 12 ui/logs/panel.log) -join "`n"
                Log "panel did not answer within 45 s. panel.log:`n$tail"
                Show-Error ("The control panel did not start within 45 s.`n`nEnd of ui/logs/panel.log:`n$tail`n`n" +
                            "Start it by hand to see the error:  bash ui/windows/start_panel.sh  (in the repository)")
                exit 1
            }
            Start-Sleep -Milliseconds 700
        }
        Log ("panel answering after {0:N1} s" -f $clock.Elapsed.TotalSeconds)
    }

    $chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
                "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
                "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") |
              Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if ($chrome) {
        Log "opening $chrome --app=$url"
        Start-Process -FilePath $chrome -ArgumentList @("--app=$url", "--window-size=1500,980")
    } else {
        Log "Chrome not found; opening the default browser"
        Start-Process $url
    }
} catch {
    Log "error: $_"
    Show-Error "The launcher stopped with an error:`n$_`n`nLog: $logFile"
    exit 1
}
