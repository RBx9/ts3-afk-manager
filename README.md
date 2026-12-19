# RBx9 AFK Manager

[Windows releases](https://github.com/RBx9/ts3-afk-manager/releases) · TeamSpeak 3 ServerQuery · Python 3.11

## First connection

1. Run AFK_Manager.exe on Windows. Import a trusted 1.9 file if offered. Passwords in the new profiles file under %LOCALAPPDATA%\RBx9\AFK Manager are protected for your Windows account. Remove any old plaintext copies after verifying migration.
2. Enter the host, raw ServerQuery port (default 10011), virtual server ID and query login. Use an encrypted tunnel or trusted private network. Raw ServerQuery does not encrypt credentials in transit. Give the account only the permissions to list channels, groups and clients, move clients and optionally poke them.
3. Connect in preview. In AFK rules, browse the server directory, choose the AFK channel and review exemptions. The old defaults are 900 seconds, channel 9 and server groups 6 and 10. IDs vary by server. Blank lists disable exemptions.
4. Save rules and inspect the Overview. Clear Preview and save again when ready. Disconnect before editing credentials or switching profiles. Save edits before switching profiles or exiting. The last saved profile controls launch and auto-connect.
5. Hide to tray keeps the engine running. Closing the window quits. Activity keeps the last 1,000 entries in memory. Export CSV before exit to keep a copy. Check for updates opens the GitHub release page for manual download.

## How the policy works

Scans run approximately every five seconds. The warning is optional and may be missed for very short windows. A successful move may trigger a poke. Return is optional and applies only to clients moved during this connection with matching unique and client IDs, still in AFK, whose reported idle time drops below ten seconds. Manual AFK joins are left alone. Reconnecting discards return history. Missing client data is skipped. Rejected moves wait a minute before retry. Network failures retry after 3–60 seconds. Correct rejected logins or missing permissions manually and reconnect.

## Build on Windows

Use Python 3.11 from the repository root.

    python -m pip install -r requirements.txt
    python -m unittest -v
    python AFK_Manager.py --self-test
    pyinstaller --onefile --noconsole --icon=icon.ico AFK_Manager.py

The release workflow tests the packaged executable before publishing it and a SHA-256 checksum. Update VERSION and CURRENT_VERSION together for a new release. The publisher updates version.txt alongside the EXE for 1.9 users.
