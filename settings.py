import base64
import json
import os
import sys
import tempfile
from pathlib import Path

HOME = Path(os.getenv("LOCALAPPDATA", Path.home())) / "RBx9" / "AFK Manager"
CONFIG = HOME / "profiles.json"
DEFAULT = dict(host="", user="", password="", port="10011", sid="1", cid="9",
               time="900", warning="0", exempt="6, 10", ignored="", poke=True,
               restore=False, preview=True, auto_connect=False, win_startup=False)


def protect(password):
    if not password:
        return ""
    import win32crypt
    blob = win32crypt.CryptProtectData(password.encode(), "RBx9 AFK", None, None, None, 1)
    return base64.b64encode(blob).decode()


def reveal(blob):
    if not blob:
        return ""
    import win32crypt
    return win32crypt.CryptUnprotectData(base64.b64decode(blob), None, None, None, 1)[1].decode()


def write(data, path=CONFIG):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2)
    os.replace(f.name, path)


def read(path=CONFIG):
    if path.exists():
        return json.loads(path.read_text())
    return {"active": "Default", "profiles": {"Default": {}}}


def legacy(path):
    old = json.loads(path.read_text(encoding="utf-8-sig"))
    cfg = {k: old[k] for k in ("cid", "time", "host", "user", "exempt", "poke",
                               "win_startup") if k in old}
    cfg["secret"] = protect(old.get("pass", ""))
    return {"active": "Default", "profiles": {"Default": cfg}}


def startup(enabled):
    if sys.platform != "win32":
        return
    import winreg
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
        name = "AFK_Manager_Pro"
        if enabled:
            cmd = f'"{sys.executable}"'
            if not getattr(sys, "frozen", False):
                cmd += f' "{Path(sys.argv[0]).resolve()}"'
            winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(handle, name)
            except FileNotFoundError:
                pass
