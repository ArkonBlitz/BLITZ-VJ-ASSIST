"""Optional streaming title identification. Pixels stay local."""
import asyncio
import logging
import re
import time
import unicodedata

import numpy as np
from rapidfuzz.distance import Levenshtein
from server.detection.spotify_titles import SpotifyTitles
from server.matching.normalize import opaque_metadata

log = logging.getLogger("bridge.apple_titles")


def clean(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum())


def identify(title, artist, tracks, clipped=False):
    """Only return a unique collection entry, never OCR strings."""
    title, artist = clean(title), clean(artist)
    if not artist or not title:
        return None
    matches = set()
    for name, song in tracks:
        actual, performer = clean(song), clean(name)
        if not actual or not performer:
            continue
        exact = performer == artist
        if title == actual:
            if exact or (clipped and len(artist) >= 8 and performer.startswith(artist)):
                matches.add((name, song))
        elif exact and len(artist) >= 3 and min(len(title), len(actual)) >= 9:
            # Allow a single misread glyph, never a shortened version name.
            if len(title) == len(actual) and Levenshtein.distance(title, actual, score_cutoff=1) == 1:
                matches.add((name, song))
    if len(matches) == 1:
        return matches.pop()


def make_ocr():
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.globalization import Language
    return OcrEngine.try_create_from_language(Language("ja"))


def display_pair(title, artist, other_title, other_artist):
    """Accept only consistent visible labels from two scales of a Spotify header."""
    def field(value):
        value = unicodedata.normalize("NFKC", value).strip()
        flat = "".join(value.split())
        if (len(clean(value))<2 or len(value)>150 or opaque_metadata(flat)
                or re.match(r"^\$?A\d+:v\d+",flat,re.I)
                or re.search(r"(?i)://|www\.|[\\/]|@|[\x00-\x1f]|\ufffd|\.{2,}$",value)
                or re.search(r"[A-Za-z0-9+/=]{40,}",flat)):
            return ""
        return value
    title, artist, other_title, other_artist = map(field,(title,artist,other_title,other_artist))
    if (title and artist and other_title and other_artist
            and "".join(title.split()).casefold()=="".join(other_title.split()).casefold()
            and "".join(artist.split()).casefold()=="".join(other_artist.split()).casefold()):
        return artist, title


def stream_match(title, artist, tracks):
    """Match two-field evidence against a single service's local collection."""
    title, artist = clean(title), clean(artist)
    if len(title) < 9 or len(artist) < 6:
        return None
    matches = set()
    for name, song in tracks:
        a, t = clean(name), clean(song)
        if t == title:
            # A short artist label may end in an ellipsis or lose a small glyph.
            if any(Levenshtein.distance(artist, a[:n], score_cutoff=1) <= 1
                   for n in (len(artist),len(artist)+1)):
                matches.add((name, song))
        elif "【" in song:
            # Japanese OCR can lose Latin words in a mixed-script caption.
            # Require the entire long version tag and a matching performer.
            base, tag = map(clean, song.split("【",1))
            if (len(base) >= 6 and len(tag) >= 10 and title.startswith(base[:2])
                    and title.endswith(tag) and len(title) > len(tag)+3
                    and artist in (a,clean(name.lower().replace(" of "," ")))):
                matches.add((name, song))
    if len(matches) == 1:
        return matches.pop()


async def _text(ocr, img, factor):
    cols = np.flatnonzero((img[:, :, :3].min(2) > 95).any(axis=0))
    if not len(cols):
        return ""
    img = img[:, max(0, int(cols[0])-1):cols[-1]+2]
    pixels = 255 - np.clip(img[:, :, :3].max(axis=2).astype(int)*2-65, 0, 255).astype(np.uint8)
    pixels = np.pad(pixels.repeat(factor, 0).repeat(factor, 1), 12, constant_values=255)
    return await _recognize(ocr, pixels)


async def _smooth_text(ocr, img, factor):
    # Preserve antialiasing on the small grey artist line.
    pixels = 255 - img[:, :, :3].mean(axis=2)
    h, w = pixels.shape
    x, y = np.arange(w*factor)/factor, np.arange(h*factor)/factor
    rows = np.array([np.interp(x, np.arange(w), row) for row in pixels])
    scaled = np.array([np.interp(y, np.arange(h), col) for col in rows.T]).T
    return await _recognize(ocr, np.pad(scaled.astype(np.uint8), 12, constant_values=255))


