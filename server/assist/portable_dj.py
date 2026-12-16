"""Standalone desktop sender. The embedded Bridge never opens an HTTP port."""
import asyncio
import os
from pathlib import Path
import sys
import tkinter as tk

MAC = sys.platform == "darwin"
DJ_HOME = ((Path.home() / "Library" / "Application Support") if MAC else
           Path(os.environ.get("LOCALAPPDATA", Path.home()))) / "BLITZ PULSE DJ"
XML_CAPTION = ("rekordbox 6 / 7  ／  コレクションXMLを選択" if MAC else
               "6系の曲一覧が読めない場合  ／  コレクションXMLを選択")


def mac_rekordbox():
    from bridge.mac_open_files import find_rekordbox_pids
    return "（Mac）" if find_rekordbox_pids() else None


if __name__ == "__main__" and getattr(sys, "frozen", False):
    # Don't import settings, mappings or keys from a separate VJ installation.
    os.environ["BLITZ_PULSE_DATA_ROOT"] = str(DJ_HOME)

from bridge.app import build_bridge_app
from server.assist import dj, language_tk
from server.assist.language import Language
from server.assist.room import Room, authenticate, invite, parse, PATH, OPTIONS
from server.config import AppConfig, RESOURCE_ROOT
from server.assist.sender_widgets import (
    BG, BLUE, BUTTON, EDGE, FG, GREEN, MONO, MUTED, ORANGE, PANEL, RED, SOFT, WELL, JP,
    Deck, Meter, button, canvas, entry, label, panel, pulse, setup_art, shorten,
)

SPOTIFY_DEFAULT = not MAC
SPOTIFY_CAPTION = "Spotify曲名補完  ／  ロード候補の公開トラックIDをSpotify公式に問い合わせる"


async def stream_bridge(ctx, send, *, hint_delay=3.0):
    """Give the header reader time to place a file before showing a manual cue."""
    queue = ctx.bus.subscribe()
    loop = asyncio.get_running_loop()
    pending = deadline = None
    reading = getattr(ctx, "title_reader", None) is not None

    def already_loaded(hint):
        return any(d.track and (d.track.artist, d.track.title) == (hint["artist"], hint["title"])
                   for d in ctx.engine.decks.values())

    try:
        packet = dj.compact({"type":"bridge_snapshot", **ctx.engine.snapshot()})
        packets = dj.CuePackets()
        while True:
            if packet:
                if reading and "prepared_track" in packet:
                    hint = packet["prepared_track"]
                    if hint and already_loaded(hint):
                        packet = dict(packet, prepared_track=None)
                        hint = None
                    if hint != pending:
                        pending = hint
                        deadline = loop.time() + hint_delay if hint else None
                    if deadline is not None:
                        # LOAD, PLAY, MASTER and clear events pass immediately.
                        # A newer file replaces the timer, a resolved one drops it.
                        packet = dict(packet, prepared_track=None)
                await send(packet)
            if deadline is None:
                event = await queue.get()
            else:
                try:
                    event = (queue.get_nowait() if not queue.empty()
                             else await asyncio.wait_for(queue.get(), max(0, deadline-loop.time())))
                except asyncio.TimeoutError:
                    deadline = None
                    if not already_loaded(pending):
                        await send({"type":"prepare", "prepared_track":pending})
                    packet = None
                    continue
            packet = packets.convert(event)
    finally:
        ctx.bus.unsubscribe(queue)


def bridge(mock=False, screen_left=0, spotify=SPOTIFY_DEFAULT, collection_xml=None):
    config = AppConfig()
    config.bridge.expected_rekordbox_version = "7.2.18"
    if not MAC and screen_left in (1, 2):
        config.bridge.auto_left_deck = screen_left
        config.bridge.read_master_buttons = True
        config.bridge.read_apple_titles = True
    return build_bridge_app(config, mock=mock, sender=True, collection_xml=collection_xml,
                            resolve_spotify=screen_left in (1, 2) and spotify)


def route_packet(packet, screen_left):
    # VJ ASSIST expects channel 1 on the left in the wire protocol.
    if screen_left != 2 or packet["type"] != "faders":
        return packet
    cross = packet["cross"]
    if "assign" in packet:
        invert = {"A": "B", "B": "A"}
        packet = dict(packet, assign=[invert.get(v, v) for v in reversed(packet["assign"])])
    return dict(packet, left=packet["right"], right=packet["left"],
                cross=None if cross is None else 127-cross)


