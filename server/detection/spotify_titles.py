"""Session-only lookup of public track titles when Spotify matching is enabled."""
import json
import re
import time
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from server.matching.normalize import opaque_metadata


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class SpotifyTitles:
    def __init__(self):
        self.opener = build_opener(_NoRedirect())
        self.cache = {}

    def title(self, track_id):
        if not re.fullmatch(r"[A-Za-z0-9]{22}", track_id):
            return None
        cached = self.cache.get(track_id)
        if cached and (cached[0] or time.monotonic() < cached[1]):
            return cached[0]
        query = urlencode({"url": "https://open.spotify.com/track/" + track_id})
        request = Request("https://open.spotify.com/oembed?" + query,
                          headers={"Accept": "application/json"})
        title = None
        try:
            with self.opener.open(request, timeout=4) as response:
                row = json.loads(response.read(65536))
            if isinstance(row, dict) and row.get("provider_name") == "Spotify":
                value = row.get("title")
                if isinstance(value, str) and 0 < len(value) <= 150 and not opaque_metadata(value):
                    title = value.strip() or None
        except (OSError, ValueError, HTTPException):
            pass
        if len(self.cache) >= 64:
            self.cache.pop(next(iter(self.cache)))
        self.cache[track_id] = title, time.monotonic() + 45
        return title
