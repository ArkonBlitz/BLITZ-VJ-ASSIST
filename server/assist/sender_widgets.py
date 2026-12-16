"""Small native widgets for the DJ Sender. All artwork is drawn in the app."""
import math
import sys
import tkinter as tk
from tkinter import font
from server.assist.language_tk import Button, Label

BG = "#101114"
PANEL = "#1c1e23"
WELL = "#0c0d10"
EDGE = "#35383f"
FG = "#f3f5fa"
SOFT = "#b2b8c4"
MUTED = "#9098a7"
BLUE = "#41c4ff"
ORANGE = "#ffac4b"
GREEN = "#63e7aa"
RED = "#ff7d81"
BUTTON = "#30353e"
JP = "Hiragino Sans" if sys.platform == "darwin" else "Yu Gothic UI"
MONO = "Menlo" if sys.platform == "darwin" else "Consolas"


def panel(parent, bg=PANEL, **kw):
    return tk.Frame(parent, bg=bg, **kw)


def label(parent, text, size=14, color=FG, bold=False, face=JP, **kw):
    return Label(parent, text=text, bg=parent["bg"], fg=color, bd=0, padx=0, pady=0,
                    font=(face, -size, "bold" if bold else "normal"), anchor="w", **kw)


def button(parent, text, command, bg=BUTTON, fg=FG, **kw):
    b = Button(parent, text=text, command=command, relief="flat", bd=0,
                  highlightthickness=0, bg=bg, fg=fg, activebackground="#515b68",
                  activeforeground="white", disabledforeground="#828a98", padx=14,
                  pady=7, cursor="hand2", font=(JP, -14, "bold"), **kw)
    b.bind("<Return>", lambda event: b.invoke())
    b.bind("<FocusIn>", lambda event: b.config(relief="ridge", bd=1, padx=13, pady=6))
    b.bind("<FocusOut>", lambda event: b.config(relief="flat", bd=0, padx=14, pady=7))
    return b


def entry(parent, **kw):
    return tk.Entry(parent, bg=WELL, fg=FG, insertbackground=BLUE, relief="flat",
                    highlightbackground=EDGE, highlightcolor=BLUE, highlightthickness=1,
                    selectbackground="#175d91", disabledbackground=PANEL, disabledforeground=MUTED,
                    font=(JP, -15), bd=5, **kw)


def shorten(widget, value, pixels):
    face = font.Font(font=widget.cget("font"))
    if face.measure(value) <= pixels:
        return value
    low, high = 0, len(value)
    while low < high:
        mid = (low + high + 1)//2
        if face.measure(value[:mid]+"…") <= pixels:
            low = mid
        else:
            high = mid - 1
    return value[:low]+"…"


def canvas(parent, width, height, bg=None):
    return tk.Canvas(parent, width=width, height=height, bg=bg or parent["bg"], bd=0,
                     highlightthickness=0)


def pulse(c, x, y, color, heights):
    for i, h in enumerate(heights):
        c.create_line(x+i*4, y-h, x+i*4, y+h, fill=color, width=2)


def platter(c, x, y, color, radius):
    for r, fill, stroke in [(radius, WELL, EDGE), (radius-4, "#25282e", color),
                             (radius-10, "#15171b", EDGE), (radius-14, WELL, EDGE)]:
        c.create_oval(x-r,y-r,x+r,y+r, fill=fill, outline=stroke, width=2)
    for angle in range(0,360,10):
        a = math.radians(angle)
        dx, dy = math.cos(a), math.sin(a)
        c.create_line(x+dx*(radius-8),y+dy*(radius-8),x+dx*(radius-5),y+dy*(radius-5),
                      fill=color if angle % 30 == 0 else "#646872")
    c.create_line(x,y-radius+9,x,y-radius+17,fill="white",width=2)