async def _recognize(ocr, pixels):
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
    from winrt.windows.storage.streams import DataWriter
    height, width = pixels.shape
    with DataWriter() as writer:
        writer.write_bytes(pixels.tobytes())
        with SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.GRAY8, width, height
        ) as bitmap:
            return (await ocr.recognize_async(bitmap)).text


def spotify_pair(readings, titles, clipped, *, contrast=()):
    """Require both scales to identify the same unique public title."""
    def agrees(seen, actual):
        if not seen or not actual:
            return False
        if seen == actual:
            return True
        if len(actual) >= 12 and Levenshtein.distance(seen, actual, score_cutoff=1) <= 1:
            return True
        return (min(len(seen), len(actual)) >= 20 and seen[:4] == actual[:4]
                and seen[-5:] == actual[-5:]
                and Levenshtein.normalized_similarity(seen, actual) >= .75)

    def credit(name, exact):
        name = unicodedata.normalize("NFKC", name).strip()
        partial = False
        if clipped or name.endswith(".."):
            parts = re.split("[,、]", name, maxsplit=1)
            if len(parts) > 1:
                name = parts[0].strip()
            else:
                # A single clipped name has no complete credit. Only use a
                # visibly abbreviated prefix with a twice-exact public title.
                if not exact or not name.endswith(".."):
                    return "", False
                name = name.rstrip(". ").strip()
                if len(clean(name)) < 5:
                    return "", False
                partial = True
        return re.sub(r"(?<=[ぁ-ヿ一-鿿])\s+(?=[ぁ-ヿ一-鿿])", "", name), partial

    # Thin kana accents can disappear during interpolation. The existing
    # high-contrast OCR may rescue a title only if both scales agree exactly.
    matches = [song for song in titles if song and (
        all(agrees(clean(seen), clean(song)) for seen, _ in readings)
        or (len(contrast) == 2 and clean(song)
            and all(clean(seen) == clean(song) for seen in contrast)))]
    if len(matches) == 1:
        song = matches[0]
        exact = any(len(pair) == 2 and all(clean(text) == clean(song) for text in pair)
                    for pair in (contrast, [text for text, _ in readings]))
        (a, partial_a), (b, partial_b) = [credit(name, exact) for _, name in readings]
        if partial_a != partial_b:
            return None
        pair = display_pair(song, a, song, b)
        if partial_a and pair:
            return pair[0] + "…", pair[1]
        return pair


class LocalTitles:
    """Index once. Only a unique collection identity may leave this reader."""
    def __init__(self, rows):
        self.buckets = {}
        for name, song in rows:
            title = clean(song)
            if title and name and name.strip() and not opaque_metadata(name,song):
                self.buckets.setdefault(title[:4], set()).add((name, song))

    def match(self, raw_title, raw_artist, clipped=False):
        title, artist = clean(raw_title), clean(raw_artist)
        candidates = self.buckets.get(title[:4], ())
        if not candidates:
            return None
        if artist:
            return identify(title, artist, candidates, clipped)
        # Some very short artist labels yield no characters. Require BOTH
        # ends of a long versioned title, and reject collisions across editions.
        if len(title) < 20:
            return None
        matches = set()
        for name, song in candidates:
            if "【" not in song:
                continue
            base, tag = map(clean, song.split("【",1))
            if (len(base)>=7 and len(tag)>=12 and title.startswith(base+tag[:4])
                    and title.endswith(tag[-6:]) and len(title) >= len(base)+10):
                matches.add((name,song))
        if len(matches)==1:
            return matches.pop()

    def confirmed_title(self, readings, waiting):
        """Use the full title printed on this side, never file-open order."""
        # Each reading comes from a different font scale. Require two exact
        # readings of one title, including any edition tag. Keep homonyms out.
        titles = [clean(song) for song, _ in readings]
        repeated = {t for t in titles if t and titles.count(t) >= 2}
        if len(repeated) != 1:
            return None
        title = repeated.pop()
        rows = {pair for pair in self.buckets.get(title[:4], ()) if clean(pair[1]) == title}
        if len(rows) != 1:
            return None
        pair = rows.pop()
        artist = clean(pair[0])
        seen = [clean(name) for _, name in readings if clean(name)]
        # Even a clipped credit often preserves its first word. Never use
        # a preview to decide between two artists with the same song title.
        if len(title) >= 4 and any(len(name) >= 3 and artist.startswith(name) for name in seen):
            return pair
        if waiting == pair and len(title) >= 5:
            return pair
        return None


