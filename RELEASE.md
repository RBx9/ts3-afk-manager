# RBx9 AFK Manager 2.0

Windows desktop app for TeamSpeak 3 administrators. Download AFK_Manager.exe, exit 1.9, and run the new executable. Verify the download against SHA256SUMS.txt. The binary is unsigned.

* Live, searchable dashboard with idle times and session totals.
* Preview actions without moving or poking clients. Browse channels and groups, exclude channels, set a warning timer and optionally return active clients.
* Multiple profiles, tray controls, Windows sign-in launch and CSV activity export.
* Windows DPAPI password storage, reconnect backoff, validated settings and confirmed move reporting.

**Upgrading from 1.9** — Keep bot_settings.json beside the EXE for the first launch. Import only a trusted file. The app offers to remove the old plaintext password. Verify the server, group IDs and channel in preview before disabling preview and saving rules. Imported profiles have automatic connection disabled.

ServerQuery uses raw TCP. Use a private connection or encrypted tunnel. See README.md for setup and limitations.
