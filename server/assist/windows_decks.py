"""Use the files held by rekordbox for identity and label changes for side."""
import asyncio
import time
import logging
import sqlite3
from collections import deque
import re
import unicodedata

from rapidfuzz.distance import Levenshtein

from bridge.apple_titles import LocalTitles, clean, scan_headers
from server.assist import dj

log = logging.getLogger(__name__)


def printed_title(value):
    """Preserve punctuation. A zero in a final OP tag is a common OCR error."""
    key = "".join(unicodedata.normalize("NFKC", value).casefold().split())
    if "【" in key:
        key = re.sub(r"0p(?=[0-9]*】$)", "op", key)
    return key


class AutoDeckTitles(LocalTitles):
    """Identify a displayed collection row before considering its video."""

    def __init__(self, rows, recent_reads=None):
        super().__init__(rows)
        self.recent_reads = recent_reads
        self.owned = frozenset()
        # Include unmapped songs, other performers and every edition. Having
        # a saved video must never give a candidate an identification bonus.
        self.titles = [(clean(p[1]), p) for bucket in self.buckets.values() for p in bucket]
        self.printed = {}
        for _, pair in self.titles:
            key = clean(printed_title(pair[1]))
            self.printed.setdefault(key, set()).add(pair)

    def open_title(self, readings):
        """Bootstrap the sides of already open tracks using two visible reads."""
        if not self.owned or len(readings) != 2:
            return None
        result = None
        for title, artist in readings:
            text = clean(printed_title(title))
            if len(text) < 4:
                return None
            exact = self.printed.get(text, set())
            candidates = []
            for pair in self.owned:
                actual = clean(printed_title(pair[1]))
                if exact and pair not in exact:
                    continue
                if re.findall(r"\d+", text) != re.findall(r"\d+", actual):
                    continue
                if len(exact) > 1 and printed_title(title) != printed_title(pair[1]):
                    continue
                gap = Levenshtein.distance(text, actual, score_cutoff=6)
                if gap and (len(text) < 9 or gap > min(6,len(text)//4)):
                    continue
                if gap and text[:3] != actual[:3] and text[-3:] != actual[-3:]:
                    continue
                if len(text) < 9 and clean(artist) != clean(pair[0]):
                    continue
                candidates.append((gap, pair))
            if not candidates:
                return None
            gap, pair = min(candidates)
            if any(p != pair and g <= gap + 1 for g,p in candidates):
                return None
            if result and result != pair:
                return None
            result = pair
        return result

    def confirmed_title(self, readings, waiting):
        if result := self.open_title(readings):
            return result
        # The standard reader removes punctuation. Before doing that, compare
        # two complete captions including !, version tags and edition numbers.
        if len(readings) != 2:
            return None
        (title, artist), (second, credit) = readings
        label, name = printed_title(title), clean(artist)
        if label and label == printed_title(second) and name and name == clean(credit):
            candidates = {p for p in self.printed.get(clean(label), ()) if clean(p[0]) == name}
            exact = {p for p in candidates if printed_title(p[1]) == label}
            if len(candidates) > 1:
                # OCR may drop punctuation. Do not pick the other copy just
                # because it has a saved video, or because one file is newer.
                recent = self.recent_reads(candidates) if self.recent_reads else set()
                if waiting in candidates:
                    recent.add(waiting)
                if len(recent) == 1 and recent <= exact:
                    return next(iter(recent))
                # On startup a paused file may have no recent reads. A
                # positively visible extra mark is evidence; a missing one
                # could instead be a dropped glyph.
                if not recent and len(exact) == 1 and all(
                        len(printed_title(p[1])) < len(label) for p in candidates - exact):
                    return next(iter(exact))
                return None
            if len(exact) == 1:
                return next(iter(exact))
        return super().confirmed_title(readings, waiting)

    def corroborate(self, readings, load=None):
        if len(readings) != 2:
            return None
        texts = [clean(printed_title(t)) for t, _ in readings]
        credits = [clean(a) for _, a in readings]
        # With no timed LOAD, two readings must agree on the entire long
        # label. Allow small OCR errors only if there is a clear margin.
        if not load and (texts[0] != texts[1] or len(texts[0]) < 14):
            return None
        if min(map(len, texts)) < 6:
            return None
        match = None
        for text in set(texts):
            limit = min(5, len(text)//5) if load else min(2, len(text)//14)
            nearby = [(Levenshtein.distance(text, title, score_cutoff=limit+2), pair)
                      for title, pair in self.titles if abs(len(title)-len(text)) <= limit+2]
            if not nearby:
                return None
            gap, pair = min(nearby)
            if (gap > limit or (load and pair != load) or (match and pair != match)
                    or any(other != pair and dist <= gap+2 for dist, other in nearby)):
                return None
            actual = clean(pair[1])
            if re.findall(r"\d+", text) != re.findall(r"\d+", actual):
                return None
            if not load and (text[:3] != actual[:3] or text[-3:] != actual[-3:]):
                return None
            match = pair
        artist = clean(match[0])
        if not load and len(artist) < 4:
            return None
        for credit in credits:
            if load and (not credit or (len(credit) >= 4 and artist.startswith(credit))):
                continue
            if (not credit or Levenshtein.distance(credit, artist, score_cutoff=1)
                    > int(len(artist) >= 5 and len(credit) >= 4)):
                return None
        return match

    def from_display(self, readings):
        match = super().from_display(readings) or self.corroborate(readings)
        if match or not self.recent_reads or len(readings) != 2:
            return match
        # Repeated playback reads are useful when the short LOAD window
        # expired. Only consider tracks supported by both visible captions.
        texts = [clean(printed_title(t)) for t, _ in readings]
        if min(map(len, texts)) < 6:
            return None
        possible = {p for title, p in self.titles
                    if all(Levenshtein.distance(t, title, score_cutoff=5) <= min(5,len(t)//5)
                           for t in texts)}
        if len(possible) == 1:
            recent = self.recent_reads(possible)
            if len(recent) == 1:
                return self.corroborate(readings, next(iter(recent)))

    def confirm_load(self, readings, waiting):
        return super().confirm_load(readings, waiting) or self.corroborate(readings, waiting)


def capture():
    """Probe only the two label rectangles. Never retain the image."""
    from bridge.windows_process import find_process_id
    from bridge.master_indicator import locate, _crop
    pid = find_process_id("rekordbox.exe")
    layout = locate(pid) if pid else None
    if not layout:
        return None, {}
    _, hwnd, width, top, scale = layout
    span = min(760, int(width/(2*scale))-430)
    if span < 110:
        return None, {}
    headers = {}
    for deck, x in ((1, round(63*scale)), (2, width//2+round(119*scale))):
        title = _crop(hwnd, x, top-round(26*scale), round(span*scale), round(20*scale))
        artist = _crop(hwnd, x, top-round(5*scale), round(100*scale), round(15*scale))
        if title is not None and artist is not None:
            visible = (title[:, :, :3].min(2) > 95).any()
            headers[deck] = (pid, hash(title.tobytes()) if visible else None, hash(artist.tobytes()))
    return pid, headers


def mapping(desk, pair):
    """saved_items gives exact VJ DB entries precedence over PULSE."""
    if not all(v.strip() for v in pair):
        return None, "曲名を確認中"
    try:
        rows = desk.saved_items(pair, prefer_exact=True)
    except (OSError, ValueError, sqlite3.Error):
        return None, "映像DBを確認できません"
    if len(rows) != 1:
        return None, "映像未登録" if not rows else "複数候補 ／ 手動選択"
    row = rows[0]
    if row.get("alias") or row.get("prefix"):
        return None, "部分一致 ／ 手動選択"
    if row.get("disabled", True):
        return None, "映像を利用できません"
    source = {}
    if row.get("remote"):
        source["remote"] = row["remote"]
    elif row.get("video") in desk.videos:
        source["video"] = row["video"]
    else:
        return None, "映像を利用できません"
    source.setdefault("video", "")
    source["token"] = time.monotonic_ns() // 1000
    return source, ("BLITZ PULSE" if row.get("pulse") else "VJ DB") + " ／ 完全一致"


class WindowsDecks:
    def __init__(self, desk):
        self.desk = desk
        self.reset()

    def reset(self):
        self.headers = {}
        self.stable = {}
        self.previous = {}
        self.cache = {}
        self.labels = {}
        self.auto = {}
        self.manual = set()
        self.opens = deque(maxlen=16)
        self.files = None
        self.baseline = None
        self.methods = {}
        self.wait_for_play = False
        self.pending_play = {}
        self.started = set()
        self.direct_pending = None
        self.revision = None
        self.changed = None
        self.changed_at = 0
        self.last_seen = 0

    async def set_provider_connected(self, *args, **kwargs):
        pass

    async def observe_provider_packet(self, *args):
        pass

    async def observe_history_track(self, artist, title, **kwargs):
        self.opens.append(((artist, title), time.monotonic()))

    def recent_load(self):
        """Only correlate a file open with a single recent title change."""
        now = time.monotonic()
        if not self.changed or now - self.changed_at > 4:
            return None
        opened = {pair for pair, when in self.opens if abs(when - self.changed_at) <= 1.6}
        if len(opened) == 1:
            return opened.pop()

    def press(self, side, at):
        # A PLAY edge may arrive during the file query, even before the
        # first changed frame. Bind it only after a fresh header check.
        if (self.wait_for_play and side in (1, 2) and self.desk.fader_mode == "vertical"
                and 0 <= time.monotonic() - at <= 1):
            self.pending_play[side] = at

    def release_ready(self):
        for side, at in list(self.pending_play.items()):
            if time.monotonic() - at > 8:
                self.pending_play.pop(side)
            elif self.last_seen >= at and self.valid(side):
                self.pending_play.pop(side)
                self.started.add(side)

    def observe(self, headers):
        # Withdraw the old deck before running OCR. A held mix is a separate
        # frozen copy and isn't disturbed by deck changes behind it.
        if headers != self.headers:
            changed = [d for d in (1,2) if headers.get(d) != self.headers.get(d)]
            previous_side = self.changed
            self.changed = None
            now = time.monotonic()
            if len(changed) == 1 and len(headers) == len(self.headers) == 2:
                side = changed[0]
                old, new = self.headers[side], headers[side]
                if old[0] == new[0] and now-self.last_seen < 1 and 3-side in self.stable:
                    if old[1] != new[1]:
                        self.changed, self.changed_at = side, now
                    elif previous_side == side and now-self.changed_at < 1:
                        # Artist and title can repaint in separate frames.
                        self.changed = side
            self.headers = headers.copy()
            self.direct_pending = None
            if not self.changed:
                self.baseline = None
            for d in changed:
                self.started.discard(d)
                if self.pending_play.get(d, 0) <= self.last_seen:
                    self.pending_play.pop(d, None)
                self.methods.pop(d, None)
                self.previous.pop(d, None)
                self.stable.pop(d, None)
                self.labels.pop(d, None)
                self.manual.discard(d)
                self.auto.pop(d, None)
                self.cache.pop(d, None)
                if d in self.desk.cues.loaded:
                    self.desk.cues.event(dict(type="deck_track_cleared", deck=d))
        self.last_seen = time.monotonic()

    def commit(self, headers, hits, method="画面照合"):
        if headers != self.headers:
            return
        for d, pair in hits.items():
            if d not in headers or d in self.stable:
                continue
            if self.previous.get(d) == pair:
                self.stable[d] = pair
                self.methods[d] = method
                self.desk.cues.event(dict(type="deck_track_loaded", deck=d,
                                         track=dict(artist=pair[0], title=pair[1])))
            else:
                self.previous[d] = pair
        self.previous = {d:p for d,p in self.previous.items() if hits.get(d)==p}

    def resolve(self):
        desk = self.desk
        if desk.held or desk.fader_mode != "vertical":
            return
        revision = desk.mapping_revision, desk.generation
        for d, pair in self.stable.items():
            if d in self.manual or desk.cues.loaded.get(d) != pair:
                continue
            if self.revision == revision and d in self.labels:
                continue
            current = desk.cues.assigned.get(d)
            if current is not None and current is not self.auto.get(d):
                continue
            source, self.labels[d] = mapping(desk, pair)
            if source:
                if current and all(current.get(k) == source.get(k) for k in ("video","remote")):
                    continue
                desk.cues.assigned[d] = self.auto[d] = source
            else:
                desk.cues.assigned.pop(d, None)
                self.auto.pop(d, None)
        self.revision = revision

    def valid(self, deck):
        return (time.monotonic() - self.last_seen < 2 and deck in self.stable
                and self.stable[deck] == self.desk.cues.loaded.get(deck))

    def display(self):
        def label(d):
            if not self.valid(d):
                return "ロード確認中"
            text = ("手動指定" if d in self.manual else
                    self.methods.get(d, "画面照合") + " ／ " + self.labels.get(d, "照合中"))
            if self.wait_for_play and self.desk.fader_mode == "vertical" and d in self.desk.cues.assigned:
                text = ("PLAY 受信済み" if d in self.started else "PLAY 待ち") + " ／ " + text
            return text
        return {str(d):label(d) for d in (1,2)}

    async def sender(self, peer, send):
        await dj.forward(peer, send, bridge_events=self.watch, transport=self)

    async def watch(self, send):
        from bridge.providers.file_access import FileAccessProvider
        self.reset()
        self.wait_for_play = True
        files = FileAccessProvider(self, self.desk.config)
        try:
            await files.start()
            self.files = files.track_files()
            local = await asyncio.to_thread(AutoDeckTitles, files.local_titles(), files.recent_local_reads)
            await send(dict(type="bridge_snapshot", connected=True, decks={}))
            while True:
                try:
                    await self.poll(local)
                except Exception as exc:
                    self.previous.clear()
                    self.last_seen = 0
                    log.warning("Deck check failed (%s)", type(exc).__name__)
                    await asyncio.sleep(.8)
                await asyncio.sleep(.16)
        finally:
            await files.stop()

    def file_change(self, sample, targets):
        side = self.changed
        if (not sample or not side or targets != (side,) or not self.headers[side][1]
                or time.monotonic() - self.changed_at > 6):
            return None
        return sample.replacement(self.baseline, self.stable.get(3-side))

    def lose_view(self):
        self.last_seen = 0
        self.pending_play.clear()
        self.previous.clear()
        self.baseline = self.direct_pending = self.changed = None

    async def poll(self, local):
        pid, headers = await asyncio.to_thread(capture)
        if not headers:
            self.lose_view()
            return
        self.observe(headers)
        targets = tuple(d for d in headers if d not in self.stable)
        if targets:
            hint = self.recent_load()
            sample = None
            if self.files:
                hints = {p for p,when in self.opens if time.monotonic()-when < 6}
                sample = await asyncio.to_thread(self.files.read, pid, headers.copy(), self.baseline, hints)
                owned = frozenset(p for p in sample.held.values()
                                  if p in local.buckets.get(clean(p[1])[:4], ()))
                if local.owned != owned:
                    local.owned = owned
                    self.cache.clear()
                    self.previous.clear()
                    self.direct_pending = None
            direct = self.file_change(sample, targets)
            if direct and direct in local.owned:
                # The replacement is held by rekordbox and the other file
                # and header did not change. Verify twice without OCR.
                token = (self.changed, frozenset(k for k,p in sample.held.items() if p == direct))
                if token != self.direct_pending:
                    self.previous.clear()
                self.direct_pending = token
                hits = {self.changed: direct}
            else:
                direct = None
                if self.direct_pending:
                    self.previous.clear()
                    self.direct_pending = None
                hits = await asyncio.to_thread(scan_headers, pid, None, targets, (), None, local,
                                               self.cache, None, (), hint, self.changed)
            _, after = await asyncio.to_thread(capture)
            if not after:
                self.lose_view()
                return
            self.observe(after)
            if headers != after or (not direct and hint is not None and hint != self.recent_load()):
                self.previous.clear()
                return
            if direct:
                self.commit(headers, hits, "ファイル切替")
            else:
                valid = {d:p for d,p in hits.items()
                         if d in after and d in self.cache and self.cache[d][0][:2] == after[d][1:]
                         and p in local.buckets.get(clean(p[1])[:4], ())
                         and (len(local.owned) != 2 or p in local.owned)}
                self.commit(headers, valid)
                for d,p in valid.items():
                    if d in self.stable and p in local.owned:
                        self.methods[d] = "ファイル照合"
            if len(self.stable) == 2:
                self.baseline = sample.bind(self.stable) if sample else None
                self.changed = self.direct_pending = None
        self.release_ready()
        self.resolve()