async def _retry_local(ocr, title, artist, local, clipped, waiting, contrast=()):
    """Resolve a stationary replacement using the deck's own title and artist.

    Thin pairs such as 'rn' merge under the fast contrast filter. Retry with
    antialiasing, rejecting conflicting identities across scales. A file-open
    hint alone (also produced by previews) never selects a deck.
    """
    hits = set()
    readings = []
    for factor in (2, 3):
        song = await _smooth_text(ocr, title, factor)
        name = await _smooth_text(ocr, artist, factor)
        readings.append((song, name))
        if not clean(song) or not clean(name):
            continue
        match = local.match(song, name, clipped)
        if match:
            hits.add(match)
        # New imports may not yet be in the startup index. Require both
        # fields in full before accepting a pending local file as evidence.
        if (waiting and not clipped and not opaque_metadata(*waiting)
                and clean(waiting[0]) == clean(name) and clean(waiting[1]) == clean(song)):
            hits.add(waiting)
    for pair in (readings, contrast):
        confirmed = local.confirmed_title(pair, waiting)
        if confirmed:
            hits.add(confirmed)
    if len(hits) == 1:
        return hits.pop()


async def read_headers(pid, master, sides, tracks, spotify=None, local=None, cache=None,
                       lookup=None, candidates=(), waiting=None):
    from bridge.master_indicator import locate, _crop
    layout = locate(pid)
    if not layout or (master is not None and layout[0] != master):
        return {}
    _, hwnd, width, top, scale = layout
    ocr = make_ocr()
    if not ocr:
        return {}
    found = {}
    for side in sides:
        x = round(63*scale) if side == 1 else width//2 + round(119*scale)
        def crop(dx, dy, size, h):
            return _crop(hwnd, x+round(dx*scale), top+round(dy*scale), round(size*scale), round(h*scale))

        # Only use a service-specific catalog for the corresponding badge.
        badge = crop(3, -24, 16, 16)
        if badge is None:
            continue
        b, g, r = badge[:, :, :3].transpose(2, 0, 1)
        catalog = tracks
        green = False
        start = 21
        if ((r > 185) & (g < 115) & (b < 150)).mean() >= .40:
            pass
        elif ((g > 145) & (r < 100) & (b < 145)).mean() >= .32:
            green = spotify is not None
            catalog = spotify
        elif local is not None:
            catalog = local
            start = 0
        else:
            continue
        if not catalog and not green:
            continue
        span = min(540, int(width/(2*scale)) - 430)
        if span < 110:
            continue
        title = crop(start, -26, span, 20)
        artist = crop(0, -5, 100, 15)
        if title is None or artist is None:
            continue
        if (title[:, -4:, :3].min(2) > 95).any():
            continue
        supplement = green and lookup is not None and bool(candidates)
        if cache is not None:
            # After two independent reads, skip OCR while the header is
            # unchanged. Keep fingerprints and labels in this session only.
            signature = (hash(title.tobytes()), hash(artist.tobytes()), start, green, len(tracks), len(spotify or ()))
            prior = cache.get(side)
            # A new import on the other deck can displace this song from
            # the two recent IDs. Keep a verified, unchanged header intact.
            if supplement and prior and prior[2] and prior[1] and prior[0][:-1] == signature:
                found[side] = prior[1]
                continue
            if supplement:
                signature += (candidates,)
            if start == 0:
                signature += (waiting,)
            retry = supplement and prior and not prior[1] and time.monotonic() >= prior[3]
            if prior and prior[0]==signature and prior[2] and not retry:
                if prior[1]:
                    found[side] = prior[1]
                continue
        clipped = bool((artist[:, -5:, :3].min(2) > 95).any())
        title_text = await _text(ocr, title, 3 if scale < 1.6 else 2)
        artist_text = await _text(ocr, artist, 2)
        if start == 0:
            result = local.match(title_text, artist_text, clipped)
            if not result:
                small = await _text(ocr, title, 2 if scale < 1.6 else 3)
                result = local.match(small, artist_text, clipped)
            if not result and (local.buckets or waiting):
                contrast = ((title_text, artist_text), (small, await _text(ocr, artist, 3)))
                result = await _retry_local(ocr, title, artist, local, clipped, waiting, contrast)
        else:
            result = identify(title_text, artist_text, catalog, clipped)
        if not result and start and spotify is not None:
            small = await _text(ocr, title, 2 if scale < 1.6 else 3)
            other = await _text(ocr, artist, 3)
            hits = {hit for t in (small,title_text) for a in (artist_text,other)
                    if (hit := stream_match(t,a,catalog))}
            if len(hits)==1:
                result = hits.pop()
            elif not hits and green:
                # A Spotify row may have no usable database labels. First try
                # readable collection records, then verify both visible fields.
                local_hits = set()
                if local is not None:
                    local_hits = {hit for t in (small,title_text) for a in (artist_text,other)
                                  if a and (hit := local.match(t,a,clipped))}
                if len(local_hits)==1:
                    result = local_hits.pop()
                elif not local_hits and supplement:
                    readings = [(await _smooth_text(ocr, title, factor),
                                 await _smooth_text(ocr, artist, factor)) for factor in (2, 3)]
                    titles = [lookup.title(key) for key in candidates[:2]]
                    result = spotify_pair(readings, titles, clipped, contrast=(title_text, small))
                elif not local_hits and not clipped:
                    result = display_pair(title_text,artist_text,small,other)
        if result and opaque_metadata(*result):
            result = None
        if cache is not None:
            cache[side] = (signature, result, bool(prior and prior[:2] == (signature, result)),
                           time.monotonic() + 50)
        if result:
            found[side] = result
    return found


