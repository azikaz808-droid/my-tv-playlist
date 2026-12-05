#!/usr/bin/env python3
"""Curated debloat for X96 M200A (Amlogic S7D, Android 14) — "Мой ТВ бокс".

Only disables packages confirmed safe on THIS box. Wi-Fi helpers, TV settings,
RRO overlays, BT-remote and the vendor shell service are deliberately kept.

Usage:
    python _audit/debloat_x96.py --serial 192.168.1.187:37535 [--dry-run]
    python _audit/debloat_x96.py --serial ... --restore _audit/debloat_report.json

Writes _audit/debloat_report.json (list of disabled packages + rollback command).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "_audit" / "debloat_report.json"

# --- 22 of the 23 script targets (com.droidlogic.wifion intentionally kept) ---
FROM_SCRIPT = [
    "com.android.camera2",
    "com.android.cts.ctsshim",
    "com.android.cts.priv.ctsshim",
    "com.android.dreams.basic",
    "com.android.gallery3d",
    "com.android.htmlviewer",
    "com.android.music",
    "com.android.musicfx",
    "com.android.printspooler",
    "com.android.providers.calendar",
    "com.android.wallpaperbackup",
    "com.droidlogic.FileBrower",
    "com.droidlogic.appinstall",
    "com.droidlogic.mediacenter",
    "com.droidlogic.updater",
    "com.google.android.backdrop",
    "com.google.android.onetimeinitializer",
    "com.google.android.partnersetup",
    "com.google.android.syncadapters.calendar",
    "com.google.android.tv.remote.service",
    "com.google.android.tvlauncher",
    "com.google.android.tvrecommendations",
]

# --- vendor bloat absent from the Tanix list ---
VENDOR_BLOAT = [
    "com.yxt.appstore",
    "com.yxt.memoryclean",
    "com.yxt.factorytest",
    "com.chihim.store",
    "com.vv.browser",
    "com.abupdate.fota_demo_iot",
    "com.droidlogic.exoplayer2.demo",
    "com.droidlogic.imageplayer",
    "com.android.deskclock",
    "com.google.android.feedback",
    "com.google.android.play.games",
    "com.google.android.videos",
    "com.google.android.youtube.tvmusic",
    "org.chromium.webview_shell",
]

# --- preinstalled third-party apps (user approved: Kodi, Nova, IPTV, stores) ---
PREINSTALLED = [
    "cm.aptoidetv.pt",
    "com.clap.netflix",
    "com.cetusplay.remoteservice",
    "com.metaxtv.amedia",
    "com.seraphic.openinet.amedia",
    "com.teamsmart.videomanager.tv",
    "com.yyt.zapptv",
    "org.courville.nova",
    "org.xbmc.kodi",
]

TARGETS = list(dict.fromkeys(FROM_SCRIPT + VENDOR_BLOAT + PREINSTALLED))

# Must remain enabled after the run (looped check).
KEEP = [
    "com.droidlogic.wifion",
    "com.droidlogic.tv.settings",
    "com.droidlogic.launcher.provider",
    "com.droidlogic.systemui.overlay",
    "com.droidlogic.tvprovider.overlay",
    "com.droidlogic.tvsettings.energymode.resoverlay",
    "com.droidlogic.wifitetheringoverlay",
    "com.droidlogic.mictoggle",
    "com.yxt.btremote",
    "com.define.shellservice",
    "com.android.bluetooth",
    "com.android.wifi.resources",
    "com.android.tv.settings",
    "com.google.android.tts",
    "com.google.android.apps.mediashell",
    "com.android.appdrawer",
    "com.google.android.youtube.tv",
]


def adb_bin() -> str:
    for c in (shutil.which("adb"),):
        if c:
            return c
    raise SystemExit("adb not found in PATH")


def sh(adb: str, serial: str, cmd: str) -> str:
    res = subprocess.run([adb, "-s", serial, "shell", cmd], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=120)
    return (res.stdout or "") + (res.stderr or "")


def packages(adb: str, serial: str, flag: str = "") -> set[str]:
    out = sh(adb, serial, f"pm list packages {flag}".strip())
    return {l.split(":", 1)[1].strip().removesuffix(" (disabled)")
            for l in out.splitlines() if l.startswith("package:")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--restore", metavar="JSON")
    args = ap.parse_args()
    adb = adb_bin()

    if args.restore:
        data = json.loads(Path(args.restore).read_text(encoding="utf-8"))
        pkgs = data.get("disabled", [])
        print(f"restore: {len(pkgs)} packages")
        for pkg in pkgs:
            out = sh(adb, args.serial, f"pm enable {pkg}")
            print(f"  {'OK ' if 'new state: enabled' in out else '.. '} {pkg}")
        return 0

    installed = packages(adb, args.serial)
    todo = [p for p in TARGETS if p in installed]
    absent = [p for p in TARGETS if p not in installed]
    print(f"targets: {len(TARGETS)} | installed: {len(todo)} | absent: {len(absent)}")
    for p in absent:
        print(f"  (skip, not installed) {p}")

    disabled, failed = [], []
    for pkg in todo:
        if args.dry_run:
            print(f"  [dry] pm disable-user --user 0 {pkg}")
            continue
        out = sh(adb, args.serial, f"pm disable-user --user 0 {pkg}")
        if "new state: disabled" in out:
            disabled.append(pkg)
            print(f"  - {pkg}")
        else:
            failed.append({"package": pkg, "output": out.strip()[-160:]})
            print(f"  ! {pkg}: {out.strip().splitlines()[-1][:120] if out.strip() else 'no output'}")

    if args.dry_run:
        return 0

    still = packages(adb, args.serial, "-d")
    missing_keep = [p for p in KEEP if p in installed and p in still]
    print(f"\ndisabled now: {len(disabled)} | failed: {len(failed)}")
    if missing_keep:
        print("!! CRITICAL: these were supposed to stay enabled but are disabled:")
        for p in missing_keep:
            print("   ", p)
    else:
        print("keep-list check: OK (all protected packages still enabled)")

    data = {
        "device_serial": args.serial,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "disabled": disabled,
        "failed": failed,
        "kept_intentionally": KEEP,
        "restore_command": f"python _audit/debloat_x96.py --serial {args.serial} --restore _audit/debloat_report.json",
    }
    REPORT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"report: {REPORT}")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
