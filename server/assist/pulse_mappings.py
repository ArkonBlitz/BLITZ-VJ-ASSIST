"""Read only the mappings explicitly saved in the portable BLITZ PULSE data folder."""
import json
import re
from pathlib import Path

import yaml

from server.assist.library import mapping_key
from server.matching import niconico


class PulseMappings:
    def __init__(self, root=None):
        self.root = Path(root) if root else None
        self.paths = []
        self.stamp = None
        self.rows = {}
        self.blocked = set()
        self.error = ""
        self.count = 0
        self.reload()

    def status(self):
        return dict(enabled=bool(self.root), count=self.count, error=self.error)

    def signature(self):
        return tuple((p.stat().st_mtime_ns, p.stat().st_size) if p.is_file() else None
                     for p in self.paths)

    def reload(self):
        if not self.root:
            return False
        try:
            if self.paths and self.stamp == self.signature():
                return False
            config = self.root / "config.yaml"
            options = (yaml.safe_load(config.read_text("utf-8-sig")) or {}) if config.is_file() else {}
            path = self.root / options.get("mapping", {}).get("path", "mapping.json")
            folder = (self.root / options.get("local_video", {}).get("directory", "videos")).resolve()
            deny = self.root / options.get("blacklist", {}).get("path", "blacklist.json")
            self.paths = [config, path, deny]
            stamp = self.signature()
            records = json.loads(path.read_text("utf-8-sig"))
            blocked = set(json.loads(deny.read_text("utf-8-sig")).get("video_ids", [])) if deny.is_file() else set()
            index = {}
            for record in records.values():
                if not isinstance(record, dict):
                    continue
                artist, title = record.get("artist"), record.get("title")
                if not all(isinstance(s, str) and s.strip() for s in (artist, title)):
                    continue
                kind, vid = record.get("type"), record.get("video_id")
                local = ""
                if kind == "local":
                    name = record.get("path")
                    if not isinstance(name, str) or not name or Path(name).is_absolute():
                        continue
                    full = (folder / name).resolve()
                    if not full.is_relative_to(folder):
                        continue
                    local, vid = str(full), ""
                elif not isinstance(vid, str) or not (
                        kind == "youtube" and re.fullmatch(r"[\w-]{11}", vid, re.ASCII)
                        or kind == "niconico" and vid.startswith("nico:") and niconico.extract(vid) == vid):
                    continue
                a, t = mapping_key((artist, title))
                index.setdefault((a[:5], t[:5]), []).append(
                    (None, vid, artist+" ／ "+title, local, artist, title))
            self.rows, self.blocked, self.stamp = index, blocked, stamp
            self.count = sum(map(len, index.values()))
            self.error = ""
        except (OSError, ValueError, AttributeError, TypeError, RuntimeError, yaml.YAMLError):
            self.rows, self.blocked, self.stamp = {}, set(), None
            self.count = 0
            if self.error:
                return False
            self.error = "BLITZ PULSEの登録を読み込めません"
        return True

    def merge(self, pair, saved, *, prefer_exact=False):
        keys = mapping_key(pair)
        if not all(keys) or not self.rows:
            return saved
        # Exact manual choices outrank exact imports. For prefixes consider
        # both libraries together so a conflicting second video prevents TAKE.
        pulse = self.rows.get((keys[0][:5], keys[1][:5]), [])
        if prefer_exact:
            exact_saved = [row for row in saved if tuple(row[4:]) == pair]
            if exact_saved:
                return exact_saved
            exact_pulse = [row for row in pulse if tuple(row[4:]) == pair]
            if exact_pulse:
                return list({(row[1], row[3]):row for row in exact_pulse}.values())
        if any(mapping_key(row[4:]) == keys for row in saved):
            return saved
        exact = [row for row in pulse if mapping_key(row[4:]) == keys]
        distinct = {}
        for row in exact or [*saved, *pulse]:
            distinct.setdefault((row[1], row[3]), row)
        return list(distinct.values())
