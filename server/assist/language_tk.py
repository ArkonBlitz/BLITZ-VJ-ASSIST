"""Localize Tk control captions without rebuilding the running app."""
import tkinter as tk
from tkinter import messagebox, ttk
from server.assist.language import NAMES


class Caption:
    def __init__(self, parent, **kw):
        self.language = getattr(parent._root(), "language", None)
        self.source = None
        if "text" in kw:
            kw["text"] = self.render(kw["text"])
        super().__init__(parent, **kw)

    def render(self, text):
        self.source = text
        if isinstance(text, str) and self.language:
            return self.language.status(text)
        return text

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            kw["text"] = self.render(kw["text"])
        return super().configure(cnf, **kw)

    config = configure

    def raw(self, text, **kw):
        # Never interpret track names, performer names or hint titles as UI strings.
        self.source = None
        super().configure(text=text, **kw)


class Label(Caption, tk.Label):
    pass


class Button(Caption, tk.Button):
    pass


class Checkbutton(Caption, tk.Checkbutton):
    pass


def refresh(parent):
    for widget in parent.winfo_children():
        if isinstance(widget, Caption) and widget.source is not None:
            widget.configure(text=widget.source)
        refresh(widget)


def selector(parent, language, changed):
    codes = list(NAMES)
    control = ttk.Combobox(parent, state="readonly", width=9, values=list(NAMES.values()))
    control.current(codes.index(language.code))

    def choose(event):
        try:
            language.set(codes[control.current()])
        except OSError:
            control.current(codes.index(language.code))
            messagebox.showerror("BLITZ-VJ-ASSIST", language("設定を保存できません。"), parent=parent)
            return
        changed()

    control.bind("<<ComboboxSelected>>", choose)
    return control
