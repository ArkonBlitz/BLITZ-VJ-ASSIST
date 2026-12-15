import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bridge.apple_titles import identify, StartupTitles
from bridge.core.event_bus import EventBus
from bridge.core.event_engine import EventEngine

LEFT = ("MAHO堂", "おジャ魔女カーニバル!!")
RIGHT = ("DREAMS COME TRUE", "大阪LOVER")


class AppleTitlesTests(unittest.IsolatedAsyncioTestCase):
    def test_unverified_screen_labels_are_rejected(self):
        from bridge.apple_titles import display_pair
        self.assertEqual(display_pair("夜 の 星","Band","夜の星","Band"),("Band","夜 の 星"))
        self.assertIsNone(display_pair("Song","Band","Song","Other"))
        self.assertIsNone(display_pair("Song","Band","Wrong","Band"))
        for text in ("", "Album…", "$A7:v1:dummy", "$ A7 : v1 : dummy", "https://invalid.test"):
            self.assertIsNone(display_pair(text,"Band",text,"Band"))

    async def test_spotify_visible_pair_without_database_labels(self):
        import numpy as np
        from bridge.apple_titles import LocalTitles
        from server.assist.dj import compact
        from server.assist.room import clean_event
        rows={"spotify:1":("$A7:v1:dummy-artist","$A7:v1:dummy-title")}
        reader=StartupTitles(self.provider,self.engine,SimpleNamespace(tracks=rows),1,continuous=True)
        reader.local=LocalTitles([])
        def crop(hwnd,x,y,w,h):
            pixels=np.zeros((h,w,4),dtype=np.uint8)
            if w==16 and x>1000:
                pixels[:,:,1]=190
            elif w>16:
                pixels[:,1:5,:3]=255
            return pixels
        async def text(ocr,image,factor):
            return "Artist" if image.shape[1]==100 else "New track"
        with patch("bridge.master_indicator.locate",return_value=(1,42,2400,280,1)), \
             patch("bridge.master_indicator._crop",side_effect=crop), \
             patch("bridge.apple_titles.make_ocr",return_value=True), \
             patch("bridge.apple_titles._text",side_effect=text):
            await reader.poll()
            self.assertIsNone(self.engine.decks[2].track)
            await reader.poll()
            await self.engine.flush_settles()
            event=clean_event(compact({"type":"bridge_snapshot",**self.engine.snapshot()}))
            self.assertIsNone(event["decks"]["1"])
            self.assertEqual(event["decks"]["2"],{"artist":"Artist","title":"New track"})
            self.assertNotIn("$A7",str(event))
            self.assertFalse(event["playing"])

    async def test_new_spotify_load_replaces_stale_playing_label_on_one_side(self):
        import numpy as np
        from bridge.apple_titles import LocalTitles
        from server.assist.dj import compact
        from server.assist.room import clean_event
        left, right = "a"*22, "b"*22
        source = SimpleNamespace(tracks={}, resolve_spotify=True, spotify_candidates=(left,))
        reader = StartupTitles(self.provider, self.engine, source, 1, continuous=True)
        reader.local = LocalTitles([])
        def crop(hwnd, x, y, w, h):
            img = np.zeros((h, w, 4), dtype=np.uint8)
            if w == 16:
                img[:, :, 1] = 190
            elif x > 1000 and right in source.spotify_candidates:
                img[0, 0, 0] = 1
            return img
        async def read(ocr, img, factor):
            if img[0, 0, 0]:
                return "NEEDY GIRL .." if img.shape[1] == 100 else "INTERNET YAMERO"
            return "いきものがかり" if img.shape[1] == 100 else "ブルーバード"
        with patch("bridge.master_indicator.locate", return_value=(1, 42, 2400, 280, 1)), \
             patch("bridge.master_indicator._crop", side_effect=crop), \
             patch("bridge.apple_titles.make_ocr", return_value=True), \
             patch("bridge.apple_titles._text", side_effect=read), \
             patch("bridge.apple_titles._smooth_text", side_effect=read), \
             patch.object(reader.lookup, "title", side_effect={left:"ブルーバード", right:"INTERNET YAMERO"}.get):
            await reader.poll()
            await reader.poll()
            await self.engine.flush_settles()
            self.engine.decks[2].playing = True
            source.spotify_candidates = (right,)
            await reader.poll()
            self.assertEqual(self.engine.decks[2].track.title, "ブルーバード")
            await reader.poll()
            await self.engine.flush_settles()
            event = clean_event(compact({"type":"bridge_snapshot", **self.engine.snapshot()}))
            self.assertEqual(event["decks"]["1"]["title"], "ブルーバード")
            self.assertEqual(event["decks"]["2"], {"artist":"NEEDY GIRL…","title":"INTERNET YAMERO"})
            self.assertFalse(reader.needs_input)
            self.assertNotIn(right, str(event))

    async def test_stopped_reload_resolves_unplaced_file_only_on_changed_header(self):
        import numpy as np
        from bridge.apple_titles import LocalTitles
        from bridge.core.event_engine import SOURCE_LOAD
        from server.assist.dj import compact
        engine = self.engine
        await engine.set_provider_connected("file_access", True)
        reader = StartupTitles(self.provider, engine, SimpleNamespace(tracks={}), 1, continuous=True)
        first = ("Band", "Original")
        second = ("fripSide", "eternal pain")
        third = ("Band", "New import")
        reader.local = LocalTitles([first, second, RIGHT])
        left = first
        def crop(hwnd, x, y, w, h):
            img = np.zeros((h, w, 4), dtype=np.uint8)
            if w > 16:
                img[0, 0, 0] = 3 if x > 1000 else (first, second, third).index(left)
            return img
        async def smooth(ocr, img, factor):
            pair = (first, second, third, RIGHT)[img[0, 0, 0]]
            return pair[0] if img.shape[1] == 100 else pair[1]
        async def fast(ocr, img, factor):
            result = await smooth(ocr, img, factor)
            return "etemal pain" if result == second[1] else result
        async def settle():
            await reader.poll()
            await reader.poll()
            await engine.flush_settles()
        with patch("bridge.master_indicator.locate", return_value=(1, 42, 2400, 280, 1)), \
             patch("bridge.master_indicator._crop", side_effect=crop), \
             patch("bridge.apple_titles.make_ocr", return_value=True), \
             patch("bridge.apple_titles._text", side_effect=fast), \
             patch("bridge.apple_titles._smooth_text", side_effect=smooth):
            await settle()
            for pair in (second, third):
                previous = engine.decks[1].track
                await engine.observe_history_track(*pair, source=SOURCE_LOAD)
                await settle()  # A browser preview leaves both labels untouched.
                self.assertEqual(engine._prepared_track, pair)
                self.assertIs(engine.decks[1].track, previous)
                left = pair
                await reader.poll()
                self.assertIs(engine.decks[1].track, previous)
                await reader.poll()
                await engine.flush_settles()
                packet = compact({"type":"bridge_snapshot", **engine.snapshot()})
                self.assertEqual(packet["decks"]["1"], {"artist":pair[0], "title":pair[1]})
                self.assertEqual(packet["decks"]["2"]["title"], RIGHT[1])
                self.assertIsNone(engine._prepared_track)
                self.assertFalse(packet["playing"])

    async def test_stationary_retry_rejects_conflicting_deck_labels(self):
        from bridge.apple_titles import LocalTitles, _retry_local
        index = LocalTitles([LEFT, RIGHT])
        with patch("bridge.apple_titles._smooth_text",
                   side_effect=[LEFT[1], LEFT[0], RIGHT[1], RIGHT[0]]):
            self.assertIsNone(await _retry_local(None, None, None, index, False, RIGHT))

    def test_unique_title_with_truncated_credit_and_preview_guards(self):
        from bridge.apple_titles import LocalTitles
        track = ("Ado（ウタ from ONE PIECE FILM RED）", "私は最強【劇場版 ONE PIECE FILM RED 挿入歌】")
        other = ("Cover", track[1])
        index = LocalTitles([track])
        readings = [(track[1], "A 面"), (track[1], "Ado( ウ タ from . ~")]
        self.assertEqual(index.confirmed_title(readings, None), track)
        self.assertEqual(index.confirmed_title([readings[0]]*2, track), track)
        self.assertIsNone(index.confirmed_title([readings[0]]*2, LEFT))
        self.assertIsNone(index.confirmed_title(readings[:1], track))
        self.assertIsNone(LocalTitles([track, other]).confirmed_title(readings, track))

    async def test_manual_pin_survives_preview_but_releases_on_stationary_header_change(self):
        task = StartupTitles(self.provider, self.engine, SimpleNamespace(tracks={}), 1, continuous=True)
        task.session = 42
        await self.engine.place_named_track(1, *LEFT)
        await self.engine.flush_settles()
        task.cache[1] = ((1, 2, 0, False, 0, 0, None), RIGHT, True, 0)
        task.pin(1, *LEFT)
        with patch("bridge.apple_titles.scan_headers", side_effect=lambda *_: {1:RIGHT}):
            task.cache[1] = ((1, 2, 0, False, 0, 0, RIGHT), RIGHT, True, 0)
            await task.poll()
            await task.poll()
            await self.engine.flush_settles()
            self.assertEqual(self.engine.decks[1].track.title, LEFT[1])
            task.cache[1] = ((3, 4, 0, False, 0, 0, RIGHT), RIGHT, True, 0)
            await task.poll()
            await task.poll()
            await self.engine.flush_settles()
            self.assertEqual(self.engine.decks[1].track.title, RIGHT[1])

    @unittest.skipUnless(sys.platform == "win32", "Windows DJ Sender")
    async def test_sender_delays_only_unplaced_hints(self):
        import asyncio
        from server.assist.portable_dj import stream_bridge
        ctx = SimpleNamespace(engine=self.engine, bus=self.engine.bus, title_reader=self.task)
        sent = asyncio.Queue()
        task = asyncio.create_task(stream_bridge(ctx, sent.put, hint_delay=.05))
        async def take():
            return await asyncio.wait_for(sent.get(), 2)
        hint = {"title":"Next","artist":"Band"}
        try:
            self.assertEqual((await take())["type"], "bridge_snapshot")
            await ctx.bus.publish(dict(type="history_track_detected", prepared_track=hint))
            self.assertIsNone((await take())["prepared_track"])
            await ctx.bus.publish(dict(type="tempo_master_changed", deck=2, prepared_track=hint))
            self.assertEqual((await take())["type"], "tempo_master_changed")
            await ctx.bus.publish(dict(type="deck_track_loaded", deck=2, track=hint, prepared_track=None))
            self.assertEqual((await take())["type"], "deck_track_loaded")
            await asyncio.sleep(.08)
            self.assertTrue(sent.empty())
            await ctx.bus.publish(dict(type="history_track_detected", prepared_track=hint))
            self.assertIsNone((await take())["prepared_track"])
            self.assertEqual((await take())["prepared_track"], hint)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def test_local_headers_require_unambiguous_metadata(self):
        from bridge.apple_titles import LocalTitles
        song = ("Band", "Winter Nights【長編アニメーション作品 挿入歌第二十二話】")
        index = LocalTitles([song, LEFT, ("Other", "Winter Nights")])
        self.assertEqual(index.match(LEFT[1],LEFT[0]),LEFT)
        self.assertIsNone(index.match(LEFT[1],""))
        self.assertIsNone(index.match(song[1],"Someone else"))
        self.assertEqual(index.match(song[1].replace("メーション","誤読"),""),song)
        self.assertIsNone(index.match("Winter Nights",""))
        other = ("Other",song[1].replace("作品","シリーズ"))
        self.assertIsNone(LocalTitles([song,other]).match(song[1],""))

    async def test_local_header_corrects_stale_playing_identity_without_faking_play(self):
        from bridge.apple_titles import LocalTitles
        engine=self.engine
        task=StartupTitles(self.provider,engine,SimpleNamespace(tracks={}),1,continuous=True)
        task.local=LocalTitles([LEFT,RIGHT])
        await engine.place_named_track(1,"Old","Previous")
        await engine.flush_settles()
        engine.decks[1].playing=True
        with patch("bridge.apple_titles.scan_headers",return_value={1:LEFT,2:RIGHT}):
            await task.poll()
            self.assertEqual(engine.decks[1].track.title,"Previous")
            await task.poll()
            await engine.flush_settles()
        self.assertEqual(engine.decks[1].track.title,LEFT[1])
        self.assertEqual(engine.decks[2].track.title,RIGHT[1])
        self.assertFalse(engine.decks[1].playing)
        for position in (5.,5.05,5.1,5.15):
            await engine.observe_deck_position(1,position)
        self.assertTrue(engine.decks[1].playing)
        self.assertFalse(engine.decks[2].playing)

    def test_stream_tag_needs_unique_version_and_artist(self):
        from bridge.apple_titles import stream_match
        name = ("East of Garden","Cloud Sequence【とある夜の長い物語ですOP】")
        title = "Cl誤読英語【とある夜の長い物語ですOP】"
        self.assertEqual(stream_match(title,"East Garden",[name]),name)
        self.assertIsNone(stream_match(title,"Wrong Artist",[name]))
        self.assertIsNone(stream_match(title,"East Garden",[name,(name[0],name[1].replace("Cloud","Clear"))]))

    async def test_sender_replaces_stale_stopped_track_only_after_two_matches(self):
        self.task.continuous=True
        await self.engine.place_named_track(2,"Test","Previous")
        await self.engine.flush_settles()
        with patch("bridge.apple_titles.scan_headers",return_value={1:LEFT}):
            await self.task.poll()
            self.assertEqual(self.engine.decks[2].track.title,"Previous")
            await self.task.poll()
            await self.engine.flush_settles()
            self.assertEqual(self.engine.decks[2].track.title,LEFT[1])
        self.engine.decks[2].playing=True
        with patch("bridge.apple_titles.scan_headers",return_value={}) as scan:
            await self.task.poll()
            self.assertEqual(scan.call_args.args[2],(2,))

    def test_ocr_substitution_requires_artist_and_long_title(self):
        self.assertEqual(identify("お ジ ャ 麗 女 カ ー ニ バ ル ! !", "MAHO 堂 、", [LEFT]), LEFT)
        self.assertIsNone(identify("おジャ麗女カーニバル", "MAHO", [LEFT]))
        self.assertIsNone(identify("大阪LOVFR", RIGHT[0], [RIGHT]))
        self.assertIsNone(identify("大阪LOVER", "", [RIGHT]))

    def test_truncated_artist_requires_unique_exact_title(self):
        self.assertIsNone(identify("大 阪 LOVER", "DREAMS COM,", [RIGHT]))
        self.assertEqual(identify("大 阪 LOVER", "DREAMS COM,", [RIGHT], True), RIGHT)
        tracks = [RIGHT, ("DREAMS COMET", "大阪LOVER")]
        self.assertIsNone(identify("大阪LOVER", "DREAMS COM", tracks, True))

    async def asyncSetUp(self):
        self.engine = EventEngine(EventBus(), decks=2, settle_seconds=0)
        await self.engine.set_provider_connected("direct_memory", True, degraded=True)
        self.engine.side_lock = "screen"
        await self.engine.observe_tempo_master(1)
        for n in (1, 2):
            await self.engine.observe_deck_position(n, 0)
        state = SimpleNamespace(pid=42, deck_of=lambda block: 1, confirmed_numbers=lambda:{11:1, 22:2})
        self.provider = SimpleNamespace(_state=state, _held_master=False, _new_master_block=None,
                                        _current_master_block=11)
        self.task = StartupTitles(self.provider, self.engine,
                                  SimpleNamespace(tracks={"a":LEFT, "b":RIGHT}), 2)

    async def test_startup_both_decks_need_two_reads_and_stop(self):
        with patch("bridge.apple_titles.scan_headers", return_value={1:LEFT, 2:RIGHT}) as read:
            await self.task.poll()
            self.assertIsNone(self.engine.decks[1].track)
            await self.task.poll()
            await self.engine.flush_settles()
            self.assertEqual(self.engine.decks[2].track.title, LEFT[1])
            self.assertEqual(self.engine.decks[1].track.title, RIGHT[1])
            await self.task.poll()
            self.assertEqual(read.call_count, 2)

    async def test_sender_can_read_same_track_on_both_sides_with_only_master_transport(self):
        engine = self.engine
        engine._deck_link_seen.discard(2)
        self.provider._state.confirmed_numbers = lambda: {11:1}
        task = StartupTitles(self.provider,engine,self.task.collection,1,continuous=True)
        with patch("bridge.apple_titles.scan_headers",return_value={1:LEFT,2:LEFT}) as scan:
            await task.poll()
            self.assertEqual(scan.call_args.args[2], (1,2))
            self.assertIsNone(engine.decks[2].track)
            await task.poll()
            await engine.flush_settles()
        self.assertEqual([engine.decks[n].track.title for n in (1,2)],[LEFT[1],LEFT[1]])
        self.assertNotIn(2,engine._deck_link_seen)
        self.assertFalse(engine.decks[2].playing)
        self.assertEqual(engine.tempo_master_deck,1)

    async def test_sender_never_assigns_from_an_unlocked_layout(self):
        self.task.continuous=True
        self.engine.side_lock="pending"
        with patch("bridge.apple_titles.scan_headers") as scan:
            await self.task.poll()
            scan.assert_not_called()

    async def test_manual_track_is_preserved_and_reset_disarms_old_read(self):
        with patch("bridge.apple_titles.scan_headers", return_value={1:LEFT}) as read:
            await self.engine.place_named_track(1, "Artist", "Local")
            await self.engine.flush_settles()
            await self.task.poll()
            self.engine._deck_reset_at[2] = 10
            await self.task.poll()
            self.assertEqual(read.call_args.args[2], (1,))
            self.assertEqual(self.engine.decks[1].track.title, "Local")
            self.assertIsNone(self.engine.decks[2].track)

    async def test_unaligned_and_expired_decks_are_not_read(self):
        with patch("bridge.apple_titles.scan_headers") as read:
            self.engine.side_lock = "pending"
            await self.task.poll()
            self.engine.side_lock = "midi"
            self.task.session = 42
            self.task.deadlines = {11:0,22:0}
            await self.task.poll()
            read.assert_not_called()
