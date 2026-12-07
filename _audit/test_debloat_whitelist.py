"""Оффлайн-проверка whitelist-логики debloat: без adb, на фейковом списке пакетов."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import deploy_new_box as m  # noqa: E402

PACKAGES = [
    "android",
    "com.android.systemui",
    "com.android.settings",
    "com.android.providers.settings",
    "com.android.bluetooth",
    "com.android.wifi",
    "com.android.networkstack",
    "com.android.packageinstaller",
    "com.android.permissioncontroller",
    "com.google.android.gsf",
    "com.google.android.gms",
    "com.droidlogic",
    "com.android.vending",
    "com.google.android.youtube.tv",
    "cm.aptoidetv.pt",
    "com.mxtech.videoplayer.ad",
    "org.xbmc.kodi",
    "com.vv.browser",
    "com.netflix.mediaclient",
    "com.tanix.something",
    "com.android.chrome",
    "com.oranth.tvlauncher",
    "ru.azik.mytvlauncher",
    "com.youtube.commensal",
    "com.seena.app",
    "cc.alcopa.tv",
    "com.ottplay.ottplay",
    "com.alphainventor.filemanager",
    "com.rupleide.netfix",
    "top.rootu.dddplayer",
    "com.droidlogic.mediacenter",
    "com.android.webview",
    "com.google.android.webview",
    "com.google.android.inputmethod.latin",
    "com.android.intentresolver",
    "com.android.rkpdapp",
    "com.google.android.tts",
    "com.droidlogic.tv.settings",
]

calls: list[str] = []


class FakeDeploy(m.Deploy):
    def __init__(self):
        super().__init__(serial="fake", adb="adb", dry_run=False)

    def log(self, text: str) -> None:
        calls.append(text)
        print(text)

    def sh(self, command: str, timeout: int = 120) -> str:
        if "pm list packages -d" in command:
            return ""
        if "pm list packages" in command:
            return "\n".join("package:" + p for p in PACKAGES)
        return "Success"

    def sh_soft(self, command: str, timeout: int = 120):
        calls.append("CMD " + command)
        return True, "Success"


d = FakeDeploy()
m.stage_debloat(d, enabled=True, aggressive=True)

removed = set(d.report["removed_user0"]) | set(d.report["disabled"])
must_remove = {
    "com.google.android.youtube.tv", "cm.aptoidetv.pt",
    "com.mxtech.videoplayer.ad", "org.xbmc.kodi", "com.vv.browser",
    "com.netflix.mediaclient", "com.tanix.something", "com.android.chrome",
    "com.oranth.tvlauncher", "com.droidlogic.mediacenter",
}
must_keep = {
    "com.android.vending",  # Play Market защищён с 2.6.35
    "android", "com.android.systemui", "com.android.settings",
    "com.android.providers.settings", "com.android.bluetooth", "com.android.wifi",
    "com.android.networkstack", "com.android.packageinstaller",
    "com.android.permissioncontroller", "com.google.android.gsf",
    "com.google.android.gms", "com.droidlogic",
    "ru.azik.mytvlauncher", "com.youtube.commensal", "com.seena.app",
    "cc.alcopa.tv", "com.ottplay.ottplay", "com.alphainventor.filemanager",
    "com.rupleide.netfix", "top.rootu.dddplayer",
}
bad_removed = sorted(must_keep & removed)
missed = sorted(must_remove - removed)
print("\n=== результат ===")
print("ошибочно удалено:", bad_removed or "нет")
print("не удалено:", missed or "нет")
print("команд uninstall:", sum(1 for c in calls if c.startswith("CMD pm uninstall")))


class FakeNoUninstall(FakeDeploy):
    """Система запрещает uninstall: должен сработать fallback на disable-user."""

    def sh_soft(self, command: str, timeout: int = 120):
        calls.append("CMD " + command)
        if command.startswith("pm uninstall"):
            return True, "Failure [DELETE_FAILED_INTERNAL_ERROR]"
        if command.startswith("pm disable-user"):
            return True, "Package " + command.split()[-1] + " new state: disabled"
        return True, "Success"


d2 = FakeNoUninstall()
m.stage_debloat(d2, enabled=True, aggressive=True)
fallback_disabled = set(d2.report["disabled"])
expected = set(d2.report.get("planned", [])) or None
uninstall_cmds = sum(1 for c in calls if c.startswith("CMD pm uninstall"))
disable_cmds = sum(1 for c in calls if c.startswith("CMD pm disable-user"))
print("fallback: отключено", len(fallback_disabled), "| disable-user команд:", disable_cmds)

ok = not bad_removed and not missed and len(fallback_disabled) > 0 and disable_cmds >= len(fallback_disabled)
raise SystemExit(0 if ok else 1)
