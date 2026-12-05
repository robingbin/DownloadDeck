"""Registers the native messaging host for Chromium browsers (Chrome, Edge, Brave, Opera,
Vivaldi, Chromium) and Firefox - current user only, no admin rights.

Chromium: allowed_origins = every ID a local browser profile gave our unpacked extension
(the ID depends on the folder) + the store IDs once the extension is published.
Firefox: allowed_extensions = the add-on's fixed ID from its manifest.
"""
import glob
import json
import os
import sys

HOST = "com.downloaddeck.bridge"
FIREFOX_ID = "downloaddeck@robingbin.github.io"
# fill in after publishing (Chrome Web Store / Edge Add-ons give each listing a fixed ID)
STORE_IDS: list[str] = []
FROZEN = getattr(sys, "frozen", False)
HERE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
EXT_DIR = os.path.join(HERE, "chrome-extension")
LOCAL = os.environ.get("LOCALAPPDATA", "")
ROAMING = os.environ.get("APPDATA", "")

# name: (native-messaging registry key, profile Preferences globs)
BROWSERS = {
    "Chrome": (r"Software\Google\Chrome\NativeMessagingHosts", [os.path.join(LOCAL, r"Google\Chrome\User Data\*")]),
    "Edge": (r"Software\Microsoft\Edge\NativeMessagingHosts", [os.path.join(LOCAL, r"Microsoft\Edge\User Data\*")]),
    "Brave": (r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts",
              [os.path.join(LOCAL, r"BraveSoftware\Brave-Browser\User Data\*")]),
    # Opera reads Chrome's registry key
    "Opera": (None, [os.path.join(ROAMING, r"Opera Software\Opera Stable"),
                     os.path.join(ROAMING, r"Opera Software\Opera Stable\*"),
                     os.path.join(ROAMING, r"Opera Software\Opera GX Stable"),
                     os.path.join(ROAMING, r"Opera Software\Opera GX Stable\*")]),
    "Vivaldi": (r"Software\Vivaldi\NativeMessagingHosts", [os.path.join(LOCAL, r"Vivaldi\User Data\*")]),
    "Chromium": (r"Software\Chromium\NativeMessagingHosts", [os.path.join(LOCAL, r"Chromium\User Data\*")]),
}
FIREFOX_KEY = r"Software\Mozilla\NativeMessagingHosts"


def _profile_settings(browser):
    for root in BROWSERS[browser][1]:
        for pref in glob.glob(os.path.join(root, "*Preferences")):
            try:
                with open(pref, encoding="utf-8") as f:
                    yield json.load(f).get("extensions", {}).get("settings", {}) or {}
            except (OSError, ValueError):
                continue


def installed_ids(browser=None):
    """IDs of our unpacked extension (or the store one) in local browser profiles."""
    ids = set()
    target = os.path.normcase(os.path.normpath(EXT_DIR))
    for b in ([browser] if browser else BROWSERS):
        for settings in _profile_settings(b):
            for ext_id, e in settings.items():
                p = e.get("path") if isinstance(e, dict) else None
                if (p and os.path.normcase(os.path.normpath(p)) == target) or ext_id in STORE_IDS:
                    ids.add(ext_id)
    return ids


def firefox_installed():
    for prof in glob.glob(os.path.join(ROAMING, r"Mozilla\Firefox\Profiles\*")):
        try:
            with open(os.path.join(prof, "extensions.json"), encoding="utf-8") as f:
                addons = json.load(f).get("addons", [])
        except (OSError, ValueError):
            continue
        if any(a.get("id") == FIREFOX_ID and a.get("active") for a in addons):
            return True
    return False


def register():
    if sys.platform != "win32":
        return False
    import winreg
    ids = installed_ids() | set(STORE_IDS)
    try:
        with open(os.path.join(HERE, "extension_id.txt"), encoding="utf-8") as f:
            ids.add(f.read().strip())
    except OSError:
        pass
    ids.discard("")
    # keep the host manifests in AppData so the app folder can be read-only / anywhere
    folder = os.path.join(LOCAL or HERE, "DownloadDeck")
    os.makedirs(folder, exist_ok=True)
    host = os.path.join(HERE, "native_host.exe" if FROZEN else "native_host.bat")
    chromium = os.path.join(folder, f"{HOST}.json")
    firefox = os.path.join(folder, f"{HOST}.firefox.json")
    base = {"name": HOST, "description": "DownloadDeck browser bridge", "path": host, "type": "stdio"}
    with open(chromium, "w", encoding="utf-8") as f:
        json.dump({**base, "allowed_origins": [f"chrome-extension://{i}/" for i in sorted(ids)]}, f, indent=2)
    with open(firefox, "w", encoding="utf-8") as f:
        json.dump({**base, "allowed_extensions": [FIREFOX_ID]}, f, indent=2)
    keys = [k for k, _ in BROWSERS.values() if k]
    for key in keys:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key + "\\" + HOST) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, chromium)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, FIREFOX_KEY + "\\" + HOST) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, firefox)
    return sorted(ids)


if __name__ == "__main__":
    print(register())