def scan_headers(*args):
    return asyncio.run(read_headers(*args))


class LocalDeckReader:
    """LOAD-only sender. Match visible local labels without transport evidence."""
    def __init__(self, engine, local, left):
        self.engine, self.local = engine, local
        self.order = {1: left, 2: 3-left}
        self.cache = {}
        self.previous = {}
        self.manual = {}
        self.needs_input = set()
        self.pid = None

    def pin(self, number, artist, title):
        side = next(s for s, deck in self.order.items() if deck == number)
        self.manual[side] = self.cache[side][0][:4] if side in self.cache else None
        self.previous.clear()

    async def poll(self, pid):
        if pid != self.pid:
            self.cache.clear()
            self.manual.clear()
            self.previous.clear()
            self.pid = pid
        pending = self.engine._prepared_track
        # locate() must recognize the paired button outlines. They only
        # locate columns here. No MASTER number, position or PLAY is inferred.
        matches = await asyncio.to_thread(scan_headers, pid, None, (1, 2), (), None,
                                          self.local, self.cache, None, (), pending)
        previous, self.previous = self.previous, {}
        for side, pair in matches.items():
            number = self.order[side]
            header = self.cache[side][0][:4]
            if side in self.manual:
                if self.manual[side] is None:
                    self.manual[side] = header
                if header == self.manual[side]:
                    continue
            original = self.engine.decks[number].track
            if (number in self.engine._deck_settle_tasks or
                    (original and (original.artist, original.title) == pair)):
                continue
            evidence = (pair, header, original)
            if previous.get(side) != evidence:
                self.previous[side] = evidence
                continue
            self.manual.pop(side, None)
            await self.engine.place_named_track(number, *pair, origin="Local deck display")

    async def run(self):
        from bridge.windows_process import find_process_id
        while True:
            try:
                await self.poll(find_process_id("rekordbox.exe"))
            except Exception as exc:
                self.previous.clear()
                log.debug("Local deck labels unavailable: %s", type(exc).__name__)
            await asyncio.sleep(.25 if self.previous else .85)