async def place_stream(ctx, deck, artist, title):
    title, artist = title.strip(), artist.strip()
    if deck not in (1, 2) or not title or max(len(title), len(artist)) > 300:
        raise ValueError("曲名を入力してください。曲名とアーティストは各300文字以内です。")
    if dj.opaque_metadata(artist,title):
        raise ValueError("rekordboxに表示された曲名とアーティストを入力してください。")
    if ctx.engine.decks[deck].playing:
        raise ValueError("再生中のデッキは変更できません。停止後に指定してください。")
    await ctx.engine.place_named_track(deck, artist, title, origin="DJ Sender")
    if reader := getattr(ctx, "title_reader", None):
        reader.pin(deck, artist, title)


async def transmit(code, status, display, bind, screen_left, spotify=SPOTIFY_DEFAULT, collection_xml=None, *, mac_ocr=False):
    parse(code)
    status("内蔵Bridgeを準備しています…")
    app = bridge(screen_left=screen_left, spotify=spotify, collection_xml=collection_xml)
    async with app.router.lifespan_context(app):
        if not MAC and app.state.ctx.local_only and not app.state.ctx.engine.is_provider_connected("file_access"):
            raise ValueError("XMLに読めるローカル曲がありません" if collection_xml else
                             "6系の曲一覧を開けません。コレクションXMLを選択してください")
        if MAC and mac_ocr:
            from bridge.mac_titles import ScreenTitles
            ctx = app.state.ctx
            ctx.title_reader = await asyncio.to_thread(ScreenTitles, ctx.engine, ctx.local_titles, screen_left)

        async def paired(peer, send):
            status("VJに接続済み   ／   送信中")

            async def publish(packet):
                await send(route_packet(packet, screen_left))
                if packet["type"] == "faders":
                    display(packet, None)
                elif "prepared_track" in packet:
                    bind(app.state.ctx, packet.get("prepared_track"))

            async def events(push):
                await stream_bridge(app.state.ctx, push)

            async def monitor():
                while True:
                    display(None, app.state.ctx.engine.snapshot())
                    await asyncio.sleep(.4)

            tasks = [asyncio.create_task(monitor())]
            if MAC and mac_ocr:
                tasks.append(asyncio.create_task(app.state.ctx.title_reader.run()))
            bind(app.state.ctx, None)
            try:
                await dj.forward(peer, publish, bridge_events=events)
            finally:
                bind(None, None)
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

        status("VJに接続しています…")
        await dj.join(code, sender=paired, notify=status)