def setup_art(parent):
    """An illustration of the two decks, mixer and their physical order."""
    c = canvas(parent, 608, 154)
    c.create_rectangle(27,5,581,149,fill="#111317",outline=EDGE)
    for side, (x, color) in enumerate(((39, BLUE),(371, ORANGE)), 1):
        c.create_rectangle(x,15,x+198,43,fill="#07090c",outline=EDGE)
        for i in range(96):
            h = 2+int(8*abs(math.sin(i*.23+side)*math.cos(i*1.12)))+(i%4==0)*2
            c.create_line(x+4+i*2,29-h,x+4+i*2,29+h,fill=color if i%4 else "#cddce7")
        c.create_line(x+99,13,x+99,45,fill="white")
        cx = x+56 if side == 1 else x+142
        platter(c,cx,94,color,42)
        c.create_text(cx,94,text=str(side),fill=color,font=(MONO,-23,"bold"))
        dx = x+111 if side == 1 else x+9
        c.create_text(dx+39,66,text=f"DECK {side}",font=(MONO,-13,"bold"),fill=color)
        for i in range(8):
            px,py = dx+i%4*20,86+i//4*22
            c.create_rectangle(px,py,px+15,py+15,fill="#222b34",outline=color if i<4 else "#5d6572")
    for x in (249,359):
        c.create_line(x,15,x,138,fill=EDGE)
    for x, color, offset in ((273,BLUE,70),(335,ORANGE,90)):
        for y in (28,49):
            c.create_oval(x-7,y-7,x+7,y+7,fill="#292d34",outline=MUTED)
            c.create_line(x,y,x+2,y-6,fill=FG)
        c.create_line(x,61,x,110,fill="#050608",width=6)
        c.create_rectangle(x-10,offset,x+10,offset+10,fill="#474c56",outline=EDGE)
        c.create_line(x-8,offset+5,x+8,offset+5,fill=color)
        for i in range(17):
            y=108-i*5
            mx=297 if x<300 else 306
            c.create_rectangle(mx,y,mx+5,y+2,fill=(GREEN if i<11 else ORANGE) if i<14-(x>300)*3 else EDGE,outline="")
    c.create_line(271,129,337,129,width=6,fill=WELL)
    c.create_rectangle(295,121,305,137,fill="#454a54",outline=MUTED)
    c.create_line(300,123,300,135,fill=FG)
    return c


class Deck:
    def __init__(self, parent, number):
        self.number = number
        self.color = BLUE if number == 1 else ORANGE
        self.frame = panel(parent, WELL, height=146, width=328)
        self.frame.pack_propagate(False)
        self.line = panel(self.frame, self.color, height=2)
        self.line.pack(fill="x")
        row = panel(self.frame, WELL)
        row.pack(fill="x", padx=14, pady=(10,5))
        label(row, f"DECK {number}", 16, self.color, True, MONO).pack(side="left")
        self.tags = label(row, "", 13, ORANGE, True, MONO)
        self.tags.pack(side="right")
        self.title = label(self.frame, "", 18, FG, True)
        self.title.pack(fill="x", padx=14)
        self.artist = label(self.frame, "", 14, SOFT)
        self.artist.pack(fill="x", padx=14, pady=3)
        bottom = panel(self.frame, WELL)
        bottom.pack(fill="x", side="bottom", padx=14, pady=10)
        self.play = label(bottom, "", 14, MUTED, True, MONO)
        self.play.pack(side="left")
        self.clock = label(bottom, "", 18, FG, True, MONO)
        self.clock.pack(side="right")
        self.last = None
        self.update({}, False, False)

    def update(self, row, master, unresolved):
        track = row.get("track") or {}
        title, artist = track.get("title"), track.get("artist")
        if unresolved:
            title, artist = "Spotify 読取保留", "「曲を指定」から確認してください"
        state = (title, artist, master, row.get("playing"), unresolved)
        if self.last != state:
            self.last = state
            if unresolved or not title:
                self.title.config(text=title or "ロード待ち", fg=FG if title else MUTED)
            else:
                self.title.raw(shorten(self.title, title, 294), fg=FG)
            if unresolved:
                self.artist.config(text=artist)
            else:
                self.artist.raw(shorten(self.artist, artist or "—", 294))
            self.tags.config(text="MASTER" if master else "")
            playing = row.get("playing")
            self.play.config(text="▶ PLAY" if playing else "LOAD" if title and not unresolved else "—",
                             fg=GREEN if playing else self.color if title else MUTED)
        seconds = row.get("position")
        self.clock.config(text=f"{int(seconds)//60:02d}:{int(seconds)%60:02d}"
                          if isinstance(seconds,(float,int)) and seconds >= 0 else "--:--")


class Meter:
    def __init__(self, parent, name, color, cross=False):
        self.cross, self.color = cross, color
        self.frame = panel(parent)
        row = panel(self.frame)
        row.pack(fill="x")
        label(row, name, 13, SOFT, True, MONO).pack(side="left")
        self.value = label(row, "", 14, color, True, MONO)
        self.value.pack(side="right")
        self.bar = canvas(self.frame, 196, 14)
        self.bar.pack(pady=(3,0))
        self.last = -1
        self.update(None)

    def update(self, value):
        if value == self.last:
            return
        self.last = value
        self.value.config(text="—" if value is None else value)
        bar = self.bar
        bar.delete("all")
        x = round((value or 0)*188/127)
        if self.cross:
            bar.create_rectangle(3,5,193,9,fill=EDGE,outline="")
            bar.create_line(98,1,98,13,fill=MUTED)
            if value is not None:
                bar.create_rectangle(x,0,x+8,14,fill=FG,outline="")
                bar.create_line(x+4,2,x+4,12,fill=WELL)
        else:
            for i in range(28):
                bar.create_rectangle(7*i,3,7*i+5,11,outline="",
                                     fill=self.color if value and 7*i < x else EDGE)
