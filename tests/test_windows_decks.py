import asyncio
import os
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge.apple_titles import LocalTitles, _retry_local
from bridge.providers.file_access import FileAccessProvider
from bridge.open_tracks import Snapshot, TrackFiles
from server.assist.app import Console
from server.assist.midi import MidiInput, FLX4
from server.assist import dj
from server.assist.pulse_mappings import PulseMappings
from server.assist.windows_decks import AutoDeckTitles, WindowsDecks, mapping
from server.config import AppConfig


LEFT = ("Group", "Track A")
RIGHT = ("Singer", "Track B")
NEXT = ("Solo", "Track C")
HEADERS = {1: (17, 1, 10), 2: (17, 2, 20)}
CHANGED = {1: HEADERS[1], 2: (17, 3, 30)}


class AutoDeckTitleTests(unittest.TestCase):
    row = ("あいうえお", "Winter I Song【Northern Lights Season 2】")
    seen = "Winter l Song【Northern Lights Season 2】"

    def test_bootstrap_uses_open_file_credit_not_noisy_artist_ocr(self):
        local = AutoDeckTitles([self.row, LEFT])
        local.owned = {self.row, LEFT}
        self.assertEqual(local.open_title([(self.seen,"bad caption"), (self.seen,"")]), self.row)
        self.assertIsNone(local.open_title([(self.seen,""), (LEFT[1],LEFT[0])]))
        self.assertIsNone(local.open_title([(self.seen.replace("2","3"),"")]*2))


    def test_snapshot_requires_verified_partner_and_unique_new_path(self):
        before = Snapshot(17, {"A":LEFT, "B":RIGHT})
        now = Snapshot(17, {"A":LEFT, "C":NEXT}, {"B"}, {"C"})
        self.assertEqual(now.replacement(before, LEFT), NEXT)
        self.assertIsNone(now.replacement(before, RIGHT))
        self.assertIsNone(now.replacement(Snapshot(99, before.held), LEFT))
        now.closed.clear()
        self.assertIsNone(now.replacement(before, LEFT))
        now.held["B"] = RIGHT
        self.assertEqual(now.replacement(before, LEFT), NEXT)
        bound = now.bind({1:LEFT,2:NEXT})
        self.assertEqual(bound.retained, {"B"})
        self.assertIsNone(now.replacement(bound, LEFT))
        now.fresh.clear()
        self.assertIsNone(now.replacement(before, LEFT))
        now.fresh.update(("C","D"))
        now.held["D"] = ("Other","Other")
        self.assertIsNone(now.replacement(before, LEFT))

    def test_only_verified_file_users_count_and_no_change_to_audio(self):
        files = TrackFiles({r"C:\songs\a.mp3": LEFT, r"C:\songs\b.mp3": RIGHT,
                            r"C:\songs\c.mp3": NEXT}, query=lambda path,pid:
                            True if path.endswith("a.mp3") else False if path.endswith("b.mp3") else None)
        with patch("bridge.open_tracks.os.stat") as stat:
            stat.return_value.st_atime_ns = 1000
            stat.return_value.st_atime = 0
            sample = files.read(17, HEADERS, None, set())
        self.assertEqual(list(sample.held.values()), [LEFT])
        self.assertEqual(sample.closed, {r"C:\songs\b.mp3"})
        self.assertEqual(sample.fresh, set())

    def test_punctuation_and_ocr_zero_before_op_number(self):
        marked = ("Singer", "テストの曲!【番組！OP1】")
        plain = ("Singer", "テストの曲【番組！OP1】")
        second = ("Singer", "テストの曲!【番組！OP2】")
        heard = {marked}
        local = AutoDeckTitles([plain, marked, second], lambda options: heard & options)
        reads = [("テストの曲！【番組 ! 0 P 1】", "Singer")] * 2
        self.assertEqual(local.confirmed_title(reads, None), marked)
        self.assertIsNone(local.confirmed_title(reads, plain))
        self.assertIsNone(local.confirmed_title([(plain[1], "Singer")]*2, None))
        self.assertIsNone(local.confirmed_title([reads[0], (plain[1], "Singer")], None))
        self.assertEqual(local.confirmed_title([(second[1], "Singer")]*2, None), second)
        heard.add(plain)
        self.assertIsNone(local.confirmed_title(reads, None))
        heard.clear()
        self.assertEqual(local.confirmed_title(reads, None), marked)
        self.assertIsNone(local.confirmed_title([(plain[1], "Singer")]*2, None))
        self.assertEqual(local.confirmed_title([(plain[1], "Singer")]*2, plain), plain)

    def test_recent_reads_ignore_stale_future_missing_and_unrelated_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider = FileAccessProvider(None, AppConfig())
            for i, (pair, timestamp) in enumerate(((LEFT, 999), (RIGHT, 900), (NEXT, 1001))):
                path = Path(tmp) / str(i)
                path.touch()
                os.utime(path, (timestamp, timestamp))
                provider._by_path[str(path)] = pair
            provider._by_path[str(Path(tmp) / "missing")] = RIGHT
            with patch("bridge.providers.file_access.time.time", return_value=1000):
                self.assertEqual(provider.recent_local_reads({LEFT, RIGHT, NEXT}), {LEFT})
                self.assertFalse(provider.recent_local_reads({RIGHT, NEXT}))

    def test_late_playback_activity_still_requires_two_corresponding_titles(self):
        local = AutoDeckTitles([self.row], lambda candidates: set(candidates))
        reads = [(self.seen, ""), (self.seen.replace("Northern", "Nrthern"), "")]
        self.assertEqual(local.from_display(reads), self.row)
        self.assertIsNone(local.from_display([reads[0], ("unrelated", "")]))
        self.assertIsNone(local.from_display([(self.seen.replace("2", "1"), "")] * 2))

    def test_two_glyph_errors_with_unique_long_title_and_two_credits(self):
        local = AutoDeckTitles([self.row, (self.row[0], "Other【Northern Lights Season 2】")])
        reads = [(self.seen, "さいうえお"), (self.seen, "さあいうえお")]
        self.assertEqual(local.from_display(reads), self.row)
        self.assertIsNone(local.from_display([reads[0], (self.seen, "12345")]))
        self.assertIsNone(local.from_display([reads[0], (self.seen, "")]))
        self.assertIsNone(local.from_display([reads[0], (self.seen+"x", reads[1][1])]))

    def test_nearby_unmapped_edition_prevents_guess(self):
        reads = [(self.seen, "さいうえお")] * 2
        for other in [(self.row[0], self.row[1].replace("2", "3")),
                      ("Another", self.row[1]), (self.row[0], self.seen)]:
            local = AutoDeckTitles([self.row, other])
            self.assertIsNone(local.corroborate(reads))
            self.assertIsNone(local.corroborate(reads, self.row))

    def test_numeric_change_and_different_file_rejected(self):
        local = AutoDeckTitles([self.row])
        self.assertIsNone(local.corroborate([(self.seen.replace("2","3"), self.row[0])]*2))
        self.assertIsNone(local.corroborate([(self.seen, self.row[0])]*2, NEXT))

    def test_timed_load_still_needs_visible_title_support(self):
        local = AutoDeckTitles([self.row])
        reads = [(self.seen, ""), (self.seen.replace("Northern", "Nrthern"), "")]
        self.assertEqual(local.confirm_load(reads, self.row), self.row)
        self.assertIsNone(local.corroborate(reads))
        self.assertIsNone(local.confirm_load([("Another unrelated song", "")]*2, self.row))


class DeckTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = AppConfig()
        config.resolve_path = lambda name: root / name
        self.desk = desk = Console(config)
        desk.fader_mode = "vertical"
        desk.cues.mode = "test"
        self.decks = desk.windows_decks = WindowsDecks(desk)
        desk.cues.faders = dict(status="connected", left=0, right=127)
        desk.videos = {"left.mp4": "", "right.mp4": "", "other.mp4": ""}
        desk.library.saved_videos(LEFT, {"path": str(desk.folder / "left.mp4")})
        desk.library.saved_videos(NEXT, {"path": str(desk.folder / "other.mp4")})
        (root / "mapping.json").write_text(json.dumps({"track": dict(
            artist=RIGHT[0], title=RIGHT[1], type="youtube", video_id="12345678901")}))
        desk.pulse = PulseMappings(root)
        config.youtube.enabled = True

    async def asyncTearDown(self):
        # LOAD starts background SQLite lookups. Close all worker handles
        # before TemporaryDirectory attempts to unlink the Windows DB.
        await asyncio.gather(*self.desk.cues.jobs.values())
        await asyncio.get_running_loop().shutdown_default_executor()

    def load(self):
        self.decks.observe(HEADERS)
        for _ in range(2):
            self.decks.commit(HEADERS, {1: LEFT, 2: RIGHT})
            self.decks.resolve()

    async def test_play_gates_only_pressed_deck_even_with_open_faders(self):
        self.decks.wait_for_play = True
        self.load()
        self.desk.cues.faders.update(left=127, right=127)
        self.assertFalse(self.desk.mix()["sources"])
        self.assertEqual(set(self.desk.mix()["cued"]), {"1","2"})
        self.assertIn("PLAY 待ち", self.decks.display()["1"])
        self.decks.press(2, time.monotonic())
        self.decks.observe(HEADERS)
        self.decks.release_ready()
        self.assertEqual(set(self.desk.mix()["sources"]), {"2"})
        self.assertEqual(set(self.desk.mix()["cued"]), {"1"})
        first = self.desk.mix()["sources"]["2"]
        self.decks.press(2, time.monotonic())
        self.decks.observe(HEADERS)
        self.decks.release_ready()
        self.assertIs(first, self.desk.mix()["sources"]["2"])
        self.decks.observe(CHANGED)
        for _ in range(2):
            self.decks.commit(CHANGED, {2:NEXT})
            self.decks.resolve()
        self.decks.release_ready()
        self.assertFalse(self.desk.mix()["sources"])
        self.assertEqual(self.desk.mix()["cued"]["2"]["video"], "other.mp4")

    async def test_press_during_file_lookup_is_not_lost_or_carried_into_another_load(self):
        self.decks.wait_for_play = True
        self.load()
        self.decks.observe(CHANGED)
        self.decks.press(2, time.monotonic())
        self.decks.observe(CHANGED)
        self.decks.release_ready()
        self.assertFalse(self.desk.mix()["sources"])
        for _ in range(2):
            self.decks.commit(CHANGED,{2:NEXT})
            self.decks.resolve()
        self.decks.release_ready()
        self.assertEqual(list(self.desk.mix()["sources"]),["2"])
        self.decks.observe(HEADERS)
        self.load()
        self.assertFalse(self.desk.mix()["sources"])
        self.decks.press(1, time.monotonic()-10)
        self.decks.release_ready()
        self.assertFalse(self.desk.mix()["sources"])

    async def test_midi_play_is_local_and_delivered_without_fader_change(self):
        self.load()
        reader = MidiInput(profile={})
        reader.name, reader.controls, reader.status = "DDJ-FLX4", FLX4, "connected"
        reader.poll = lambda: None
        def message(status, control, value):
            reader._message(None,0x3C3,None,status|(control<<8)|(value<<16),0)
        for status,note,velocity in [(0x90,11,0),(0x80,11,127),(0x92,11,127),
                                     (0x90,12,127),(0xb0,19,127)]:
            message(status,note,velocity)
        self.assertFalse(reader.play_presses)
        self.assertEqual(reader.levels[0],127)
        packets=[]
        async def send(data):
            packets.append(data)
            message(0x91,11,127)
        with patch.object(dj,"MidiInput",return_value=reader):
            job=asyncio.create_task(dj.faders(send,self.decks))
            try:
                for _ in range(40):
                    if self.decks.pending_play: break
                    await asyncio.sleep(.01)
                self.assertTrue(self.decks.wait_for_play)
                self.assertEqual(list(self.decks.pending_play), [2])
                self.assertEqual(len(packets),1)
                self.assertEqual(set(packets[0]),{"type","status","left","right","cross"})
            finally:
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)

    async def test_silence_and_hold_do_not_release_unplayed_deck(self):
        self.load()
        self.decks.wait_for_play=True
        self.desk.idle=True
        self.assertIsNone(self.desk.mix()["levels"])
        self.assertFalse(self.desk.mix()["sources"])
        self.desk.frozen_mix=self.desk.mix()
        self.desk.held=True
        self.decks.press(1,time.monotonic())
        self.decks.observe(HEADERS)
        self.decks.release_ready()
        self.assertFalse(self.desk.mix()["sources"])
        self.desk.held=self.desk.idle=False
        self.assertEqual(set(self.desk.mix()["sources"]),{"1"})

    async def test_one_changed_deck_replaces_file_twice_with_zero_ocr_calls(self):
        self.load()
        self.decks.baseline = Snapshot(17, {"A":LEFT, "B":RIGHT})
        local = AutoDeckTitles([LEFT, RIGHT, NEXT])
        with (patch.object(self.decks,"files") as files,
              patch("server.assist.windows_decks.capture",return_value=(17,CHANGED)),
              patch("server.assist.windows_decks.scan_headers",side_effect=AssertionError("unexpected OCR"))):
            files.read.return_value = Snapshot(17, {"A":LEFT, "B":RIGHT, "C":NEXT}, fresh={"C"})
            await self.decks.poll(local)
            self.assertNotIn(2,self.desk.cues.loaded)
            await self.decks.poll(local)
            self.assertEqual(self.desk.cues.loaded,{1:LEFT,2:NEXT})
            self.assertEqual(self.decks.methods[2],"ファイル切替")
            self.assertEqual(self.desk.mix()["sources"]["2"]["video"],"other.mp4")
            self.assertEqual(self.decks.baseline.retained, {"B"})

    async def test_file_swap_during_detection_discards_stale_result(self):
        self.load()
        self.decks.baseline = Snapshot(17, {"A":LEFT, "B":RIGHT})
        with (patch.object(self.decks,"files") as files,
              patch("server.assist.windows_decks.capture",
                    side_effect=[(17,CHANGED), (17,HEADERS)]),
              patch("server.assist.windows_decks.scan_headers",side_effect=AssertionError("unexpected OCR"))):
            files.read.return_value = Snapshot(17, {"A":LEFT, "C":NEXT}, {"B"}, {"C"})
            await self.decks.poll(AutoDeckTitles([LEFT,RIGHT,NEXT]))
            self.assertNotIn(2,self.desk.cues.loaded)
            self.assertFalse(self.decks.previous)

    async def test_change_with_fader_up_removes_only_old_side_before_ocr(self):
        self.load()
        self.assertEqual(self.desk.mix()["levels"], [0, 1])
        left = self.desk.mix()["sources"]["1"]
        self.assertEqual(self.desk.mix()["sources"]["2"]["remote"]["id"], "12345678901")
        self.decks.observe(CHANGED)
        self.assertEqual(self.desk.mix()["sources"], {"1": left})
        self.decks.commit(HEADERS, {2: RIGHT})
        self.decks.commit(CHANGED, {2: NEXT})
        self.assertNotIn(2, self.desk.cues.loaded)
        self.decks.commit(CHANGED, {2: NEXT})
        self.decks.resolve()
        self.assertEqual(self.desk.mix()["sources"]["2"]["video"], "other.mp4")
        self.assertIs(self.desk.mix()["sources"]["1"], left)

    async def test_recent_file_needs_unique_single_side_change(self):
        self.load()
        await self.decks.observe_history_track(*NEXT)
        self.assertIsNone(self.decks.recent_load())
        self.decks.observe(CHANGED)
        self.assertEqual(self.decks.recent_load(), NEXT)
        self.decks.observe({1: HEADERS[1], 2: (17, 3, 31)})
        self.assertEqual(self.decks.recent_load(), NEXT)
        await self.decks.observe_history_track(*RIGHT)
        self.assertIsNone(self.decks.recent_load())
        self.decks.observe({1: (17, 3, 8), 2: (17, 4, 7)})
        self.assertIsNone(self.decks.recent_load())

    async def test_stale_display_and_manual_clear(self):
        self.load()
        self.decks.manual.add(2)
        self.desk.cues.assigned.pop(2)
        self.desk.mapping_revision += 1
        self.decks.resolve()
        self.assertNotIn(2, self.desk.cues.assigned)
        self.decks.last_seen -= 10
        self.assertFalse(self.desk.mix()["sources"])

    def test_prefer_exact_vj_over_pulse_and_pulse_over_alias(self):
        saved = self.desk.library.saved_videos
        saved(("Singer", "TrackB"), {"path":str(self.desk.folder / "other.mp4")})
        self.assertIn("BLITZ PULSE", mapping(self.desk, RIGHT)[1])
        saved(RIGHT, {"path":str(self.desk.folder / "right.mp4")})
        self.assertEqual(mapping(self.desk, RIGHT)[0]["video"], "right.mp4")
        saved(RIGHT, {"path":str(self.desk.folder / "other.mp4")})
        self.assertIsNone(mapping(self.desk, RIGHT)[0])

    def test_no_prefix_or_disabled_take(self):
        self.assertIsNone(mapping(self.desk, ("Singer", "Track B remix"))[0])
        self.desk.config.youtube.enabled = False
        self.assertIsNone(mapping(self.desk, RIGHT)[0])

    async def test_missing_short_credit_and_lost_letters_inside_tag(self):
        row = ("Abc", "Alpha【LONG EXAMPLE SECOND TAG】")
        title = "Alpha【LG EXAMPLE SECOND TAG】"
        index = LocalTitles([row])
        with patch("bridge.apple_titles._smooth_text", side_effect=[title, "Abc", title, ""]):
            result = await _retry_local(None, None, None, index, False, None,
                                        ((title, ""), (title, "Abc")))
        self.assertEqual(result, row)
        self.assertIsNone(index.from_display([(title, "Abc"), (title, "Xyz")]))

    def test_load_can_supply_credit_but_cannot_guess_a_version(self):
        row = ("Abc", "Alpha【LONG EXAMPLE SECOND TAG】")
        reads = [("Alpha【LG EXAMPLE SECOND TAG】", "")] * 2
        self.assertEqual(LocalTitles([row]).confirm_load(reads, row), row)
        index = LocalTitles([row, ("Abc", "Alpha【LONG EXAMPLE THIRD TAG】")])
        self.assertIsNone(index.confirm_load(reads, row))
        self.assertIsNone(LocalTitles([row]).confirm_load([("Other", "")]*2, row))