class Window:
    """One shared connection form, with optional first-run pages."""
    def __init__(self, root, *, marker=None, version_reader=None):
        self.root = root
        self.closed = False
        self.task = self.ctx = self.hint = self.picker = None
        self.collection_xml = None
        self.marker = marker or (DJ_HOME / "guide-v1.done")
        self.language = root.language = Language(self.marker.with_name("ui-language.txt"))
        self.read_titles = tk.BooleanVar(root, True)
        self.reverse = tk.BooleanVar(root, False)
        self.spotify = tk.BooleanVar(root, SPOTIFY_DEFAULT)
        self.invitation = tk.StringVar(root)
        self.page = None
        self.version = None
        if version_reader is None and MAC:
            version_reader = mac_rekordbox
        if version_reader is None:
            from bridge.windows_process import running_version
            version_reader = running_version
        self.version_reader = version_reader

        root.title("BLITZ-VJ-ASSIST  /  DJ Sender")
        icon = tk.PhotoImage(master=root, width=32, height=32)
        icon.put(BG, to=(0,0,32,32))
        for i, h in enumerate((4,9,6,13,8,5,3)):
            icon.put(BLUE, to=(3+4*i,16-h,6+4*i,16+h))
        if not MAC:
            root.iconphoto(True, icon)
        root.configure(bg=BG)
        root.resizable(False, False)
        root.option_add("*Font", (JP, -14))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.geometry("804x594")
        top = panel(root, PANEL, height=58)
        top.pack(fill="x")
        top.pack_propagate(False)
        mark = canvas(top, 40, 34)
        mark.pack(side="left", padx=(20,8))
        pulse(mark, 3,17,BLUE,[3,7,12,5,15,10,4,8,3])
        label(top,"BLITZ-VJ-ASSIST",18,FG,True,"Segoe UI").pack(side="left")
        label(top," /  DJ SENDER",15,SOFT,True,MONO).pack(side="left")
        self.languages = language_tk.selector(top, self.language, self.relabel)
        self.languages.pack(side="right", padx=(0,14))
        self.nav = button(top, "ガイド", self.navigate)
        self.nav.pack(side="right", padx=(10,20))
        self.settings = button(top,"設定",lambda: self.show("settings"))
        self.indicator = label(top,"●  未接続",13,MUTED,True)
        self.indicator.pack(side="right",padx=8)
        self.body = panel(root, BG, width=764, height=504)
        self.body.pack(padx=20, pady=16)
        self.body.pack_propagate(False)
        self.main = panel(self.body, BG)
        self.guide = panel(self.body, BG)
        self._main()
        self._guide()
        self.invitation.trace_add("write", self._input_changed)
        self.read_titles.trace_add("write", self.update_options)
        self.reverse.trace_add("write", self.update_options)
        self.spotify.trace_add("write", self.update_options)
        self.show("main" if self.marker.is_file() else 0)

    def relabel(self):
        language_tk.refresh(self.root)
        if self.picker and self.picker.winfo_exists():
            self.picker.title(self.language("曲のデッキを指定"))
        if self.hint:
            self.hint_text(self.hint)
        if hasattr(self, "last_status"):
            self.status(*self.last_status)

    def hint_text(self, hint):
        prefix = self.language("デッキ未確定  ／") + "  "
        self.tip.raw(shorten(self.tip, prefix + hint["title"], 540), fg=ORANGE)

    def _input(self, parent, callback):
        row = panel(parent)
        row.pack(fill="x", pady=6)
        control = entry(row, textvariable=self.invitation, show="●", exportselection=False, width=20)
        control.pack(side="left", fill="x", expand=True, ipady=2)
        control.bind("<Return>", lambda _: callback())
        paste = button(row, "貼り付け", lambda: self.paste(control))
        paste.pack(side="right", padx=(8,0))
        return control, paste

    def _main(self):
        box = panel(self.main, PANEL, padx=16, pady=10)
        box.pack(fill="x")
        line = panel(box)
        line.pack(fill="x")
        label(line, "VJの招待コード", 15, FG, True).pack(side="left")
        self.state = label(line,"自分用のコードを入力してください",13,SOFT)
        self.state.pack(side="right")
        row = panel(box)
        row.pack(fill="x")
        self.action = button(row, "接続して送信", self.toggle, BLUE, WELL, width=14)
        self.action.pack(side="right", padx=(8,0))
        self.code, self.paste_button = self._input(row, self.start)
        self.summary = label(box, "", 13, SOFT)
        self.summary.pack(fill="x")
        self.privacy = label(box, "曲名・アーティスト・MIDI値をVJへ送信。画面照合はMac内で行い、画像は保存・送信しません。" if MAC else "試聴を含む曲情報・再生状態・MIDI値をVJへ送信。音声はSYNCROOMから送ってください。",13,SOFT)
        self.privacy.pack(fill="x", pady=(2,0))

        line = panel(self.main, BG, height=40)
        line.pack(fill="x")
        line.pack_propagate(False)
        label(line, "DECK MONITOR", 14, MUTED, True, MONO).pack(side="left")
        self.rb = label(line,"rekordbox  ／  接続待ち",13,SOFT)
        self.rb.pack(side="right")
        decks = panel(self.main, BG)
        decks.pack(fill="x")
        self.decks = [Deck(decks, i) for i in (1,2)]
        for deck in self.decks:
            deck.frame.pack(side="left", expand=True, fill="x", padx=(0,5) if deck.number==1 else (5,0))
        mixer = panel(self.main, PANEL, padx=16, pady=10)
        mixer.pack(fill="x", pady=(10,0))
        row = panel(mixer)
        row.pack(fill="x")
        label(row,"MIXER",14,FG,True,MONO).pack(side="left")
        self.midi = label(row,"MIDI  ／  接続待ち",13,SOFT)
        self.midi.pack(side="right")
        row = panel(mixer)
        row.pack(fill="x", pady=(5,0))
        self.meters = [Meter(row,"CH 1",BLUE), Meter(row,"CROSS",FG,True), Meter(row,"CH 2",ORANGE)]
        for i, meter in enumerate(self.meters):
            meter.frame.pack(side="left", padx=(0,30) if i<2 else 0)
        self.checkline = label(mixer, "FLX2 / FLX4 / FLX10 は接続後に CH 1・2 の縦フェーダーと横フェーダーを確認します。",13,MUTED)
        self.checkline.pack(fill="x",pady=(8,0))
        bottom = panel(self.main, BG)
        bottom.pack(side="bottom",fill="x")
        self.pick = button(bottom,"曲を指定",self.open_picker,state="disabled")
        self.pick.pack(side="right")
        self.tip = label(bottom,"接続後に曲をロードして、左右の曲名を確認してください。",14,SOFT)
        self.tip.pack(side="left")

    def _guide(self):
        self.steps = panel(self.guide,BG)
        self.progress = []
        for i, text in enumerate(("01   準備","02   招待コード","03   送信の確認")):
            slot = panel(self.steps,BG,width=224,height=42)
            slot.pack(side="left",fill="x",expand=True,padx=(0,6) if i<2 else 0)
            slot.pack_propagate(False)
            tag = label(slot,text,14,MUTED,True)
            tag.pack(anchor="w",pady=(0,7))
            rule = panel(slot, EDGE, height=3)
            rule.pack(fill="x")
            self.progress.append((tag,rule))
        self.footer = panel(self.guide,BG)
        self.footer.pack(side="bottom",fill="x")
        self.back = button(self.footer,"戻る",self.prev)
        self.back.pack(side="left")
        self.next = button(self.footer,"次へ",self.advance,BLUE,WELL,width=16)
        self.next.pack(side="right")
        self.footnote = label(self.footer,"",13,SOFT)
        self.footnote.pack(side="right",padx=14)
        self.pages = [panel(self.guide,PANEL,padx=24,pady=16) for _ in range(3)]
        intro, code, options = self.pages
        label(intro,"rekordbox を準備しましょう",23,FG,True).pack(anchor="w")
        label(intro,"rekordbox を左右2デッキ表示にします。コントローラーを使う場合はPCに接続します。",15,SOFT).pack(anchor="w",pady=(3,7))
        setup_art(intro).pack()
        line=panel(intro,WELL,padx=12,pady=7)
        line.pack(fill="x",pady=9)
        self.detected = label(line,"",14,BLUE,True)
        self.detected.pack(side="left")
        button(line,"再確認",self.detect).pack(side="right")
        label(intro,"音声は SYNCROOM で送ります。Sender は曲情報と操作の状態をVJに届けます。",14,SOFT).pack(anchor="w")

        label(code,"招待コードを貼り付けます",23,FG,True).pack(anchor="w")
        label(code,"VJから届いた、自分専用の「BP1.」で始まるコードをすべてコピーしてください。",14,SOFT).pack(anchor="w",pady=6)
        guide_card=panel(code,WELL,padx=18,pady=13)
        guide_card.pack(fill="x",pady=(14,17))
        label(guide_card,"INVITE    /    DJ ONLY",14,BLUE,True,MONO).pack(anchor="w")
        label(guide_card,"BP1.  ••••••••••••  .  ••••••••••••••••••••••",18,SOFT,True,MONO).pack(anchor="w",pady=5)
        label(code,"招待コード",15,FG,True).pack(anchor="w")
        self.guide_code, self.guide_paste = self._input(code, self.advance)
        self.guide_message=label(code,"Senderはコードを保存しません。ほかの人に共有しないでください。",14,SOFT)
        self.guide_message.pack(anchor="w",pady=5)
        label(code,"「次へ」では形式だけを確認します。最後に「接続して送信」を押すまで送信しません。",13,MUTED).pack(anchor="w",pady=10)

        self.heading=label(options,"",22,FG,True)
        self.heading.pack(anchor="w")
        self.explanation=label(options,"",14,SOFT)
        self.explanation.pack(anchor="w",pady=(3,9))
        self.options=[]
        if MAC:
            label(options,"接続後、画面収録を許可すると左右の曲名をこのMac内で読み取ります。\nApple Music・Spotifyも対象です。画像は保存・送信しません。",
                  14,SOFT,justify="left").pack(anchor="w",pady=5)
        for var, text in ((self.read_titles,"曲名を自動照合　／　MASTER・曲名・アーティスト欄をこのPCで読み取る"),
                          (self.reverse,"左右を反転　／　左がDECK 2の場合のみ。フェーダーも反転"),
                          (self.spotify,SPOTIFY_CAPTION)):
            if MAC and var is self.spotify:
                continue
            if MAC and var is self.read_titles:
                text = "画面照合  ／  rekordboxの左右2デッキから曲名とアーティストを取得"
            opt=language_tk.Checkbutton(options,text=text,variable=var,anchor="w",bg=PANEL,fg=FG,
                               selectcolor=WELL,activebackground=BUTTON,activeforeground=FG,
                               disabledforeground=MUTED,highlightthickness=0,bd=0,pady=6,
                               font=(JP,-14),cursor="hand2")
            opt.pack(fill="x")
            self.options.append(opt)
        panel(options,EDGE,height=1).pack(fill="x",pady=7)
        self.xml_button = button(options,XML_CAPTION,self.choose_xml)
        self.xml_button.pack(anchor="w")
        self.mode_text = label(options,"",13,BLUE)
        self.mode_text.pack(anchor="w", pady=5)
        label(options,("待機中も試聴を含む曲名・アーティストとMIDI値をVJに送ります。画面・音源・XMLは送りません。" if MAC else "待機中も、試聴・未確定曲を含む曲名、アーティスト、再生情報とMIDI値をVJに送ります。\n画面・音源・XMLは送りません。本番に出すDJはVJが選びます。"),14,SOFT,justify="left").pack(anchor="w",pady=(4,0))

    def detect(self):
        self.version = self.version_reader()
        self.detected.config(text=f"●  rekordbox {self.version} を検出" if self.version else
                             "○  rekordbox を起動して「再確認」を押してください",
                             fg=GREEN if self.version else ORANGE)
        self.update_options()

    def remember(self):
        try:
            self.marker.parent.mkdir(parents=True,exist_ok=True)
            self.marker.write_text("1\n",encoding="ascii")
        except OSError:
            self.tip.config(text="ガイドの完了を記録できませんでした。次回も表示します。")

    def show(self, page):
        if self.task and page != "main":
            return
        if self.page is None or page == 0 or page in (2, "settings"):
            self.detect()
        self.page=page
        self.main.pack_forget()
        self.guide.pack_forget()
        self.settings.pack_forget()
        if page=="main":
            self.main.pack(fill="both",expand=True)
            self.nav.config(text="ガイド")
            self.settings.pack(side="right",before=self.indicator,padx=(4,0))
            self.code.focus_set()
            self.update_options()
            return
        self.guide.pack(fill="both",expand=True)
        for p in self.pages:
            p.pack_forget()
        self.steps.pack_forget()
        settings = page=="settings"
        if not settings:
            self.steps.pack(fill="x")
        self.pages[2 if settings else page].pack(fill="both",expand=True,pady=(0,14))
        self.nav.config(text="閉じる" if settings else "スキップ")
        self.heading.config(text="送信設定" if settings else "設定を確認して、VJに接続します")
        self.explanation.config(text="通常はこのまま使えます。設定を変更する場合は接続前に行ってください。")
        for i,(tag,rule) in enumerate(self.progress):
            color = BLUE if i==page else GREEN if not settings and i<page else MUTED
            tag.config(fg=color)
            rule.config(bg=EDGE if color==MUTED else color)
        self.back.config(state="disabled" if page==0 else "normal")
        self.next.config(text="設定を閉じる" if settings else "接続して送信" if page==2 else "次へ   →")
        self.footnote.config(text="" if settings else ("接続後に曲をロードしてください" if page==2 else f"STEP  {page+1} / 3"))
        (self.guide_code if page==1 else self.next).focus_set()

    def navigate(self):
        if self.page=="main":
            self.show(0)
        else:
            if self.page != "settings":
                self.remember()
            self.show("main")

    def prev(self):
        if self.page=="settings":
            self.show("main")
        elif self.page in (1,2):
            self.show(self.page-1)

    def advance(self):
        if self.page=="settings":
            self.show("main")
        elif self.page==0:
            self.show(1)
        elif self.page==1 and self.valid_code():
            self.show(2)
        elif self.page==2:
            self.start()

    def _input_changed(self, *_):
        self.guide_message.config(text="Senderはコードを保存しません。ほかの人に共有しないでください。",fg=SOFT)
        if not self.task:
            self.status("自分用のコードを入力してください")

    def input_error(self,msg):
        if self.page==1:
            self.guide_message.config(text=msg,fg=RED)
        else:
            self.status(msg,RED)

    def paste(self, control):
        if self.task:
            return
        try:
            value=self.root.clipboard_get().strip()
        except tk.TclError:
            value=""
        if not value.startswith("BP1.") or len(value)>256:
            self.input_error("VJから届いたBP1.で始まるコードをコピーしてください。")
            return
        self.invitation.set(value)
        control.focus_set()
        control.icursor("end")
        control.xview_moveto(1)

    def valid_code(self):
        try:
            parse(self.invitation.get())
            return True
        except ValueError:
            self.input_error("BP1.で始まる招待コードを最後まで貼り付けてください。")
            return False

    def choose_xml(self):
        from tkinter import filedialog
        if self.collection_xml:
            self.collection_xml=None
            self.xml_button.config(text=XML_CAPTION)
        else:
            path=filedialog.askopenfilename(parent=self.root,title=self.language("rekordbox コレクションXML"),
                                             filetypes=[("rekordbox XML","*.xml")])
            if not path:
                return
            self.collection_xml=Path(path)
            self.xml_button.config(text="XMLを選択中  ／  自動選択に戻す")
        self.update_options()

    def update_options(self,*_):
        if MAC:
            for option in self.options:
                option.config(state="disabled" if self.task else "normal")
            source = "XML" if self.collection_xml else "コレクション"
            order = "左 D2・右 D1" if self.reverse.get() else "左 D1・右 D2"
            mode = "画面照合 ON（画面収録の許可が必要）" if self.read_titles.get() else "画面照合 OFF ／ 左右は手動指定"
            self.summary.config(text=f"Mac   ／   {source}    {order}    {mode}")
            self.mode_text.config(text="曲一覧が開けない場合は、rekordboxから書き出したXMLを選んでください。")
            return
        local = bool(self.collection_xml or (self.version or "").startswith("6."))
        auto = self.read_titles.get()
        for opt, enabled in zip(self.options,(True, auto, auto and not local)):
            opt.config(state="normal" if enabled and not self.task else "disabled")
        self.options[2].config(text="Spotify曲名補完  ／  ローカルLOAD専用のため無効" if local else SPOTIFY_CAPTION)
        spotify = auto and not local and self.spotify.get()
        order = "左 D2・右 D1" if auto and self.reverse.get() else "左 D1・右 D2"
        mode = "自動照合 ON" if auto else "自動照合 OFF"
        if local:
            note="ローカルLOAD専用  ／  配信曲・PLAY・MASTERは対象外"
        else:
            note="Spotify補完 ON（公開トラックIDをSpotifyに送信）" if spotify else "Spotify補完 OFF"
        self.summary.config(text=f"{mode}    {order}    {note}")
        self.mode_text.config(text=note if local else
                              "6系はローカル曲のみ。通常はXMLを選択せず、自動検出のまま使えます。")

    def bind(self, ctx, hint):
        self.ctx,self.hint=ctx,hint
        self.pick.config(state="normal" if ctx else "disabled",
                         text="デッキを指定" if hint else "曲を指定",bg=ORANGE if hint else BUTTON,
                         fg=WELL if hint else FG)
        if ctx:
            if not self.marker.is_file():
                self.remember()
            self.indicator.config(text="●  送信中",fg=GREEN)
            if hint:
                self.hint_text(hint)
            else:
                self.tip.config(text="曲をロードして左右の曲名を確認。本番DJはVJが選びます。", fg=SOFT)
        else:
            self.indicator.config(text="●  未接続",fg=MUTED)
            self.tip.config(text="接続後に曲をロードして、左右の曲名を確認してください。",fg=SOFT)
            if self.picker and self.picker.winfo_exists():
                self.picker.destroy()
                self.picker=None

    def open_picker(self):
        if self.picker and self.picker.winfo_exists():
            self.picker.lift()
            return
        ctx = self.ctx
        if not ctx:
            return
        win = self.picker = tk.Toplevel(self.root)
        win.title(self.language("曲のデッキを指定"))
        win.configure(bg=BG,padx=20,pady=18)
        win.transient(self.root)
        label(win, text="このPCの曲を検索。候補にない曲は下の欄に直接入力できます。").pack()
        search = entry(win, width=58)
        search.pack(fill="x")
        rows = tk.Listbox(win, height=7, exportselection=False, bg=WELL, fg=FG, selectbackground='#175d91', selectforeground=FG, relief='flat', highlightthickness=0)
        rows.pack(fill="x", pady=5)
        def field(name, key):
            label(win, text=name).pack(anchor="w")
            control = entry(win)
            control.pack(fill="x")
            control.insert(0, (self.hint or {}).get(key, ""))
            return control
        title = field("曲名", "title")
        artist = field("アーティスト", "artist")
        info = label(win, text="指定した曲名をVJに送ります。実際の再生はrekordboxで操作してください。")
        info.pack(pady=7)
        choices = []
        def update(*_):
            tracks = getattr(getattr(ctx, "streaming", None), "tracks", None) or {}
            words = search.get().casefold().split()
            choices.clear()
            rows.delete(0, "end")
            for a, t in dict.fromkeys([*tracks.values(), *ctx.local_titles]):
                caption = t+" ／ "+a
                if all(word in caption.casefold() for word in words):
                    choices.append((a, t))
                    rows.insert("end", caption)
                    if len(choices) >= 100:
                        break
        def select(_):
            if rows.curselection():
                for entry, value in zip((artist, title), choices[rows.curselection()[0]]):
                    entry.delete(0, "end")
                    entry.insert(0, value)
        async def apply(deck):
            if self.ctx is not ctx or not win.winfo_exists():
                return
            try:
                await place_stream(ctx, deck, artist.get(), title.get())
            except ValueError as exc:
                info.config(text=str(exc), fg=RED)
                return
            if win.winfo_exists():
                win.destroy()
        rows.bind("<<ListboxSelect>>", select)
        search.bind("<KeyRelease>", update)
        update()
        search.focus_set()
        for deck in (1, 2):
            button(win, text=f"DECK {deck} に指定", bg=BLUE if deck==1 else ORANGE, fg=WELL,
                      command=lambda d=deck: asyncio.create_task(apply(d))).pack(
                          side="left", expand=True, fill="x", padx=3)

    def display(self, midi, snapshot):
        if midi:
            msg = {"busy":"使用中", "offline":"未接続", "connected":"接続済み"}[midi["status"]]
            values = [midi[k] for k in ("left","cross","right")]
            if (MAC or self.read_titles.get()) and self.reverse.get():
                values = [values[2],None if values[1] is None else 127-values[1],values[0]]
            for meter,value in zip(self.meters,values):
                meter.update(value)
            if midi["status"]=="connected":
                if "assign" in midi:
                    a, b = midi["assign"]
                    msg += f"   ／   CH 1 → {a or '未受信'}   CH 2 → {b or '未受信'}"
                missing = [name for name,value in zip(("CH 1","横フェーダー","CH 2"),values) if value is None]
                self.checkline.config(text=("音量に注意して、"+"・".join(missing)+" を動かしてください。" if missing
                                            else "✓  左右の縦フェーダーと横フェーダーを受信しました。"),
                                      fg=SOFT if missing else GREEN)
            else:
                self.checkline.config(text="MIDIを使わなくても曲情報は送信できます。",fg=SOFT)
            if midi["status"]=="busy":
                msg += "  ／  他のMIDIアプリを確認してください"
            self.midi.config(text="MIDI  "+msg,fg=ORANGE if midi["status"]=="busy" else SOFT)
        if snapshot:
            text = "取得中" if snapshot["rekordbox_connected"] else "接続待ち"
            if MAC and self.ctx:
                if getattr(self.ctx, "title_reader", None):
                    text = self.ctx.title_reader.status
                elif self.ctx.engine.is_provider_connected("file_access"):
                    text = f"LOAD候補を検出中  ／  {len(self.ctx.local_titles)}曲"
                else:
                    text = "手入力モード  ／  次回接続前に設定からXMLを選択"
            elif self.ctx and self.ctx.local_only:
                source = "XML" if self.collection_xml else "6"
                text = f"{source} ／ ローカルLOAD専用  {len(self.ctx.local_titles)}曲"
            elif self.read_titles.get():
                text += "  ／  " + ("左右確定" if snapshot.get("side_lock")=="screen"
                                  else "左右を確認中。2デッキ表示・権限を確認")
            else:
                text += "  ／  自動照合 OFF"
            self.rb.config(text="rekordbox  "+text)
            reader = getattr(self.ctx,"title_reader",None)
            for i,deck in enumerate(self.decks,1):
                row = snapshot["decks"].get(str(i),{})
                deck.update(dict(row,track=dj.label(row.get("track"))),snapshot["tempo_master_deck"]==i,
                            bool(reader and i in reader.needs_input))

    def status(self, msg, color=SOFT):
        self.last_status = msg, color
        self.state.raw(shorten(self.state, self.language.status(msg), 530), fg=color)

    def start(self):
        if self.task:
            return
        if not self.valid_code():
            return
        self.show("main")
        left = (2 if self.reverse.get() else 1) if MAC or self.read_titles.get() else 0
        self.task = asyncio.create_task(transmit(self.invitation.get().strip(), self.status, self.display,
                                                 self.bind, left, self.spotify.get(), self.collection_xml,
                                                 **({"mac_ocr":self.read_titles.get()} if MAC else {})))
        self.update_options()
        for widget in (self.code,self.paste_button,self.xml_button,self.settings,self.nav):
            widget.config(state="disabled")
        self.indicator.config(text="●  接続中",fg=ORANGE)
        self.action.config(text="送信を終了", bg=RED)
        self.status("VJに接続しています…")

    def toggle(self):
        if not self.task:
            self.start()
        else:
            self.action.config(state="disabled")
            self.task.cancel()

    def close(self):
        self.closed = True
        if self.task:
            self.task.cancel()

    def finish(self):
        try:
            self.task.result()
            self.status("送信終了")
        except asyncio.CancelledError:
            self.status("送信を停止しました")
        except ValueError as exc:
            self.status(str(exc), RED)
        except Exception as exc:
            self.status(f"接続できません。rekordboxと通信を確認してください（{type(exc).__name__}）",RED)
        self.task = None
        self.bind(None,None)
        self.action.config(text="接続して送信",state="normal",bg=BLUE)
        for widget in (self.code,self.paste_button,self.xml_button,self.settings,self.nav):
            widget.config(state="normal")
        self.update_options()
        self.code.selection_range(0,"end")
        self.rb.config(text="rekordbox  ／  接続待ち")
        self.midi.config(text="MIDI  ／  接続待ち",fg=SOFT)
        self.checkline.config(text="FLX2 / FLX4 / FLX10 は接続後に CH 1・2 の縦フェーダーと横フェーダーを確認します。",fg=MUTED)
        for meter in self.meters:
            meter.update(None)
        for deck in self.decks:
            deck.update({},False,False)

    async def run(self):
        while not self.closed or self.task:
            self.root.update()
            if self.task and self.task.done():
                self.finish()
            await asyncio.sleep(.02)
        self.root.destroy()


