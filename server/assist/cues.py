"""Load prepares media. Only a fresh master-deck start near zero can take it."""
import asyncio
import sqlite3
import threading
import time

import websockets

from server.assist.dj import label, stream
from server.assist.collection import collection_rows, local_tracks
from server.assist.library import FORMATS
from server.assist.midi import cross_gain

# Allow a short gap between the transport event and incoming audio.
INTRO_AUDIO_GRACE = 1.0


def identity(track):
    info = label(track)
    if info and info["title"]:
        return info["artist"], info["title"]


class Cues:
    def __init__(self, desk):
        self.desk = desk
        self.local_sender = None
        self.task = None
        self.room = None
        self.guests = {}
        self.on_air = None
        self.mode = "local"
        self.status = "未接続"
        self.jobs = {}
        self.faders = {}
        self.collection = None
        self.use_collection = False
        self.cancel = threading.Event()
        self.import_lock = threading.Lock()
        self.reset()

    def reset(self):
        for task in self.jobs.values():
            task.cancel()
        self.jobs.clear()
        self.loaded = {}
        self.assigned = {}
        self.playing = {}
        self.db_choices = {}
        self.active_play = None
        self.manual_play = None
        self.play_mix = None
        self.picks = {}
        self.waiting = self.master = self.live = None
        self.pending_intro = None
        self.ready = {}
        self.preload = []
        self.note = ""

    def stop(self):
        self.desk.syncroom.stop()
        self.desk.fader_mode = "off"
        if self.room:
            self.room.revoke()
            self.room = None
        self.cancel.set()
        self.guests.clear()
        self.on_air = None
        self.faders = {}
        self.use_collection = False
        self.collection = None
        if self.task:
            self.task.cancel()
        self.task = None
        self.status = "未接続"
        self.reset()

    def connect(self, host, key, use_collection=False, *, invite=False, loopback=False):
        self.stop()
        self.cancel = threading.Event()
        self.collection = None
        self.use_collection = use_collection
        self.mode = "test" if loopback else "room" if invite else "vpn" if host else "local"
        self.status = "接続中"
        if invite or loopback:
            from server.assist.room import Room
            self.status = "PC内で送受信テスト中" if loopback else "招待を準備中…"
            self.room = Room(self.event, self.wait_for_dj) if loopback else self.lineup()
            self.task = asyncio.create_task(self.run_room(self.room, loopback))
            return

        async def run():
            while True:
                try:
                    await stream(host, key, self.event)
                except (OSError, ValueError, TypeError, KeyError, asyncio.TimeoutError,
                        websockets.WebSocketException):
                    pass
                self.reset()
                self.faders = {}
                self.status = "再接続中。Bridge・VPN・接続コードを確認"
                self.desk.follow()
                await asyncio.sleep(3)
        self.task = asyncio.create_task(run())

    def lineup(self):
        from server.assist.room import Room
        room = Room(self.event, self.wait_for_dj)
        self.guests = {i: Cues(self.desk) for i in range(1, 7)}
        room.seats = [Room(lambda packet, n=i: self.receive_guest(n, packet),
                           lambda n=i: self.guest_left(n)) for i in self.guests]
        return room

    def guest(self, n):
        return self if n == self.on_air else self.guests.get(n)

    def receive_guest(self, n, packet):
        self.guest(n).event(packet, standby=n != self.on_air)

    def guest_left(self, n):
        if n == self.on_air:
            self.on_air = None
            self.wait_for_dj()
        self.guests[n].reset()
        self.guests[n].faders = {}

    def roster(self):
        if not self.guests:
            return []
        rows = []
        for n in self.guests:
            source = self.guest(n)
            tracks = [dict(deck=d, artist=a, title=t, playing=d in source.playing,
                           master=d==source.master, assigned=d in source.assigned, dj=n)
                      for d,(a,t) in sorted(source.loaded.items())]
            waiting = dict(artist=source.waiting[0],title=source.waiting[1]) if source.waiting else None
            rows.append(dict(dj=n, live=n==self.on_air, waiting=waiting, connected=bool(self.room.seats[n-1].active),
                             tracks=tracks, midi=source.faders.get("status")))
        return rows

    def select_guest(self, n):
        if self.desk.held or n not in self.guests or not self.room.seats[n-1].active:
            raise ValueError("HOLD またはDJの接続状態を確認してください。")
        if self.on_air == n:
            return
        # Reject unmapped seats and port failures before moving PROGRAM.
        transition = self.desk.transition
        self.desk.syncroom.switch(n, transition.style, transition.ms)
        # Only the selected state runs recognition, warms media or drives PROGRAM.
        fields = ("loaded", "playing", "assigned", "faders", "master", "waiting")
        if self.on_air:
            old = self.guests[self.on_air]
            for field in fields:
                setattr(old, field, getattr(self, field))
        self.reset()
        self.on_air = n
        for field in fields:
            setattr(self, field, getattr(self.guests[n], field))
        self.status = f"DJ {n}・接続中"
        self.warm()
        self.trigger()

    def wait_for_dj(self):
        self.reset()
        self.faders = {}
        self.status = "本番DJを選択してください" if self.guests else "DJの接続待ち"
        self.desk.follow()

    async def run_room(self, room, loopback):
        message = "招待期限が切れました"
        try:
            if loopback:
                from server.assist.dj import forward
                from server.assist.room import PATH, OPTIONS, authenticate
                async with room.listen() as port:
                    async with websockets.connect(f"ws://127.0.0.1:{port}{PATH}", **OPTIONS) as ws:
                        await (self.local_sender or forward)(ws, await authenticate(ws, room.secret))
                message = "PC内の送受信テスト終了"
            else:
                await room.run(self.wait_for_dj)
        except asyncio.TimeoutError:
            message = "接続タイムアウト。Cloudflareへの接続を確認してください。"
        except RuntimeError as exc:
            message = str(exc)
        except (OSError, websockets.WebSocketException, ValueError):
            message = "PC内接続に失敗しました" if loopback else "中継を起動できません。cloudflared を確認してください。"
        finally:
            if self.room is room:
                self.task = None
                self.stop()
                self.status = message
                self.desk.follow()

    def index_loaded(self, pair, cancel):
        with self.import_lock:
            if cancel.is_set() or self.desk.progress["running"]:
                return
            if self.collection is None:
                rows = collection_rows(self.desk.config.rekordbox.db_path)
                if cancel.is_set():
                    return
                collection = {}
                for path, artist, title in rows:
                    key = ((artist or "").strip().casefold(), (title or "").strip().casefold())
                    collection.setdefault(key, []).append((path, artist, title))
                if cancel.is_set():
                    return
                self.collection = collection
            rows = (self.collection or {}).get(tuple(part.casefold() for part in pair), [])
            files, _ = local_tracks(rows, FORMATS | {".mp4"}, cancel)
            if len(files) == 1:
                self.desk.library.index_tracks(files, cancel, lambda *_: None)

    def resolve(self, pair, ids, cancel):
        tid, tokens = self.desk.library.intro(*pair)
        if not tid and self.use_collection:
            self.index_loaded(pair, cancel)
            tid, tokens = self.desk.library.intro(*pair)
        if not tid:
            return None
        match = self.desk.audio.video_library.match_tokens(tokens, ids) if ids else None
        return tid, match

    def selection(self, pair):
        result = self.ready.get(pair)
        if not result:
            return None
        tid, match = result
        explicit = self.desk.approved_video(tid)
        if match:
            clip = self.desk.clips.get(match["id"])
            if (clip and self.desk.valid_file(*clip) and match["position"] >= -.15
                    and (explicit == clip[0] or (not explicit and self.desk.allow_clips))):
                return clip[0], max(0, match["position"])
        if explicit:
            return explicit, 0

    def warm(self):
        wanted = set(self.loaded.values()) | {self.waiting}
        wanted.discard(None)
        for pair in set(self.jobs) - wanted:
            self.jobs.pop(pair).cancel()
        for pair in set(self.ready) - wanted:
            self.ready.pop(pair)

        async def prepare(pair):
            try:
                self.ready[pair] = await asyncio.to_thread(self.resolve, pair, self.desk.audio.video_ids, self.cancel)
                self.desk.count = self.desk.library.count()
            except Exception:
                self.note = "事前照合に失敗しました"
            finally:
                if self.jobs.get(pair) is asyncio.current_task():
                    self.jobs.pop(pair)
                    self.update()
        for pair in wanted - self.ready.keys() - self.jobs.keys():
            self.jobs[pair] = asyncio.create_task(prepare(pair))
        self.update()

    def update(self):
        self.picks = {k: p for k in self.ready if (p := self.selection(k))}
        self.preload = list(dict.fromkeys(p[0] for p in self.picks.values()))

    def mix_sources(self):
        sources = {}
        for deck in (1, 2):
            if deck in self.assigned:
                sources[str(deck)] = self.assigned[deck]
            elif self.desk.auto and deck in self.playing:
                pick = self.picks.get(self.loaded.get(deck))
                if pick:
                    video, offset = pick
                    sources[str(deck)] = dict(video=video, start=self.playing[deck]-offset)
        return sources

    def play_weights(self):
        midi = self.faders if self.faders.get("status") == "connected" else {}
        cross = midi.get("cross")
        weights = {}
        for deck, side in ((1,"left"),(2,"right")):
            if deck not in self.playing or deck not in self.loaded:
                continue
            gain = midi.get(side)
            if gain is None and midi.get("left" if deck==2 else "right") is not None:
                continue
            if gain is None and cross is None and deck != self.master:
                continue
            gain = 127 if gain is None else gain
            if cross is not None:
                gain *= cross_gain(midi, deck)
            if gain > 2:
                weights[deck] = gain
        return weights

    def audible_deck(self):
        weights = self.play_weights()
        if not weights:
            return
        deck = max(weights, key=weights.get)
        if len(weights)==2 and abs(weights[1]-weights[2]) < 12:
            # Let MASTER break close ties. Don't flap around the center detent.
            if self.master not in weights:
                return
            deck = self.master
        return deck

    def play_key(self, deck):
        # Assignments change the automatic pick, not the identity of a PLAY.
        return (deck, self.loaded[deck], self.playing[deck])

    def manual_take(self):
        """Override only this play, never disable tracking of the next audible deck."""
        deck = self.audible_deck()
        self.manual_play = self.play_key(deck) if deck else None
        self.active_play = None
        self.play_mix = None
        self.note = "手動出力中 ／ 次の再生・デッキ切替で自動復帰"

    def play_item(self, deck):
        desk = self.desk
        pair = self.loaded[deck]
        item = self.assigned.get(deck)
        if not item and not all(part.strip() for part in pair):
            return None, "曲名またはアーティスト未確定"
        if not item:
            if pair not in self.db_choices:
                try:
                    # Cache the DB choice only. Temporary output refusals are
                    # checked below on each use, including after they expire.
                    rows = desk.saved_items(pair, check_cooldown=False)
                except (sqlite3.Error, OSError):
                    return None, "VJ DBを確認できません"
                self.db_choices[pair] = rows
            rows = self.db_choices[pair]
            if not rows:
                return None, "映像未登録 ／ VJ DBに保存してください"
            if len(rows) > 1:
                return None, f"映像候補が{len(rows)}本あります。手動割り当て待ち"
            item = rows[0]
            if item["disabled"]:
                return None, "登録した映像は利用できません"
        video, remote = item.get("video",""),item.get("remote")
        if remote:
            vid = remote["id"]
            if desk.youtube.output_rejected(vid) or desk.blacklist.is_blocked(vid):
                return None, "再生不可のため保留"
        elif video not in desk.videos or not (desk.folder / video).is_file():
            return None, "ローカル動画が見つかりません"
        return item, ""

    def prepare_decks(self):
        """Cue only uniquely resolved sources on the selected DJ's two decks."""
        decks = {}
        for deck in (1, 2):
            if deck not in self.loaded:
                continue
            item, _ = self.play_item(deck)
            if item and item.get("remote"):
                decks[str(deck)] = {"video":"", "remote":item["remote"]}
        return decks

    def trigger(self):
        """Keep both playing sources alive. PROGRAM metadata follows the dominant deck."""
        desk = self.desk
        if desk.fader_mode != "play" or desk.held or desk.idle:
            return
        deck = self.audible_deck()
        if self.manual_play is not None and (not deck or self.manual_play == self.play_key(deck)):
            return
        self.manual_play = None
        weights = self.play_weights()
        items, errors, sources = {}, {}, {}
        for i in (1,2):
            if i not in self.playing or i not in self.loaded:
                continue
            item, errors[i] = self.play_item(i)
            if item:
                items[i] = item
                source = dict(video=item.get("video",""), play_id=self.playing[i])
                if item.get("remote"):
                    source["remote"] = item["remote"]
                sources[str(i)] = source
        # A closed deck still needs a running player, even on the first PLAY.
        # Only positive weights below can change PROGRAM.
        if self.play_mix is not None or sources:
            self.play_mix = dict(sources=sources, levels=[weights.get(i,0)/127 for i in (1,2)],
                                 follow_play=True)
        if not deck:
            return
        if deck not in items:
            self.note = f"Deck {deck} "+errors[deck]
            return
        item = items[deck]
        key = (*self.play_key(deck), item.get("token"), item.get("key"))
        if self.active_play == key and desk.program.get("deck")==deck:
            return
        video, remote = item.get("video",""),item.get("remote")
        # Re-arming PLAY on an already visible manual take must not restart it.
        same = (desk.program["video"] == video and
                desk.program.get("remote",{}).get("id") == (remote or {}).get("id"))
        if not same or desk.program.get("deck") is not None:
            desk.publish(video,desk.program["visual"])
            if remote:
                desk.program["remote"] = remote
        desk.program["deck"] = deck
        self.active_play = key
        reason = "手動割り当て"
        if deck not in self.assigned:
            reason = ("BLITZ PULSE" if item.get("pulse") else "VJ DB") + (
                " 先頭5文字一致" if item.get("prefix") else " 完全一致")
        self.note = f"Deck {deck} 再生連動 ／ "+reason

    def loads(self):
        rows = []
        pairs = list(sorted(self.loaded.items()))
        if self.waiting and self.waiting not in self.loaded.values():
            pairs.append((None, self.waiting))
        for deck, pair in pairs:
            if deck in (1,2) and self.desk.fader_mode == "play":
                item, error = self.play_item(deck)
                if not item:
                    status = error
                elif deck in self.assigned:
                    status = "今回の割り当て"
                else:
                    status = ("BLITZ PULSE" if item.get("pulse") else "VJ DB") + (
                        " 先頭5文字一致" if item.get("prefix") else " 完全一致")
            elif pair in self.jobs:
                status = "照合中"
            elif not self.ready.get(pair):
                status = "音源未登録・重複など"
            elif self.selection(pair):
                status = "映像準備済み"
            elif self.ready[pair][1]:
                status = "映像一致・許可または位置を確認"
            else:
                status = "対応映像なし"
            rows.append(dict(deck=deck, master=bool(deck and deck == self.master), playing=deck in self.playing,
                             artist=pair[0], title=pair[1], status=status))
        return rows

    def invalidate(self):
        self.pending_intro = None
        self.picks.clear()
        self.db_choices.clear()
        if not self.loaded and not self.waiting:
            return
        self.ready.clear()
        for job in self.jobs.values():
            job.cancel()
        self.jobs.clear()
        self.live = None
        self.warm()

    def event(self, event, *, standby=False):
        kind, deck = event["type"], event.get("deck")
        if kind == "faders":
            self.faders = event
            if not standby:
                self.trigger()
            return
        prior = self.live
        source = {"test":"PC内テスト", "room":"外部DJ", "local":"このPCのBridge", "vpn":"VPN"}[self.mode]
        if self.on_air:
            source = f"DJ {self.on_air}・"
        if kind == "rekordbox_disconnected":
            self.reset()
            self.status = source + "・Bridge / rekordbox待ち"
            if not standby:
                self.desk.follow()
            return
        if kind == "bridge_snapshot":
            self.reset()
            self.status = source + "接続中"
            self.master = event.get("tempo_master_deck")
            self.loaded = {int(d): pair for d, info in event["decks"].items()
                           if str(d) in ("1","2","3","4") and (pair := identity(info))}
            if event.get("connected") is False:
                self.status += "・rekordbox待ち"
            else:
                now = time.monotonic()
                for number, position in event.get("playing",{}).items():
                    if int(number) in self.loaded:
                        self.playing[int(number)] = now-position
        if kind == "deck_track_loaded":
            self.status = source + "接続中"
        if "prepared_track" in event:
            self.waiting = identity(event["prepared_track"])
        if kind == "tempo_master_changed":
            self.master = deck
            if self.pending_intro and self.pending_intro[0] != deck:
                self.pending_intro = None
            if self.live and self.live[0] != deck:
                self.live = None
        elif kind == "decks_swapped":
            self.pending_intro = None
            a, b = event["decks"]
            swap = {a:b, b:a}
            for mapping in (self.loaded, self.assigned, self.playing):
                mapping_copy = {swap.get(d, d): v for d, v in mapping.items()}
                mapping.clear()
                mapping.update(mapping_copy)
            self.master = event.get("tempo_master_deck", swap.get(self.master, self.master))
            self.live = None
        elif deck in (1,2,3,4):
            if kind in ("deck_track_loaded", "deck_track_cleared"):
                self.db_choices.pop(self.loaded.get(deck),None)
                self.assigned.pop(deck, None)
                self.loaded.pop(deck, None)
                if kind == "deck_track_loaded" and (pair := identity(event.get("track"))):
                    self.loaded[deck] = pair
            if self.live and self.live[0] == deck and kind in (
                    "deck_track_loaded", "deck_track_cleared", "deck_play_stopped"):
                self.live = None
            if kind in ("deck_track_loaded", "deck_track_cleared", "deck_play_stopped"):
                self.playing.pop(deck, None)
                if self.pending_intro and self.pending_intro[0] == deck:
                    self.pending_intro = None
            if kind == "deck_play_started":
                pair, position = identity(event.get("track")), event.get("position")
                if pair and pair == self.loaded.get(deck) and type(position) in (int, float) and 0 <= position < 86400:
                    self.playing[deck] = time.monotonic()-position
                    # Two starts can have the same estimated origin, especially
                    # after a rapid stop/start on a coarse system clock.
                    if self.manual_play and self.manual_play[0] == deck:
                        self.manual_play = None
                else:
                    self.playing.pop(deck, None)
                if deck == self.master and not standby:
                    self.start(deck, pair, position)
        if standby:
            return
        self.warm()
        if kind in ("bridge_snapshot","tempo_master_changed","deck_play_started","deck_play_stopped",
                    "deck_track_loaded","deck_track_cleared","decks_swapped"):
            self.trigger()
        if prior and not self.live:
            self.note = ""
            self.desk.follow()

    def start(self, deck, pair, position):
        desk = self.desk
        self.live = None
        self.pending_intro = None
        if not desk.auto or desk.held or not pair or self.loaded.get(deck) != pair:
            return
        if type(position) not in (int, float) or not 0 <= position <= 1:
            return
        pick = self.selection(pair)
        if not pick:
            self.note = "曲頭の準備なし。音声照合待ち"
            return
        started = self.playing[deck]
        if desk.idle:
            self.pending_intro = (deck, pair, started, pick, time.monotonic() + INTRO_AUDIO_GRACE)
            return
        self._publish_intro(deck, pair, started, pick)

    def resume_intro(self):
        pending, self.pending_intro = self.pending_intro, None
        if not pending or not self.desk.auto or self.desk.held or self.desk.idle:
            return
        deck, pair, started, pick, deadline = pending
        if (time.monotonic() <= deadline and self.master == deck and self.loaded.get(deck) == pair
                and self.playing.get(deck) == started and self.selection(pair) == pick):
            self._publish_intro(deck, pair, started, pick)

    def _publish_intro(self, deck, pair, started, pick):
        desk = self.desk
        video, offset = pick
        desk.publish(video, desk.program["visual"])
        desk.program["start"] = started - offset
        self.live = (deck, pair, time.monotonic(), desk.program["number"])
        self.note = f"Deck {deck} 曲頭から再生　{video}"

    def leading(self):
        if not self.live:
            return False
        deck, pair, start, number = self.live
        desk = self.desk
        pick = self.selection(pair)
        if (deck != self.master or not pick or pick[0] != desk.program["video"] or
                number != desk.program["number"] or time.monotonic() - start >= 10):
            self.live = None
            return False
        return True
