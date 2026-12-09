#!/usr/bin/env python3
"""AndroidTV_Installer — тёмный GUI-установщик «Мой ТВ бокс» (Windows).

Кнопки:
  • «Обновить устройства» — adb devices, выбор приставки;
  • «Установить систему» — запускает deploy_new_box.py для выбранной приставки
    (APK из apks/, обои из wallpapers/, полный zero-touch сценарий).

Сборка EXE:
    pyinstaller --noconfirm --onefile --windowed --name AndroidTV_Installer ^
        --add-data "deploy_new_box.py;." tv_installer.py

Проверка без GUI:
    AndroidTV_Installer.exe --selftest
"""
from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

APP_TITLE = "Мой ТВ бокс · AndroidTV Installer 3.12"


def asset_root() -> Path:
    """Папка с apks/ и wallpapers/: рядом с EXE, иначе рядом со скриптом."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


ROOT = asset_root()


def load_deploy():
    """Импорт deploy_new_box.py и перенастройка путей под папку установщика."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import deploy_new_box as dep  # noqa: WPS433 (поздний импорт нужен для EXE)

    dep.ROOT = ROOT
    dep.DEFAULT_APKS = ROOT / "apks"
    dep.DEFAULT_WALLPAPERS = ROOT / "wallpapers"
    dep.DEFAULT_REPORT = ROOT / "deploy_report.json"
    dep.DEFAULT_LOG = ROOT / "deploy_new_box.log"
    return dep


def adb_devices(dep) -> list[tuple[str, str]]:
    adb = dep.find_adb()
    res = subprocess.run(
        [adb, "devices"], capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=30,
    )
    out: list[tuple[str, str]] = []
    for line in res.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] in {"device", "unauthorized"}:
            out.append((parts[0], parts[1]))
    return out


class StdoutBridge:
    """Пишет print() из deploy_new_box.py в очередь лога GUI."""

    def __init__(self, q: "queue.Queue[str]") -> None:
        self.q = q

    def write(self, text: str) -> int:
        if text:
            self.q.put(text)
        return len(text)

    def flush(self) -> None:  # noqa: D401
        return None


class InstallerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.running = False
        self.serial: str | None = None
        self.dep = None

        root.title(APP_TITLE)
        root.geometry("860x560")
        root.minsize(720, 460)
        root.configure(bg="#151515")

        self._style()
        self._build()
        self.root.after(120, self._pump_log)
        self.root.after(350, self.refresh_devices)

    # ------------------------------------------------------------------ ui --
    def _style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background="#151515")
        style.configure("TLabel", background="#151515", foreground="#d7d7d7")
        style.configure(
            "Title.TLabel", font=("Segoe UI", 16, "bold"), foreground="#ffffff",
        )
        style.configure("Hint.TLabel", foreground="#8f8f8f", font=("Segoe UI", 9))
        style.configure(
            "TButton", background="#2b2b2b", foreground="#e8e8e8", borderwidth=0,
            focusthickness=1, padding=(14, 8),
        )
        style.map(
            "TButton",
            background=[("active", "#3a3a3a"), ("disabled", "#202020")],
            foreground=[("disabled", "#5c5c5c")],
        )
        style.configure("Accent.TButton", background="#c42b1c", foreground="#ffffff")
        style.map(
            "Accent.TButton",
            background=[("active", "#e03524"), ("disabled", "#3a1a16")],
            foreground=[("disabled", "#7d7d7d")],
        )
        style.configure(
            "TCombobox", fieldbackground="#232323", background="#2b2b2b",
            foreground="#e8e8e8", arrowcolor="#e8e8e8", padding=6,
        )
        style.configure("Horizontal.TProgressbar", background="#c42b1c")

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=18)
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text="МОЙ ТВ БОКС", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            outer,
            text="Zero-Touch установка Golden Image: APK, обои, деблоат, HOME-лаунчер.",
            style="Hint.TLabel",
        ).pack(anchor="w", pady=(2, 14))

        dev = ttk.Frame(outer)
        dev.pack(fill="x", pady=(0, 12))
        ttk.Label(dev, text="Приставка:").pack(side="left")
        self.device_var = tk.StringVar()
        self.combo = ttk.Combobox(dev, textvariable=self.device_var, state="readonly", width=52)
        self.combo.pack(side="left", padx=(8, 8))
        self.refresh_btn = ttk.Button(dev, text="Обновить устройства", command=self.refresh_devices)
        self.refresh_btn.pack(side="left")
        self.device_state = ttk.Label(dev, text="", style="Hint.TLabel")
        self.device_state.pack(side="left", padx=(10, 0))

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=(0, 10))
        self.install_btn = ttk.Button(
            actions, text="Установить систему", style="Accent.TButton", command=self.install,
        )
        self.install_btn.pack(side="left")
        self.progress = ttk.Progressbar(actions, mode="indeterminate", length=220)
        self.progress.pack(side="left", padx=(14, 0))

        self.log = tk.Text(
            outer, bg="#0f0f0f", fg="#d6d6d6", insertbackground="#d6d6d6",
            relief="flat", font=("Consolas", 9), wrap="word", padx=10, pady=8,
        )
        self.log.pack(fill="both", expand=True, pady=(4, 0))
        self.log.configure(state="disabled")
        self.log.tag_configure("ok", foreground="#58c26a")
        self.log.tag_configure("warn", foreground="#e0b64a")
        self.log.tag_configure("err", foreground="#ff6b5e")

        self.status = ttk.Label(outer, text="Готов", style="Hint.TLabel")
        self.status.pack(anchor="w", pady=(8, 0))

    # ------------------------------------------------------------- helpers --
    def _log_line(self, text: str) -> None:
        tag = "err" if ("ошибка" in text.lower() or "fatal" in text.lower()) else None
        if tag is None and ("!" in text or "предупреж" in text.lower()):
            tag = "warn"
        if tag is None and ("✓" in text or "готово" in text.lower()):
            tag = "ok"
        self.log.configure(state="normal")
        self.log.insert("end", text, (tag,) if tag else ())
        self.log.see("end")
        self.log.configure(state="disabled")

    def _pump_log(self) -> None:
        while True:
            try:
                text = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self._log_line(text)
        self.root.after(120, self._pump_log)

    def _set_running(self, running: bool) -> None:
        self.running = running
        state = "disabled" if running else "normal"
        self.refresh_btn.configure(state=state)
        self.install_btn.configure(state=state)
        if running:
            self.progress.start(12)
            self.status.configure(text="Идёт установка… не отключайте приставку.")
        else:
            self.progress.stop()

    # ------------------------------------------------------------ devices --
    def refresh_devices(self) -> None:
        self.status.configure(text="Ищу устройства…")
        try:
            self.dep = load_deploy()
            devices = adb_devices(self.dep)
        except SystemExit as exc:
            self.device_state.configure(text="adb не найден")
            self._log_line(f"! {exc}\n")
            self.status.configure(text="adb не найден — положите adb.exe рядом с установщиком или в PATH.")
            return
        except Exception as exc:  # noqa: BLE001
            self._log_line(f"! Не удалось опросить adb: {exc}\n")
            self.status.configure(text="Ошибка adb")
            return
        ready = [serial for serial, state in devices if state == "device"]
        self.combo["values"] = [f"{serial}  (готово)" for serial in ready]
        if ready:
            self.combo.current(0)
            self.device_state.configure(text=f"{len(ready)} устройств(а) готово")
            self.status.configure(text="Выберите приставку и нажмите «Установить систему».")
        else:
            self.combo.set("")
            self.device_state.configure(text="нет подключённых")
            self.status.configure(
                text="Нет устройств. Включите отладку по USB и подтвердите запрос на приставке."
            )

    # ------------------------------------------------------------ install --
    def install(self) -> None:
        if self.running:
            return
        raw = self.device_var.get().strip()
        serial = raw.split()[0] if raw else ""
        if not serial:
            messagebox.showwarning(APP_TITLE, "Сначала выберите приставку (кнопка «Обновить устройства»).")
            return
        if not messagebox.askyesno(
            APP_TITLE,
            f"Установить систему на {serial}?\n\n"
            "Будут установлены APK, залиты обои, назначен домашний лаунчер и выполнен деблоат.",
        ):
            return
        self._set_running(True)
        threading.Thread(target=self._run_deploy, args=(serial,), daemon=True).start()

    def _run_deploy(self, serial: str) -> None:
        self.log_queue.put(f"\n=== Установка на {serial} ===\n")
        rc = 1
        try:
            dep = self.dep or load_deploy()
            old_stdout = sys.stdout
            sys.stdout = StdoutBridge(self.log_queue)  # type: ignore[assignment]
            try:
                sys.argv = [
                    "deploy_new_box.py",
                    "--serial", serial,
                    "--apks", str(ROOT / "apks"),
                    "--wallpapers", str(ROOT / "wallpapers"),
                ]
                rc = dep.main()
            finally:
                sys.stdout = old_stdout
        except SystemExit as exc:
            rc = int(exc.code) if isinstance(exc.code, int) else 1
        except Exception as exc:  # noqa: BLE001
            self.log_queue.put(f"\nФАТАЛЬНАЯ ОШИБКА: {exc}\n")
            rc = 1
        self.root.after(0, lambda: self._done(rc))

    def _done(self, rc: int) -> None:
        self._set_running(False)
        if rc == 0:
            self.status.configure(text="Готово.")
            self.log_queue.put("\n=== ГОТОВО ===\n")
            messagebox.showinfo(APP_TITLE, "Готово! Приставка настроена.")
        else:
            self.status.configure(text=f"Ошибка (код {rc}). Смотрите лог.")
            self.log_queue.put(f"\n=== ОШИБКА (код {rc}) ===\n")
            messagebox.showerror(APP_TITLE, f"Установка не завершена (код {rc}). Подробности — в окне лога.")


def selftest() -> int:
    try:
        dep = load_deploy()
        devices = adb_devices(dep)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "root": str(ROOT), "devices": devices}, ensure_ascii=False))
    return 0 if any(state == "device" for _, state in devices) else 2


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    root = tk.Tk()
    InstallerApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
