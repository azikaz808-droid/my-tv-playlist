"""Проверка записи дефолтных настроек лаунчера (тема/прозрачность) на живом устройстве."""
import sys

sys.path.insert(0, r"D:\AI\DeepSeek\mytvbox")
import deploy_new_box as m

d = m.Deploy(serial=sys.argv[1] if len(sys.argv) > 1 else "192.168.1.187:5555", adb="adb")
before = m._read_launcher_prefs(d, "launcher_ui.xml")
print("BEFORE:", "есть" if before else "нет файла")
values = {
    "theme": ("string", "black"),
    "widget_opacity": ("float", "1.00"),
    "icon_opacity": ("float", "1.00"),
}
xml = m._prefs_upsert(before, values)
ok, out = m._write_launcher_prefs(d, "launcher_ui.xml", xml)
print("write ok:", ok)
after = m._read_launcher_prefs(d, "launcher_ui.xml")
print("AFTER:\n" + after)
print("theme ok:", 'name="theme">black<' in after)
print("widget 1.0 ok:", 'name="widget_opacity" value="1.00"' in after)
print("icon 1.0 ok:", 'name="icon_opacity" value="1.00"' in after)
