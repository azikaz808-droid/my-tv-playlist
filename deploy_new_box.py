#!/usr/bin/env python3
"""Zero-Touch deployment for a new Tanix W2 box ("Golden Image").

Что делает:
  1. ставит все APK из apks/ (NoDpiTube вместо SmartTube);
  2. настраивает главный экран лаунчера (только 6 плиток, порядок «золотого образа»);
  3. прозрачность виджетов = 35 %, служба курсора выключена;
  4. копирует обои в files/wallpapers/ лаунчера;
  5. заливает televizo.backup и запускает Televizo;
  6. агрессивный debloat (Tanix/Oranth/Google-мусор), с журналом для отката;
  7. назначает ru.azik.mytvlauncher домашним лаунчером.

Запуск:
    python deploy_new_box.py
    python deploy_new_box.py --dry-run
    python deploy_new_box.py --serial <serial> --no-debloat
    python deploy_new_box.py --restore deploy_report.json

Требования: Windows/Linux, Python 3.10+, adb в PATH (или ANDROID_SDK_ROOT).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent
DEFAULT_APKS = ROOT / "apks"
DEFAULT_WALLPAPERS = ROOT / "wallpapers"
DEFAULT_REPORT = ROOT / "deploy_report.json"
DEFAULT_LOG = ROOT / "deploy_new_box.log"

# ---------------------------------------------------------------- packages ---
LAUNCHER = "ru.azik.mytvlauncher"
LAUNCHER_ACTIVITY = f"{LAUNCHER}/.MainActivity"
NO_DPI_TUBE = "com.youtube.commensal"       # наш YouTube (вместо SmartTube)
SEENA = "com.seena.app"
ALPAC = "cc.alcopa.tv"
TELEVIZO = "com.ottplay.ottplay"
VITRINA = "tv.vitrina.tvclient"
FILE_MANAGER = "com.alphainventor.filemanager"
NETFIX = "com.rupleide.netfix"
DDD_PLAYER = "top.rootu.dddplayer"

# Порядок плиток на главном экране «золотого образа».
GOLDEN_ORDER = [NO_DPI_TUBE, SEENA, ALPAC, TELEVIZO, VITRINA, FILE_MANAGER]
# Витрина ТВ не входит в TARGETS лаунчера — добавляем её как extra.
GOLDEN_EXTRA = [VITRINA]

# Пакеты, которые НИКОГДА не отключаем.
PROTECT = {
    LAUNCHER,
    "android",
    "android.ext.services",
    "android.ext.shared",
    "com.android.systemui",
    "com.android.systemui.statusbar.tv.TvStatusBar",
    "com.android.systemui.plugin",
    "com.android.settings",
    "com.android.tv.settings",
    "com.android.tv",
    "com.android.tv.remote",
    "com.android.bluetooth",
    "com.android.bluetoothmidiservice",
    "com.android.inputdevices",
    "com.android.keychain",
    "com.android.providers.settings",
    "com.android.providers.media",
    "com.android.providers.media.module",
    "com.android.providers.downloads",
    "com.android.providers.contacts",
    "com.android.providers.tv",
    "com.android.packageinstaller",
    "com.android.permissioncontroller",
    "com.android.externalstorage",
    "com.android.mtp",
    "com.android.location.fused",
    "com.android.networkstack",
    "com.android.networkstack.permissionconfig",
    "com.android.networkstack.tethering",
    "com.android.networkstack.tethering.droidlogic",
    "com.android.networkstack.tethering.inprocess.droidlogic",
    "com.android.wifi.resources",
    "com.android.se",
    "com.android.shell",
    "com.android.webview",
    "com.android.dynsystem",
    "com.android.modulemetadata",
    "com.android.certinstaller",
    "com.android.captiveportallogin",
    "com.android.hotspot2.osulogin",
    "com.android.vpndialogs",
    "com.android.proxyhandler",
    "com.android.statementservice",
    "com.android.inputmethod.latin",
    "com.android.soundpicker",
    "com.android.providers.userdictionary",
    "com.android.localtransport",
    "com.android.sharedstoragebackup",
    "com.android.vending",
    "com.google.android.gms",
    "com.google.android.gsf",
    "com.google.android.ext.services",
    "com.google.android.ext.shared",
    "com.google.android.katniss",
    "com.google.android.tv",
    "com.google.android.atv.widget",
    "com.droidlogic",
    "com.droidlogic.miracast",
    "com.droidlogic.overlay",
    "com.oranth.accessibility",  # Netflix accessibility bridge
    NETFIX,
    DDD_PLAYER,
    NO_DPI_TUBE,
    SEENA,
    ALPAC,
    TELEVIZO,
    VITRINA,
    FILE_MANAGER,
}

# Точные пакеты-кандидаты на отключение (Tanix W2 / Amlogic / Google TV).
DEBLOAT_EXACT = [
    # стоковые лаунчеры и выбор лаунчера
    "com.oranth.tvlauncher",
    "com.oranth.homepicker",
    "com.google.android.tvlauncher",
    "com.google.android.leanbacklauncher",
    "com.google.android.apps.tv.launcherx",
    # Oranth / Tanix мусор
    "com.oranth.setupwizard",
    "com.oranth.upgradeapplication",
    "com.oranth.ledstatus",
    "com.oranth.atvapplist",
    "com.oranth.filebrowser",
    "com.cskj.factorytest",
    # Amlogic/DroidLogic лишнее
    "com.droidlogic.updater",
    "com.droidlogic.FileBrower",
    "com.droidlogic.appinstall",
    "com.droidlogic.videoplayer",
    "com.droidlogic.wifion",
    "com.droidlogic.mediacenter",
    # Google-обвязка, не нужная на ТВ
    "com.google.android.backdrop",
    "com.google.android.landscape",
    "com.google.android.tvrecommendations",
    "com.google.android.tv.remote.service",
    "com.google.android.partnersetup",
    "com.google.android.onetimeinitializer",
    "com.google.android.syncadapters.calendar",
    "com.google.android.syncadapters.contacts",
    "com.google.android.backuptransport",
    "com.google.android.tag",
    # медиа-хлам
    "com.android.camera2",
    "com.android.gallery3d",
    "com.android.music",
    "com.android.musicfx",
    "com.android.printspooler",
    "com.android.traceur",
    "com.android.htmlviewer",
    "com.android.dreams.basic",
    "com.android.wallpaperbackup",
    "com.android.providers.calendar",
    "com.android.cts.ctsshim",
    "com.android.cts.priv.ctsshim",
    "com.android.bookmarkprovider",
]

# Медиа-хлам и магазины, которых в «золотом образе» быть не должно.
BLOAT_STORE = [
    "cm.aptoidetv.pt",            # Aptoide TV
    "com.cetusplay.remoteservice",  # CetusPlay
    "com.yyt.zapptv",             # Zapp TV
    "org.xbmc.kodi",              # Kodi
    "org.courville.nova",         # Nova Video Player
    "com.mxtech.videoplayer.ad",  # MX Player
    "com.clap.netflix",           # Netflix (TV-сборка)
    "com.netflix.ninja",
    "com.netflix.mediaclient",
    "com.vv.browser",             # стоковый «Open Browser»
    "com.google.android.youtube.tv",   # родной YouTube (нам нужен NoDpiTube)
]
DEBLOAT_EXACT += BLOAT_STORE

# Эти пакеты не просто отключаем, а сносим для пользователя 0:
# `pm uninstall --user 0` убирает иконку из лаунчера и освобождает место,
# при этом сам APK остаётся в системе (откат — `pm install-existing`).
REMOVE_USER = BLOAT_STORE

# Префиксы вендорского мусора (PROTECT имеет приоритет).
DEBLOAT_PREFIX = [    "com.tanix.",
    "com.cskj.",
    "com.oranth.",
    "com.droidlogic.updater",
    "com.droidlogic.FileBrower",
    "com.droidlogic.appinstall",
    "com.droidlogic.videoplayer",
    "com.droidlogic.wifion",
    "com.droidlogic.mediacenter",
]

EXPECTED_PACKAGES = {
    "app-debug.apk": LAUNCHER,
    "NoDpiTube.apk": NO_DPI_TUBE,
    "Seena.apk": SEENA,
    "Alpac.apk": ALPAC,
    "Televizo.apk": TELEVIZO,
    "Витрина ТВ.apk": VITRINA,
    "Файловый менеджер + .apk": FILE_MANAGER,
    "NetFix.apk": NETFIX,
    "dddplaer.apk": DDD_PLAYER,
}

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


# ---------------------------------------------------------------- helpers ---
class Repo:
    """Мини-парсер бинарного AndroidManifest.xml (package / versionName)."""

    STRING_POOL = 0x0001
    START_ELEMENT = 0x0102

    @classmethod
    def read(cls, apk: Path) -> str:
        try:
            with zipfile.ZipFile(apk) as z:
                data = z.read("AndroidManifest.xml")
        except Exception:
            return ""
        offset, strings = 8, []
        while offset + 8 <= len(data):
            ctype, header_size, chunk_size = struct.unpack_from("<HHI", data, offset)
            if chunk_size < 8 or offset + chunk_size > len(data):
                break
            if ctype == cls.STRING_POOL:
                strings = cls._strings(data, offset)
            elif ctype == cls.START_ELEMENT:
                tag = cls._str(strings, struct.unpack_from("<I", data, offset + 20)[0])
                attr_start = struct.unpack_from("<H", data, offset + 24)[0]
                attr_size = struct.unpack_from("<H", data, offset + 26)[0]
                attr_count = struct.unpack_from("<H", data, offset + 28)[0]
                if tag == "manifest":
                    base = offset + 16 + attr_start
                    for i in range(attr_count):
                        a = base + i * attr_size
                        name = cls._str(strings, struct.unpack_from("<I", data, a + 4)[0])
                        raw = struct.unpack_from("<I", data, a + 8)[0]
                        atype = data[a + 15]
                        adata = struct.unpack_from("<I", data, a + 16)[0]
                        if name == "package":
                            value = cls._str(strings, raw) if raw else (cls._str(strings, adata) if atype == 0x03 else "")
                            if value:
                                return value
            offset += chunk_size
        return ""

    @classmethod
    def _strings(cls, data: bytes, offset: int) -> list[str]:
        count = struct.unpack_from("<I", data, offset + 8)[0]
        flags = struct.unpack_from("<I", data, offset + 16)[0]
        start = offset + struct.unpack_from("<I", data, offset + 20)[0]
        utf8 = bool(flags & 0x100)
        out: list[str] = []
        for i in range(count):
            rel = struct.unpack_from("<I", data, offset + 28 + 4 * i)[0]
            p = start + rel
            if utf8:
                n = data[p]
                p += 1 if n < 0x80 else 2
                if n >= 0x80:
                    n = ((n & 0x3F) << 8) | data[p - 1] if n & 0x40 else n & 0x7F
                bl = data[p]
                p += 1
                out.append(data[p:p + bl].decode("utf-8", "replace"))
            else:
                n = struct.unpack_from("<H", data, p)[0]
                p += 2
                out.append(data[p:p + 2 * n].decode("utf-16-le", "replace"))
        return out

    @staticmethod
    def _str(strings: list[str], idx: int) -> str:
        return strings[idx] if 0 <= idx < len(strings) else ""


@dataclass
class Deploy:
    serial: str
    adb: str
    dry_run: bool = False
    report: dict = field(default_factory=dict)

    def log(self, text: str) -> None:
        print(text, flush=True)
        with open(DEFAULT_LOG, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")

    def adb_cmd(self, *cmd: str, timeout: int = 180) -> subprocess.CompletedProcess:
        args = [self.adb, "-s", self.serial, *cmd]
        if self.dry_run:
            return subprocess.CompletedProcess(args, 0, "", "")
        return subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout,
        )

    def sh(self, command: str, timeout: int = 120) -> str:
        if self.dry_run:
            print(f"    [dry] adb shell {command}")
            return ""
        res = self.adb_cmd("shell", command, timeout=timeout)
        if res.returncode != 0:
            raise RuntimeError(f"adb shell failed ({res.returncode}): {command}\n{res.stderr.strip()}")
        return res.stdout

    def sh_soft(self, command: str, timeout: int = 120) -> tuple[bool, str]:
        try:
            return True, self.sh(command, timeout=timeout)
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def push(self, local: Path, remote: str) -> None:
        if self.dry_run:
            print(f"    [dry] adb push {local} {remote}")
            return
        res = self.adb_cmd("push", str(local), remote, timeout=600)
        if res.returncode != 0:
            raise RuntimeError(f"push failed: {local} -> {remote}\n{res.stderr.strip()}")

    def push_soft(self, local: Path, remote: str) -> tuple[bool, str]:
        try:
            self.push(local, remote)
            return True, ""
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def install(self, apk: Path) -> tuple[bool, str]:
        if self.dry_run:
            print(f"    [dry] adb install -r -d {apk.name}")
            return True, ""
        install_path = apk
        tmp_dir = None
        if not apk.name.isascii():
            try:
                tmp_dir = Path(tempfile.mkdtemp(prefix="deploy_tmp_", dir=str(ROOT)))
                install_path = tmp_dir / "app.apk"
                shutil.copy2(apk, install_path)
            except OSError as exc:
                if tmp_dir:
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                return False, f"не удалось подготовить APK: {exc}"
        try:
            last = ""
            for extra in (["-d"], []):
                try:
                    res = self.adb_cmd("install", "-r", *extra, str(install_path), timeout=900)
                except Exception as exc:  # noqa: BLE001
                    last = str(exc)
                    continue
                out = (res.stdout or "") + (res.stderr or "")
                last = out.strip()
                if res.returncode == 0 and "Success" in out:
                    return True, last
            return False, last
        finally:
            if tmp_dir:
                shutil.rmtree(tmp_dir, ignore_errors=True)


# --------------------------------------------------------------- preflight ---
def find_adb() -> str:
    candidates = [
        shutil.which("adb"),
        os.environ.get("ANDROID_HOME") and str(Path(os.environ["ANDROID_HOME"]) / "platform-tools" / "adb.exe"),
        os.environ.get("ANDROID_SDK_ROOT") and str(Path(os.environ["ANDROID_SDK_ROOT"]) / "platform-tools" / "adb.exe"),
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk" / "platform-tools" / "adb.exe"),
        r"C:\Android\Sdk\platform-tools\adb.exe",
        str(ROOT / "adb.exe"),
        str(ROOT / "tools" / "adb.exe"),
    ]
    for item in candidates:
        if item and Path(item).is_file():
            return str(item)
    raise SystemExit(
        "adb не найден.\n"
        "Установите Platform Tools и добавьте в PATH, либо положите adb.exe в папку проекта.\n"
        "https://developer.android.com/tools/releases/platform-tools"
    )


def pick_serial(adb: str, requested: str | None) -> str:
    res = subprocess.run([adb, "devices"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    devices = []
    for line in res.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
        elif len(parts) >= 2 and parts[1] == "unauthorized":
            print(f"! {parts[0]}: статус unauthorized — подтвердите отладку на ТВ.")
    if requested:
        if requested not in devices:
            raise SystemExit(f"Устройство {requested} не найдено среди готовых: {devices or '—'}")
        return requested
    if not devices:
        raise SystemExit("Нет подключённых устройств. Включите отладку по USB и подтвердите «Разрешить».")
    if len(devices) > 1:
        raise SystemExit(f"Подключено несколько устройств: {devices}. Укажите --serial.")
    return devices[0]


def check_assets(args: argparse.Namespace) -> tuple[Path, list[Path], Path | None]:
    apks = Path(args.apks).expanduser().resolve()
    if not apks.is_dir():
        raise SystemExit(f"Папка с APK не найдена: {apks}")
    apk_files = sorted(p for p in apks.glob("*.apk") if p.is_file())
    if not apk_files:
        raise SystemExit(f"В {apks} нет APK.")
    wallpapers = Path(args.wallpapers).expanduser().resolve()
    backups = [
        Path(args.televizo_backup).expanduser().resolve() if args.televizo_backup else None,
        ROOT / "televizo.backup",
        apks / "televizo.backup",
    ]
    backup = next((b for b in backups if b and b.is_file()), None)
    return apks, apk_files, backup


# ------------------------------------------------------------------ stages ---
def stage_device(d: Deploy) -> None:
    d.log("\n[1/9] Проверка устройства")
    model = d.sh("getprop ro.product.model").strip()
    sdk = d.sh("getprop ro.build.version.sdk").strip()
    product = d.sh("getprop ro.product.name").strip()
    d.report["device"] = {"serial": d.serial, "model": model, "sdk": sdk, "product": product}
    d.log(f"    модель: {model} ({product}), Android SDK {sdk}")
    if model.lower() not in {"p281", "w2", "tanix w2"}:
        d.log("    ! Модель не Tanix W2 — продолжаю, но образ проверен на p281.")
    d.sh_soft("input keyevent 224")      # WAKEUP
    d.sh_soft("wm dismiss-keyguard")


def stage_install(d: Deploy, apk_files: list[Path], skip: bool) -> list[str]:
    d.log(f"\n[2/9] Установка приложений ({len(apk_files)})")
    if skip:
        d.log("    пропущено (--skip-install)")
        return []
    installed, failed = [], []
    for apk in apk_files:
        pkg = EXPECTED_PACKAGES.get(apk.name) or Repo.read(apk)
        d.log(f"    • {apk.name}  [{pkg or 'package?'}]")
        ok, msg = d.install(apk)
        if ok:
            if pkg:
                installed.append(pkg)
        else:
            failed.append({"apk": apk.name, "package": pkg or "", "error": msg})
            d.log(f"      ! ошибка: {msg}")
    d.report["installed"] = installed
    d.report["install_failures"] = failed
    if d.dry_run:
        d.log("    (dry-run: фактическая установка не выполнялась)")
    return installed


def stage_verify_install(d: Deploy, installed: list[str]) -> None:
    d.log("\n[3/9] Проверка установленных пакетов")
    if d.dry_run:
        d.log("    (dry-run)")
        return
    have = set()
    for line in d.sh("pm list packages").splitlines():
        if line.startswith("package:"):
            have.add(line.split(":", 1)[1].strip())
    expected = set(EXPECTED_PACKAGES.values())
    missing = sorted(p for p in expected if p not in have and p in installed)
    d.report["missing_packages"] = missing
    for pkg in sorted(expected & have):
        d.log(f"    ✓ {pkg}")
    for pkg in missing:
        d.log(f"    ! не установился: {pkg}")
    # SmartTube не ставим: если он был — предупреждаем.
    if "org.smarttube.stable" in have:
        d.log("    ! на устройстве есть org.smarttube.stable — удалите вручную (мы ставим NoDpiTube).")


def stage_debloat(d: Deploy, enabled: bool) -> list[str]:
    d.log("\n[4/9] Debloat (отключение мусора)")
    if not enabled:
        d.log("    пропущено (--no-debloat)")
        return []
    if d.dry_run:
        d.log(f"    будет отключено до {len(set(DEBLOAT_EXACT))} точных пакетов + префиксы")
        for pkg in DEBLOAT_EXACT:
            d.log(f"    [dry] pm disable-user --user 0 {pkg}")
        for pkg in REMOVE_USER:
            d.log(f"    [dry] pm uninstall --user 0 {pkg}")
        return []

    all_pkgs = set()
    disabled_now = set()
    for line in d.sh("pm list packages").splitlines():
        if line.startswith("package:"):
            all_pkgs.add(line.split(":", 1)[1].strip().removesuffix(" (disabled)"))
    for line in d.sh("pm list packages -d").splitlines():
        if line.startswith("package:"):
            disabled_now.add(line.split(":", 1)[1].strip().removesuffix(" (disabled)"))

    # 1) Сначала сносим магазины/плееры для пользователя 0 (быстрее отключаемого
    #    disable-user: пропадает иконка и ярлык в лаунчере).
    removed: list[str] = []
    for pkg in REMOVE_USER:
        if pkg not in all_pkgs:
            continue
        ok, out = d.sh_soft(f"pm uninstall --user 0 {pkg}")
        if ok and "Success" in out:
            removed.append(pkg)
            d.log(f"    × удалён: {pkg}")
        else:
            d.log(f"    ~ {pkg}: не удалился ({out.strip().splitlines()[-1][:80] if out.strip() else '—'}), отключим")
    d.report["removed_user0"] = removed

    targets: list[str] = []
    for pkg in sorted(all_pkgs):
        if pkg in PROTECT or pkg in disabled_now:
            continue
        if pkg in DEBLOAT_EXACT or any(pkg.startswith(pref) for pref in DEBLOAT_PREFIX):
            targets.append(pkg)

    if not targets:
        d.log("    нечего отключать — всё уже вычищено.")
        return []

    disabled: list[str] = []
    failed: list[str] = []
    for pkg in targets:
        ok, out = d.sh_soft(f"pm disable-user --user 0 {pkg}")
        if ok and "new state: disabled" in out:
            disabled.append(pkg)
            d.log(f"    − {pkg}")
        else:
            failed.append(pkg)
            d.log(f"    ! {pkg}: {(out or 'не отключился').strip().splitlines()[-1][:120]}")
    d.report["disabled"] = disabled
    d.report["debloat_failed"] = failed
    d.report["disabled_before"] = sorted(disabled_now)
    d.log(f"    итог: отключено {len(disabled)}, защищено/нельзя {len(failed)}")
    return disabled


def stage_prefs(d: Deploy, opacity: float) -> None:
    d.log("\n[5/9] Настройки лаунчера (плитки, прозрачность)")
    if d.dry_run:
        d.log(f"    order: {'|'.join(GOLDEN_ORDER)}")
        d.log(f"    extra: {'|'.join(GOLDEN_EXTRA)}")
        d.log(f"    widget_opacity: {opacity}")
        return
    d.sh_soft(f"am force-stop {LAUNCHER}")
    tiles = (
        "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n"
        "<map>\n"
        f"    <string name=\"order\">{'|'.join(GOLDEN_ORDER)}</string>\n"
        f"    <string name=\"extra\">{'|'.join(GOLDEN_EXTRA)}</string>\n"
        "</map>\n"
    )
    ui = (
        "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n"
        "<map>\n"
        "    <boolean name=\"show_clock\" value=\"true\" />\n"
        "    <boolean name=\"show_weather\" value=\"true\" />\n"
        "    <boolean name=\"show_crypto\" value=\"true\" />\n"
        f"    <float name=\"widget_opacity\" value=\"{opacity:.2f}\" />\n"
        "</map>\n"
    )
    for name, xml in (("launcher_tiles.xml", tiles), ("launcher_ui.xml", ui)):
        b64 = base64.b64encode(xml.encode("utf-8")).decode("ascii")
        cmd = (
            f"run-as {LAUNCHER} sh -c 'mkdir -p shared_prefs && "
            f"echo {b64} | base64 -d > shared_prefs/{name}'"
        )
        ok, out = d.sh_soft(cmd)
        if not ok:
            d.report.setdefault("warnings", []).append(
                f"run-as не смог записать {name}: {out}. Установите плитки вручную."
            )
            d.log(f"    ! не удалось записать {name}: {out}")
            continue
        d.log(f"    ✓ {name}")
    # проверка
    ok, out = d.sh_soft(f"run-as {LAUNCHER} cat shared_prefs/launcher_tiles.xml")
    if ok:
        d.report["tiles_ok"] = "order" in out and NO_DPI_TUBE in out
        d.log(f"    проверка плиток: {'OK' if d.report['tiles_ok'] else 'НЕ ОК'}")


def stage_wallpapers(d: Deploy, folder: Path, skip: bool) -> None:
    d.log("\n[6/9] Обои")
    if skip:
        d.log("    пропущено (--skip-wallpapers)")
        return
    images = [p for p in folder.glob("*") if p.suffix.lower() in IMAGE_EXT] if folder.is_dir() else []
    if not folder.is_dir():
        d.log(f"    ! папка {folder} не найдена — обои пропущены.")
        d.report.setdefault("warnings", []).append(f"Нет папки обоев: {folder}")
        return
    if not images:
        d.log(f"    ! в {folder} нет картинок ({', '.join(sorted(IMAGE_EXT))}).")
        d.report.setdefault("warnings", []).append(f"Папка обоев пуста: {folder}")
        return
    remote_dir = f"/sdcard/Android/data/{LAUNCHER}/files/wallpapers/"
    if d.dry_run:
        for img in sorted(images):
            d.log(f"    [dry] push {img.name} -> {remote_dir}")
        return
    d.sh(f"mkdir -p {remote_dir}")
    for img in sorted(images):
        d.push(img, remote_dir + img.name)
        d.log(f"    ✓ {img.name}")
    d.report["wallpapers"] = [p.name for p in sorted(images)]
    # Android 14: adb push создаёт файлы от shell:shell, каталог drwxrws--- (группа
    # ext_data_rw) — приложение-владелец пути не может его прочитать и обоев «нет».
    # Отдаём каталог uid приложения и перезапускаем лаунчер.
    uid_ok, uid = d.sh_soft(f"su 0 stat -c %u /data/data/{LAUNCHER}")
    uid = uid.strip() if uid_ok else ""
    if uid.isdigit():
        d.sh_soft(f"su 0 chown -R {uid}:{uid} {remote_dir}")
        d.sh_soft(f"su 0 chmod -R u+rwX {remote_dir}")
        d.log(f"    владелец обоев: uid {uid} (иначе лаунчер их не видит)")
        d.sh_soft(f"am force-stop {LAUNCHER}")
    else:
        d.log("    ! нет root: обои могут не подхватиться (владелец shell:shell)")
        d.report.setdefault("warnings", []).append("обои: нет root для chown")


def stage_televizo(d: Deploy, backup: Path | None, skip: bool) -> None:
    d.log("\n[7/9] Televizo: бэкап настроек")
    if skip:
        d.log("    пропущено (--skip-televizo)")
        return
    if backup is None:
        d.log("    ! televizo.backup не найден (искал в корне и в apks/) — пропущено.")
        d.report.setdefault("warnings", []).append("televizo.backup не найден")
        return
    if d.dry_run:
        for remote in (
            f"/sdcard/Android/data/{TELEVIZO}/files/televizo.backup",
            "/sdcard/Download/televizo.backup",
        ):
            d.log(f"    [dry] push {backup.name} -> {remote}")
        return
    if not d.dry_run:
        app_dir = f"/sdcard/Android/data/{TELEVIZO}/files"
        # Android 13+ запрещает adb push создавать каталоги в Android/data
        # (remote secure_mkdirs failed: Operation not permitted) — создаём заранее.
        d.sh_soft(f"mkdir -p {app_dir}")
        for remote in (
            f"{app_dir}/televizo.backup",
            "/sdcard/Download/televizo.backup",
        ):
            ok, err = d.push_soft(backup, remote)
            if ok:
                d.log(f"    ✓ {remote}")
            else:
                first = (err or "").strip().splitlines()[0] if err else "unknown"
                d.log(f"    ! не удалось: {remote} — {first}")
                d.report.setdefault("warnings", []).append(f"push {remote}: {first}")
        d.sh_soft(f"monkey -p {TELEVIZO} -c android.intent.category.LAUNCHER 1")
        time.sleep(3)
        d.sh_soft("input keyevent 3")  # BACK to home, приложение остаётся в фоне
        d.log("    бэкап скопирован, но на Android 13/14 Televizo НЕ импортирует его сам:")
        d.log("    «Файловый менеджер +» → Загрузки → televizo.backup → «Открыть как» →")
        d.log("    Текст → Televizo → «Восстановить резервную копию?» → Да.")
        d.report.setdefault("manual_steps", []).append(
            "Televizo: ФМ+ → Загрузки → televizo.backup → Открыть как → Текст → Televizo → Да"
        )
    d.report["televizo_backup"] = backup.name


def stage_accessibility_on(d: Deploy) -> None:
    d.log("\n[8/9] Служба клавиш RemoteInputService — включена")
    comp = f"{LAUNCHER}/ru.azik.mytvlauncher.remote.RemoteInputService"
    assistant = f"{LAUNCHER}/.AssistantActivity"
    if d.dry_run:
        d.log(f"    [dry] settings put secure enabled_accessibility_services {comp}")
        d.log("    [dry] settings put secure accessibility_enabled 1")
        d.log(f"    [dry] cmd role add-role-holder android.app.role.ASSISTANT {LAUNCHER}")
        d.log(f"    [dry] settings put secure assistant {assistant}")
        return

    # После обновления APK Android сам снимает флажок службы доступности,
    # и кнопка микрофона на пульте перестаёт работать — включаем принудительно.
    current = d.sh("settings get secure enabled_accessibility_services").strip()
    parts = [p for p in current.split(":") if p and "null" not in p and p != comp]
    parts.append(comp)
    d.sh(f"settings put secure enabled_accessibility_services '{':'.join(parts)}'")
    d.sh("settings put secure accessibility_enabled 1")

    # Роль ассистента: прошивки сбрасывают её на обновлении пакета.
    d.sh_soft(f"cmd role add-role-holder android.app.role.ASSISTANT {LAUNCHER}")
    d.sh(f"settings put secure assistant {assistant}")
    holders = d.sh_soft("cmd role get-role-holders android.app.role.ASSISTANT")[1]

    time.sleep(2)
    enabled = d.sh("settings get secure enabled_accessibility_services").strip()
    bound = d.sh("dumpsys accessibility | grep -m1 'Bound services'")
    d.report["accessibility_ok"] = comp in enabled
    d.report["accessibility_bound"] = "ru.azik.mytvlauncher" in bound
    d.report["assistant_role"] = LAUNCHER in holders
    d.log(f"    {'✓' if d.report['accessibility_ok'] else '!'} служба: {enabled or 'null'}")
    d.log(f"    {'✓' if d.report['assistant_role'] else '!'} роль ASSISTANT: {holders.strip() or '—'}")


def stage_home(d: Deploy) -> None:
    d.log("\n[9/9] Домашний лаунчер")
    if d.dry_run:
        d.log(f"    [dry] cmd package set-home-activity {LAUNCHER_ACTIVITY}")
        return
    ok, out = d.sh_soft(f"cmd package set-home-activity {LAUNCHER_ACTIVITY}")
    if not ok or "Success" not in out:
        ok2, out2 = d.sh_soft(f"pm set-home-activity {LAUNCHER_ACTIVITY}")
        if not ok2:
            d.log(f"    ! не удалось назначить лаунчер: {out2}")
            d.report.setdefault("warnings", []).append("Не назначен домашний лаунчер")
    resolved = d.sh("cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME")
    d.report["home_resolved"] = LAUNCHER in resolved
    d.log(f"    HOME → {resolved.strip().splitlines()[-1] if resolved.strip() else '?'}")
    d.sh_soft(f"am start -n {LAUNCHER_ACTIVITY}")
    time.sleep(4)
    resumed = d.sh_soft("dumpsys activity activities | grep -m1 mResumedActivity")[1]
    d.report["launcher_resumed"] = LAUNCHER in resumed


def restore(d: Deploy, report_path: Path) -> None:
    data = json.loads(report_path.read_text(encoding="utf-8"))
    pkgs = data.get("disabled", [])
    d.log(f"Откат debloat: включить {len(pkgs)} пакетов…")
    for pkg in pkgs:
        ok, out = d.sh_soft(f"pm enable {pkg}")
        d.log(f"    {'✓' if ok else '!'} {pkg}")
    d.log("Готово. Перезагрузите приставку.")


# -------------------------------------------------------------------- main ---
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-Touch deploy для новой приставки Tanix W2")
    parser.add_argument("--serial", help="serial устройства (adb devices)")
    parser.add_argument("--apks", default=str(DEFAULT_APKS), help="папка с APK")
    parser.add_argument("--wallpapers", default=str(DEFAULT_WALLPAPERS), help="папка с обоями")
    parser.add_argument("--televizo-backup", help="путь к televizo.backup")
    parser.add_argument("--opacity", type=float, default=0.35, help="прозрачность виджетов (0.35–1.0)")
    parser.add_argument("--dry-run", action="store_true", help="только показать план")
    parser.add_argument("--skip-install", action="store_true")
    parser.add_argument("--skip-wallpapers", action="store_true")
    parser.add_argument("--skip-televizo", action="store_true")
    parser.add_argument("--no-debloat", action="store_true")
    parser.add_argument("--restore", metavar="REPORT_JSON", help="включить пакеты из отчёта деплоя")
    args = parser.parse_args(argv)

    if not 0.35 <= args.opacity <= 1.0:
        raise SystemExit("--opacity должен быть в диапазоне 0.35…1.0")

    adb = find_adb()
    serial = pick_serial(adb, args.serial)
    d = Deploy(serial=serial, adb=adb, dry_run=args.dry_run)

    if DEFAULT_LOG.exists():
        DEFAULT_LOG.write_text("", encoding="utf-8")
    d.log("=" * 64)
    d.log(f" Мой ТВ бокс · Zero-Touch deploy · {datetime.now():%Y-%m-%d %H:%M:%S}")
    d.log(f" serial: {serial}{'  [DRY-RUN]' if args.dry_run else ''}")
    d.log("=" * 64)

    if args.restore:
        restore(d, Path(args.restore))
        return 0

    apks_dir, apk_files, backup = check_assets(args)
    d.log(f" APK: {len(apk_files)} шт. в {apks_dir}")
    d.log(f" televizo.backup: {backup or 'НЕ НАЙДЕН'}")
    wall_dir = Path(args.wallpapers).expanduser().resolve()
    d.log(f" обои: {wall_dir if wall_dir.is_dir() else 'папка не найдена'}")

    try:
        stage_device(d)
        stage_install(d, apk_files, args.skip_install)
        stage_verify_install(d, d.report.get("installed", []))
        stage_debloat(d, enabled=not args.no_debloat)
        stage_prefs(d, opacity=args.opacity)
        stage_wallpapers(d, wall_dir, args.skip_wallpapers)
        stage_televizo(d, backup, args.skip_televizo)
        stage_accessibility_on(d)
        stage_home(d)
    except KeyboardInterrupt:
        d.log("\nПрервано пользователем.")
        return 130
    except Exception as exc:  # noqa: BLE001
        d.log(f"\nФАТАЛЬНАЯ ОШИБКА: {exc}")
        d.report.setdefault("errors", []).append(str(exc))
        _write_report(d, args)
        return 1

    d.log("\n" + "=" * 64)
    d.log(" ГОТОВО")
    d.log(f" установлено: {len(d.report.get('installed', []))}")
    d.log(f" отключено:  {len(d.report.get('disabled', []))}")
    warnings = d.report.get("warnings", [])
    for w in warnings:
        d.log(f" ! {w}")
    d.log(f" отчёт: {DEFAULT_REPORT}")
    d.log("=" * 64)
    _write_report(d, args)
    return 0


def _write_report(d: Deploy, args: argparse.Namespace) -> None:
    d.report["generated_at"] = datetime.now().isoformat(timespec="seconds")
    d.report["dry_run"] = args.dry_run
    DEFAULT_REPORT.write_text(json.dumps(d.report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
