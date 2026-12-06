# install_shortcut.ps1 - creates the desktop icon and Start-menu entry "Topic 11 Mission Planner".
# Run it once from WSL:  bash ui/install_desktop.sh
# It copies launch.ps1 and the icon to %LOCALAPPDATA%\Topic11Panel, so the icon works without opening WSL paths.
param([string]$Distro, [string]$Repo, [int]$Port = 8600)

if (-not $Distro -or -not $Repo) { Write-Error "Run it through ui/install_desktop.sh (it passes -Distro and -Repo)."; exit 1 }

$dir = Join-Path $env:LOCALAPPDATA "Topic11Panel"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
Copy-Item -Force (Join-Path $PSScriptRoot "launch.ps1") $dir
Copy-Item -Force (Join-Path $PSScriptRoot "topic11.ico") $dir

$ps = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
$arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$dir\launch.ps1`" -Distro `"$Distro`" -Repo `"$Repo`" -Port $Port"
$shell = New-Object -ComObject WScript.Shell
$made = @()
foreach ($folder in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
    $lnk = $shell.CreateShortcut((Join-Path $folder "Topic 11 Mission Planner.lnk"))
    $lnk.TargetPath = $ps
    $lnk.Arguments = $arguments
    $lnk.IconLocation = "$dir\topic11.ico"
    $lnk.WindowStyle = 7
    $lnk.Description = "Topic 11: voice-driven multi-UAS mission planning (control panel)"
    $lnk.Save()
    $made += $lnk.FullName
}
Write-Output "Created:"
$made | ForEach-Object { Write-Output "  $_" }
Write-Output "WSL distribution: $Distro, repository: $Repo, port: $Port"
