r"""Builds the browser-store packages from chrome-extension\:
  release\DownloadDeck-extension-chromium-<v>.zip  -> Chrome Web Store / Edge Add-ons / Opera add-ons
  release\DownloadDeck-extension-firefox-<v>.zip   -> addons.mozilla.org (Mozilla signs it)
Run: .venv\Scripts\python.exe tools\build_extensions.py
"""
import json
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from native_reg import FIREFOX_ID  # noqa: E402

SRC = os.path.join(ROOT, "chrome-extension")
OUT = os.path.join(ROOT, "release")


def files():
    for name in sorted(os.listdir(SRC)):
        if name != "manifest.json" and not name.startswith("."):
            yield name


def build(target):
    with open(os.path.join(SRC, "manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    if target == "firefox":
        # Firefox runs MV3 background code as an event page, and needs a fixed add-on ID
        m["background"] = {"scripts": ["background.js"]}
        m["browser_specific_settings"] = {"gecko": {"id": FIREFOX_ID, "strict_min_version": "128.0"}}
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"DownloadDeck-extension-{target}-{m['version']}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(m, indent=2))
        for name in files():
            z.write(os.path.join(SRC, name), name)
    print("built", path)
    return path


if __name__ == "__main__":
    build("chromium")
    build("firefox")