def check_languages(ui):
    # Exercise all translations in the packaged app without touching user preferences.
    for code, caption in (("ko", "연결 및 전송"), ("en", "Connect & send"), ("ja", "接続して送信")):
        ui.language.code = code
        ui.relabel()
        for page in (0, 1, 2, "settings", "main"):
            ui.show(page)
            ui.root.update_idletasks()
        if ui.action["text"] != caption:
            raise RuntimeError("Sender translation missing")
    print("PASS Sender UI ja / en / ko")


async def self_test():
    from tempfile import TemporaryDirectory
    import websockets
    import sqlcipher3.dbapi2
    if MAC:
        import certifi
        import rtmidi
        import ssl
        ssl.create_default_context(cafile=certifi.where())
        if rtmidi.API_MACOSX_CORE not in rtmidi.get_compiled_api():
            raise RuntimeError("CoreMIDI backend missing")
    else:
        from bridge.apple_titles import stream_match
        from bridge.master_indicator import locate
        from winrt.windows.media.ocr import OcrEngine
    from server.detection.rekordbox_history import _import_pyrekordbox
    _import_pyrekordbox()
    with TemporaryDirectory() as folder:
        collection = Path(folder) / "collection.xml"
        location = "/Users/test/song.mp3" if MAC else "/C:/test/song.mp3"
        collection.write_text('<DJ_PLAYLISTS><COLLECTION><TRACK Artist="DJ" Name="Load" '
                              f'Location="file://localhost{location}"/></COLLECTION></DJ_PLAYLISTS>')
        local = bridge(collection_xml=collection)
        providers = local.state.ctx.providers
        if not local.state.ctx.local_only or [p.name for p in providers] != ["file_access"]:
            raise RuntimeError("Unexpected local LOAD providers")
        providers[0]._load_index()
        if providers[0].local_titles() != (("DJ", "Load"),):
            raise RuntimeError("Embedded XML test failed")
    for v in (() if MAC else ("7.2.18", "7.3.0")):
        if not (RESOURCE_ROOT / "bridge" / "layouts" / (v+".json")).is_file():
            raise RuntimeError("Missing Bridge layout")
    app = bridge(mock=True)
    packets = []
    room = Room(packets.append, lambda: None)
    parse(invite("self-test", room.secret))
    async with app.router.lifespan_context(app), room.listen() as port:
        async with websockets.connect(f"ws://127.0.0.1:{port}{PATH}", **OPTIONS) as ws:
            send = await authenticate(ws, room.secret)
            ctx = app.state.ctx
            task = asyncio.create_task(stream_bridge(ctx, send))
            try:
                await asyncio.sleep(.03)
                await ctx.mock_provider.load(1, artist="TEST", title="曲名")
                await ctx.engine.flush_settles()
                await ctx.mock_provider.set_master(1)
                await ctx.engine.observe_apple_track("Test", "Stream", source="spotify_import")
                await place_stream(ctx, 2, "Test", "Stream")
                await ctx.engine.flush_settles()
                await send(dict(type="faders",status="connected",left=112,right=0,cross=9))
                for _ in range(100):
                    if ({"bridge_snapshot","faders"} <= {p["type"] for p in packets}
                            and any((p.get("prepared_track") or {}).get("title")=="Stream" for p in packets)
                            and any(p["type"]=="deck_track_loaded" and p["deck"]==2
                                    and p["track"]["title"]=="Stream" for p in packets)):
                        return
                    await asyncio.sleep(.02)
                raise RuntimeError("Embedded bridge loopback failed")
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    root = tk.Tk()
    root.withdraw()
    if MAC and "--self-test" in sys.argv:
        ui = Window(root, version_reader=lambda: None)
        check_languages(ui)
        ui.invitation.set(invite("local-test", b"A"*16))
        for page in (0, 1, 2, "main", "settings", "main"):
            ui.show(page)
            root.update_idletasks()
        from bridge.mac_vision import Vision
        Vision().check()
        if ui.spotify.get() or not ui.read_titles.get() or not ui.valid_code():
            raise RuntimeError("Unexpected Mac settings")
        asyncio.run(self_test())
        root.destroy()
        print("PASS Mac UI, TLS, CoreMIDI, XML and encrypted loopback")
    elif "--self-test" in sys.argv:
        ui = Window(root, version_reader=lambda: "7.3.0")
        check_languages(ui)
        if (not ui.read_titles.get() or ui.reverse.get() or not ui.spotify.get()
                or any(option.cget("state") != "normal" for option in ui.options)):
            raise RuntimeError("Unexpected streaming defaults")
        ui.read_titles.set(False)
        if ui.options[2].cget("state") != "disabled":
            raise RuntimeError("Spotify lookup must depend on screen matching")
        ui.read_titles.set(True)
        ui.options[2].invoke()
        if ui.spotify.get():
            raise RuntimeError("Spotify lookup could not be switched off")
        asyncio.run(self_test())
        root.destroy()
    else:
        ui = Window(root)
        root.deiconify()
        asyncio.run(ui.run())