class StartupTitles:
    """Read unnamed decks at startup or monitor a DJ's confirmed two-deck layout."""
    def __init__(self, provider, engine, collection, left, *, continuous=False):
        self.provider, self.engine, self.collection = provider, engine, collection
        self.continuous = continuous
        self.lookup = SpotifyTitles() if continuous and getattr(collection, "resolve_spotify", False) else None
        self.local = None
        self.cache = {}
        self.needs_input = set()
        self.order = {1: left, 2: 3-left}
        self.session = None
        self.previous = {}
        self.manual = {}
        self.manual_headers = {}
        self.done = set()
        self.deadlines = {}

    def pin(self, number, artist, title):
        """Keep a correction until the visible header changes, even at cue zero."""
        self.manual[number] = (artist, title, self.engine._deck_reset_at.get(number))
        side = next(s for s, deck in self.order.items() if deck == number)
        self.manual_headers[number] = self.cache[side][0][:4] if side in self.cache else None
        self.previous.clear()

    def context(self):
        state = self.provider._state
        engine = self.engine
        if (state is None or engine.side_lock not in ("screen", "midi", "manual")
                or engine.tempo_master_deck not in (1, 2)
                or not engine.is_provider_connected("direct_memory")
                or self.provider._held_master or self.provider._new_master_block is not None):
            return None
        master = self.provider._current_master_block
        if state.deck_of(master) != engine.tempo_master_deck:
            return None
        return (state, master, engine.side_lock, engine.tempo_master_deck,
                tuple(sorted(state.confirmed_numbers().items())))

    async def poll(self):
        ctx = self.context()
        if not ctx or not (self.continuous or self.collection.tracks or self.local):
            self.previous.clear()
            self.cache.clear()
            self.needs_input.clear()
            return
        state, master, lock, current, pairs = ctx
        if self.session != state.pid:
            self.done.clear()
            self.deadlines.clear()
            self.previous.clear()
            self.manual.clear()
            self.manual_headers.clear()
            self.cache.clear()
            self.session = state.pid
        engine = self.engine
        now = asyncio.get_running_loop().time()
        targets = {}
        for side, number in self.order.items():
            block = next((b for b, n in pairs if n == number), None)
            # A locked, visible two-deck layout identifies each title column
            # even before the second deck has reported a transport sample.
            # This never assigns a transport block, position or PLAY state.
            if not self.continuous and (block is None or number not in engine._deck_link_seen or block in self.done):
                continue
            if self.continuous and (number not in engine.decks or
                    (engine.decks[number].playing and self.local is None)):
                continue
            if number in self.manual:
                track = engine.decks[number].track
                if not track or self.manual[number] != (track.artist,track.title,engine._deck_reset_at.get(number)):
                    self.manual.pop(number)
                    self.manual_headers.pop(number, None)
            if not self.continuous and (engine.decks[number].track or now >= self.deadlines.setdefault(block, now + 60)):
                self.done.add(block)
                continue
            if number not in engine._deck_settle_tasks:
                targets[side] = (block, engine._deck_reset_at.get(number), engine.decks[number].track)
        if not targets:
            self.previous.clear()
            self.needs_input.clear()
            return
        physical_master = 1 if current == self.order[1] else 2
        rows = self.collection.tracks or {}
        catalogs = (tuple(rows.values()),)
        if self.continuous:
            catalogs = tuple(tuple(pair for key,pair in rows.items()
                                   if key.startswith("spotify:")==service and not opaque_metadata(*pair))
                             for service in (False,True))
            catalogs += (self.local, self.cache, self.lookup, getattr(self.collection, "spotify_candidates", ()),
                         engine._prepared_track)
        matches = await asyncio.to_thread(scan_headers, state.pid, physical_master, tuple(targets), *catalogs)
        if self.context() != ctx:
            self.previous.clear()
            self.needs_input.clear()
            return
        for side in targets:
            number = self.order[side]
            if number not in self.manual:
                continue
            row = self.cache.get(side)
            if row and self.manual_headers.get(number) is None:
                self.manual_headers[number] = row[0][:4]
            if not row or self.manual_headers.get(number) == row[0][:4]:
                matches.pop(side, None)
        self.needs_input = {self.order[side] for side,(signature,match,stable,_) in self.cache.items()
                            if side in targets and stable and signature[3] and match is None
                            and self.order[side] not in self.manual}
        previous, self.previous = self.previous, {}
        for side, match in matches.items():
            number = self.order[side]
            block, reset, original = targets[side]
            if (engine.decks[number].track is not original or number in engine._deck_settle_tasks
                    or (self.continuous and engine.decks[number].playing and self.local is None)
                    or (original and (original.artist,original.title)==match)
                    or reset != engine._deck_reset_at.get(number)
                    or ctx != self.context()):
                continue
            evidence = (ctx, block, reset, match, original)
            if previous.get(side) != evidence:
                self.previous[side] = evidence
                continue
            await engine.place_named_track(number, *match,
                                           origin="Deck display" if self.continuous else "Apple Music startup")
            if not self.continuous:
                self.done.add(block)

    async def run(self):
        while True:
            try:
                await self.poll()
                await asyncio.sleep(.25 if self.continuous and self.previous else .85)
            except Exception as exc:
                self.previous.clear()
                log.warning("Startup title recognition unavailable: %s", type(exc).__name__)
                await asyncio.sleep(5)
