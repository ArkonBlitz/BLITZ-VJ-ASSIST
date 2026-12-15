"""Read stable deck headers, without inferring PLAY or MASTER from the UI."""
import asyncio
import hashlib
import platform
import re
import time
import unicodedata

import numpy as np

from bridge.mac_open_files import find_rekordbox_pids
from bridge.mac_vision import Vision
from server.matching.normalize import opaque_metadata


def key(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def safe(text):
    compact = key(text)
    return (1 <= len(text) <= 180 and any(c.isalnum() for c in compact)
            and not opaque_metadata(text)
            and not re.search(r"(?i)://|www\.|[\\@]|[\x00-\x1f\ufffd]|^\$?a\d+:v\d+|[a-z0-9+/=]{40,}", compact)
            and not compact.startswith(("/", "file:", "bp1.")))


def _runs(mask, gap=1):
    indexes = np.flatnonzero(mask)
    if not len(indexes):
        return
    for group in np.split(indexes, np.flatnonzero(np.diff(indexes) > gap) + 1):
        yield int(group[0]), int(group[-1]) + 1


def master_row(frame):
    """Paired outlines are layout anchors only. No transport signal is emitted."""
    w = frame.shape[1]
    pairs = []
    for edge in (w//2-128, w-18):
        area = frame[:, edge-136:edge, :].astype(np.int16)
        r, g, b = area.transpose(2, 0, 1)
        outline = ((b > 120) & (b-r > 55) & (b-g > 30)) | (
            (abs(r-g) < 11) & (abs(g-b) < 11) & (b > 65) & (b < 160))
        lines = np.flatnonzero(outline.mean(1) > .88)
        centers = set()
        for y in lines:
            if not 180 < y < len(frame)-30 or not np.any((lines-y >= 21) & (lines-y <= 27)):
                continue
            white = area[y+3:y+21].min(2) > 145
            if .035 < white.mean() < .36 and white[:, 15:-15].any():
                centers.add(int(y))
        pairs.append(centers)
    rows = [y for y in pairs[0] if any(abs(y-z) < 4 for z in pairs[1])]
    return round(sum(rows)/len(rows)) if rows and max(rows)-min(rows) <= 5 else None


def badges(frame, x, anchor):
    """Find compact red or green service marks beside the title at 2 px/point."""
    top, end = (anchor-62, anchor-4) if anchor else (142, 785)
    region = frame[top:end, x-36:x+80]
    r, g, b = region.transpose(2, 0, 1)
    for service, mask in (("Spotify",(g > 140) & (r < 112) & (b < 155)),
                          ("Apple Music",(r > 182) & (g < 128) & (b < 158))):
        for first, last in _runs(mask.sum(1) >= 6, 3):
            if not 19 <= last-first <= 39:
                continue
            for a, z in _runs(mask[first:last].sum(0) >= 5, 3):
                if not 19 <= z-a <= 39 or abs(z-a-(last-first)) > 9:
                    continue
                if mask[first:last,a:z].mean() < .34:
                    continue
                left = x-36+a
                y = top+(first+last)//2
                if abs(left-x) <= 31 and (not anchor or abs(y+32-anchor) <= 10):
                    yield service, left-4, y


def grayscale(rgb):
    # Include the muted artist credit, suppress near-black background.
    v = rgb.min(axis=2).astype(np.int16)
    return (255-np.clip((v-40)*3, 0, 255)).astype(np.uint8)


def read_line(vision, gray):
    ink = gray < 175
    rs, cs = np.nonzero(ink)
    if len(rs) < 14:
        return ""
    crop = gray[rs.min():rs.max()+1, cs.min():cs.max()+1]
    factor = max(1, min(3, 60//len(crop), 4900//crop.shape[1]))
    pixels = np.pad(crop.repeat(factor, 0).repeat(factor, 1), ((10,10),(14,14)),
                    constant_values=255)
    return vision.text(pixels).strip()


def fields(frame, x, center, stream, edge):
    start = x+39 if stream else x
    stop = min(start+1100, edge-312)
    if stop-start < 165:
        return
    title = grayscale(frame[center-18:center+19, start:stop])
    artist = grayscale(frame[center+22:center+51, x-2:x+202])
    if not (title < 133).any() or not (artist < 175).any():
        return
    # Split off adjacent controls after a long empty run.
    ink = np.flatnonzero((title < 155).any(0))
    gaps = np.flatnonzero(np.diff(ink) > 43)
    if len(gaps):
        title = title[:, :ink[gaps[0]]+4]
    if (title[:, -3:] < 130).any():
        return
    return title, artist


class ScreenTitles:
    def __init__(self, engine, tracks, left):
        self.engine = engine
        self.order = {1:left, 2:3-left}
        self.tracks = {}
        for artist, title in tracks:
            self.tracks.setdefault(key(title), set()).add((artist, title))
        self.previous = {}
        self.manual = {}
        self.current = {}
        self.cache = {}
        self.seen = {}
        self.needs_input = set()
        self.status = "画面照合を準備中"
        self.vision = None
        self.pid = None

    def pin(self, number, artist, title):
        self.manual[number] = self.current.get(number)
        self.previous.pop(number, None)

    def identify(self, service, title, artist):
        if not safe(title) or not safe(artist) or key(title).endswith(("..","…")):
            return
        credit = key(artist)
        clipped = credit.endswith("..")
        prefix = credit.rstrip(".")
        if clipped and len(prefix) < 4:
            return
        matches = {pair for pair in self.tracks.get(key(title), ())
                   if key(pair[0]) == credit or (clipped and key(pair[0]).startswith(prefix))}
        if len(matches) == 1:
            return next(iter(matches))
        if service and not matches:
            return artist, title

    def scan(self, frame):
        found = {}
        anchor = master_row(frame)
        half = frame.shape[1]//2
        for side, x, edge in ((1,126,half-112),(2,half+238,2*half)):
            marks = list(badges(frame, x, anchor))
            if not marks and anchor:
                marks = [("", x, anchor-32)]
            candidates = []
            for service, origin, center in marks[:4]:
                strips = fields(frame, origin, center, service, edge)
                if strips is None:
                    continue
                title, artist = strips
                token = (service, hashlib.blake2s(title.tobytes()+artist.tobytes(),digest_size=12).digest())
                prior = self.cache.get(side)
                if prior and prior[0] == token and prior[2] >= 2 and (prior[1] or time.monotonic() < prior[3]):
                    pair = prior[1]
                else:
                    if not anchor:
                        # Do not mistake a colored icon elsewhere for a deck.
                        tempo = read_line(self.vision, grayscale(frame[center+20:center+52, origin+200:origin+390]))
                        if not re.search(r"\d{2,3}[.,]\d{1,2}", key(tempo)):
                            continue
                    pair = self.identify(service, read_line(self.vision,title), read_line(self.vision,artist))
                    count = prior[2]+1 if prior and prior[:2] == (token,pair) else 1
                    self.cache[side] = token, pair, count, time.monotonic()+5
                if pair:
                    candidates.append((service,pair))
            if len(candidates) == 1:
                found[self.order[side]] = candidates[0]
        return found

    async def apply(self, found):
        last, self.previous = self.previous, {}
        for deck, (service, pair) in found.items():
            mark = tuple(map(key, pair))
            self.current[deck] = mark
            if deck in self.manual:
                if self.manual[deck] is None:
                    self.manual[deck] = mark
                if self.manual[deck] == mark:
                    continue
            existing = self.engine.decks[deck]
            if existing.playing or deck in self.engine._deck_settle_tasks:
                continue
            self.previous[deck] = mark
            if last.get(deck) != mark:
                continue
            self.manual.pop(deck, None)
            if existing.track and tuple(map(key,(existing.track.artist,existing.track.title))) == mark:
                continue
            await self.engine.place_named_track(deck, *pair, origin="Mac deck display")

    def sample(self):
        pids = find_rekordbox_pids()
        if len(pids) != 1:
            return {}, "rekordboxの起動を確認"
        if self.pid != pids[0]:
            self.pid = pids[0]
            self.cache.clear()
        frame = self.vision.capture(self.pid)
        if frame is None:
            return {}, "rekordboxを表示してください"
        found = self.scan(frame)
        summary = "  ".join(f"D{n} {s or 'ローカル'}" for n,(s,_) in sorted(found.items()))
        return found, summary or "左右2デッキ表示を確認 ／ 手動指定可"

    async def run(self):
        if int(platform.mac_ver()[0].split(".")[0] or 0) < 14:
            self.status = "画面照合はmacOS 14以降 ／ 手動指定可"
            return
        try:
            self.vision = Vision()
            if not self.vision.access(prompt=True):
                self.status = "画面収録を許可して再起動 ／ 手動指定可"
                return
        except (OSError, AttributeError):
            self.status = "画面照合を起動できません ／ 手動指定可"
            return
        while True:
            try:
                found, self.status = await asyncio.to_thread(self.sample)
                await self.apply(found)
            except Exception:
                self.previous.clear()
                self.status = "読み取り待ち ／ 手動指定可"
            await asyncio.sleep(.65)
