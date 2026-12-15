import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from bridge.auto_sides import AutoSides
from bridge.master_indicator import detect
from bridge.core.event_bus import EventBus
from bridge.core.event_engine import EventEngine
from server.realtime.flx4 import FaderInput


class IndicatorTests(unittest.TestCase):
    def test_both_button_frames_and_captions_required(self):
        def frame(left, blue):
            a = np.zeros((164, 159, 4), np.uint8)
            x = 27 if left else 82
            a[[75,87], x:x+68, :3] = (220,130,30) if blue else (100,100,100)
            a[78:85, x+14:x+54:2, :3] = 255
            return a
        self.assertEqual(detect(frame(True, True), frame(False, False)), 1)
        self.assertEqual(detect(frame(True, False), frame(False, True)), 2)
        self.assertIsNone(detect(frame(True, True), frame(False, True)))
        self.assertIsNone(detect(frame(True, False), frame(False, False)))
        right = frame(False, True)
        right[76:87] = 0
        self.assertIsNone(detect(frame(True, False), right))

    def test_play_note_is_not_a_fader_or_release(self):
        f = FaderInput()
        for status in (0x90, 0x91):
            f._message(None, 0x3C3, 0, status | (11 << 8) | (127 << 16), 0)
            self.assertEqual(f.play_presses[-1][1], status - 0x90 + 1)
        last = f.play_presses[-1]
        for data in (0x000b90, 0x7f0e90, 0x7f0b92, 0x7f0b80):
            f._message(None, 0x3C3, 0, data, 0)
        self.assertEqual(last, f.play_presses[-1])
        self.assertEqual(f.levels, [None, None])


@unittest.skipUnless(sys.platform == "win32", "Windows deck link")
class AutoSidesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from bridge.providers.direct_memory import _Discovered
        self.engine = EventEngine(EventBus(), decks=2, settle_seconds=0)
        self.state = _Discovered(pid=1, candidates=frozenset([11,22]), pointer_slots=[],
                                 quorum=1, frames_offset=0, seconds_offset=0, deck_blocks=[11])
        self.provider = SimpleNamespace(_state=self.state, _current_master_block=11, _new_master_block=None)
        self.auto = AutoSides(self.engine, 2, True, 8765)
        await self.engine.observe_tempo_master(1)

    async def sample(self, side, n=1):
        with patch("bridge.master_indicator.read_side", return_value=side):
            for _ in range(n):
                self.auto.next_check = 0
                await self.auto.tick(self.provider, 11, {11: 0})

    async def test_left_first_then_new_partner_and_master_changes(self):
        await self.engine.place_named_track(1, "artist", "first")
        await self.engine.flush_settles()
        await self.sample(1, 4)
        self.assertEqual(self.engine.snapshot()["side_lock"], "screen")
        self.assertEqual(self.engine.decks[2].track.title, "first")
        self.assertEqual(self.engine.tempo_master_deck, 2)
        self.assertEqual(self.state.adopt(22), 1)
        self.provider._current_master_block = 22
        await self.engine.observe_tempo_master(1)
        with patch("bridge.master_indicator.read_side", side_effect=AssertionError) as read:
            await self.auto.tick(self.provider, 22, {11: 1,22: 1})
            read.assert_not_called()
        self.assertEqual(self.state.numbers(), {11: 2,22: 1})

    async def test_right_first_and_process_change(self):
        await self.sample(2, 4)
        self.assertEqual(self.state.deck_of(11), 1)
        self.assertEqual(self.state.adopt(22), 2)
        self.auto.begin(self.state)
        self.assertEqual(self.engine.side_lock, "screen")
        self.state.pid = 2
        self.auto.begin(self.state)
        self.assertEqual(self.engine.side_lock, "pending")

    async def test_return_of_only_a_reservation_cannot_restore_a_lock(self):
        self.state.keep_blocks({22: 2})
        self.state._unconfirmed.add(22)
        await self.sample(2, 4)
        self.assertEqual(self.engine.side_lock, "screen")
        self.state._unconfirmed = {11}
        self.auto.begin(self.state)
        self.assertEqual(self.engine.side_lock, "pending")
        await self.sample(1, 4)
        self.assertEqual(self.engine.side_lock, "pending")

    async def test_ambiguous_and_manual(self):
        await self.sample(1, 3)
        await self.sample(None)
        await self.sample(2, 3)
        self.assertEqual(self.engine.side_lock, "pending")
        await self.auto.finish(self.state, "manual")
        await self.sample(1, 6)
        self.assertEqual(self.engine.side_lock, "manual")

    async def test_conflict_waits_for_manual(self):
        now = time.monotonic()
        self.auto.presses.append((now-.6, 1))
        self.engine._deck_started_at[1] = now-.45
        self.engine._deck_moving[1] = True
        self.engine._last_progress_at[1] = now
        await self.sample(2, 5)
        self.assertEqual(self.engine.side_lock, "conflict")
        self.assertEqual(self.state.deck_of(11), 1)
        await self.auto.finish(self.state, "manual")
        self.assertEqual(self.engine.side_lock, "manual")

    async def test_play_only_with_recent_unique_start(self):
        self.auto.screen = False
        now = time.monotonic()
        self.auto.presses.append((now-.62, 1))
        await self.sample(None)
        self.assertEqual(self.engine.side_lock, "pending")
        self.engine._deck_started_at = {1:now-.48, 2:now-.42}
        self.engine._deck_moving[1] = True
        self.engine._last_progress_at[1] = now
        await self.sample(None)
        self.assertEqual(self.engine.side_lock, "pending")
        del self.engine._deck_started_at[2]
        await self.sample(None)
        self.assertEqual(self.engine.side_lock, "midi")
        self.assertEqual(self.state.deck_of(11), 2)
