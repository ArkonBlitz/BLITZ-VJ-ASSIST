import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from bridge.apple_titles import read_headers, spotify_pair
from server.detection.apple_collection import AppleAccess
from server.detection.spotify_titles import SpotifyTitles


class SpotifyTitlesTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows DJ Sender")
    def test_sender_lookup_defaults_on_but_respects_both_switches(self):
        from server.assist import portable_dj
        with patch.object(portable_dj, "build_bridge_app") as build:
            for left in (1, 2):
                portable_dj.bridge(screen_left=left)
                self.assertTrue(build.call_args.kwargs["resolve_spotify"])
                portable_dj.bridge(screen_left=left, spotify=False)
                self.assertFalse(build.call_args.kwargs["resolve_spotify"])
            portable_dj.bridge(screen_left=0, spotify=True)
            self.assertFalse(build.call_args.kwargs["resolve_spotify"])

    def test_public_request_and_session_cache(self):
        lookup = SpotifyTitles()
        key = "x" * 22
        response = lookup.opener.open = Mock()
        from io import BytesIO
        response.return_value = BytesIO(json.dumps({
            "provider_name": "Spotify", "title": "Song", "html": "ignore"
        }).encode())
        for invalid in (key + "?x", "$A7:v1:fake", "spotify:track:" + key):
            self.assertIsNone(lookup.title(invalid))
        response.assert_not_called()
        self.assertEqual(lookup.title(key), "Song")
        self.assertEqual(lookup.title(key), "Song")
        response.assert_called_once()
        request = response.call_args.args[0]
        self.assertEqual(request.full_url,
                         "https://open.spotify.com/oembed?url=https%3A%2F%2Fopen.spotify.com%2Ftrack%2F" + key)
        self.assertIsNone(request.data)

    def test_failure_backoff(self):
        lookup = SpotifyTitles()
        lookup.opener.open = Mock(side_effect=TimeoutError())
        with patch("server.detection.spotify_titles.time.monotonic", side_effect=[2, 3, 60, 61]):
            for _ in range(3):
                self.assertIsNone(lookup.title("a" * 22))
        self.assertEqual(lookup.opener.open.call_count, 2)

    @patch("server.detection.apple_collection.analysis_index")
    def test_no_public_ids_as_hints(self, index):
        key = "a"*22
        paths = [Mock(), Mock()]
        for path in paths:
            path.stat.return_value = SimpleNamespace(st_atime_ns=1, st_mtime_ns=2)
        def fake(*, include_spotify, spotify_ids):
            if spotify_ids is None:
                return {}, {}
            spotify_ids["public:"+key] = key
            return {}, dict.fromkeys(paths, "public:"+key)
        index.side_effect = fake
        off = AppleAccess(include_spotify=True)
        self.assertIsNone(off.scan())
        self.assertFalse(off.spotify_candidates)
        on = AppleAccess(include_spotify=True, resolve_spotify=True)
        self.assertIsNone(on.scan())
        self.assertEqual(on.spotify_candidates, (key,))
        for path in paths:
            path.stat.return_value.st_atime_ns += 1
        self.assertIsNone(on.scan())
        self.assertFalse(on.tracks)

    def test_public_titles_must_be_unique_and_credit_complete(self):
        title = "Deep In Abyss - Anime Intro Version"
        reads = [("Deep Abyss - Anime t 「 0 Version", "Miyu Tomita, M..")] * 2
        self.assertEqual(spotify_pair(reads, [title], True), ("Miyu Tomita", title))
        self.assertIsNone(spotify_pair(reads, [title, title], True))
        self.assertIsNone(spotify_pair(reads, ["Other Song"], True))
        self.assertIsNone(spotify_pair([(title, "Miyu...")]*2, [title], True))
        self.assertIsNone(spotify_pair([(title, "One"), (title, "Two")], [title], False))

    def test_abbreviated_artist_requires_five_visible_letters_and_exact_unique_song(self):
        song = "INTERNET YAMERO"
        reads = [(song, "NEEDY GIRL .."), (song, "NEEDYGIRL…")]
        self.assertEqual(spotify_pair(reads, [song], False), ("NEEDY GIRL…", song))
        self.assertIsNone(spotify_pair(reads, [song, song], False))
        self.assertIsNone(spotify_pair([(song, "N E E D ..")]*2, [song], False))
        self.assertIsNone(spotify_pair([(song, "NEEDY GIRL .."), (song, "OTHER ..")], [song], False))
        self.assertIsNone(spotify_pair([(song+"X", "NEEDY GIRL ..")]*2, [song], False))
        self.assertIsNone(spotify_pair([(song, "NEEDY GIRL")]*2, [song], True))

    def test_short_kana_needs_two_exact_contrast_reads(self):
        reads = [("ー パ ー ド", "い き も の が か り"), ("ブルーパード", "いきものがかり")]
        contrast = ("ブ ル ー バ ー ド", "ブルーバード")
        songs = ["ブルーバード", "ピースサイン - Peace Sign"]
        self.assertEqual(spotify_pair(reads, songs, False, contrast=contrast),
                         ("いきものがかり", "ブルーバード"))
        self.assertIsNone(spotify_pair(reads, songs, False, contrast=(contrast[0], "ブルーパード")))
        self.assertIsNone(spotify_pair(reads, songs * 2, False, contrast=contrast))
        self.assertIsNone(spotify_pair([("Other Song", "Band")]*2, songs + ["Other Song"],
                                       False, contrast=contrast))

    async def test_only_green_deck_uses_candidates_and_stable_result_is_cached(self):
        def crop(hwnd, x, y, w, h):
            pixels = np.zeros((h, w, 4), dtype=np.uint8)
            if w == 16 and x > 1000:
                pixels[:, :, 1] = 190
            return pixels
        async def smooth(ocr, image, factor):
            if image.shape[1] == 100:
                return "米 津 玄 師"
            return ("ビースサイン" if factor == 2 else "ースサイン") + " - Peace Sign"
        cache = {}
        lookup = Mock()
        lookup.title.return_value = "ピースサイン - Peace Sign"
        with patch("bridge.master_indicator.locate", return_value=(1, 42, 2400, 280, 1)), \
             patch("bridge.master_indicator._crop", side_effect=crop), \
             patch("bridge.apple_titles.make_ocr", return_value=True), \
             patch("bridge.apple_titles._text", return_value=""), \
             patch("bridge.apple_titles._smooth_text", side_effect=smooth):
            for _ in range(3):
                result = await read_headers(1, 1, [1, 2], (), (), cache=cache,
                                            lookup=lookup, candidates=("a"*22,))
                self.assertEqual(result, {2: ("米津玄師", "ピースサイン - Peace Sign")})
            self.assertEqual(lookup.title.call_count, 2)
            result = await read_headers(1, 1, [1, 2], (), (), cache=cache,
                                        lookup=lookup, candidates=("b"*22, "c"*22))
            self.assertEqual(result, {2: ("米津玄師", "ピースサイン - Peace Sign")})
            self.assertEqual(lookup.title.call_count, 2)
