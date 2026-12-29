"""Reproduce Windows streaming loads with synthetic headers and transport events."""
import asyncio
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

from bridge.apple_titles import StartupTitles, read_headers
from bridge.core.event_bus import EventBus
from bridge.core.event_engine import EventEngine
from server.config import AppConfig, load_config
from server.assist.dj import CuePackets
from server.assist.room import clean_event
from server.assist.cues import Cues


@unittest.skipUnless(sys.platform == "win32", "Windows streaming reader")
class StreamingDeckTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = SimpleNamespace(tracks={}, include_spotify=True)
        self.engine = EventEngine(EventBus(), decks=2, settle_seconds=0)
        state = SimpleNamespace(pid=25, deck_of=lambda block: 1, confirmed_numbers=lambda: {11: 1})
        self.provider = SimpleNamespace(_state=state, _held_master=False, _new_master_block=None,
                                        _current_master_block=11)
        self.reader = StartupTitles(self.provider, self.engine, self.source, 1, continuous=True)
        self.badge = "apple"
        self.title = "New Single"
        self.artist = "New Artist"
        self.clip = False

        def crop(hwnd, x, y, w, h):
            image = np.zeros((h, w, 4), dtype=np.uint8)
            if w == 16:
                if x < 1000:
                    image[:, :, int(self.badge == "apple") + 1] = 220
            elif self.clip and w == 100:
                image[:, -1, :3] = 255
            return image

        async def read(ocr, img, factor):
            return self.artist if img.shape[1] == 100 else self.title

        self.enterContext(patch("bridge.master_indicator.locate", return_value=(1, 42, 2400, 280, 1)))
        self.enterContext(patch("bridge.master_indicator._crop", side_effect=crop))
        self.enterContext(patch("bridge.apple_titles.make_ocr", return_value=True))
        self.text = self.enterContext(patch("bridge.apple_titles._text", side_effect=read))
        self.enterContext(patch("bridge.apple_titles._smooth_text", side_effect=read))

    async def asyncSetUp(self):
        await self.engine.set_provider_connected("direct_memory", True, degraded=True)
        self.engine.side_lock = "screen"
        await self.engine.observe_tempo_master(1)
        await self.engine.observe_deck_position(1, 0)

    def test_vj_settings_without_left_use_one_but_explicit_off_wins(self):
        from bridge.compatibility import inspect_compatibility
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "config.yaml"
            base = "bridge:\n  read_master_buttons: true\n  read_apple_titles: true\n"
            for extra, expected in [("", 1), ("  auto_left_deck: 0\n", 0), ("  auto_left_deck: 2\n", 2)]:
                f.write_text(base + extra, encoding="utf8")
                self.assertEqual(load_config(f).bridge.auto_left_deck, expected)
            version = load_config(f).bridge.expected_rekordbox_version
            for active in ("7.2.18", "7.3.0", "7.99.0"):
                report = inspect_compatibility(Path(__file__).resolve().parents[1], expected_version=version,
                                               installed_versions=(active,), active_version=active)
                self.assertEqual(report.ready, active != "7.99.0")
            f.write_text(base + "  expected_rekordbox_version: '7.3.0'\n", encoding="utf8")
            self.assertEqual(load_config(f).bridge.expected_rekordbox_version, "7.3.0")
            f.write_text("bridge: {}\n", encoding="utf8")
            self.assertEqual(load_config(f).bridge.auto_left_deck, 0)

    async def test_bridge_watches_both_services_after_start_without_public_lookup(self):
        from bridge.app import build_bridge_app
        config = AppConfig()
        config.bridge.history_fallback_enabled = False
        config.bridge.auto_left_deck = 2
        config.bridge.read_apple_titles = config.bridge.read_master_buttons = True
        for name in ("bridge.app.DirectMemoryProvider", "bridge.app.FileAccessProvider"):
            provider = self.enterContext(patch(name)).return_value
            provider.start, provider.stop = AsyncMock(), AsyncMock()
        for name in ("bridge.auto_sides.AutoSides.listen", "bridge.apple_titles.StartupTitles.run",
                     "server.detection.apple_collection.AppleAccess.run"):
            self.enterContext(patch(name))
        with patch("bridge.app.running_version", return_value="7.3.0"):
            app = build_bridge_app(config)
            async with app.router.lifespan_context(app):
                ctx = app.state.ctx
                self.assertTrue(ctx.streaming.include_spotify)
                self.assertTrue(ctx.title_reader.continuous)
                self.assertEqual(ctx.title_reader.order[1], 2)
                self.assertIsNone(ctx.title_reader.lookup)

    async def test_apple_visible_twice_before_database_import_and_no_preview_guess(self):
        await self.reader.poll()
        self.assertIsNone(self.engine.decks[1].track)
        await self.reader.poll()
        await self.engine.flush_settles()
        self.assertEqual(self.engine.decks[1].track.title, self.title)
        self.assertFalse(self.engine.decks[1].playing)
        self.assertIsNone(self.engine.decks[2].track)

    async def test_mixed_services_change_one_deck_without_replacing_its_partner(self):
        # No catalog or Spotify lookup available. The two headers alone must
        # stay separate, including when the right deck switches services.
        columns = [("apple", "Left song"), ("spotify", "Right song")]

        def crop(hwnd, x, y, w, h):
            side = int(x > 1000)
            service, title = columns[side]
            img = np.zeros((h, w, 4), dtype=np.uint8)
            if w == 16:
                img[:, :, 2 if service == "apple" else 1] = 220
            else:
                img[0, 0, 0] = side
                img[0, 1, 0] = len(title)
            return img

        async def text(ocr, img, factor):
            side = img[0, 0, 0]
            return ("Band A", "Band B")[side] if img.shape[1] == 100 else columns[side][1]

        self.text.side_effect = text
        peers = Cues(Mock())
        peers.room = peers.lineup()
        packets = CuePackets()
        queue = self.engine.bus.subscribe()

        async def poll():
            await self.reader.poll()
            await self.engine.flush_settles()
            while not queue.empty():
                if packet := packets.convert(queue.get_nowait()):
                    peers.receive_guest(2, clean_event(packet))
            return peers.guest(2).loaded

        with patch("bridge.master_indicator._crop", side_effect=crop):
            self.assertEqual(await poll(), {})
            original = {1: ("Band A", "Left song"), 2: ("Band B", "Right song")}
            self.assertEqual(await poll(), original)
            columns[1] = ("apple", "Another right song")
            self.assertEqual(await poll(), original)
            self.assertEqual(await poll(), {1: original[1], 2: ("Band B", "Another right song")})
            self.assertFalse(peers.guest(2).playing)
            self.assertFalse(peers.guest(1).loaded)

    async def test_stream_fallback_is_disabled_for_local_only_reader(self):
        from bridge.apple_titles import LocalTitles
        for self.badge in ("apple", "spotify"):
            self.assertEqual(await read_headers(25, None, (1,), (), None, LocalTitles([])), {})
        self.text.assert_not_awaited()

    async def test_spotify_stale_or_unreachable_candidates_do_not_hide_full_labels(self):
        self.badge = "spotify"
        lookup = Mock()
        for answer in [None, "Unrelated track"]:
            lookup.title.return_value = answer
            result = await read_headers(25, 1, (1,), (), (), lookup=lookup, candidates=("a"*22,))
            self.assertEqual(result, {1: (self.artist, self.title)})
        self.clip = True
        self.assertEqual(await read_headers(25, 1, (1,), (), (), lookup=lookup, candidates=("a"*22,)), {})

    async def test_failed_reads_with_unchanged_pixels_are_retried(self):
        self.badge = "spotify"
        cache = {}
        self.artist = ""
        with patch("bridge.apple_titles.time.monotonic", return_value=10):
            for _ in range(2):
                self.assertEqual(await read_headers(25, 1, (1,), (), (), cache=cache), {})
        self.artist = "New Artist"
        with patch("bridge.apple_titles.time.monotonic", return_value=14):
            result = await read_headers(25, 1, (1,), (), (), cache=cache)
        self.assertEqual(result, {1: (self.artist, self.title)})

    async def test_unconfirmed_mixed_or_truncated_labels_do_not_assign(self):
        for badge in ("apple", "spotify"):
            self.badge = badge
            self.clip = True
            self.assertEqual(await read_headers(25, 1, (1,), (), ()), {})
            self.clip = False
            self.text.side_effect = [self.title, self.artist, "Another song", self.artist]
            self.assertEqual(await read_headers(25, 1, (1,), (), ()), {})
            self.text.side_effect = None
            self.text.return_value = ""
        self.engine.side_lock = "pending"
        with patch("bridge.apple_titles.scan_headers") as scan:
            await self.reader.poll()
            scan.assert_not_called()

    async def test_late_name_needs_fresh_motion_then_reaches_correct_dj(self):
        engine = self.engine
        await engine.place_named_track(1, "Old Artist", "Old Song")
        await engine.flush_settles()
        for p in (10, 10.1, 10.2):
            await engine.observe_deck_position(1, p)
        self.assertTrue(engine.decks[1].playing)
        peers = Cues(Mock())
        peers.room = peers.lineup()
        packets = CuePackets()
        queue = engine.bus.subscribe()

        def forward():
            while not queue.empty():
                packet = packets.convert(queue.get_nowait())
                if packet:
                    peers.receive_guest(2, clean_event(packet))

        peers.receive_guest(2, clean_event(packets.convert(dict(type="bridge_snapshot", **engine.snapshot()))))
        peers.receive_guest(1, dict(type="deck_track_loaded", deck=1, track={"artist":"DJ1","title":"Other"}))
        self.source.tracks = {"a": (self.artist, self.title)}
        await engine.observe_apple_track(self.artist, self.title, source="apple_access")
        await self.reader.poll()
        self.assertEqual(engine.decks[1].track.title, "Old Song")
        await self.reader.poll()
        await engine.flush_settles()
        forward()
        row = peers.roster()[1]
        self.assertIsNone(row["waiting"])
        self.assertEqual(row["tracks"][0]["title"], self.title)
        self.assertFalse(row["tracks"][0]["playing"])
        await engine.observe_deck_position(1, 10.3)
        forward()
        self.assertTrue(peers.roster()[1]["tracks"][0]["playing"])
        self.assertEqual(peers.roster()[0]["tracks"][0]["title"], "Other")

    async def test_invalidated_master_withdraws_stale_label_from_sender(self):
        await self.engine.place_named_track(1, "Band", "Old")
        await self.engine.flush_settles()
        queue = self.engine.bus.subscribe()
        await self.engine.observe_tempo_master(1, force=True, reset_identity=True)
        events = []
        while not queue.empty():
            events.append(queue.get_nowait()["type"])
        self.assertIn("deck_track_cleared", events)

    async def test_delayed_read_after_a_pause_never_generates_play_on_its_own(self):
        engine = self.engine
        for p in (.1, .2, .3):
            await engine.observe_deck_position(1, p)
        await engine.place_named_track(1, self.artist, self.title, origin="Deck display")
        await engine.flush_settles()
        self.assertFalse(engine.decks[1].playing)
        engine._last_progress_at[1] -= 1
        await engine.observe_deck_position(1, .4)
        self.assertFalse(engine.decks[1].playing)
        await engine.observe_deck_position(1, .5)
        self.assertTrue(engine.decks[1].playing)

    async def test_same_track_can_be_waiting_on_one_dj_and_loaded_on_another(self):
        cues = Cues(Mock())
        cues.room = cues.lineup()
        hint = {"artist": self.artist, "title": self.title}
        for n in (1, 2):
            cues.receive_guest(n, {"type":"prepare", "prepared_track":hint})
        cues.receive_guest(1, {"type":"deck_track_loaded", "deck":2, "track":hint})
        self.assertIsNone(cues.guest(1).waiting)
        cues.receive_guest(1, {"type":"prepare", "prepared_track":hint})
        self.assertIsNone(cues.roster()[0]["waiting"])
        self.assertEqual(cues.roster()[1]["waiting"], hint)
        self.assertFalse(cues.roster()[1]["tracks"])

    async def test_sender_forwards_new_stream_title_then_play_without_stale_hint(self):
        from server.assist.portable_dj import stream_bridge
        from server.assist.room import PATH, authenticate, parse
        import websockets

        engine = self.engine
        guests = Cues(Mock())
        room = guests.room = guests.lineup()
        room.issue("stream-check")
        ctx = SimpleNamespace(engine=engine, bus=engine.bus, title_reader=self.reader)

        async def wait_for(predicate):
            for _ in range(200):
                row = guests.roster()[1]
                if predicate(row):
                    return row
                await asyncio.sleep(.01)
            self.fail("Sender did not update the VJ")

        async with room.listen() as port:
            async with websockets.connect(f"ws://127.0.0.1:{port}{PATH}") as ws:
                send = await authenticate(ws, parse(room.seats[1].code)[1])
                task = asyncio.create_task(stream_bridge(ctx, send, hint_delay=.04))
                try:
                    await wait_for(lambda row: guests.guest(2).master == 1)
                    for i, badge in enumerate(("apple", "spotify")):
                        self.badge, self.title = badge, f"Single {i+1}"
                        await engine.observe_apple_track(self.artist, self.title, source=badge+"_import")
                        await wait_for(lambda row: row["waiting"] and row["waiting"]["title"] == self.title)
                        await self.reader.poll()
                        await self.reader.poll()
                        await engine.flush_settles()
                        row = await wait_for(lambda row: row["tracks"] and row["tracks"][0]["title"] == self.title)
                        self.assertIsNone(row["waiting"])
                        self.assertFalse(row["tracks"][0]["playing"])
                        for pos in (1, 1.1, 1.2, 1.3):
                            await engine.observe_deck_position(1, pos+i*2)
                        await wait_for(lambda row: row["tracks"][0]["playing"])
                        self.assertFalse(guests.roster()[0]["tracks"])
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
