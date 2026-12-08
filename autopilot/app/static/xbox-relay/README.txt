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

Optional: Unity development host for NOVA Game Studio (native editing, no browser build)
-------------------------------------------------------------------------------------------
Needs Unity (Unity Hub, your own licence), Git, Unity CLI Loop (uloop) and, to watch the Editor, Sunshine + Moonlight.
No Xbox needed for this part: when pairing, leave the console address empty (or run `pair --unity-only`).
Run it as a standard (non-administrator) Windows user. Then, once:
  & "$env:LOCALAPPDATA\NOVA\xbox-relay\venv\Scripts\python.exe" "$env:LOCALAPPDATA\NOVA\xbox-relay\nova_xbox_relay.py" unity-setup --root D:\NovaUnity
and run xbox-relay.ps1 again. NOVA can then only: get/update the project into that folder (your own Git login),
open it in Unity, compile, read errors, run tests, Play/Stop, take a Game view screenshot, try an agent change you
approved in NOVA, and save a checkpoint you asked for. No other commands. Turn it off: ... unity-setup --off
