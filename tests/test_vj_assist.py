import asyncio
from contextlib import AsyncExitStack
import importlib.util
import json
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
import websockets
from fastapi import HTTPException

from server.assist.app import Console, Lookup, SavedRequest, Slot, Take, Transition, levels
from server.assist.dj import address, compact
from server.assist.midi import FLX4, MidiInput, learn
from server.models import Candidate
from server.assist.audio import BLOCK, FPS, Listener, capture, tempo
from server.assist.library import Library, RATE
from server.config import AppConfig


def music(seed):
    random = np.random.default_rng(seed)
    t = np.arange(RATE//4) / RATE
    return np.concatenate([
        np.mean(np.sin(2*np.pi*t*random.integers(130, 3300, (6, 1))), axis=0)
        for _ in range(144)
    ])


def write(path, samples):
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, RATE, 0, "NONE", ""))
        f.writeframes((samples*25000).astype("<i2").tobytes())


class AssistTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "videos").mkdir()
        (self.root / "videos/曲.mp4").touch()
        (self.root / "videos/映像.webm").touch()
        config = AppConfig()
        config.resolve_path = lambda path: self.root / path
        self.console = Console(config)
        self.audio = self.console.audio
        self.library = self.console.library

    def request(self, video):
        return Take(video=video, revision=self.audio.revision,
                    generation=self.console.generation, program=self.console.program["number"],
                    remember=True)

    async def test_six_djs_preconnect_and_only_selected_dj_drives_program(self):
        from server.assist.room import PATH, authenticate, parse
        desk, cues = self.console, self.console.cues
        desk.fader_mode = "play"
        cues.mode = "room"
        room = cues.room = cues.lineup()
        room.issue("lineup-demo")
        self.assertEqual(len({seat.code for seat in room.seats}), 6)
        self.assertNotIn("BP1.", json.dumps(cues.roster()))
        track = dict(artist="Singer", title="Shared")
        async def until(predicate):
            for _ in range(100):
                if predicate():
                    return
                await asyncio.sleep(.01)
            self.fail("DJ packet timeout")

        async with room.listen() as port, AsyncExitStack() as stack:
            url = f"ws://127.0.0.1:{port}"+PATH
            clients, sends = {}, {}
            with self.assertRaises(ValueError):
                cues.select_guest(1)
            for n, seat in enumerate(room.seats, 1):
                ws = clients[n] = await stack.enter_async_context(websockets.connect(url))
                send = sends[n] = await authenticate(ws, parse(seat.code)[1])
                await send(dict(type="bridge_snapshot", decks={"1":track},
                                playing={"1":n}, tempo_master_deck=1))
                await send(dict(type="faders", status="connected", left=100+n,right=0,cross=0))
                if n == 1:
                    async with websockets.connect(url) as duplicate:
                        with self.assertRaises(websockets.ConnectionClosed):
                            await authenticate(duplicate, seat.secret)
            await until(lambda: all(g.faders for g in cues.guests.values()))
            self.assertFalse(cues.loaded or cues.faders or desk.mix())
            self.assertIsNone(cues.on_air)
            for n, video in ((1,"曲.mp4"),(2,"映像.webm")):
                desk.assign(Slot(**self.request(video).model_dump(), deck=1, dj=n, **track))
            self.assertFalse(desk.mix())
            cues.select_guest(1)
            self.assertEqual(desk.mix()["sources"]["1"]["video"],"曲.mp4")
            self.assertEqual(cues.faders["left"],101)
            await sends[2](dict(type="faders",status="connected",left=127,right=0,cross=0))
            await until(lambda: cues.guests[2].faders["left"]==127)
            self.assertEqual(cues.faders["left"],101)
            desk.held = True
            with self.assertRaises(ValueError):
                cues.select_guest(2)
            desk.held = False
            cues.select_guest(2)
            self.assertEqual(desk.mix()["sources"]["1"]["video"],"映像.webm")
            self.assertEqual(cues.faders["left"],127)
            await sends[1](dict(type="deck_track_cleared",deck=1))
            await until(lambda: not cues.guests[1].loaded)
            self.assertFalse(cues.guests[1].assigned)
            self.assertEqual(cues.loaded[1], ("Singer","Shared"))
            await clients[1].close()
            self.assertEqual(cues.on_air,2)
            await clients[2].close()
            await until(lambda: cues.on_air is None)
            self.assertFalse(cues.loaded or cues.faders)
            self.assertEqual(sum(row["connected"] for row in cues.roster()),4)
        self.assertFalse(any(s.code for s in room.seats))

    def confirm(self):
        track = dict(id=1, artist="A", title="曲")
        self.audio.observe(dict(track, position=9), 6*FPS)
        self.assertIsNone(self.audio.track)
        self.audio.observe(dict(track, position=11), 8*FPS)
        self.assertEqual(self.audio.track["id"], 1)

    def test_never_auto_take_and_never_replace_normal_mapping(self):
        self.confirm()
        self.assertEqual(self.console.program["video"], "")
        self.assertEqual(self.console.candidates("")[0]["video"], "曲.mp4")
        self.console.take(self.request("映像.webm"))
        self.assertEqual(self.console.candidates("")[0]["tag"], "前回の選択")
        self.assertFalse((self.root/"mapping.json").exists())
        self.audio.stop()
        self.assertEqual(self.console.program["video"], "映像.webm")
        self.assertEqual(self.console.candidates(""), [])
        self.assertEqual(self.console.candidates("曲")[0]["video"], "曲.mp4")

    def test_reject_hold_stale_double_take_and_outside(self):
        cmd = self.request("曲.mp4")
        self.console.held = True
        with self.assertRaises(HTTPException):
            self.console.take(cmd)
        self.console.held = False
        self.confirm()
        with self.assertRaises(HTTPException):
            self.console.take(cmd)
        with self.assertRaises(HTTPException):
            self.console.take(self.request("../曲.mp4"))
        cmd = self.request("曲.mp4")
        self.console.take(cmd)
        with self.assertRaises(HTTPException):
            self.console.take(cmd)
        self.console.take(self.request(""))
        self.assertFalse(self.console.program["video"])

    def test_silence_and_offset_jump_clear_match(self):
        self.confirm()
        self.audio.observe(dict(id=1, position=170), 10*FPS)
        self.assertIsNone(self.audio.track)
        self.confirm()
        for _ in range(FPS):
            self.audio.feed(np.zeros(BLOCK))
        self.assertIsNone(self.audio.track)
        self.assertFalse(self.audio.blocks)
        self.assertEqual(self.audio.meter["pulse"], 0)

    def test_no_device_fallback(self):
        import sys
        from unittest.mock import Mock
        sc = Mock()
        sc.all_microphones.return_value = [Mock(id="default")]
        with patch.dict(sys.modules, {"soundcard":sc}):
            with self.assertRaises(ValueError):
                capture("missing", threading.Event(), lambda _: None)
            sc.default_microphone.assert_not_called()
            sc.all_microphones.return_value[0].recorder.assert_not_called()

    def test_automation_requires_explicit_permission_and_current_media(self):
        desk = self.console
        self.confirm()
        desk.take(self.request("曲.mp4"))
        desk.take(self.request(""))
        desk.auto = True
        desk.follow()
        self.assertEqual(desk.program["video"], "")
        desk.approve(self.request("曲.mp4"))
        self.assertEqual(desk.program["video"], "曲.mp4")
        desk.held = True
        self.audio.stop()
        self.assertEqual(desk.program["video"], "曲.mp4")
        desk.held = False
        desk.follow()
        self.assertEqual(desk.program["video"], "")
        self.confirm()
        self.assertEqual(desk.program["video"], "曲.mp4")
        (desk.folder/"曲.mp4").write_bytes(b"replaced")
        desk.follow()
        self.assertFalse(desk.program["video"])
        desk.approve(self.request("映像.webm"))
        desk.approve(self.request(""))
        self.assertFalse(desk.program["video"])
        self.assertIsNone(self.library.approved(1))
        desk.take(self.request("曲.mp4"))
        self.assertFalse(desk.auto)

    async def test_catalog_never_takes_or_needs_key_for_manual_search(self):
        desk = self.console
        desk.config.youtube.enabled = True
        req = Lookup(provider="youtube", query="曲", revision=self.audio.revision)
        item = Candidate("abcde123456","曲","Artist",None,1)
        with patch("server.assist.app.manual_search",return_value=[item]), \
             patch("server.assist.app.search_candidates",side_effect=AssertionError):
            self.assertEqual((await desk.lookup(req))[0]["id"], item.video_id)
        req.provider = "niconico"
        item.video_id = "nico:sm123456"
        with patch("server.assist.app.niconico.search",return_value=[item]):
            self.assertEqual((await desk.lookup(req))[0]["id"], item.video_id)
        req.provider = "url"
        req.query = "https://youtu.be/abcde123456"
        self.assertEqual((await desk.lookup(req))[0]["id"], "abcde123456")
        req.query = "https://invalid.example/watch?v=abcde123456"
        with self.assertRaises(HTTPException):
            await desk.lookup(req)
        self.assertEqual(desk.program["number"], 0)

    async def test_catalog_excludes_embed_denials_but_not_transport_errors(self):
        desk = self.console
        desk.config.youtube.enabled = True
        req = Lookup(provider="youtube", query="曲", revision=self.audio.revision)
        items = [Candidate("abcde12345"+str(i),"Song","Artist",None,1,embeddable=flag)
                 for i,flag in enumerate([False, True, True, None])]
        desk.youtube.report_output_error(items[1].video_id,150)
        desk.youtube.report_output_error(items[2].video_id,153)
        with patch("server.assist.app.manual_search",return_value=items):
            results = await desk.lookup(req)
        self.assertEqual([(row["id"],row["checked"]) for row in results],
                         [(items[2].video_id, True),(items[3].video_id,False)])

    def test_relay_excludes_private_fields(self):
        packet = compact(dict(type="deck_track_loaded",deck=1,track=dict(
            artist="A", title="B", path="secret", track_id="secret"),history="secret"))
        self.assertNotIn("secret",str(packet))
        self.assertEqual(packet["track"],dict(artist="A",title="B"))
        with self.assertRaises(ValueError):
            address("0.0.0.0")
        self.assertEqual(address("100.64.0.1"),"100.64.0.1")

    def test_explicit_external_take_and_return_to_generated(self):
        desk = self.console
        desk.config.youtube.enabled = True
        desk.auto = True
        for vid in ("abcde123456", "nico:sm123456"):
            cmd = self.request("")
            cmd.remember = False
            cmd.remote_id = vid
            cmd.remote_title = "Test"
            desk.held = True
            with self.assertRaises(HTTPException):
                desk.take(cmd)
            desk.held = False
            desk.take(cmd)
            self.assertFalse(desk.auto)
            self.assertEqual(desk.output()["remote"], dict(id=vid,title="Test"))
            with self.assertRaises(HTTPException):
                desk.take(cmd)
            desk.auto = True
            desk.follow()
            self.assertNotIn("remote", desk.output())
        for value in ("../abcde123456", "https://youtu.be/abcde123456","nico:sm2?x"):
            cmd = self.request("")
            cmd.remember = False
            cmd.remote_id = value
            with self.assertRaises(HTTPException):
                desk.take(cmd)

    def test_vj_db_is_explicit_persistent_and_scoped_to_exact_track(self):
        desk = self.console
        desk.config.youtube.enabled = True
        desk.cues.loaded = {1:("A","Song"),2:("B","Song")}
        request = SavedRequest(**self.request("").model_dump(),artist="A",title="Song",
                               deck=1,from_deck=True,action="save")
        request.remember = False
        for vid in ("abcde123456","nico:sm12345","abcde123456"):
            request.remote_id = vid
            desk.saved(request)
        request.remote_id,request.video = "","曲.mp4"
        rows = desk.saved(request)
        self.assertEqual(len(rows),3)
        self.assertEqual(len(Library(desk.library.path).saved_videos(("A","Song"))),3)
        self.assertEqual(desk.program["number"],0)
        self.assertIsNone(desk.standby)
        request.action, request.remove_id = "remove", rows[0]["key"]
        self.assertEqual(len(desk.saved(request)),2)
        request.deck = 2
        with self.assertRaises(HTTPException):
            desk.saved(request)
        request.artist,request.action = "B","list"
        self.assertFalse(desk.saved(request))

    def test_pulse_db_prefix_dedup_priority_and_play(self):
        from server.assist.pulse_mappings import PulseMappings
        desk = self.console
        desk.config.youtube.enabled = True
        db = self.root / "mapping.json"
        record = dict(type="youtube", artist="East Of Eden", title="Ghost Sequence", video_id="abcde123456")
        records = {"a":record, "b":dict(record,title="Ghost Sequence [TV]")}
        db.write_text(json.dumps(records), encoding="utf8")
        desk.pulse = PulseMappings(self.root)
        pair = ("East Of Eden", "Gh ost   Sequence extended")
        desk.cues.loaded = {2:pair}
        desk.fader_mode = "play"
        self.assertEqual(desk.cues.prepare_decks()["2"]["remote"]["id"],record["video_id"])
        self.assertEqual(desk.program["number"],0)
        desk.cues.playing[2]=1
        desk.cues.master=2
        desk.cues.trigger()
        self.assertEqual(desk.program["remote"]["id"],record["video_id"])
        self.assertEqual(json.loads(db.read_text()),records)
        records["c"]=dict(record,title="Ghost club",video_id="other123456")
        db.write_text(json.dumps(records),encoding="utf8")
        self.assertTrue(desk.pulse.reload())
        desk.cues.db_choices.clear()
        self.assertEqual(desk.cues.prepare_decks(),{})
        self.assertEqual(len(desk.saved_items(("East Of Eden","Ghost Sequence"))),1)
        desk.library.saved_videos(pair,dict(remote=dict(id="nico:sm123",title="manual")))
        self.assertEqual([r["remote"]["id"] for r in desk.saved_items(pair)],["nico:sm123"])
        db.write_text("{",encoding="utf8")
        self.assertTrue(desk.pulse.reload())
        self.assertTrue(desk.pulse.error)
        self.assertFalse(desk.pulse.rows)

    def test_opaque_db_fields_are_not_forwarded_or_used_for_mappings(self):
        from server.assist.room import clean_event
        for key in ("artist","title"):
            track={"artist":"Live","title":"Readable",key:"  $A7:v1:dummy-data"}
            hint=dict(type="prepare",prepared_track=track)
            event=dict(type="deck_track_loaded",deck=1,track=track)
            for packet in (hint,event):
                self.assertNotIn("$A7",str(clean_event(packet)))
                self.assertNotIn("$A7",str(compact(packet)))
            pair=track["artist"],track["title"]
            self.assertEqual(self.library.saved_videos(pair,dict(remote=dict(id="abcde123456"))),[])
            self.assertFalse(self.console.saved_items(pair))
        self.assertEqual(compact(dict(type="deck_track_loaded",deck=1,
                                      track={"title":"$A7 is a song"}))["track"]["title"],"$A7 is a song")

    async def test_direct_and_vpn_streams_keep_unplaced_hint_until_load(self):
        from contextlib import asynccontextmanager
        from server.assist import dj

        track = dict(artist="Band", title="Stream")
        events = [
            dict(type="apple_track_detected", track=track, prepared_track=None),
            dict(type="tempo_master_changed", deck=1, prepared_track=None),
            dict(type="tick", prepared_track=None),
            dict(type="deck_track_loaded", deck=2, track=track, prepared_track=None),
        ]

        async def bridge(ws):
            for event in events:
                await ws.send(json.dumps(event))

        # Exercise both ends of the VPN relay on an ephemeral loopback port.
        listen = websockets.serve
        relay_port = asyncio.get_running_loop().create_future()

        @asynccontextmanager
        async def loopback(handler, host, port, **kwargs):
            async with listen(handler, "127.0.0.1", 0, **kwargs) as server:
                relay_port.set_result(server.sockets[0].getsockname()[1])
                yield server

        async with listen(bridge, "127.0.0.1", 0) as server:
            url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            direct, relay = [], []
            with patch.object(dj, "LOCAL", url), patch.object(dj, "MidiInput") as midi:
                midi.return_value.packet.return_value = dict(type="faders")
                await asyncio.wait_for(dj.stream("", "", direct.append), 3)
                with patch.object(websockets, "serve", loopback), patch("builtins.print"):
                    task = asyncio.create_task(dj.serve("127.0.0.1", "test"))
                    try:
                        port = await asyncio.wait_for(relay_port, 2)
                        with patch.object(dj, "PORT", port):
                            await asyncio.wait_for(dj.stream("127.0.0.1", "test", relay.append), 3)
                    finally:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
        relay = [p for p in relay if p["type"] != "faders"]
        self.assertEqual([p for p in direct if p["type"] != "faders"], relay)
        cues = self.console.cues
        for packet in relay[:-1]:
            cues.event(packet)
        self.assertEqual(cues.master, 1)
        self.assertEqual(cues.waiting, ("Band", "Stream"))
        self.assertFalse(cues.loaded or cues.playing)
        cues.event(relay[-1])
        self.assertIsNone(cues.waiting)
        self.assertEqual(cues.loaded, {2: ("Band", "Stream")})
        await asyncio.gather(*cues.jobs.values())

    async def test_stream_hint_survives_ticks_and_never_assigns_a_deck(self):
        from server.assist.dj import CuePackets
        from server.assist.room import clean_event
        packets = CuePackets()
        track = dict(artist="Test",title="Stream")
        hint = packets.convert(dict(type="apple_track_detected",track={**track,"path":"private"},prepared_track=None))
        self.assertEqual(hint,dict(type="prepare",prepared_track=track))
        self.assertIsNone(packets.convert(dict(type="tick",prepared_track=None)))
        self.console.cues.event(clean_event(hint))
        self.assertEqual(self.console.cues.waiting, ("Test","Stream"))
        self.assertFalse(self.console.cues.loaded)
        event = packets.convert(dict(type="deck_track_loaded",deck=2,track=track,prepared_track=None))
        self.console.cues.event(clean_event(event))
        self.assertIsNone(self.console.cues.waiting)
        self.assertEqual(self.console.cues.loaded,{2:("Test","Stream")})
        await asyncio.gather(*self.console.cues.jobs.values())

    def test_db_prefixes_are_literal_unicode_and_exact_wins(self):
        desk = self.console
        desk.config.youtube.enabled = True
        a,b = ("アーティストA","曲名の先頭 Full"),("アーティストB","曲名の先頭 TV")
        other = ("アーティストC","曲名の先頭 Edit")
        first = dict(remote=dict(id="abcde123456",title="first"))
        second = dict(remote=dict(id="nico:sm123",title="second"))
        desk.library.saved_videos(a,first)
        self.assertTrue(desk.saved_items(b)[0]["prefix"])
        spaced = ("ア ー　ティ ストB"," 曲　名の\t先 頭 TV")
        self.assertEqual(desk.saved_items(spaced)[0]["remote"],first["remote"])
        self.assertEqual(desk.saved_items(("　アー ティストA","曲名の先頭Full"))[0]["remote"],first["remote"])
        self.assertFalse(desk.saved_items(("　 \t",a[1])))
        self.assertFalse(desk.saved_items(("アーティ女","曲名の先頭")))
        self.assertFalse(desk.saved_items((a[0],"曲名の先")))
        self.assertFalse(desk.saved_items(("",a[1])))
        desk.library.saved_videos(other,first)
        self.assertEqual(len(desk.saved_items(b)),1)
        desk.library.saved_videos(other,second)
        self.assertEqual(len(desk.saved_items(b)),2)
        self.assertEqual(len(desk.saved_items(a)),1)
        self.assertNotIn("prefix",desk.saved_items(a)[0])
        desk.cues.loaded[1]=b
        desk.cues.playing[1]=1
        desk.cues.master=1
        desk.fader_mode="play"
        desk.cues.trigger()
        self.assertEqual(desk.program["number"],0)
        desk.cues.loaded[1]=a
        desk.cues.trigger()
        self.assertEqual(desk.program["remote"]["id"],first["remote"]["id"])

    def test_silent_return_needs_audio_and_respects_hold_and_next(self):
        desk = self.console
        silence, sound = np.zeros(BLOCK), np.ones(BLOCK)*.1
        desk.take(self.request("曲.mp4"))
        desk.queue(self.request("映像.webm"))
        for _ in range(3*FPS):
            desk.audio.feed(silence)
        self.assertEqual(desk.program["video"],"曲.mp4")
        desk.audio.feed(sound)
        for _ in range(2*FPS-1):
            desk.audio.feed(silence)
        self.assertEqual(desk.program["video"],"曲.mp4")
        desk.audio.feed(silence)
        self.assertEqual(desk.program["video"],"")
        self.assertTrue(desk.idle)
        self.assertEqual(desk.standby["video"],"映像.webm")
        desk.take(self.request("曲.mp4"))
        desk.held = True
        desk.audio.feed(sound)
        for _ in range(2*FPS):
            desk.audio.feed(silence)
        self.assertEqual(desk.program["video"],"曲.mp4")

    def test_stopping_audio_after_silence_resumes_dj_only_mix(self):
        desk, cues = self.console, self.console.cues
        desk.fader_mode = "play"
        cues.loaded = {2: ("Band", "Second")}
        cues.playing = {2: 1}
        cues.assigned[2] = dict(video="曲.mp4")
        cues.event(dict(type="faders", status="connected", left=0, right=127))
        self.audio.feed(np.ones(BLOCK)*.1)
        for _ in range(2*FPS):
            self.audio.feed(np.zeros(BLOCK))
        self.assertTrue(desk.idle)
        self.assertIsNone(desk.mix())
        self.audio.stop()
        self.assertFalse(desk.idle)
        self.assertEqual(desk.mix()["sources"]["2"]["video"], "曲.mp4")
        self.assertEqual(desk.mix()["levels"], [0, 1])

    def test_next_is_manual_and_survives_recognition_changes(self):
        desk = self.console
        desk.config.youtube.enabled = True
        number = desk.program["number"]
        for vid in ("abcde123456", "nico:sm123456"):
            cmd = self.request("")
            cmd.remote_id, cmd.remember = vid, False
            desk.queue(cmd)
            token = desk.standby["token"]
            self.assertEqual(desk.program["number"],number)
            desk.audio.reset()
            with self.assertRaises(HTTPException):
                desk.release(token+1, True)
            desk.held = True
            with self.assertRaises(HTTPException):
                desk.release(token, True)
            desk.held = False
            desk.release(token, True)
            number += 1
            self.assertEqual(desk.program["remote"]["id"],vid)
            self.assertEqual(desk.program["token"],token)
            self.assertIsNone(desk.standby)
        desk.queue(self.request("曲.mp4"))
        desk.release(desk.standby["token"],False)
        self.assertEqual(desk.program["number"],number)

    async def test_play_uses_only_open_playing_decks_and_unique_db_choice(self):
        desk, cues = self.console,self.console.cues
        desk.config.youtube.enabled = True
        desk.fader_mode = "play"
        tracks = {"1":dict(artist="A",title="One"),"2":dict(artist="B",title="Two")}
        cues.event(dict(type="bridge_snapshot",decks=tracks,tempo_master_deck=1))
        await asyncio.gather(*cues.jobs.values())
        desk.library.saved_videos(("A","One"),dict(remote=dict(id="abcde123456",title="One")))
        for vid in ("nico:sm1234","nico:sm1235"):
            desk.library.saved_videos(("B","Two"),dict(remote=dict(id=vid,title="Two")))
        def faders(left,right,cross=None):
            cues.event(dict(type="faders",status="connected",left=left,right=right,cross=cross))
        faders(0,127)
        cues.event(dict(type="deck_play_started",deck=1,position=0,track=tracks["1"]))
        self.assertEqual(desk.program["number"],0)
        faders(127,0,127)
        self.assertEqual(desk.program["number"],0)
        faders(127,0,0)
        self.assertEqual(desk.program["remote"]["id"],"abcde123456")
        faders(122,0,1)
        cues.event(dict(type="deck_play_started",deck=2,position=0,track=tracks["2"]))
        cues.event(dict(type="tempo_master_changed",deck=2))
        faders(0,127,127)
        self.assertEqual(desk.program["number"],1)
        desk.held = True
        cues.assigned[2] = dict(video="曲.mp4",token=42)
        faders(0,104,126)
        self.assertEqual(desk.program["number"],1)
        desk.held = False
        cues.trigger()
        self.assertEqual(desk.program["video"],"曲.mp4")
        self.assertEqual(desk.program["number"],2)
        cues.event(dict(type="deck_play_stopped",deck=1))
        faders(127,0,0)
        self.assertEqual(desk.program["number"],2)

    async def test_same_play_assignment_preserves_manual_take_and_next(self):
        desk, cues = self.console, self.console.cues
        desk.fader_mode = "play"
        track = dict(artist="Band", title="First")
        cues.event(dict(type="bridge_snapshot", decks={"1": track}, tempo_master_deck=1,
                        playing={"1": 3}))
        await asyncio.gather(*cues.jobs.values())
        for next_clip in (False, True):
            if next_clip:
                desk.queue(self.request("映像.webm"))
                desk.release(desk.standby["token"], True)
            else:
                desk.take(self.request("映像.webm"))
            before = desk.program.copy()
            desk.assign(Slot(**self.request("曲.mp4").model_dump(), deck=1, **track))
            cues.trigger()
            self.assertEqual(desk.program, before)
            self.assertIsNone(desk.mix())
            cues.event(dict(type="deck_play_stopped", deck=1))
            with patch("server.assist.cues.time.monotonic", return_value=100):
                cues.event(dict(type="deck_play_started", deck=1, track=track, position=0))
            self.assertEqual(desk.program["video"], "曲.mp4")
            self.assertEqual(desk.program["deck"], 1)

    async def test_manual_take_and_next_preserve_play_until_audible_deck_changes(self):
        desk, cues = self.console,self.console.cues
        tracks = {"1":dict(artist="A",title="One"),"2":dict(artist="B",title="Two")}
        cues.event(dict(type="bridge_snapshot",decks=tracks,tempo_master_deck=1,
                        playing={"1":15,"2":9}))
        await asyncio.gather(*cues.jobs.values())
        cues.assigned = {1:dict(video="曲.mp4",token=1),2:dict(video="映像.webm",token=2)}
        def fade(left,right):
            cues.event(dict(type="faders",status="connected",left=left,right=right,cross=None))
        desk.fader_mode="play"
        fade(127,0)
        self.assertEqual(desk.program["deck"],1)
        desk.take(self.request(""))
        number=desk.program["number"]
        fade(122,7)
        self.assertEqual(desk.program["number"],number)
        self.assertEqual(desk.fader_mode,"play")
        fade(0,127)
        self.assertEqual(desk.program["deck"],2)
        self.assertEqual(desk.program["video"],"映像.webm")
        desk.queue(self.request("曲.mp4"))
        desk.release(desk.standby["token"],True)
        self.assertEqual(desk.fader_mode,"play")
        fade(0,126)
        self.assertEqual(desk.program["video"],"曲.mp4")
        cues.event(dict(type="deck_play_stopped",deck=2))
        cues.event(dict(type="deck_play_started",deck=2,track=tracks["2"],position=0))
        self.assertEqual(desk.program["deck"],2)
        self.assertEqual(desk.program["video"],"映像.webm")

    def test_play_mix_keeps_both_sources_with_changing_master_and_faders(self):
        desk,cues = self.console,self.console.cues
        desk.config.youtube.enabled = True
        desk.fader_mode="play"
        cues.loaded={1:("A","First"),2:("B","Second")}
        cues.playing={1:1,2:2}
        cues.master=1
        cues.assigned[1]=dict(video="曲.mp4",token=1)
        desk.library.saved_videos(cues.loaded[2],dict(remote=dict(id="abcde123456",title="Second")))
        def move(left,right,cross=None):
            cues.event(dict(type="faders",status="connected",left=left,right=right,cross=cross))
            return desk.mix()
        m=move(127,0)
        self.assertTrue(m["follow_play"])
        self.assertEqual(m["levels"],[1,0])
        self.assertEqual(m["sources"]["2"]["remote"]["id"],"abcde123456")
        both=move(48,48)
        self.assertEqual(both["levels"],[48/127]*2)
        self.assertEqual(move(127,127,127)["levels"],[0,1])
        self.assertEqual(desk.program["deck"],2)
        self.assertEqual(move(0,0)["sources"],m["sources"])
        self.assertEqual(move(127,0)["sources"],m["sources"])
        del cues.playing[2]
        self.assertNotIn("2",move(127,127)["sources"])
        desk.sound(False)
        self.assertIsNone(desk.mix())
        self.assertEqual(desk.program["video"],"")

    def test_output_rejection_expires_without_reloading_or_bypassing_disabled_video(self):
        desk, cues = self.console, self.console.cues
        pair, vid = ("Band", "First"), "abcde123456"
        desk.config.youtube.enabled = True
        cues.loaded[1] = pair
        desk.library.saved_videos(pair, dict(remote=dict(id=vid, title="First")))
        with patch("server.matching.youtube_api.time.monotonic", return_value=1000) as now:
            desk.youtube.report_output_error(vid, 101)
            self.assertTrue(desk.saved_items(pair)[0]["disabled"])
            self.assertIsNone(cues.play_item(1)[0])
            now.return_value += 599
            self.assertEqual(cues.prepare_decks(), {})
            now.return_value += 2
            self.assertEqual(cues.prepare_decks()["1"]["remote"]["id"], vid)
            desk.youtube.report_output_error(vid, 101)
            self.assertIsNone(cues.play_item(1)[0])
            desk.config.youtube.enabled = False
            cues.db_choices.clear()
            self.assertIsNone(cues.play_item(1)[0])
            now.return_value += 601
            self.assertIsNone(cues.play_item(1)[0])

    def test_first_play_with_closed_faders_runs_hidden_without_changing_program(self):
        desk, cues = self.console, self.console.cues
        desk.fader_mode = "play"
        cues.loaded[1] = ("Band", "First")
        cues.assigned[1] = dict(video="曲.mp4")
        cues.playing[1] = 123
        cues.master = 1
        before = desk.program.copy()
        cues.event(dict(type="faders", status="connected", left=0, right=0))
        self.assertEqual(desk.program, before)
        self.assertEqual(desk.mix()["levels"], [0, 0])
        source = desk.mix()["sources"]["1"]
        self.assertEqual(source, dict(video="曲.mp4", play_id=123))
        cues.event(dict(type="faders", status="connected", left=127, right=0))
        self.assertEqual(desk.mix()["levels"], [1, 0])
        self.assertEqual(desk.mix()["sources"]["1"], source)
        self.assertEqual(desk.program["video"], "曲.mp4")

    def test_play_uses_the_only_known_vertical_fader_even_on_non_master(self):
        cues = self.console.cues
        cues.loaded = {1: ("A", "First"), 2: ("B", "Second")}
        cues.playing = {1: 1, 2: 2}
        for deck in (1, 2):
            cues.master = 3 - deck
            cues.faders = dict(status="connected", left=None, right=None, cross=None)
            self.assertEqual(cues.play_weights(), {cues.master: 127})
            side = "left" if deck == 1 else "right"
            cues.faders[side] = 91
            self.assertEqual(cues.play_weights(), {deck: 91})
            cues.faders[side] = 0
            self.assertEqual(cues.play_weights(), {})

    def test_fader_modes_do_not_guess_unknown_positions(self):
        midi = dict(status="connected",left=127,right=0,cross=127)
        self.assertEqual(levels("vertical",midi),[1,0])
        self.assertEqual(levels("cross",midi),[0,1])
        self.assertEqual(levels("both",midi),[0,0])
        self.assertIsNone(levels("vertical",dict(midi,right=None)))
        self.assertIsNone(levels("both",dict(midi,cross=None)))
        self.assertIsNone(levels("cross",dict(midi,status="offline")))
        self.assertEqual(levels("cross",dict(midi,left=None,right=None,cross=0)),[1,0])

    async def test_loopback_swap_master_mix_and_unload(self):
        desk, cues = self.console, self.console.cues
        events = asyncio.Queue()
        async def bridge(ws):
            await ws.send(json.dumps(dict(type="bridge_snapshot",tempo_master_deck=1,
                decks={"1":dict(track=dict(artist="A",title="First"),playing=True,position=10),
                       "2":dict(track=dict(artist="B",title="Second"),playing=False,position=9)})))
            while (event := await events.get()) is not None:
                await ws.send(json.dumps(event))
        async def until(predicate):
            for _ in range(200):
                if predicate():
                    return
                await asyncio.sleep(.01)
            self.fail(cues.status)
        async with websockets.serve(bridge,"127.0.0.1",0) as server:
            url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            with patch("server.assist.dj.LOCAL",url), patch("server.assist.dj.MidiInput") as midi:
                midi.return_value.packet.return_value = dict(type="faders",status="connected",left=127,right=0,cross=0)
                cues.connect("","",loopback=True)
                session = cues.task
                try:
                    await until(lambda: len(cues.loaded)==2 and cues.faders and not cues.jobs)
                    self.assertEqual(cues.preload,[])
                    self.assertEqual(set(cues.playing),{1})
                    self.assertTrue(cues.loads()[0]["master"])
                    self.assertEqual(desk.program["number"],0)
                    cmd = Slot(**self.request("曲.mp4").model_dump(),deck=1,artist="A",title="First")
                    desk.assign(cmd)
                    self.assertIsNone(desk.mix())
                    desk.set_transition(Transition(fader="both"))
                    self.assertEqual(desk.mix()["sources"]["1"]["video"],"曲.mp4")
                    events.put_nowait(dict(type="decks_swapped",decks=[1,2],tempo_master_deck=2))
                    await until(lambda: cues.master==2)
                    self.assertEqual(cues.loaded[2],("A","First"))
                    self.assertTrue(cues.loads()[1]["master"])
                    self.assertEqual(desk.mix()["sources"]["2"]["video"],"曲.mp4")
                    with self.assertRaises(HTTPException):
                        desk.assign(cmd)
                    events.put_nowait(dict(type="deck_track_cleared",deck=2))
                    await until(lambda: 2 not in cues.loaded)
                    self.assertFalse(desk.mix()["sources"])
                    desk.take(self.request("映像.webm"))
                    self.assertIsNone(desk.mix())
                finally:
                    events.put_nowait(None)
                    cues.stop()
                    await asyncio.gather(session,return_exceptions=True)

    async def test_fx_random_follows_audible_track_and_clock_falls_back_to_audio(self):
        fx, cues = self.console.fx, self.console.cues
        self.assertEqual(fx.live_fx["effect"], "off")
        self.assertEqual(fx.live_fx["visual_mode"], "overlay")
        self.audio.meter["bpm"] = 128
        self.assertIsNone(fx.sample())
        fx.live_fx.update(sync="deck", visual="random")
        cues.master = 1
        cues.loaded = {1: ("A", "One"), 2: ("B", "Two")}
        cues.playing = {1: 1}
        first = fx.visual_settings()["resolved_visual"]
        self.assertEqual(first, fx.visual_settings()["resolved_visual"])
        cues.loaded[1] = ("C", "Three")
        self.assertNotEqual(first, fx.visual_settings()["resolved_visual"])
        estimate = fx.sample()
        self.assertTrue(estimate["estimated"])
        self.assertEqual(estimate["bpm"], 128)
        fx.link_connected = True
        transport = dict(type="fx_clock", at=estimate["at"], beat=6, bpm=133)
        await fx.broadcast(transport)
        self.assertEqual(fx.sample(), transport)
        transport["at"] -= 2000
        self.assertTrue(fx.sample()["estimated"])

    def test_flx2_and_flx4_share_three_coarse_fader_messages(self):
        reader = MidiInput()
        reader.profile = None
        for name in ("DDJ-FLX2", "2- DDJ-FLX4", "DDJ-FLX2 MIDI"):
            with patch("server.assist.midi.devices",return_value={7:name}):
                self.assertEqual(reader._find(),7)
            for status,cc,level in [(0xb0,19,41),(0xb1,19,111),(0xb6,31,9)]:
                reader._message(0,0x3c3,0,status|(cc<<8)|(level<<16),0)
                reader._message(0,0x3c3,0,status|((cc+32)<<8)|(127<<16),0)
            self.assertEqual([*reader.levels,reader.cross],[41,111,9])
        with patch("server.assist.midi.devices",return_value={1:"DDJ-FLX2",2:"DDJ-FLX4"}):
            self.assertIsNone(reader._find())
        with patch("server.assist.midi.devices",return_value={1:"DDJ-FLX20"}):
            self.assertIsNone(reader._find())

    def test_flx10_two_channel_assign_to_mixer(self):
        from server.assist.cues import Cues
        from server.assist.portable_dj import route_packet
        from server.assist.room import clean_event
        reader = MidiInput({})
        reader.profile = None
        reader._api = None
        with patch("server.assist.midi.devices",return_value={7:"2- DDJ-FLX10 MIDI"}):
            self.assertEqual(reader._find(),7)
        reader.status = "connected"
        def signal(status, key, value):
            reader._message(0,0x3c3,0,status|(key<<8)|(value<<16),0)
        for ch in range(4):
            signal(0xb0+ch,19,127 if ch<2 else 0)
        signal(0xb6,31,0)
        first = reader.packet()
        self.assertEqual(levels("both", first),[1,0])
        for channel, note in enumerate((24,29,22,22)):
            for key in (22,24,29):
                signal(0x90+channel,key,127 if note==key else 0)
        signal(0x81,22,127)
        packet = clean_event(reader.packet())
        self.assertEqual(first["assign"],[None,None])
        self.assertEqual(packet["assign"],["B","THRU"])
        self.assertEqual(levels("both",packet),[0,1])
        self.assertEqual(levels("vertical",packet),[1,1])
        self.assertEqual(levels("cross",route_packet(packet,2)),[1,0])
        cues = Cues(None)
        cues.faders, cues.playing, cues.loaded = packet, {1,2}, {1,2}
        self.assertEqual(cues.play_weights(),{2:127})
        for invalid in ("AB", [1,2], ["A"], ["A","C"], [None,{}]):
            with self.assertRaises(ValueError):
                clean_event(dict(packet,assign=invalid))
        reader.close()
        self.assertEqual(reader.assign,[None,None])
        with patch("server.assist.midi.devices",return_value={7:"DDJ-FLX4"}):
            reader._find()
        signal(0x90,22,127)
        self.assertNotIn("assign",reader.packet())

    def test_three_faders_and_learned_reverse(self):
        reader = MidiInput({})
        reader._api = None
        reader.controls = FLX4
        for channel, cc, value in [(0,19,3),(1,19,55),(6,31,127),(6,63,22),(0,51,0)]:
            reader._message(None,0x3C3,0,0xB0+channel+(cc<<8)+(value<<16),0)
        self.assertEqual(reader.levels,[3,55])
        self.assertEqual(reader.cross,127)
        reader.close()
        self.assertIsNone(reader.cross)
        values = list(range(127,-1,-1))
        sweep = [(4,c,v) for v in values for c in (8,40)]
        key = learn(sweep)
        self.assertEqual(key,[4,8,True])
        self.assertIsNone(learn(sweep+[(5,13,v) for v in values]))
        reader.controls = [None,None,key]
        reader._message(None,0x3C3,0,0xB4+(8<<8)+(9<<16),0)
        self.assertEqual(reader.cross,118)
        self.assertIsNone(learn([(1,1,2)]))

    @unittest.skipUnless(importlib.util.find_spec("av"), "optional assist decoder")
    async def test_video_only_identification_and_folder_permission(self):
        desk = self.console
        source = music(21)
        write(desk.folder/"曲.mp4", source)
        desk.scan(clips=True)
        await desk.job
        self.assertEqual(len(desk.clips),1)
        self.assertEqual(desk.count,0)
        self.assertFalse(desk.allow_clips)
        desk.auto = True
        for block in np.repeat(source[4*RATE:8*RATE],6).reshape(-1,BLOCK):
            self.audio.feed(block)
            if self.audio.busy:
                await self.audio.pending
        self.assertEqual(desk.matched_clip(),"曲.mp4")
        self.assertEqual(desk.program["video"],"")
        self.assertEqual(desk.candidates("")[0]["tag"],"動画の音声が一致")
        desk.allow_clips = True
        desk.follow()
        self.assertEqual(desk.program["video"],"曲.mp4")
        self.assertAlmostEqual(desk.output()["seek"],8,delta=.35)
        self.audio.stop()
        self.assertFalse(desk.program["video"])
        desk.refresh_clips()
        self.assertFalse(desk.allow_clips)

    @unittest.skipUnless(importlib.util.find_spec("av"), "optional assist decoder")
    async def test_load_can_index_only_a_unique_local_song(self):
        path = self.root/"selected.wav"
        write(path,music(3))
        other = self.root/"other.wav"
        write(other,music(1))
        rows = [(str(path),"A","Title"),(str(other),"A","Unrelated")]
        cues = self.console.cues
        with patch("server.assist.cues.collection_rows",return_value=rows) as collection:
            cues.event(dict(type="deck_track_loaded",deck=1,track=dict(artist="A",title="Title")))
            await asyncio.gather(*cues.jobs.values())
            collection.assert_not_called()
            cues.use_collection=True
            cues.invalidate()
            await asyncio.gather(*cues.jobs.values())
            self.assertEqual(self.console.count,1)
            self.assertTrue(cues.ready["A","Title"][0])
            self.assertFalse(self.library.intro("A","Unrelated")[0])

    @unittest.skipUnless(importlib.util.find_spec("av"), "optional assist decoder")
    async def test_collection_and_master_start_preload_without_mapping(self):
        desk = self.console
        source = music(14)
        path = self.root/"local.wav"
        write(path,source)
        write(desk.folder/"映像.webm",np.concatenate([np.zeros(2*RATE),source]))
        rows = [(str(path),"A","Title"),(str(path),"dup","dup"),("stream:abc",None,None),
                (str(self.root/"missing.wav"),None,None)]
        with patch("server.assist.app.collection_rows",return_value=rows):
            desk.scan()
            await desk.job
        self.assertEqual(desk.count,1)
        for name in ("duplicates","missing","excluded"):
            self.assertEqual(desk.progress[name],1)
        desk.scan(clips=True)
        await desk.job
        desk.auto = desk.allow_clips = True
        cues = desk.cues
        track = dict(artist="A",title="Title")
        cues.event(dict(type="bridge_snapshot",decks={"1":track},tempo_master_deck=2))
        await asyncio.gather(*cues.jobs.values())
        self.assertEqual(cues.preload,["映像.webm"])
        start = dict(type="deck_play_started",deck=1,track=track,position=.2)
        cues.event(start)
        self.assertFalse(desk.program["video"])
        cues.event(dict(type="tempo_master_changed",deck=1))
        cues.event(dict(start,position=30))
        cues.event(dict(start,track=dict(artist="A",title="Other")))
        self.assertFalse(desk.program["video"])
        desk.held = True
        cues.event(start)
        self.assertFalse(desk.program["video"])
        desk.held = False
        cues.event(start)
        self.assertEqual(desk.program["video"],"映像.webm")
        self.assertAlmostEqual(desk.output()["seek"],2.2,delta=.15)
        self.audio.observe(None, 2*FPS)
        self.assertEqual(desk.program["video"],"映像.webm")
        cues.event(dict(type="rekordbox_disconnected"))
        self.assertFalse(desk.program["video"])

    def test_prepared_intro_waits_for_audio_and_keeps_original_timing(self):
        desk, cues = self.console, self.console.cues
        pair = ("Band", "First")
        desk.auto = True
        desk.library.remember(42, str(desk.video("曲.mp4")), approve=True)
        cues.loaded, cues.master, cues.ready = {1: pair}, 1, {pair: (42, None)}
        cues.update()
        self.assertEqual(cues.preload, ["曲.mp4"])
        desk.sound(False)
        with patch("server.assist.cues.time.monotonic", return_value=100) as now:
            cues.event(dict(type="deck_play_started", deck=1, position=.12,
                            track=dict(artist="Band", title="First")))
            self.assertFalse(desk.program["video"])
            now.return_value += .25
            desk.sound(True)
            self.assertEqual(desk.program["video"], "曲.mp4")
            self.assertAlmostEqual(desk.output()["seek"], .37)
            number = desk.program["number"]
            desk.sound(True)
            self.assertEqual(desk.program["number"], number)

    def test_delayed_audio_cannot_take_a_stale_unapproved_or_held_intro(self):
        desk, cues = self.console, self.console.cues
        pair = ("Band", "First")
        desk.auto = True
        start = dict(type="deck_play_started", deck=1, position=.12,
                     track=dict(artist="Band", title="First"))
        for reason in ("expired", "master", "stop", "revoked", "held", "mid-song", "reload"):
            with self.subTest(reason=reason):
                cues.reset()
                desk.held = False
                desk.library.remember(42, str(desk.video("曲.mp4")), approve=True)
                cues.loaded, cues.master, cues.ready = {1: pair}, 1, {pair: (42, None)}
                desk.sound(False)
                with patch("server.assist.cues.time.monotonic", return_value=100) as now:
                    cues.event(dict(start, position=12 if reason == "mid-song" else .12))
                    if reason == "expired":
                        now.return_value += 1.1
                    elif reason == "master":
                        for deck in (2, 1):
                            cues.event(dict(type="tempo_master_changed", deck=deck))
                    elif reason == "stop":
                        cues.event(dict(type="deck_play_stopped", deck=1))
                    elif reason == "revoked":
                        desk.library.revoke(42)
                    elif reason == "held":
                        desk.held = True
                    elif reason == "reload":
                        cues.event(dict(start, type="deck_track_loaded"))
                    desk.sound(True)
                    self.assertFalse(desk.program["video"])

    def test_bpm(self):
        self.assertIsNone(tempo([0]*500))
        self.assertEqual(tempo([int(i%25 == 0) for i in range(500)]), 120)

    @unittest.skipUnless(importlib.util.find_spec("av"), "optional assist decoder")
    async def test_scan_match_ambiguity_and_incremental_registration(self):
        source = music(9)
        write(self.root/"アーティスト - テスト.wav", source)
        write(self.root/"different.wav", music(18))
        (self.root/"bad.mp3").write_bytes(b"corrupt")
        self.console.scan(self.root)
        await self.console.job
        self.assertEqual(self.console.count, 2)
        self.assertEqual(self.console.progress["errors"], 1)
        # Cross a 30-second decoding batch boundary with a non-aligned excerpt.
        start = 27*RATE+340
        query = source[start:start+6*RATE]*.35 + np.random.default_rng(5).normal(0,.01,6*RATE)
        hit = self.library.match(query)
        self.assertEqual((hit["artist"],hit["title"]), ("アーティスト","テスト"))
        self.assertAlmostEqual(hit["position"], start/RATE+6, delta=.12)
        self.assertIsNone(self.library.match(music(44)[:6*RATE]))
        self.assertIsNone(self.library.match(np.zeros(6*RATE)))
        write(self.root/"duplicate.wav", source)
        self.console.scan(self.root)
        await self.console.job
        self.assertEqual(self.console.progress["skipped"], 2)
        self.assertIsNone(self.library.match(query))

    @unittest.skipUnless(importlib.util.find_spec("av"), "optional assist decoder")
    async def test_stream_without_decks_or_external_services(self):
        source = music(7)
        write(self.root/"Test - Live.wav", source)
        self.console.scan(self.root)
        await self.console.job
        blocks = np.repeat(source[1391:1391+8*RATE],6).reshape(-1,BLOCK)
        with patch.object(Listener,"external",side_effect=AssertionError("unexpected lookup")):
            for i, block in enumerate(blocks):
                self.audio.feed(block)
                if self.audio.busy:
                    await self.audio.pending
            self.assertEqual(self.audio.track["title"], "Live")
            self.assertEqual(self.console.program["video"], "")

    async def test_stopped_capture_cannot_restore_old_track(self):
        self.confirm()
        self.audio.blocks.append(np.zeros(BLOCK))
        revision = self.audio.revision
        def delayed(_):
            return dict(id=1, position=13)
        with patch.object(Library, "match", side_effect=delayed):
            task = asyncio.create_task(self.audio.identify(revision,10*FPS))
            await asyncio.sleep(0)
            self.audio.stop()
            await task
        self.assertIsNone(self.audio.track)
        self.assertIsNone(self.audio.previous)
