import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from bridge.mac_open_files import OpenFileWatcher
from server.assist import portable_dj as sender
from server.assist.mac_midi import MacMidiInput
from server.assist.room import clean_event


class FakePort:
    def __init__(self):
        self.ports = ["Other", "DDJ-FLX10"]
        self.messages = []
        self.active = None

    def get_ports(self):
        return self.ports

    def is_port_open(self):
        return self.active is not None

    def open_port(self, index, name):
        self.active = index

    def close_port(self):
        self.active = None

    def get_message(self):
        return (self.messages.pop(0), 0.01) if self.messages else None


class MacMidiTests(unittest.TestCase):
    def test_input_maps_to_windows_receiver_and_releases_on_disconnect(self):
        port = FakePort()
        midi = MacMidiInput(lambda: port)
        port.messages = [[0xb0,19,77], [0xb1,19,50], [0xb2,19,4], [0xb6,31,9],
                         [0xb6,63,33], [0x90,22,127], [0x91,29,127], [0x91,24,0]]
        packet = clean_event(midi.packet())
        self.assertEqual(port.active, 1)
        self.assertEqual(packet, dict(type="faders", status="connected", left=77, right=50,
                                      cross=9, assign=["A", "THRU"]))
        reverse = clean_event(sender.route_packet(packet, 2))
        self.assertEqual((reverse["left"], reverse["right"], reverse["cross"]), (50,77,118))
        self.assertEqual(reverse["assign"], ["THRU","B"])
        port.ports = []
        midi._next_check = 0
        self.assertEqual(midi.packet(), dict(type="faders", status="offline",
                                             left=None, right=None, cross=None))
        self.assertIsNone(port.active)
        port.ports = ["DDJ-FLX2", "DDJ-FLX4"]
        midi._next_check = 0
        self.assertEqual(midi.packet()["status"], "busy")
        self.assertIsNone(port.active)
        port.ports = ["DDJ-FLX4"]
        midi._next_check = 0
        port.messages = [[0xb1,19,101]]
        self.assertEqual(midi.packet()["right"], 101)
        midi.close()

    def test_core_midi_failure_is_not_a_network_error(self):
        def unavailable():
            raise RuntimeError("no port")
        midi = MacMidiInput(unavailable)
        self.assertEqual(midi.packet()["status"], "busy")
        midi.close()


class MacLoadTests(unittest.IsolatedAsyncioTestCase):
    async def test_unplaced_mac_candidate_then_manual_deck_and_no_path(self):
        with tempfile.TemporaryDirectory() as folder:
            xml = Path(folder)/"test.xml"
            xml.write_text('<DJ_PLAYLISTS><COLLECTION><TRACK Artist="DJ" Name="試験曲" '
                           'Location="file://localhost/Users/demo/Music/Caf%C3%A9%201.mp3"/>'
                           '<TRACK Name="no" Location="file://other/private.mp3"/>'
                           '</COLLECTION></DJ_PLAYLISTS>',encoding="utf-8")
            with patch("sys.platform","darwin"), patch("bridge.providers.file_access._WINDOWS",False), \
                    patch("bridge.app.deck_link_supported",return_value=False), \
                    patch("server.assist.portable_dj.MAC",True), \
                    patch("bridge.mac_open_files.OpenFileWatcher.start"), \
                    patch("bridge.providers.file_access.FileAccessProvider._collection_rows",
                          side_effect=AssertionError("unexpected DB access")):
                app = sender.bridge(collection_xml=xml,screen_left=1)
                async with app.router.lifespan_context(app):
                    ctx = app.state.ctx
                    self.assertTrue(ctx.local_only)
                    self.assertEqual(ctx.local_titles,(("DJ","試験曲"),))
                    self.assertEqual([p.name for p in ctx.providers],["file_access"])
                    self.assertFalse(getattr(ctx,"title_reader",None))
                    events = []

                    async def capture(packet):
                        events.append(clean_event(packet))

                    task = asyncio.create_task(sender.stream_bridge(ctx, capture))
                    try:
                        await asyncio.sleep(0)
                        files = ctx.providers[0]
                        watcher = files._watchers[0]
                        with patch("bridge.mac_open_files.find_rekordbox_pids",return_value=[123]), \
                                patch("bridge.mac_open_files.open_files",side_effect=[
                                    {"/tmp/already-open"}, {"/tmp/already-open","/Users/demo/Music/Cafe\u0301 1.mp3"}]):
                            watcher._poll()
                            watcher._poll()
                            watcher._poll()
                        for _ in range(100):
                            if any(e.get("prepared_track") for e in events):
                                break
                            await asyncio.sleep(.01)
                        self.assertEqual(events[-1]["prepared_track"],{"artist":"DJ","title":"試験曲"})
                        self.assertFalse(any(d.track for d in ctx.engine.decks.values()))
                        await sender.place_stream(ctx,2,"DJ","試験曲")
                        await ctx.engine.flush_settles()
                        await asyncio.sleep(.02)
                        self.assertTrue(any(e["type"]=="deck_track_loaded" and e["deck"]==2
                                            and e["track"]["title"]=="試験曲" for e in events))
                        self.assertFalse(any(e["type"] in ("deck_play_started","tempo_master_changed")
                                             for e in events))
                        self.assertNotIn("/Users",json.dumps(events))
                    finally:
                        task.cancel()
                        await asyncio.gather(task,return_exceptions=True)

    @unittest.skipUnless(sys.platform=="darwin","Uses the real macOS lsof")
    async def test_local_new_open_via_lsof(self):
        found = []
        with tempfile.TemporaryDirectory() as folder:
            song = Path(folder).resolve() / "Test 1.mp3"
            song.touch()
            watcher = OpenFileWatcher(found.append)
            watcher._pids = [os.getpid()]
            watcher._poll()
            self.assertNotIn(song,found)
            with song.open("rb"):
                watcher._poll()
                watcher._poll()
            self.assertEqual(found.count(song),1)
