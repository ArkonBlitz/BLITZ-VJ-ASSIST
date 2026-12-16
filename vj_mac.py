"""Finder entry point. Keep Cocoa/Tk on the main thread and HTTP on loopback."""
import multiprocessing
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from concurrent.futures import Future

from vj_main import configure_data


class Panel:
    def __init__(self, root):
        from server.assist.mac_vj import Desktop
        self.root = root
        self.pending = queue.Queue()
        self.stopping = False
        self.ready = False
        self.options = (True, 1)
        self.desktop = Desktop(self.browse, lambda: self.options)
        self.status = tk.StringVar(value="起動しています…")
        self.reader = tk.StringVar(value="1台でVDJを使うときだけ、接続前に設定します。")
        self.ocr = tk.BooleanVar(value=True)
        self.reverse = tk.BooleanVar(value=False)
        root.title("BLITZ-VJ-ASSIST")
        root.resizable(False, False)
        panel = ttk.Frame(root, padding=20)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="BLITZ-VJ-ASSIST", font=("Helvetica", 21, "bold")).pack(anchor="w")
        ttk.Label(panel, textvariable=self.status, wraplength=470).pack(anchor="w", pady=(8, 12))
        row = ttk.Frame(panel)
        row.pack(fill="x")
        self.console = ttk.Button(row, text="操作画面を開く", command=lambda: self.open("/"), state="disabled")
        self.console.pack(side="left")
        self.output = ttk.Button(row, text="出力を確認", command=lambda: self.open("/output"), state="disabled")
        self.output.pack(side="left", padx=8)
        ttk.Button(row, text="終了", command=self.quit).pack(side="right")
        ttk.Label(panel, text="OBS   http://127.0.0.1:8770/output").pack(anchor="w", pady=10)
        ttk.Separator(panel).pack(fill="x")
        ttk.Label(panel, textvariable=self.reader, wraplength=470).pack(anchor="w", pady=(12,4))
        self.toggles = []
        for label, flag in (("1台でVDJのときにrekordboxの画面照合を使う", self.ocr),
                            ("左右を反転（左がDECK 2の場合）", self.reverse)):
            toggle = ttk.Checkbutton(panel, text=label, variable=flag, command=self.set_options)
            toggle.pack(anchor="w")
            self.toggles.append(toggle)
        ttk.Label(panel, text="画面照合には画面収録の許可が必要です。画像は保存・送信しません。").pack(anchor="w", pady=6)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.createcommand("tk::mac::Quit", self.quit)

    def set_options(self):
        self.options = self.ocr.get(), 2 if self.reverse.get() else 1

    def browse(self, initial, title):
        result = Future()
        self.pending.put((result, initial, title))
        return result.result()

    def open(self, path):
        subprocess.Popen(["/usr/bin/open", "http://127.0.0.1:8770" + path])

    def quit(self):
        self.stopping = True
        self.status.set("停止しています…")
        self.server.should_exit = True
        self.console.config(state="disabled")
        self.output.config(state="disabled")

    def update(self):
        if not self.worker.is_alive():
            if self.stopping:
                self.root.destroy()
            else:
                self.status.set("起動できませんでした。ポート8770を使用中のアプリを確認してください。")
                self.console.config(state="disabled")
                self.output.config(state="disabled")
                self.root.after(250, self.update)
            return
        if self.server.started and not self.ready and not self.stopping:
            self.ready = True
            self.status.set("起動中　このウィンドウを閉じるとVJとOBS出力が停止します。")
            self.console.config(state="normal")
            self.output.config(state="normal")
            if self.auto_open:
                self.open("/")
        try:
            result, initial, title = self.pending.get_nowait()
        except queue.Empty:
            pass
        else:
            try:
                path = None
                if not self.stopping:
                    self.root.lift()
                    path = filedialog.askdirectory(parent=self.root, title=title, initialdir=initial)
                result.set_result(path or None)
            except Exception as exc:
                result.set_exception(exc)
        reader = self.desktop.reader
        self.reader.set(reader.status if reader else "1台でVDJを使うときだけ、接続前に設定します。")
        for toggle in self.toggles:
            toggle.configure(state="disabled" if self.desktop.ctx is not None else "normal")
        self.root.after(150, self.update)

    def run(self):
        import uvicorn
        from server.assist.app import build, PORT
        from server.config import load_config
        config = load_config()
        self.auto_open = config.server.open_browser
        app = build(config, desktop=self.desktop)
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT,
                  access_log=False, log_config=None, timeout_graceful_shutdown=4))
        self.worker = threading.Thread(target=self.server.run, name="vj-console", daemon=True)
        self.worker.start()
        self.root.after(100, self.update)
        self.root.mainloop()


def main():
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    root = tk.Tk()
    root.withdraw()
    if "--self-test" in sys.argv:
        with tempfile.TemporaryDirectory(prefix="vj-mac-") as tmp:
            folder = configure_data(tmp)
            from server.assist.portable_check import check
            from bridge.mac_vision import Vision
            from server.assist.mac_vj import inputs
            panel = Panel(root)
            root.update_idletasks()
            Vision().check()
            assert isinstance(inputs(), list)
            check(folder, desktop=panel.desktop)
        root.destroy()
        return
    try:
        configure_data(Path.home() / "Library/Application Support/BLITZ-VJ-ASSIST")
        panel = Panel(root)
        root.deiconify()
        panel.run()
    except Exception:
        messagebox.showerror("BLITZ-VJ-ASSIST", "起動できません。設定と保存先を確認してください。", parent=root)
        raise


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
