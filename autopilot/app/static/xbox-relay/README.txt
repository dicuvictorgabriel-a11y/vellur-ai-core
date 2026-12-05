NOVA Xbox home relay
====================

Lets NOVA install and launch the games it builds on your Xbox, without exposing the console to the internet.
It runs on a Windows PC that is on the same home network as the Xbox and only connects OUT to NOVA (HTTPS).

1. On the Xbox (Developer Mode): Dev Home -> Remote Access settings: Device Portal on, set a username and password.
   Note the address shown there (e.g. https://192.168.1.134:11443).
2. In NOVA: Settings -> Xbox console: enter the console address, then "Pair a relay" to get a one-time code.
3. On the PC: right-click xbox-relay.ps1 -> Run with PowerShell (or: powershell -ExecutionPolicy Bypass -File .\xbox-relay.ps1).
   Enter NOVA's address, the code, and the Device Portal username/password. The password stays on this PC (Windows DPAPI).

If NOVA says the console certificate changed (normal after the console restarts into Developer Mode), approve the new
certificate in NOVA: Settings -> Xbox console -> "Trust the new certificate" (relay 1.1.0 or newer). Or, on this PC, run in
PowerShell: & "$env:LOCALAPPDATA\NOVA\xbox-relay\venv\Scripts\python.exe" "$env:LOCALAPPDATA\NOVA\xbox-relay\nova_xbox_relay.py" repin

The relay never uninstalls apps, never deletes saved data and never changes console settings or modes.
Restart it after changes: run xbox-relay.ps1 again (it stops the old relay first).
Stop it: close its window, or Unregister-ScheduledTask -TaskName 'NOVA Xbox relay'. Remove it: delete
%LOCALAPPDATA%\NOVA\xbox-relay and revoke the relay in NOVA (Settings -> Xbox console).
