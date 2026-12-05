#!/usr/bin/env python3
"""Classify installed packages against deploy_new_box.py debloat rules."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import deploy_new_box as dep  # noqa: E402

pkgs = [l.split(":", 1)[1].strip() for l in
        (ROOT / "_audit" / "packages.txt").read_text(encoding="utf-8").splitlines()
        if l.startswith("package:")]

script_targets = [p for p in pkgs if p not in dep.PROTECT and (
    p in dep.DEBLOAT_EXACT or any(p.startswith(x) for x in dep.DEBLOAT_PREFIX))]

# Vendor / preinstalled apps that the script does NOT know about.
VENDOR_PREFIXES = ("com.yxt.", "com.droidlogic.", "com.abupdate.", "com.chihim.",
                   "com.define.", "com.vv.", "com.android.appdrawer", "com.android.deskclock",
                   "com.google.android.apps.mediashell", "com.google.android.feedback",
                   "com.google.android.play.games", "com.google.android.videos",
                   "com.google.android.tts", "com.google.android.marvin.talkback",
                   "com.google.android.youtube.tvmusic", "org.chromium.webview_shell",
                   "cm.aptoidetv.", "com.cetusplay.", "com.clap.", "com.metaxtv.",
                   "com.seraphic.", "com.teamsmart.", "com.yyt.", "org.courville.nova",
                   "org.xbmc.kodi", "com.android.camera2", "com.android.gallery3d",
                   "com.android.music", "com.android.musicfx", "com.android.printspooler",
                   "com.android.htmlviewer", "com.android.dreams.basic", "com.android.wallpaperbackup",
                   "com.android.providers.calendar")

uncovered = [p for p in pkgs if p not in dep.PROTECT and p not in script_targets
             and any(p.startswith(x) for x in VENDOR_PREFIXES)]

print("SCRIPT_WOULD_DISABLE", len(script_targets))
for p in script_targets:
    print("   ", p)
print()
print("VENDOR_UNCOVERED", len(uncovered))
for p in uncovered:
    print("   ", p)
