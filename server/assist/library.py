"""Sparse spectral landmarks with offset voting. SQLite holds no audio."""
from __future__ import annotations

import itertools
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np
from server.matching.normalize import opaque_metadata

RATE = 8000
HOP = 512
WINDOW = 1024
SECONDS = HOP / RATE
FORMATS = {".flac", ".wav", ".mp3", ".ogg", ".m4a", ".aac", ".aiff", ".aif", ".opus", ".alac"}


def landmarks(samples, query=False):
    """One triple per reference frame. At query time allow a displaced peak."""
    if len(samples) < WINDOW:
        return []
    frames = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    mag = np.abs(np.fft.rfft(frames * np.hanning(WINDOW)))
    # Mild pre-emphasis to avoid using only bass harmonics.
    mag *= np.sqrt(np.arange(mag.shape[1]))
    mag[:, :12] = mag[:, 470:] = 0
    peaks = np.where((mag > np.roll(mag, 1, axis=1)) &
                     (mag >= np.roll(mag, -1, axis=1)), mag, 0)
    rows = np.arange(len(peaks))
    chosen = []
    for _ in range(4 if query else 3):
        idx = peaks.argmax(axis=1)
        valid = peaks[rows, idx] > np.maximum(.01, mag.max(axis=1)*.035)
        chosen.append(np.where(valid, idx, 0))
        peaks[rows[:, None], idx[:, None] + np.arange(-3, 4)] = 0
    tokens = []
    for triple in itertools.combinations(chosen, 3):
        a, b, c = np.sort(triple, axis=0)
        keys = (a << 18) | (b << 9) | c
        tokens.extend((int(keys[t]), int(t)) for t in np.flatnonzero(a))
    return tokens


