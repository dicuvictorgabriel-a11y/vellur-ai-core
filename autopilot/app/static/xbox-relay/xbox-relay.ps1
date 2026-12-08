# NOVA Xbox home relay - setup for a Windows PC in the same home network as the Xbox (docs/XBOX.md).
#
# Run from the folder you unzipped (PowerShell, as your normal user, NOT as administrator):
#     powershell -ExecutionPolicy Bypass -File .\xbox-relay.ps1
#
# What it does, and nothing else:
#   1. checks for Python 3.10+; if missing, asks before installing it with winget (free, from python.org's package)
#   2. creates a private Python environment in %LOCALAPPDATA%\NOVA\xbox-relay and installs openappx 0.7.0 (MIT) in it
#   3. pairs with NOVA (one-time code from Settings -> Xbox console) and asks for the Device Portal username/password;
#      the password is protected with Windows DPAPI for your user and never leaves this PC
#   4. optionally starts the relay automatically when you sign in (a per-user scheduled task, no admin rights)
# It opens no port on this PC or the router; it only connects out to NOVA over HTTPS and to the console on your LAN.
$ErrorActionPreference = "Stop"
# The folder that holds nova_xbox_relay.py: this script's folder, or the current folder (if the text was pasted).
$Here = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
if (-not (Test-Path (Join-Path $Here "nova_xbox_relay.py"))) {
    Write-Host "nova_xbox_relay.py was not found next to this script."
    Write-Host "Unzip nova-xbox-relay.zip, open the nova-xbox-relay folder and run, from that folder:"
    Write-Host "    powershell -ExecutionPolicy Bypass -File .\xbox-relay.ps1"
    return
}
$Home_ = Join-Path $env:LOCALAPPDATA "NOVA\xbox-relay"
$Venv = Join-Path $Home_ "venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$Script = Join-Path $Home_ "nova_xbox_relay.py"
$OpenAppxVersion = "0.7.0"

function Find-Python {
    foreach ($c in @("py -3", "python")) {
        try {
            $v = & cmd /c "$c -c ""import sys; print('%d.%d' % sys.version_info[:2])"" 2>nul"
            if ($LASTEXITCODE -eq 0 -and [version]$v -ge [version]"3.10") { return $c }
        } catch {}
    }
    return $null
}

$python = Find-Python
if (-not $python) {
    Write-Host "Python 3.10 or newer is needed and was not found."
    $ok = Read-Host "Install Python 3.12 now with winget (free)? [y/N]"
    if ($ok -notmatch '^[yY]') { Write-Host "Stopped. Install Python from python.org and run this script again."; exit 1 }
    winget install --id Python.Python.3.12 --scope user --exact --silent
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path
    $python = Find-Python
    if (-not $python) { Write-Host "Python was installed; open a new PowerShell window and run this script again."; exit 1 }
}

New-Item -ItemType Directory -Force -Path $Home_ | Out-Null
if (-not (Test-Path $Py)) { & cmd /c "$python -m venv ""$Venv""" }
& $Py -m pip install --disable-pip-version-check --quiet "openappx==$OpenAppxVersion"
# Run from the install folder itself (kit unzipped there): the files are already in place, copying them onto themselves fails.
$SameFolder = (Resolve-Path $Here).Path.TrimEnd('\') -ieq (Resolve-Path $Home_).Path.TrimEnd('\')
if (-not $SameFolder) {
    Copy-Item (Join-Path $Here "nova_xbox_relay.py") $Script -Force
    if (Test-Path (Join-Path $Here "nova_unity_host.py")) { Copy-Item (Join-Path $Here "nova_unity_host.py") (Join-Path $Home_ "nova_unity_host.py") -Force }
}
$env:NOVA_RELAY_HOME = $Home_

if (-not (Test-Path (Join-Path $Home_ "config.json"))) {
    Write-Host ""
    Write-Host "Pairing. On the Xbox: Dev Home -> Remote Access settings shows the address and lets you set the"
    Write-Host "Device Portal username and password. In NOVA: Settings -> Xbox console -> Pair a relay gives the code."
    Write-Host "No Xbox right now? Leave the console address empty: the relay is paired for Unity only."
    & $Py $Script pair
    if ($LASTEXITCODE -ne 0) { Write-Host "Pairing did not finish."; exit 1 }
}

# Stop a relay that is already running (an older copy keeps its settings in memory); only this relay's processes.
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*nova_xbox_relay.py*run*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

$auto = Read-Host "Start the relay automatically when you sign in to Windows? [y/N]"
if ($auto -match '^[yY]') {
    $pyw = Join-Path $Venv "Scripts\pythonw.exe"
    $action = New-ScheduledTaskAction -Execute $pyw -Argument """$Script"" run" -WorkingDirectory $Home_
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0
    Register-ScheduledTask -TaskName "NOVA Xbox relay" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    [Environment]::SetEnvironmentVariable("NOVA_RELAY_HOME", $Home_, "User")
    Start-ScheduledTask -TaskName "NOVA Xbox relay"
    Write-Host "The relay now starts at sign-in. Stop it: Unregister-ScheduledTask -TaskName 'NOVA Xbox relay'"
} else {
    Write-Host "Starting the relay in this window (Ctrl+C stops it)."
    & $Py $Script run
}
