#!/usr/bin/env python3
"""Zero-Touch deployment for a new Tanix W2 box ("Golden Image").

Что делает:
  1. ставит все APK из apks/ (NoDpiTube вместо SmartTube);
  2. настраивает главный экран лаунчера (только 6 плиток, порядок «золотого образа»);
  3. прозрачность виджетов = 35 %, служба курсора выключена;
  4. копирует обои в files/wallpapers/ лаунчера;
  5. заливает televizo.backup и запускает Televizo;
  6. агрессивный debloat (Tanix/Oranth/Google-мусор), с журналом для отката;
     на сертифицированных Google TV деблоат ПОЛНОСТЬЮ отключён (0 пакетов);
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

# Windows: ADB_TRACE заставляет adb писать %TEMP%\adb.log; залоченный антивирусом файл валит
# start-server с "Permission denied". Переменную убираем из окружения и чистим файл перед adb.
os.environ.pop("ADB_TRACE", None)


def _adb_tmp_dir() -> Path:
    """Отдельный TMP для adb: пробуем LOCALAPPDATA, запасной — системный TEMP."""
    for base in (os.environ.get("LOCALAPPDATA"), tempfile.gettempdir()):
        if not base:
            continue
        try:
            d = Path(base) / "MyTVBox" / "adb-tmp"
            d.mkdir(parents=True, exist_ok=True)
            return d
        except OSError:
            continue
    return Path(tempfile.gettempdir())


_ADB_TMP = _adb_tmp_dir()
try:
    os.environ["TMP"] = str(_ADB_TMP)
    os.environ["TEMP"] = str(_ADB_TMP)
except OSError:
    pass


def _adb_env() -> dict[str, str]:
    """Окружение для запуска adb: без ADB_TRACE и с отдельным TEMP (adb.log не залочить)."""
    env = dict(os.environ)
    env.pop("ADB_TRACE", None)
    try:
        adb_tmp = _adb_tmp_dir()
        env["TMP"] = str(adb_tmp)
        env["TEMP"] = str(adb_tmp)
    except OSError:
        pass
    return env


def _clean_adb_log() -> None:
    """Удаляет залоченный adb.log, чтобы adb мог стартовать (ошибка не критична)."""
    try:
        os.remove(os.path.join(tempfile.gettempdir(), "adb.log"))
    except OSError:
        pass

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
    # Play Market оставляем по требованию пользователя (2.6.35): магазин в белом списке.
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

# Медиа-хлам, магазины и браузеры, которых в «золотом образе» быть не должно.
# Эти пакеты удаляются для пользователя 0 (`pm uninstall --user 0`), а если
# система не даёт — отключаются (`pm disable-user --user 0`) как fallback.
BLOAT_STORE = [
    # ---- магазины приложений ----
    "com.android.vending",            # Google Play Market
    "cm.aptoidetv.pt",                # Aptoide TV
    "com.aptoide.partners",
    "ru.vk.store",                    # RuStore
    "com.huawei.appmarket",
    "com.amazon.venezia",             # Amazon Appstore
    "com.aurora.store",
    # ---- браузеры ----
    "com.vv.browser",                 # стоковый «Open Browser»
    "com.android.chrome",
    "com.android.browser",
    "org.mozilla.firefox",
    "com.opera.browser",
    "com.brave.browser",
    "com.microsoft.emmx",
    "com.uc.browser",
    # ---- медиаплееры и стриминг ----
    "org.xbmc.kodi",                  # Kodi
    "org.courville.nova",             # Nova Video Player
    "com.mxtech.videoplayer.ad",      # MX Player
    "com.google.android.videos",      # Google TV «Фильмы»
    "com.clap.netflix",               # Netflix (TV-сборка)
    "com.netflix.ninja",
    "com.netflix.mediaclient",
    "com.amazon.avod.thirdpartyclient",
    "com.disney.disneyplus",
    "com.hulu.plus",
    # ---- YouTube: нам нужен только NoDpiTube ----
    "com.google.android.youtube.tv",
    "com.google.android.youtube",
    # ---- телеметрия/реклама Google TV ----
    "com.google.android.feedback",
    "com.google.android.tvads",
    "com.google.android.gms.location.history",
    "com.cetusplay.remoteservice",    # CetusPlay
    "com.yyt.zapptv",                 # Zapp TV
]
DEBLOAT_EXACT += BLOAT_STORE

# Эти пакеты не просто отключаем, а сносим для пользователя 0:
# `pm uninstall --user 0` убирает иконку из лаунчера и освобождает место,
# при этом сам APK остаётся в системе (откат — `pm install-existing`).
REMOVE_USER = BLOAT_STORE

# Префиксы вендорского мусора (PROTECT имеет приоритет).
DEBLOAT_PREFIX = [
    "com.tanix.",
    "com.x96.",
    "com.xgimi.",
    "com.cskj.",
    "com.oranth.",
    "cm.aptoide.",
    "com.aptoide.",
    "com.mxtech.",
    "com.netflix.",
    "org.xbmc.",
    "com.google.android.youtube",
    "com.google.android.apps.youtube",
    "com.google.android.tvads",
    "com.amazon.avod",
    "com.amazon.venezia",
    "com.droidlogic.updater",
    "com.droidlogic.FileBrower",
    "com.droidlogic.appinstall",
    "com.droidlogic.videoplayer",
    "com.droidlogic.wifion",
    "com.droidlogic.mediacenter",
]

# ---------------------------------------------------------------------------
# WHITELIST для --aggressive.
#
# В агрессивном режиме удаляется ВСЁ, что установлено и не попало сюда.
# Список сознательно широкий: лучше оставить лишний пакет, чем окирпичить
# приставку (SystemUI, Settings, Wi-Fi/Ethernet, Bluetooth, PackageInstaller,
# провайдеры, HAL-обвязка Amlogic, GSF/GMS).
# ---------------------------------------------------------------------------
OUR_APPS = {
    LAUNCHER, NO_DPI_TUBE, SEENA, ALPAC, TELEVIZO, VITRINA,
    FILE_MANAGER, NETFIX, DDD_PLAYER,
}

AGGRESSIVE_PROTECT_PREFIXES = (
    # ядро Android
    "android",
    "com.android.systemui",
    "com.android.settings",
    "com.android.tv.settings",
    "com.android.tv.frameworkpackagestubs",
    "com.android.server.",
    "com.android.providers.",          # settings/media/downloads/telephony/contacts…
    "com.android.phone",
    "com.android.telephony",
    "com.android.internal.",
    "com.android.shell",
    "com.android.keychain",
    "com.android.se",
    "com.android.webview",
    "com.android.packageinstaller",
    "com.android.permissioncontroller",
    "com.google.android.packageinstaller",
    "com.android.certinstaller",
    "com.android.externalstorage",
    "com.android.mtp",
    "com.android.documentsui",
    "com.android.dynsystem",
    "com.android.modulemetadata",
    "com.android.statementservice",
    "com.android.localtransport",
    "com.android.sharedstoragebackup",
    "com.android.vpndialogs",
    "com.android.inputmethod",         # экранная клавиатура/пульт
    "com.google.android.inputmethod",  # Gboard/leanback-клавиатура
    "com.android.intentresolver",      # выбор приложений (файлы/ссылки)
    "com.android.appdrawer",           # системный экран «Приложения»
    "com.android.rkpdapp",             # remote key provisioning (Widevine/DRM)
    "com.android.pacprocessor",        # PAC-прокси
    "com.android.connectivity",        # connectivity resources
    "com.google.android.webview",
    "com.google.android.overlay",      # RRO-оверлеи Google (webview/gtvs config)
    "com.google.android.tts",          # синтез речи
    "com.droidlogic.tv.settings",
    "com.droidlogic.tvsettings",
    "com.android.hotspot2",
    "com.android.captiveportallogin",
    # сеть
    "com.android.networkstack",
    "com.android.wifi",
    "com.android.dhcp",
    "com.android.dns",
    "com.android.bluetooth",
    "com.android.nfc",
    "com.android.ims",
    "com.android.modem",
    # медиа-стек (кодеки/DECODER и HAL-обвязка Amlogic)
    "com.android.media",
    "com.android.audio",
    "com.android.tv",
    "com.google.android.tv",
    "com.google.android.atv.widget",
    "com.google.android.ext.services",
    "com.google.android.ext.shared",
    # системные фреймворки Google (без них ломается стабильность/ассистент)
    "com.google.android.gsf",
    "com.google.android.gms",
    "com.google.android.katniss",       # Google TV-ассистент (голосовой пульт)
    "com.google.android.googlequicksearchbox",  # поиск/Now/ассистент
    "com.google.android.apps.googleassistant",
    "com.google.android.marvin",        # TalkBack/доступность
    "com.google.android.speech",        # распознавание/синтез речи
    "com.google.android.voicesearch",
    "com.google.android.leanbacklauncher",  # стоковый TV-лаунчер: сервисы нужны ассистенту
    "com.google.android.tvrecommendations",  # контент-рекомендации для ассистента
    # наши приложения
    "ru.azik.mytvlauncher",
    "com.youtube.commensal",
    "com.seena.app",
    "cc.alcopa.tv",
    "com.ottplay.ottplay",
    "tv.vitrina.tvclient",
    "com.alphainventor.filemanager",
    "com.rupleide.netfix",
    "top.rootu.dddplayer",
)

# Точный белый список (приоритетнее префиксов, пополняется PROTECT).
AGGRESSIVE_PROTECT_EXACT = set(PROTECT) | OUR_APPS

# ---------------------------------------------------------------------------
# ПРОФИЛИ УСТРОЙСТВ.
#
# OPEN_ANDROID    — китайские приставки (Tanix W2, X96): можно удалять стоковые
#                   лаунчеры и Google-обвязку, как описано в DEBLOAT_*.
# GOOGLE_CERTIFIED — сертифицированные Android TV / Google TV (Google Streamer,
#                   Sony, Philips…): деблоат ВЫКЛЮЧЕН ПОЛНОСТЬЮ (0 пакетов к
#                   удалению). Удаление стоковых лаунчеров/Google-пакетов на
#                   таких приставках приводило к кирпичу.
# ---------------------------------------------------------------------------
PROFILE_OPEN_ANDROID = "OPEN_ANDROID"
PROFILE_GOOGLE_CERTIFIED = "GOOGLE_CERTIFIED"
PROFILES = (PROFILE_GOOGLE_CERTIFIED, PROFILE_OPEN_ANDROID)

# Жёсткая защита для сертифицированных устройств: не удаляем и не отключаем.
GOOGLE_CERTIFIED_PROTECT = {
    # Стоковый лаунчер Google TV (brick-риск при удалении).
    "com.google.android.apps.tv.launcherx",
    "com.google.android.tvlauncher",
    "com.google.android.leanbacklauncher",
    # Умный дом / Chromecast built-in / Google Home.
    "com.google.android.apps.chromecast.app",
    "com.google.android.apps.mediashell",
    "com.google.android.chromecast.chromecastservice",
    "com.google.android.chromecast.chromecastservice.kirkwood",
    "com.google.android.chromecast.chromecastservice.kirkwoodaudio",
    "com.google.android.chromecast.chromecastserviceoverlay",
    "com.google.android.chromecast.appstate",
    "com.google.android.chromecast.setupcustomization",
    "com.google.tv.settings.chromecast",
}

# Признаки сертифицированного устройства (по установленным пакетам).
CERTIFIED_LAUNCHERX = "com.google.android.apps.tv.launcherx"
CERTIFIED_TVLAUNCHER = "com.google.android.tvlauncher"
CERTIFIED_MEDIASHELL = "com.google.android.apps.mediashell"


BROWSER_SPLIT_NAMES = (
    "Browser_base.apk",
    "Browser_arch.apk",
    "Browser_ru.apk",
    "Browser_dpi.apk",
)
BROWSER_PKG = "com.internet.tvbrowser"
BROWSER_TV_BRO_PKG = "com.phlox.tvwebbrowser.gecko"
BROWSER_TV_BRO_NAMES = ("TVbro.apk", "TVBro.apk", "tvbro.apk", "TV Bro.apk")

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
    profile: str = PROFILE_OPEN_ANDROID
    profile_override: str | None = None
    report: dict = field(default_factory=dict)

    def log(self, text: str) -> None:
        print(text, flush=True)
        with open(DEFAULT_LOG, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")

    def adb_cmd(self, *cmd: str, timeout: int = 180) -> subprocess.CompletedProcess:
        args = [self.adb, "-s", self.serial, *cmd]
        if self.dry_run:
            return subprocess.CompletedProcess(args, 0, "", "")
        attempts = 3
        res = None
        for attempt in range(1, attempts + 1):
            try:
                res = subprocess.run(
                    args, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                if attempt < attempts:
                    adb_restart_server(self.adb, self.log)
                    continue
                raise
            text = (res.stdout or "") + (res.stderr or "")
            if res.returncode != 0 and _adb_daemon_error(text) and attempt < attempts:
                adb_restart_server(self.adb, self.log)
                continue
            return res
        return res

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


ADB_DAEMON_MARKERS = (
    "cannot connect to daemon",
    "failed to start daemon",
    "daemon not running",
    "daemon still not running",
    "could not install *smartsocket*",
    "adb server version",
    "failed to check server version",
    "protocol fault",
    "cannot bind",
)


def _adb_daemon_error(text: str) -> bool:
    low = (text or "").lower()
    return any(marker in low for marker in ADB_DAEMON_MARKERS)


def adb_restart_server(adb: str, log=print) -> None:
    """Лечит «cannot connect to daemon»: kill-server → start-server → пауза 2 с."""
    log("    ! ADB-демон недоступен — перезапускаю сервер (kill-server/start-server)")
    for args in ([adb, "kill-server"], [adb, "start-server"]):
        _clean_adb_log()
        try:
            subprocess.run(
                args, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=20, env=_adb_env(),
            )
        except Exception:  # noqa: BLE001
            pass
    time.sleep(2)


def pick_serial(adb: str, requested: str | None) -> str:
    res = None
    _clean_adb_log()
    for attempt in range(1, 4):
        try:
            res = subprocess.run(
                [adb, "devices"], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=25, env=_adb_env(),
            )
        except subprocess.TimeoutExpired:
            res = None
        if res is not None and not _adb_daemon_error((res.stdout or "") + (res.stderr or "")):
            break
        if attempt < 3:
            adb_restart_server(adb)
    if res is None or _adb_daemon_error((res.stdout or "") + (res.stderr or "")):
        raise SystemExit(
            "adb-сервер не отвечает (cannot connect to daemon). "
            "Выполните: adb kill-server; adb start-server"
        )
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


def _apk_version_key(path: Path) -> tuple[int, ...]:
    """Версия из имени APK (app-3.13.apk → (3, 13)), иначе (-1,)."""
    match = re.search(r"(\d+(?:[._]\d+)*)", path.stem)
    if not match:
        return (-1,)
    return tuple(int(part) for part in re.split(r"[._]", match.group(1)) if part)


def _dedupe_apks(apk_files: list[Path]) -> tuple[list[Path], list[Path]]:
    """Оставляет по одному APK на пакет: самый свежий по версии в имени (иначе по дате).

    В apks/ исторически копились все сборки лаунчера; ставить их по очереди — трата времени
    и риск отката версии. Split-браузер не трогаем: его части ставятся одной командой.
    """
    chosen: dict[str, Path] = {}
    duplicates: list[Path] = []
    for apk in apk_files:
        pkg = "" if apk.name in BROWSER_SPLIT_NAMES else (EXPECTED_PACKAGES.get(apk.name) or Repo.read(apk))
        if not pkg:
            chosen[f"__file__{apk.name}"] = apk
            continue
        current = chosen.get(pkg)
        if current is None:
            chosen[pkg] = apk
            continue
        if (_apk_version_key(apk), apk.stat().st_mtime) > (_apk_version_key(current), current.stat().st_mtime):
            duplicates.append(current)
            chosen[pkg] = apk
        else:
            duplicates.append(apk)
    return (
        sorted(chosen.values(), key=lambda item: item.name),
        sorted(duplicates, key=lambda item: item.name),
    )


def check_assets(args: argparse.Namespace) -> tuple[Path, list[Path], list[Path], Path | None]:
    apks = Path(args.apks).expanduser().resolve()
    if not apks.is_dir():
        raise SystemExit(f"Папка с APK не найдена: {apks}")
    apk_files = sorted(p for p in apks.glob("*.apk") if p.is_file())
    if not apk_files:
        raise SystemExit(f"В {apks} нет APK.")
    apk_files, duplicate_apks = _dedupe_apks(apk_files)
    wallpapers = Path(args.wallpapers).expanduser().resolve()
    backups = [
        Path(args.televizo_backup).expanduser().resolve() if args.televizo_backup else None,
        ROOT / "televizo.backup",
        apks / "televizo.backup",
    ]
    backup = next((b for b in backups if b and b.is_file()), None)
    return apks, apk_files, duplicate_apks, backup

def stage_identify(d: Deploy) -> None:
    """Читает модель/SDK и определяет профиль устройства (без изменения состояния)."""
    model = d.sh("getprop ro.product.model").strip()
    sdk = d.sh("getprop ro.build.version.sdk").strip()
    product = d.sh("getprop ro.product.name").strip()
    d.report["device"] = {"serial": d.serial, "model": model, "sdk": sdk, "product": product}
    d.log(f"    модель: {model} ({product}), Android SDK {sdk}")
    detect_profile(d, d.profile_override)
    d.log(f"    профиль: {d.profile} — {d.report.get('profile_reason', '')}")


def stage_device(d: Deploy) -> None:
    d.log("\n[1/9] Проверка устройства")
    stage_identify(d)
    model = d.report["device"]["model"]
    if model.lower() not in {"p281", "w2", "tanix w2"}:
        d.log("    ! Модель не Tanix W2 — продолжаю, но образ проверен на p281.")
    if d.profile == PROFILE_GOOGLE_CERTIFIED:
        d.log("    сертифицированное устройство: стоковый лаунчер Google TV не будет удалён.")
    d.sh_soft("input keyevent 224")      # WAKEUP
    d.sh_soft("wm dismiss-keyguard")


_MIN_SDK_CACHE: dict[str, int | None] = {}


def _find_aapt() -> str | None:
    """Ищет aapt2/aapt в тулчейне проекта или ANDROID_HOME (нужен для проверки minSdk)."""
    candidates: list[Path] = []
    for env_name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        sdk = os.environ.get(env_name)
        if sdk:
            candidates.extend(Path(sdk).glob("build-tools/*/aapt2*"))
            candidates.extend(Path(sdk).glob("build-tools/*/aapt*"))
    candidates.extend((ROOT / ".toolchain" / "sdk").glob("build-tools/*/aapt2*"))
    for path in candidates:
        if path.is_file() and path.name.lower().startswith("aapt"):
            return str(path)
    found = shutil.which("aapt2") or shutil.which("aapt")
    return found


def apk_min_sdk(apk: Path) -> int | None:
    """minSdkVersion APK по aapt badging; None, если aapt недоступен."""
    key = str(apk)
    if key in _MIN_SDK_CACHE:
        return _MIN_SDK_CACHE[key]
    result: int | None = None
    aapt = _find_aapt()
    if aapt:
        try:
            res = subprocess.run(
                [aapt, "dump", "badging", str(apk)],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=60,
            )
            match = re.search(r"sdkVersion:'(\d+)'", res.stdout)
            if match:
                result = int(match.group(1))
        except (OSError, subprocess.SubprocessError):
            result = None
    _MIN_SDK_CACHE[key] = result
    return result


def _install_browser_split(d: Deploy, folder: Path) -> str | None:
    """Split-браузер ставится только одной командой install-multiple."""
    parts = [folder / name for name in BROWSER_SPLIT_NAMES if (folder / name).is_file()]
    d.log(f"    • Браузер (split APK, {len(parts)}/{len(BROWSER_SPLIT_NAMES)} частей)")
    if len(parts) != len(BROWSER_SPLIT_NAMES):
        d.log("      ! нужен полный набор Browser_base/arch/ru/dpi — пропущено")
        d.report.setdefault("warnings", []).append("Browser split: неполный набор файлов")
        return None
    if d.dry_run:
        d.log("      [dry] adb install-multiple -r " + " ".join(p.name for p in parts))
        return BROWSER_PKG
    try:
        res = d.adb_cmd("install-multiple", "-r", *[str(p) for p in parts], timeout=900)
    except Exception as exc:  # noqa: BLE001
        d.report.setdefault("install_failures", []).append({"apk": "Browser_*.apk", "error": str(exc)})
        d.log(f"      ! ошибка install-multiple: {exc}")
        return None
    out = ((res.stdout or "") + (res.stderr or "")).strip()
    if res.returncode == 0 and "Success" in out:
        d.log(f"      ✓ {BROWSER_PKG}")
        return BROWSER_PKG
    d.report.setdefault("install_failures", []).append({"apk": "Browser_*.apk", "error": out})
    d.log(f"      ! ошибка install-multiple: {out}")
    return None


def _is_tv_bro_apk(name: str) -> bool:
    return name.lower().replace(" ", "").startswith("tvbro")


def _install_tv_bro(d: Deploy, folder: Path) -> str | None:
    """TV Bro ставится одним APK (на Tanix/Android 11 — вместо split-браузера)."""
    apk = next((folder / n for n in BROWSER_TV_BRO_NAMES if (folder / n).is_file()), None)
    if apk is None:
        apk = next((p for p in folder.glob("*.apk") if _is_tv_bro_apk(p.name)), None)
    if apk is None:
        d.log("    • TV Bro: apks/TVBro.apk не найден")
        return None
    d.log(f"    • Браузер TV Bro ({apk.name})")
    if d.dry_run:
        d.log(f"      [dry] adb install -r {apk.name}")
        return BROWSER_TV_BRO_PKG
    ok, msg = d.install(apk)
    if ok:
        d.log(f"      ✓ {BROWSER_TV_BRO_PKG}")
        return BROWSER_TV_BRO_PKG
    d.report.setdefault("install_failures", []).append({"apk": apk.name, "error": msg})
    d.log(f"      ! ошибка установки TV Bro: {msg}")
    return None


def stage_install(d: Deploy, apk_files: list[Path], skip: bool) -> list[str]:
    d.log(f"\n[2/9] Установка приложений ({len(apk_files)})")
    if skip:
        d.log("    пропущено (--skip-install)")
        return []
    installed, failed, skipped = [], [], []
    device_sdk = None
    raw_sdk = str(d.report.get("device", {}).get("sdk") or "").strip()
    if raw_sdk.isdigit():
        device_sdk = int(raw_sdk)
    for apk in apk_files:
        if apk.name in BROWSER_SPLIT_NAMES or _is_tv_bro_apk(apk.name):
            continue  # браузер ставится ниже отдельными путями
        pkg = EXPECTED_PACKAGES.get(apk.name) or Repo.read(apk)
        need = apk_min_sdk(apk)
        if need and device_sdk and need > device_sdk:
            skipped.append({"apk": apk.name, "package": pkg or "", "min_sdk": need})
            d.log(f"    • {apk.name}  [{pkg or 'package?'}] — пропущено: "
                  f"требует Android API {need}, у устройства {device_sdk}")
            continue
        d.log(f"    • {apk.name}  [{pkg or 'package?'}]")
        ok, msg = d.install(apk)
        if ok:
            if pkg:
                installed.append(pkg)
        else:
            failed.append({"apk": apk.name, "package": pkg or "", "error": msg})
            d.log(f"      ! ошибка: {msg}")
    # Split-браузер: base+arch+ru+dpi только через install-multiple.
    folder = apk_files[0].parent
    # 3.35: TV Bro (один APK) приоритетнее split-браузера; split остаётся fallback.
    browser_pkg = _install_tv_bro(d, folder)
    if browser_pkg is None:
        browser_pkg = _install_browser_split(d, folder)
    if browser_pkg:
        installed.append(browser_pkg)
    d.report["browser"] = browser_pkg or "none"
    d.report["installed"] = installed
    d.report["install_failures"] = failed
    d.report["install_skipped"] = skipped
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


def _all_installed(d: Deploy) -> set[str]:
    """Все установленные пакеты (включая отключённые) — для автоопределения профиля."""
    if d.dry_run:
        return set()
    pkgs: set[str] = set()
    for line in d.sh("pm list packages").splitlines():
        if line.startswith("package:"):
            pkgs.add(line.split(":", 1)[1].strip().removesuffix(" (disabled)"))
    return pkgs


def _profile_protect(profile: str) -> set[str]:
    """Пакеты, дополнительно защищённые профилем устройства."""
    if profile == PROFILE_GOOGLE_CERTIFIED:
        return GOOGLE_CERTIFIED_PROTECT
    return set()


def detect_profile(d: Deploy, override: str | None = None) -> str:
    """Автоопределение профиля устройства по установленным пакетам.

    `launcherx` — однозначный признак Google TV / Streamer. Просто `tvlauncher`
    встречается и на «серых» прошивках, поэтому вторым признаком требуем
    `mediashell` (Chromecast built-in): на китайских приставках его обычно нет.
    """
    if override in PROFILES:
        d.profile = override
        reason = "задан вручную (--profile)"
    else:
        pkgs = _all_installed(d)
        if CERTIFIED_LAUNCHERX in pkgs:
            d.profile = PROFILE_GOOGLE_CERTIFIED
            reason = f"найден {CERTIFIED_LAUNCHERX}"
        elif CERTIFIED_TVLAUNCHER in pkgs and CERTIFIED_MEDIASHELL in pkgs:
            d.profile = PROFILE_GOOGLE_CERTIFIED
            reason = f"найдены {CERTIFIED_TVLAUNCHER} + {CERTIFIED_MEDIASHELL}"
        else:
            d.profile = PROFILE_OPEN_ANDROID
            reason = "лаунчеров Google TV не найдено"
    d.report["profile"] = d.profile
    d.report["profile_reason"] = reason
    return d.profile


def _is_protected(pkg: str, aggressive: bool,
                  profile: str = PROFILE_OPEN_ANDROID) -> bool:
    """Пакет из белого списка: его нельзя ни удалять, ни отключать."""
    if pkg in _profile_protect(profile):
        return True
    if pkg in AGGRESSIVE_PROTECT_EXACT or pkg in OUR_APPS:
        return True
    if not aggressive:
        return pkg in PROTECT
    # Любые «настройки» (в т.ч. OEM: com.oranth.settings, com.tanix.settings) не трогаем.
    if ".settings" in pkg or pkg.endswith("settings"):
        return True
    return any(pkg == pref or pkg.startswith(pref) for pref in AGGRESSIVE_PROTECT_PREFIXES)


def _installed_packages(d: Deploy) -> set[str]:
    pkgs: set[str] = set()
    out = d.sh("pm list packages --user 0")
    for line in out.splitlines():
        if line.startswith("package:"):
            pkgs.add(line.split(":", 1)[1].strip().removesuffix(" (disabled)"))
    return pkgs


def stage_debloat(d: Deploy, enabled: bool, aggressive: bool = False,
                  list_only: bool = False) -> list[str]:
    mode = "--aggressive (whitelist)" if aggressive else "курируемый список"
    d.log(f"\n[4/9] Debloat: {mode}")
    if not enabled:
        d.log("    пропущено (--no-debloat)")
        return []
    if d.profile == PROFILE_GOOGLE_CERTIFIED:
        # СЕРТИФИЦИРОВАННЫЕ УСТРОЙСТВА: деблоат выключен ПОЛНОСТЬЮ.
        # В прошлом удаление Google-пакетов (видео, feedback, partnersetup…)
        # превратило Google Streamer в кирпич, поэтому здесь мы не вызываем
        # ни `pm uninstall`, ни `pm disable-user` ни для одного пакета.
        d.log("    деблоат ОТКЛЮЧЁН: сертифицированное устройство (GOOGLE_CERTIFIED)")
        d.log("    БУДЕТ УДАЛЕНО: 0 (на сертифицированных устройствах деблоат отключен в целях безопасности)")
        d.report["debloat_disabled_by_profile"] = True
        d.report["planned"] = []
        d.report["removed_user0"] = []
        d.report["disabled"] = []
        return []

    d.log("    профиль OPEN_ANDROID: стоковые лаунчеры не защищены (можно удалять)")

    if d.dry_run:
        d.log(f"    белый список: {len(PROTECT)} точных пакетов + "
              f"{len(AGGRESSIVE_PROTECT_PREFIXES)} префиксов")
        d.log("    ЗАЩИЩЕНО (примеры): SystemUI, Settings, Wi-Fi/Ethernet, Bluetooth, "
              "PackageInstaller, провайдеры, GSF/GMS, HAL Amlogic, наши приложения")
        planned = sorted(set(DEBLOAT_EXACT) | set(REMOVE_USER))
        d.log(f"    БУДЕТ УДАЛЕНО (курируемый список): {len(planned)}")
        for pkg in planned:
            d.log(f"    × {pkg}")
        if aggressive:
            d.log("    + ВСЁ остальное, что не входит в белый список (список увидим на устройстве)")
        return []

    all_pkgs = _installed_packages(d)
    disabled_now: set[str] = set()
    for line in d.sh("pm list packages -d --user 0").splitlines():
        if line.startswith("package:"):
            disabled_now.add(line.split(":", 1)[1].strip().removesuffix(" (disabled)"))

    if aggressive:
        # Whitelist-подход: всё, что не защищено и не наше, — под нож.
        targets = [
            pkg for pkg in sorted(all_pkgs)
            if pkg not in disabled_now and not _is_protected(pkg, True, d.profile)
        ]
    else:
        targets = [
            pkg for pkg in sorted(all_pkgs)
            if pkg not in disabled_now
            and not _is_protected(pkg, False, d.profile)
            and (pkg in DEBLOAT_EXACT or any(pkg.startswith(pref) for pref in DEBLOAT_PREFIX))
        ]

    protected_installed = sorted(p for p in all_pkgs if _is_protected(p, aggressive, d.profile))
    d.log(f"    ЗАЩИЩЕНО (белый список): {len(protected_installed)}")
    for pkg in protected_installed:
        d.log(f"    ✓ {pkg}")
    d.log(f"    БУДЕТ УДАЛЕНО: {len(targets)}")
    for pkg in targets:
        d.log(f"    × {pkg}")

    if not targets:
        d.log("    нечего удалять — всё уже вычищено.")
        d.report["disabled"] = []
        d.report["removed_user0"] = []
        return []
    if list_only:
        d.log("    [--list-only] команды не выполнялись.")
        d.report["planned"] = targets
        d.report["protected"] = protected_installed
        return []

    removed: list[str] = []
    disabled: list[str] = []
    failed: list[str] = []
    for pkg in targets:
        # 1) сносим для пользователя 0 (освобождает место и иконку в лаунчере),
        # 2) если система не разрешает — отключаем.
        ok, out = d.sh_soft(f"pm uninstall --user 0 {pkg}")
        if ok and "Success" in out:
            removed.append(pkg)
            d.log(f"    × удалён: {pkg}")
            continue
        ok2, out2 = d.sh_soft(f"pm disable-user --user 0 {pkg}")
        if ok2 and "new state: disabled" in out2:
            disabled.append(pkg)
            d.log(f"    − отключён (fallback): {pkg}")
        else:
            failed.append(pkg)
            detail = (out2 or out or "нет ответа").strip().splitlines()
            d.log(f"    ! {pkg}: {detail[-1][:120] if detail else 'не удалось'}")

    d.report["removed_user0"] = removed
    d.report["disabled"] = disabled
    d.report["debloat_failed"] = failed
    d.report["disabled_before"] = sorted(disabled_now)
    d.report["protected"] = protected_installed
    d.log(f"    итог: удалено {len(removed)}, отключено {len(disabled)}, не удалось {len(failed)}")
    return removed + disabled


def _read_launcher_prefs(d: Deploy, name: str) -> str:
    ok, out = d.sh_soft(f"run-as {LAUNCHER} cat shared_prefs/{name}")
    return out if ok and "<map>" in out else ""


def _prefs_upsert(xml: str, values: dict[str, tuple[str, str]]) -> str:
    """Меняет только указанные ключи, сохраняя остальные настройки пользователя."""
    if "<map>" not in xml:
        xml = "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n</map>\n"
    for key, (kind, value) in values.items():
        if kind == "string":
            entry = f"    <string name=\"{key}\">{value}</string>"
            pattern = rf"[ \t]*<string name=\"{re.escape(key)}\">.*?</string>"
        else:
            entry = f"    <{kind} name=\"{key}\" value=\"{value}\" />"
            pattern = rf"[ \t]*<{kind} name=\"{re.escape(key)}\"[^>]*/>"
        if re.search(pattern, xml, flags=re.S):
            xml = re.sub(pattern, entry, xml, count=1, flags=re.S)
        else:
            xml = xml.replace("</map>", f"{entry}\n</map>")
    return xml


def _write_launcher_prefs(d: Deploy, name: str, xml: str) -> tuple[bool, str]:
    b64 = base64.b64encode(xml.encode("utf-8")).decode("ascii")
    cmd = (
        f"run-as {LAUNCHER} sh -c 'mkdir -p shared_prefs && "
        f"echo {b64} | base64 -d > shared_prefs/{name}'"
    )
    return d.sh_soft(cmd)


def stage_prefs(d: Deploy, opacity: float) -> None:
    d.log("\n[5/9] Настройки лаунчера (тема, плитки, прозрачность)")
    if d.dry_run:
        d.log(f"    order: {'|'.join(GOLDEN_ORDER)}")
        d.log(f"    extra: {'|'.join(GOLDEN_EXTRA)}")
        d.log("    widgets: channels|weather|youtube (3 по умолчанию)")
        d.log("    theme: black | widget_opacity: %.2f | icon_opacity: 1.00" % opacity)
        return
    d.sh_soft(f"am force-stop {LAUNCHER}")

    tiles_values = {
        "order": ("string", "|".join(GOLDEN_ORDER)),
        "extra": ("string", "|".join(GOLDEN_EXTRA)),
    }
    tiles = _prefs_upsert(_read_launcher_prefs(d, "launcher_tiles.xml"), tiles_values)

    ui_values = {
        "theme": ("string", "black"),          # алиас чёрной OLED-темы
        "widget_opacity": ("float", f"{opacity:.2f}"),
        "icon_opacity": ("float", "1.00"),
        "show_clock": ("boolean", "true"),
        "show_weather": ("boolean", "true"),
        "show_crypto": ("boolean", "true"),
        # 3.26: на чистой установке включены только Витрина, Погода и YouTube.
        # Флаги миграций глушим, иначе лаунчер при первом запуске сам добавит все виджеты.
        "widgets": ("string", "channels|weather|youtube"),
        "widgets_v36_migrated": ("boolean", "true"),
        "widgets_news_migrated": ("boolean", "true"),
    }
    ui = _prefs_upsert(_read_launcher_prefs(d, "launcher_ui.xml"), ui_values)

    for name, xml in (("launcher_tiles.xml", tiles), ("launcher_ui.xml", ui)):
        ok, out = _write_launcher_prefs(d, name, xml)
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
    ok, out = d.sh_soft(f"run-as {LAUNCHER} cat shared_prefs/launcher_ui.xml")
    if ok:
        prefs_ok = ('name="theme">black<' in out
                    and 'name="widget_opacity" value="%.2f"' % opacity in out
                    and 'name="icon_opacity" value="1.00"' in out)
        d.report["ui_prefs_ok"] = prefs_ok
        d.log(f"    проверка темы/прозрачности: {'OK' if prefs_ok else 'НЕ ОК'}")


def stage_wallpapers(d: Deploy, folder: Path, skip: bool) -> None:
    d.log("\n[6/9] Обои")
    if skip:
        d.log("    пропущено (--skip-wallpapers)")
        return
    if not folder.is_dir():
        d.log(f"    ! папка {folder} не найдена — обои пропущены.")
        d.report.setdefault("warnings", []).append(f"Нет папки обоев: {folder}")
        return
    images = [p for p in folder.glob("*") if p.suffix.lower() in IMAGE_EXT]
    app_tmp = "/data/local/tmp/mytv-wallpapers"
    exposed = f"/sdcard/Android/data/{LAUNCHER}/files/wallpapers/"

    if d.dry_run:
        d.log(f"    [dry] run-as {LAUNCHER} sh -c 'rm -rf files/wallpapers/*'")
        for img in sorted(images):
            d.log(f"    [dry] adb push {img.name} {app_tmp}/")
        d.log(f"    [dry] run-as {LAUNCHER} sh -c 'cp {app_tmp}/* files/wallpapers/'")
        return

    can_run_as, run_as_msg = d.sh_soft(f"run-as {LAUNCHER} id")
    if can_run_as and images:
        # Android 14 без root: adb push создаёт файлы от shell:shell, и лаунчер их не читает.
        # run-as исполняет команды под uid приложения — внутренние files/wallpapers ему доступны,
        # а приложение (начиная с 3.13) читает эту папку в первую очередь.
        d.sh_soft(f"run-as {LAUNCHER} sh -c 'rm -rf files/wallpapers/*'")
        d.sh_soft(f"run-as {LAUNCHER} mkdir -p files/wallpapers")
        d.log("    старые обои очищены (run-as, без root)")
        d.sh_soft(f"rm -rf {app_tmp}")
        d.sh_soft(f"mkdir -p {app_tmp}")
        pushed = 0
        for img in sorted(images):
            ok, msg = d.push_soft(img, app_tmp + "/")
            if ok:
                pushed += 1
            else:
                d.log(f"    ! не удалось скопировать {img.name}: {msg.strip()[:120]}")
        cp_ok, cp_msg = d.sh_soft(f"run-as {LAUNCHER} sh -c 'cp {app_tmp}/* files/wallpapers/'")
        d.sh_soft(f"rm -rf {app_tmp}")
        if not cp_ok:
            d.log(f"    ! run-as cp: {cp_msg.strip()[:140]}")
            d.report.setdefault("warnings", []).append("обои: run-as cp не сработал")
        count = d.sh_soft(f"run-as {LAUNCHER} sh -c 'ls files/wallpapers | wc -l'")[1].strip()
        # старые внешние обои (shell:shell) больше не нужны — убираем, чтобы не мешали
        d.sh_soft(f"rm -rf {exposed}*")
        d.report["wallpapers"] = [p.name for p in sorted(images)]
        d.log(f"    ✓ обои в папке приложения: {count or pushed} шт. (без root)")
        d.sh_soft(f"am force-stop {LAUNCHER}")
        return

    if not images:
        d.log(f"    ! в {folder} нет картинок ({', '.join(sorted(IMAGE_EXT))}).")
        d.report.setdefault("warnings", []).append(f"Папка обоев пуста: {folder}")
        return
    if not can_run_as:
        d.log(f"    ! run-as недоступен ({run_as_msg.strip()[:100]}) — пробую старый способ")
        d.report.setdefault("warnings", []).append("обои: run-as недоступен (сборка без debuggable?)")
    # Fallback: старый root-способ (Tanix/X96) — push во внешнюю папку и chown на uid.
    d.sh_soft(f"su 0 rm -rf {exposed}*")
    d.sh_soft(f"rm -rf {exposed}*")
    d.sh(f"mkdir -p {exposed}")
    for img in sorted(images):
        d.push_soft(img, exposed + img.name)
        d.log(f"    ✓ {img.name}")
    d.report["wallpapers"] = [p.name for p in sorted(images)]
    uid_ok, uid = d.sh_soft(f"su 0 stat -c %u /data/data/{LAUNCHER}")
    uid = uid.strip() if uid_ok else ""
    if uid.isdigit():
        d.sh_soft(f"su 0 chown -R {uid}:{uid} {exposed}")
        d.sh_soft(f"su 0 chmod -R u+rwX {exposed}")
        d.log(f"    владелец обоев: uid {uid}")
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
    current = d.sh_soft("settings get secure enabled_accessibility_services")[1].strip()
    parts = [p for p in current.split(":") if p and "null" not in p and p != comp]
    parts.append(comp)
    ok, out = d.sh_soft(f"settings put secure enabled_accessibility_services '{':'.join(parts)}'")
    if not ok:
        d.log(f"    ! enabled_accessibility_services не записан: {out.strip()[:120]}")
    d.sh_soft("settings put secure accessibility_enabled 1")

    # Роль ассистента и settings put secure assistant — НЕ фатальны: на части прошивок
    # и при сбое ADB-демона команда может не пройти, скрипт должен идти дальше.
    ok, out = d.sh_soft(f"cmd role add-role-holder android.app.role.ASSISTANT {LAUNCHER}")
    if not ok:
        d.log(f"    ! cmd role add-role-holder ASSISTANT: {out.strip()[:120]}")
    ok, out = d.sh_soft(f"settings put secure assistant {assistant}")
    if not ok:
        d.log(f"    ! settings put secure assistant: {out.strip()[:120]}")
    holders = d.sh_soft("cmd role get-role-holders android.app.role.ASSISTANT")[1]

    time.sleep(2)
    enabled = d.sh_soft("settings get secure enabled_accessibility_services")[1].strip()
    bound = d.sh_soft("dumpsys accessibility | grep -m1 'Bound services'")[1]
    d.report["accessibility_ok"] = comp in enabled
    d.report["accessibility_bound"] = "ru.azik.mytvlauncher" in bound
    d.report["assistant_role"] = LAUNCHER in holders
    d.log(f"    {'✓' if d.report['accessibility_ok'] else '!'} служба: {enabled or 'null'}")
    d.log(f"    {'✓' if d.report['assistant_role'] else '!'} роль ASSISTANT: {holders.strip() or '—'}")
    if not d.report["accessibility_ok"]:
        d.log("    ! служба выключена. На Android 14 без root включите вручную:")
        d.log("      Настройки → Специальные возможности → «Мой ТВ — пульт» → Включить")
        d.report.setdefault("manual_steps", []).append(
            "Настройки → Специальные возможности → «Мой ТВ — пульт» → Включить"
        )


def _top_activity(d: Deploy) -> str:
    """Строка верхней активности: mResumedActivity есть не во всех прошивках."""
    for pattern in ("topResumedActivity", "mResumedActivity"):
        out = d.sh_soft(f"dumpsys activity activities | grep -m1 {pattern}")[1]
        if out.strip():
            return out
    return ""


def _grant_mic(d: Deploy) -> bool:
    """pm grant + appops allow; возвращает фактическое granted из dumpsys."""
    d.sh_soft(f"pm grant {LAUNCHER} android.permission.RECORD_AUDIO")
    d.sh_soft(f"cmd appops set {LAUNCHER} RECORD_AUDIO allow")
    # granted ищем именно в строке разрешения: в списке requested там же есть
    # голая строка "android.permission.RECORD_AUDIO" без granted.
    out = d.sh_soft(f"dumpsys package {LAUNCHER} | grep -m1 'RECORD_AUDIO: granted'")[1]
    if "granted=true" not in out:
        ops = d.sh_soft(f"cmd appops get {LAUNCHER} RECORD_AUDIO")[1]
        if "allow" in ops:
            return True
    return "granted=true" in out


def stage_permissions(d: Deploy) -> None:
    d.log("\n[9/9] Разрешения лаунчера")
    if d.dry_run:
        d.log(f"    [dry] pm grant {LAUNCHER} android.permission.RECORD_AUDIO")
        d.log(f"    [dry] cmd appops set {LAUNCHER} RECORD_AUDIO allow")
        return
    # POST_NOTIFICATIONS (Android 13+): без него FGS-уведомление keep-alive не видно.
    notif_ok, _ = d.sh_soft(f"pm grant {LAUNCHER} android.permission.POST_NOTIFICATIONS")
    d.log(f"    {'✓' if notif_ok else '·'} POST_NOTIFICATIONS (keep-alive уведомление)")
    granted = _grant_mic(d)
    if not granted:
        # Android 14: разрешение иногда доезжает только после первого запуска приложения.
        d.log("    · RECORD_AUDIO не выдано — перезапускаю лаунчер и повторяю")
        d.sh_soft(f"am force-stop {LAUNCHER}")
        d.sh_soft(f"am start -n {LAUNCHER_ACTIVITY}")
        time.sleep(3)
        granted = _grant_mic(d)
    d.report["mic_granted"] = granted
    d.log(f"    {'✓' if granted else '!'} RECORD_AUDIO (микрофон) granted={granted}")
    if not granted:
        d.report.setdefault("warnings", []).append("Не выдано разрешение RECORD_AUDIO")

    # Android 14 после ребута стирает службу доступности. BootReceiver включит её обратно,
    # если у приложения есть WRITE_SECURE_SETTINGS (выдаётся только из shell).
    d.sh_soft(f"pm grant {LAUNCHER} android.permission.WRITE_SECURE_SETTINGS")
    secure_out = d.sh_soft(
        f"dumpsys package {LAUNCHER} | grep -m1 'WRITE_SECURE_SETTINGS: granted'"
    )[1]
    d.report["boot_secure_settings"] = "granted=true" in secure_out
    d.log(
        f"    {'✓' if d.report['boot_secure_settings'] else '·'} WRITE_SECURE_SETTINGS "
        f"(автовключение службы доступности после ребута)"
    )

    # Разрешение стартовать Activity из фона: нужно BootReceiver/keep-alive на Android 10+.
    d.sh_soft(f"appops set --user 0 {LAUNCHER} SYSTEM_ALERT_WINDOW allow")
    overlay_out = d.sh_soft(f"appops get --user 0 {LAUNCHER} SYSTEM_ALERT_WINDOW")[1]
    d.report["overlay_allowed"] = "allow" in overlay_out
    d.log(f"    {'✓' if d.report['overlay_allowed'] else '·'} SYSTEM_ALERT_WINDOW (старт лаунчера из фона)")
    if not d.report["boot_secure_settings"]:
        d.report.setdefault("warnings", []).append(
            "Не выдано WRITE_SECURE_SETTINGS — после ребута службу доступности придётся включать из ADB"
        )

def _assign_home(d: Deploy, quiet: bool = False) -> bool:
    """Пробует назначить наш лаунчер HOME. Android 14: роль + явный set-home-activity."""
    commands = [
        f"cmd role add-role-holder android.app.role.HOME {LAUNCHER}",
        f"cmd package set-home-activity --user 0 {LAUNCHER_ACTIVITY}",
        f"cmd package set-home-activity {LAUNCHER_ACTIVITY}",
        f"pm set-home-activity {LAUNCHER_ACTIVITY}",
    ]
    for command in commands:
        ok, out = d.sh_soft(command)
        if not quiet:
            d.log(f"    {'✓' if ok else '·'} {command} → {(out.strip().splitlines() or [''])[-1][:90]}")
    resolved = d.sh_soft(
        "cmd package resolve-activity --brief -a android.intent.action.MAIN "
        "-c android.intent.category.HOME"
    )[1]
    return LAUNCHER in resolved


def _home_manual_instructions(d: Deploy, reason: str) -> None:
    """Печатает и сохраняет в отчёт ручную инструкцию по назначению HOME."""
    d.log(f"    ! {reason}")
    d.log("      Вручную через ADB:")
    d.log(f"        adb -s {d.serial} shell cmd role add-role-holder android.app.role.HOME {LAUNCHER}")
    d.log(f"        adb -s {d.serial} shell cmd package set-home-activity {LAUNCHER_ACTIVITY}")
    d.log("      Либо на приставке: Настройки → Приложения → Приложения по умолчанию →")
    d.log("      Домашний экран → «Мой ТВ» (на Google TV: Настройки → Система → Дом).")
    d.report.setdefault("manual_steps", []).append(
        f"Домашний экран: adb shell cmd package set-home-activity {LAUNCHER_ACTIVITY}; "
        f"adb shell cmd role add-role-holder android.app.role.HOME {LAUNCHER}; "
        f"если Home всё ещё чужой — включить службу: adb shell settings put secure "
        f"enabled_accessibility_services {LAUNCHER}/ru.azik.mytvlauncher.remote.RemoteInputService"
    )


def stage_home(d: Deploy) -> None:
    d.log("\n[3.5/9] Домашний лаунчер (до удаления стоковых)")
    if d.dry_run:
        d.log(f"    [dry] cmd role add-role-holder android.app.role.HOME {LAUNCHER}")
        d.log(f"    [dry] cmd package set-home-activity {LAUNCHER_ACTIVITY}")
        return
    home_ok = _assign_home(d)
    resolved = d.sh_soft(
        "cmd package resolve-activity --brief -a android.intent.action.MAIN "
        "-c android.intent.category.HOME"
    )[1]
    d.report["home_resolved"] = home_ok
    d.log(f"    HOME → {resolved.strip().splitlines()[-1] if resolved.strip() else '?'}")
    if not home_ok:
        _home_manual_instructions(d, "лаунчер не назначен автоматически.")
        d.report.setdefault("warnings", []).append("Не назначен домашний лаунчер")
    d.sh_soft(f"am start -n {LAUNCHER_ACTIVITY}")
    time.sleep(4)
    resumed = _top_activity(d)
    d.report["launcher_resumed"] = LAUNCHER in resumed


def stage_battery(d: Deploy) -> None:
    """Android 14 (Google TV) душит лаунчер без ADB: Doze + appops.

    Whitelist Doze и разрешения appops не дают системе выгружать процесс лаунчера,
    а вместе с ним — службу доступности, которая перехватывает HOME.
    """
    d.log("\n[9.6/9] Энергосбережение: Doze whitelist и appops")
    if d.dry_run:
        d.log(f"    [dry] dumpsys deviceidle whitelist +{LAUNCHER}")
        d.log(f"    [dry] cmd appops set {LAUNCHER} RUN_IN_BACKGROUND allow")
        d.log(f"    [dry] cmd appops set {LAUNCHER} WAKE_LOCK allow")
        return
    commands = [
        f"dumpsys deviceidle whitelist +{LAUNCHER}",
        f"cmd appops set {LAUNCHER} RUN_IN_BACKGROUND allow",
        f"cmd appops set {LAUNCHER} WAKE_LOCK allow",
    ]
    for command in commands:
        ok, out = d.sh_soft(command)
        tail = (out.strip().splitlines() or [""])[-1][:80]
        d.log(f"    {'✓' if ok else '·'} {command} → {tail}")

    whitelisted = LAUNCHER in d.sh_soft("dumpsys deviceidle whitelist")[1]
    run_bg = d.sh_soft(f"cmd appops get {LAUNCHER} RUN_IN_BACKGROUND")[1]
    wake = d.sh_soft(f"cmd appops get {LAUNCHER} WAKE_LOCK")[1]
    battery_ok = whitelisted and "allow" in run_bg and "allow" in wake
    d.report["battery_whitelisted"] = whitelisted
    d.report["appops_run_in_background"] = "allow" in run_bg
    d.report["appops_wake_lock"] = "allow" in wake
    d.log(
        f"    {'✓' if battery_ok else '!'} whitelist={whitelisted} "
        f"RUN_IN_BACKGROUND={'allow' in run_bg} WAKE_LOCK={'allow' in wake}"
    )
    if not battery_ok:
        d.report.setdefault("warnings", []).append(
            "Энергосбережение: не все ограничения сняты — HOME может слетать без ADB"
        )


def stage_home_final(d: Deploy) -> None:
    """Android 14 после обновления APK может сбросить роль HOME — закрепляем в конце."""
    d.log("\n[9.5/9] Домашний лаунчер — финальное закрепление после установки")
    if d.dry_run:
        d.log(f"    [dry] cmd role add-role-holder android.app.role.HOME {LAUNCHER}")
        d.log(f"    [dry] cmd package set-home-activity {LAUNCHER_ACTIVITY}")
        return
    home_ok = False
    for attempt in range(1, 4):
        home_ok = _assign_home(d, quiet=attempt > 1)
        if home_ok:
            break
        d.log(f"    · попытка {attempt}: HOME ещё чужой, повтор через 2 с")
        time.sleep(2)
    d.report["home_resolved_final"] = home_ok
    if home_ok:
        d.log(f"    ✓ HOME → {LAUNCHER_ACTIVITY}")
    else:
        _home_manual_instructions(d, "после установки APK система всё ещё держит чужой HOME.")
        d.report.setdefault("warnings", []).append("HOME после установки не закрепился")

    # Android 14 снимает и флажок службы доступности при обновлении пакета. Без неё на
    # Google Streamer HOME не перехватывается (роль HOME система не отдаёт) — включаем заново.
    comp = f"{LAUNCHER}/ru.azik.mytvlauncher.remote.RemoteInputService"
    enabled = d.sh_soft("settings get secure enabled_accessibility_services")[1].strip()
    if comp not in enabled:
        d.log("    · служба доступности выключена после обновления APK — включаем заново")
        ok, out = d.sh_soft(f"settings put secure enabled_accessibility_services '{comp}'")
        if not ok:
            d.log(f"    ! enabled_accessibility_services не записан: {out.strip()[:120]}")
        d.sh_soft("settings put secure accessibility_enabled 1")
        time.sleep(2)
        enabled = d.sh_soft("settings get secure enabled_accessibility_services")[1].strip()
    a11y_ok = comp in enabled
    d.report["accessibility_ok_final"] = a11y_ok
    d.log(f"    {'✓' if a11y_ok else '!'} служба доступности: {enabled or 'null'}")
    if not a11y_ok:
        d.report.setdefault("warnings", []).append("Служба доступности после установки не включилась")

    # Android 14 при обновлении пакета сбрасывает и роль ASSISTANT (голосовая кнопка
    # ушла бы в Google). Возвращаем роль и системную настройку assistant.
    d.sh_soft(f"cmd role add-role-holder android.app.role.ASSISTANT {LAUNCHER}")
    d.sh_soft(f"settings put secure assistant {LAUNCHER}/.AssistantActivity")
    holders = d.sh_soft("cmd role get-role-holders android.app.role.ASSISTANT")[1]
    assistant_ok = LAUNCHER in holders
    d.report["assistant_role_final"] = assistant_ok
    d.log(f"    {'✓' if assistant_ok else '!'} роль ASSISTANT после установки: {holders.strip() or '—'}")
    if not assistant_ok:
        d.report.setdefault("warnings", []).append("Роль ASSISTANT после установки не закрепилась")

    # Служба доступности включена — принудительно поднимаем лаунчер, чтобы он сразу
    # перехватил экран (на Google TV роль HOME система не отдаёт обычным способом).
    d.sh_soft(f"am force-stop {LAUNCHER}")
    d.sh_soft(f"am start -n {LAUNCHER_ACTIVITY}")
    time.sleep(3)
    resumed = _top_activity(d)
    d.report["launcher_resumed_final"] = LAUNCHER in resumed
    d.log(f"    {'✓' if d.report['launcher_resumed_final'] else '!'} лаунчер на экране после установки")
    if d.report["launcher_resumed_final"] and a11y_ok and not home_ok:
        d.log("    · HOME системно не отдан (Android 14 Google TV) — кнопка Home перехватывается службой доступности")


    # 3.36: после установки обязательно поднимаем наш лаунчер — на Google TV система
    # может остаться на стоковом launcherx даже при включённой службе доступности.
    d.sh_soft(f"am start -n {LAUNCHER_ACTIVITY}")
    time.sleep(3)
    resumed = _top_activity(d)
    d.report["launcher_resumed_final"] = LAUNCHER in resumed
    d.log(f"    {'✓' if LAUNCHER in resumed else '!'} лаунчер на экране: {(resumed.strip()[:80] or '—')}")

def restore(d: Deploy, report_path: Path) -> None:
    data = json.loads(report_path.read_text(encoding="utf-8"))
    removed = data.get("removed_user0", [])
    disabled = data.get("disabled", [])
    d.log(f"Откат debloat: вернуть {len(removed)} удалённых и включить {len(disabled)} пакетов…")
    for pkg in removed:
        ok, out = d.sh_soft(f"pm install-existing --user 0 {pkg}")
        d.log(f"    {'✓' if ok and 'installed' in out.lower() else '!'} {pkg} (install-existing)")
    for pkg in disabled:
        ok, out = d.sh_soft(f"pm enable {pkg}")
        d.log(f"    {'✓' if ok else '!'} {pkg}")
    d.log("Готово. Перезагрузите приставку.")


# -------------------------------------------------------------------- main ---

def stage_wifi(d: Deploy) -> None:
    """Google TV после ребута помнит сеть, но сам к ней не подключается.

    Перезапускаем Wi-Fi и отключаем проверку captive portal, чтобы система
    не ждала "интернет-портал" и поднимала сохранённую сеть сразу.
    """
    d.log("\n[Wi-Fi] переподключение и отключение captive portal")
    if d.dry_run:
        d.log("    [dry] svc wifi disable → 2 c → svc wifi enable")
        d.log("    [dry] settings put global captive_portal_mode 0")
        return
    d.sh_soft("svc wifi disable")
    time.sleep(2)
    ok, _ = d.sh_soft("svc wifi enable")
    d.report["wifi_reconnect"] = ok
    d.log(f"    {'✓' if ok else '·'} Wi-Fi перезапущен (svc wifi disable/enable)")
    ok2, _ = d.sh_soft("settings put global captive_portal_mode 0")
    d.report["captive_portal_off"] = ok2
    d.log(f"    {'✓' if ok2 else '·'} captive_portal_mode=0 (без проверки портала)")
    if not ok:
        d.report.setdefault("warnings", []).append("Не удалось перезапустить Wi-Fi (svc wifi)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-Touch deploy для новой приставки Tanix W2")
    parser.add_argument("--serial", help="serial устройства (adb devices)")
    parser.add_argument("--apks", default=str(DEFAULT_APKS), help="папка с APK")
    parser.add_argument("--wallpapers", default=str(DEFAULT_WALLPAPERS), help="папка с обоями")
    parser.add_argument("--televizo-backup", help="путь к televizo.backup")
    parser.add_argument("--opacity", type=float, default=1.0, help="прозрачность виджетов (0.0–1.0, по умолчанию 1.0 = непрозрачные)")
    parser.add_argument("--dry-run", action="store_true", help="только показать план")
    parser.add_argument("--skip-install", action="store_true")
    parser.add_argument("--skip-wallpapers", action="store_true")
    parser.add_argument("--skip-televizo", action="store_true")
    parser.add_argument("--no-debloat", action="store_true")
    parser.add_argument(
        "--aggressive",
        action="store_true",
        help="whitelist-режим: удалить ВСЁ, что не входит в белый список (SystemUI, "
             "Settings, Wi-Fi/Ethernet, Bluetooth, PackageInstaller, GSF/GMS, наши приложения)",
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="только показать, что будет удалено и что защищено (ничего не меняет)",
    )
    parser.add_argument(
        "--profile",
        choices=("auto", "google", "open"),
        default="auto",
        help="профиль устройства: auto — определить по пакетам; google — сертифицированный "
             "Google TV (лаунчер и умный дом защищены); open — китайская приставка",
    )
    parser.add_argument("--restore", metavar="REPORT_JSON", help="включить пакеты из отчёта деплоя")
    args = parser.parse_args(argv)

    if not 0.0 <= args.opacity <= 1.0:
        raise SystemExit("--opacity должен быть в диапазоне 0.0…1.0")

    adb = find_adb()
    serial = pick_serial(adb, args.serial)
    override = {"google": PROFILE_GOOGLE_CERTIFIED,
                "open": PROFILE_OPEN_ANDROID}.get(args.profile)
    d = Deploy(serial=serial, adb=adb, dry_run=args.dry_run, profile_override=override)

    if DEFAULT_LOG.exists():
        DEFAULT_LOG.write_text("", encoding="utf-8")
    d.log("=" * 64)
    d.log(f" Мой ТВ бокс · Zero-Touch deploy · {datetime.now():%Y-%m-%d %H:%M:%S}")
    d.log(f" serial: {serial}{'  [DRY-RUN]' if args.dry_run else ''}")
    d.log("=" * 64)

    if args.restore:
        restore(d, Path(args.restore))
        return 0

    if args.list_only:
        # Безопасный просмотр плана: ничего не устанавливаем и не удаляем.
        stage_identify(d)
        stage_debloat(d, enabled=True, aggressive=args.aggressive, list_only=True)
        _write_report(d, args)
        return 0

    apks_dir, apk_files, duplicate_apks, backup = check_assets(args)
    d.log(f" APK: {len(apk_files)} шт. в {apks_dir}")
    if duplicate_apks:
        names = ', '.join(p.name for p in duplicate_apks[:8]) + ('…' if len(duplicate_apks) > 8 else '')
        d.log(f" дубликаты пакетов пропущены ({len(duplicate_apks)}): {names}")
        d.report['apk_duplicates'] = [p.name for p in duplicate_apks]
    d.log(f" televizo.backup: {backup or 'НЕ НАЙДЕН'}")
    wall_dir = Path(args.wallpapers).expanduser().resolve()
    d.log(f" обои: {wall_dir if wall_dir.is_dir() else 'папка не найдена'}")

    try:
        stage_device(d)
        stage_install(d, apk_files, args.skip_install)
        stage_verify_install(d, d.report.get("installed", []))
        # HOME назначаем ДО агрессивного удаления: стоковые лаунчеры исчезнут,
        # и система не должна остаться без единого домашнего экрана.
        stage_home(d)
        stage_debloat(
            d,
            enabled=not args.no_debloat,
            aggressive=args.aggressive,
            list_only=args.list_only,
        )
        stage_prefs(d, opacity=args.opacity)
        stage_wallpapers(d, wall_dir, args.skip_wallpapers)
        stage_televizo(d, backup, args.skip_televizo)
        stage_accessibility_on(d)
        stage_permissions(d)
        stage_battery(d)
        # Android 14 после `adb install -r` может сбросить роль HOME — закрепляем в самом конце,
        # когда все APK уже стоят и система перестала трогать выбор домашнего экрана.
        stage_home_final(d)
        stage_wifi(d)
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