def decode(path):
    import av

    with av.open(str(path), container_options={"protocol_whitelist": "file"},
                 metadata_errors="replace") as container:
        stream = container.streams.audio[0]
        tags = {k.lower(): v for k, v in {**container.metadata, **stream.metadata}.items()}
        artist = tags.get("artist", "")
        title = tags.get("title", "")
        if not title:
            prefix, sep, name = path.stem.partition(" - ")
            title = name if sep else prefix
            if sep and not artist:
                artist = prefix
        resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE, frame_size=RATE)
        # Keep memory bounded even for a whole set recorded as one file.
        pending, size, offset, tokens = [], 0, 0, []
        for packet in itertools.chain(container.decode(stream), [None]):
            for frame in resampler.resample(packet):
                pending.append(frame.to_ndarray().reshape(-1))
                size += frame.samples
            if size >= RATE*30 or (packet is None and size):
                chunk = np.concatenate(pending)
                tokens.extend((key, t + offset) for key, t in landmarks(chunk))
                used = max(0, (size - WINDOW)//HOP + 1)
                offset += used
                pending = [chunk[used*HOP:]]
                size -= used*HOP
    if not tokens:
        raise ValueError("no usable landmarks")
    return artist.strip(), title.strip(), tokens


def mapping_key(pair):
    if opaque_metadata(*pair):
        return ("","")
    return tuple("".join(part.split()) for part in pair)


class Library:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS tracks(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT UNIQUE,
                    stamp TEXT, artist TEXT, title TEXT);
                CREATE TABLE IF NOT EXISTS prints(
                    hash INTEGER, track INTEGER, frame INTEGER,
                    PRIMARY KEY(hash, track, frame)) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS by_track ON prints(track);
                CREATE TABLE IF NOT EXISTS choices(
                    track INTEGER PRIMARY KEY, video TEXT);
                CREATE TABLE IF NOT EXISTS approved(
                    track INTEGER PRIMARY KEY, video TEXT, stamp TEXT);
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS saved_videos(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, artist TEXT NOT NULL, title TEXT NOT NULL,
                    remote_id TEXT NOT NULL, caption TEXT NOT NULL, path TEXT NOT NULL,
                    UNIQUE(artist,title,remote_id,path));
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(saved_videos)")}
            if "artist_key" not in columns:
                db.execute("ALTER TABLE saved_videos ADD COLUMN artist_key TEXT")
            if "title_key" not in columns:
                db.execute("ALTER TABLE saved_videos ADD COLUMN title_key TEXT")
            missing = db.execute("""SELECT id,artist,title FROM saved_videos
                WHERE artist_key IS NULL OR title_key IS NULL""").fetchall()
            db.executemany("UPDATE saved_videos SET artist_key=?,title_key=? WHERE id=?",
                           ((*mapping_key((artist,title)),key) for key,artist,title in missing))
            db.execute("""CREATE INDEX IF NOT EXISTS saved_compact_prefix
                ON saved_videos(substr(artist_key,1,5),substr(title_key,1,5))""")

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def settings(self):
        with closing(self.connect()) as db:
            return dict(db.execute("SELECT key,value FROM settings"))

    def saved_videos(self, pair, source=None, remove=None):
        if opaque_metadata(*pair):
            return []
        keys = mapping_key(pair)
        with closing(self.connect()) as db, db:
            if source:
                remote = source.get("remote", {})
                db.execute("""INSERT INTO saved_videos(artist,title,remote_id,caption,path,artist_key,title_key)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(artist,title,remote_id,path)
                    DO UPDATE SET caption=excluded.caption""",
                    (*pair, remote.get("id",""), remote.get("title",""), source.get("path",""), *keys))
            elif remove is not None:
                db.execute("DELETE FROM saved_videos WHERE artist=? AND title=? AND id=?", (*pair,remove))
            rows = db.execute("""SELECT id,remote_id,caption,path,artist,title FROM saved_videos
                WHERE artist=? AND title=? ORDER BY id DESC""",pair).fetchall()
            if rows or not all(keys):
                return rows
            # SQLite substr counts Unicode characters. Short names must match in full.
            rows = db.execute("""SELECT id,remote_id,caption,path,artist,title FROM saved_videos
                WHERE substr(artist_key,1,5)=? AND substr(title_key,1,5)=? ORDER BY id DESC""",
                (keys[0][:5],keys[1][:5])).fetchall()
            full = [row for row in rows if mapping_key(row[4:]) == keys]
            distinct = {}
            for row in full or rows:
                distinct.setdefault((row[1],row[3]),row)
            return list(distinct.values())

    def save(self, key, value):
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, value))

    def count(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT count(*) FROM tracks").fetchone()[0]

    def indexed_files(self):
        with closing(self.connect()) as db:
            return {tid: (Path(path), stamp) for tid, path, stamp in
                    db.execute("SELECT id,path,stamp FROM tracks")}

    def choice(self, track):
        with closing(self.connect()) as db:
            row = db.execute("SELECT video FROM choices WHERE track=?", (track,)).fetchone()
            return row[0] if row else None

    @staticmethod
    def stamp(path):
        stat = path.stat()
        return f"{stat.st_size}/{stat.st_mtime_ns}"

    def approved(self, track):
        with closing(self.connect()) as db:
            row = db.execute("SELECT video,stamp FROM approved WHERE track=?", (track,)).fetchone()
        return row

    def remember(self, track, video, approve=False):
        stamp = self.stamp(Path(video)) if approve else None
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO choices VALUES(?,?)", (track, video))
            if approve:
                db.execute("INSERT OR REPLACE INTO approved VALUES(?,?,?)", (track, video, stamp))
            else:
                db.execute("DELETE FROM approved WHERE track=? AND video<>?", (track, video))

    def revoke(self, track):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM approved WHERE track=?", (track,))

    def index(self, root, stop, report):
        files = {}
        for path in root.rglob("*"):
            if stop.is_set():
                return
            if path.suffix.lower() in FORMATS and path.is_file():
                files[path] = ("", "")
        self.index_tracks(files, stop, report)

    def index_tracks(self, files, stop, report):
        total, errors, skipped = len(files), 0, 0
        report(0, total, errors, skipped, "")
        with closing(self.connect()) as db:
            for n, (path, (artist_hint, title_hint)) in enumerate(files.items(), 1):
                if stop.is_set():
                    return
                failure = ""
                try:
                    stamp = self.stamp(path)
                    row = db.execute("SELECT id,stamp,artist,title FROM tracks WHERE path=?", (str(path),)).fetchone()
                    if row and row[1] == stamp:
                        labels = (artist_hint or row[2], title_hint or row[3])
                        if labels != row[2:]:
                            with db:
                                db.execute("UPDATE tracks SET artist=?,title=? WHERE id=?", (*labels, row[0]))
                        skipped += 1
                    else:
                        artist, title, tokens = decode(path)
                        if stop.is_set():
                            return
                        with db:
                            if row:
                                db.execute("DELETE FROM prints WHERE track=?", (row[0],))
                                db.execute("DELETE FROM choices WHERE track=?", (row[0],))
                                db.execute("DELETE FROM approved WHERE track=?", (row[0],))
                                db.execute("DELETE FROM tracks WHERE id=?", (row[0],))
                            tid = db.execute("INSERT INTO tracks(path,stamp,artist,title) VALUES(?,?,?,?)",
                                             (str(path), stamp, artist_hint or artist,
                                              title_hint or title)).lastrowid
                            db.executemany("INSERT INTO prints VALUES(?,?,?)",
                                           ((h, tid, t) for h, t in tokens))
                except (OSError, ValueError, IndexError, RuntimeError, EOFError, OverflowError) as exc:
                    errors += 1
                    failure = f"{path.name} ({type(exc).__name__})"
                report(n, total, errors, skipped, failure)

    def intro(self, artist, title):
        """Exact labels only. Keep editions distinct and reject duplicates."""
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id FROM tracks WHERE artist=? COLLATE NOCASE "
                              "AND title=? COLLATE NOCASE LIMIT 2", (artist, title)).fetchall()
            if len(rows) != 1:
                return None, []
            tid = rows[0][0]
            return tid, db.execute("SELECT hash,frame FROM prints WHERE track=? AND frame<?",
                                   (tid, int(20/SECONDS))).fetchall()

    def match(self, samples, allowed=None):
        return self.match_tokens(landmarks(samples, query=True), allowed, len(samples)/RATE)

    def match_tokens(self, tokens, allowed, elapsed=0):
        by_key = defaultdict(list)
        for key, frame in tokens:
            by_key[key].append(frame)
        votes = defaultdict(int)
        with closing(self.connect()) as db:
            for key, frames in by_key.items():
                # Repeating tones and common chords carry little identity.
                if len(frames) > 8:
                    continue
                hits = db.execute("SELECT track,frame FROM prints WHERE hash=? LIMIT 257",
                                  (key,)).fetchall()
                if len(hits) > 256:
                    continue
                for track, t in hits:
                    if allowed is not None and track not in allowed:
                        continue
                    for f in frames:
                        # One vote per query frame, even when several triples
                        # occur in the adjacent reference frames.
                        votes[track, t-f] |= 1 << f
            if not votes:
                return None
            # Fractional alignment splits votes across two adjacent offsets.
            best = {}
            for (track, offset), mask in votes.items():
                score = (mask | votes.get((track, offset+1), 0)).bit_count()
                if track not in best or score > best[track][0]:
                    best[track] = score, offset
            ranked = sorted(best, key=lambda k: best[k][0], reverse=True)
            tid = ranked[0]
            score, offset = best[tid]
            if score < (9 if elapsed else 20) or (len(ranked) > 1 and score < 1.5*best[ranked[1]][0]):
                return None
            row = db.execute("SELECT artist,title FROM tracks WHERE id=?", (tid,)).fetchone()
            if row:
                return dict(id=tid, artist=row[0], title=row[1], votes=score,
                            position=round(offset * SECONDS + elapsed, 2))
        return None
