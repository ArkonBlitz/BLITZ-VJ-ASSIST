"""Exercise the real Tk controls with an isolated first-run marker and no relay."""
import asyncio
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if sys.platform != "win32":
    raise unittest.SkipTest("Windows DJ Sender UI")

import tkinter as tk
from server.assist import portable_dj as sender
from server.assist.room import invite


class SenderGuideTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.marker = Path(self.temp.name) / "guide.done"
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.version = "7.3.0"
        self.ui = self.create()
        self.code = invite("self-test", b"x"*16)

    def create(self):
        return sender.Window(self.root, marker=self.marker, version_reader=lambda: self.version)

    async def test_language_keeps_invite_page_and_track_and_persists(self):
        ui = self.ui
        ui.show(1)
        ui.invitation.set(self.code)
        deck = ui.decks[0]
        deck.update({"track": {"title": "接続中", "artist": "ライブ"}}, False, False)
        for index, text in [(1, "Connect & send"), (0, "接続して送信"), (2, "연결 및 전송")]:
            ui.languages.current(index)
            ui.languages.event_generate("<<ComboboxSelected>>")
            self.root.update()
            self.assertEqual(ui.page, 1)
            self.assertEqual(ui.action["text"], text)
            self.assertEqual(ui.invitation.get(), self.code)
            self.assertEqual(deck.title["text"], "接続中")
            self.assertEqual(deck.artist["text"], "ライブ")
            self.assertIsNone(ui.task)
        for widget in self.root.winfo_children():
            widget.destroy()
        reopened = self.create()
        self.assertEqual(reopened.language.code, "ko")
        self.assertEqual(reopened.invitation.get(), "")
        self.assertEqual(reopened.action["text"], "연결 및 전송")

    async def test_skip_each_step_reopen_and_preserve_only_completion(self):
        ui = self.ui
        self.assertEqual(ui.page,0)
        for page in range(3):
            ui.show(page)
            ui.invitation.set(self.code)
            ui.nav.invoke()
            self.assertEqual(ui.page, "main")
            self.assertIsNone(ui.task)
            self.assertEqual(ui.code.get(), self.code)
            self.assertEqual(ui.code["show"],"●")
            ui.nav.invoke()
            self.assertEqual(ui.page, 0)
        self.assertEqual([self.marker], list(self.marker.parent.iterdir()))
        self.assertEqual(self.marker.read_text(),"1\n")
        for widget in self.root.winfo_children():
            widget.destroy()
        ui = self.create()
        self.assertEqual(ui.page, "main")
        self.assertEqual(ui.invitation.get(), "")

    async def test_back_invalid_paste_and_settings_do_not_connect(self):
        ui = self.ui
        ui.next.invoke()
        ui.invitation.set("bad")
        ui.next.invoke()
        self.assertEqual(ui.page, 1)
        self.assertIn("BP1.",ui.guide_message["text"])
        with patch.object(self.root,"clipboard_get",return_value=" \n"+self.code+" "):
            ui.guide_paste.invoke()
        ui.next.invoke()
        self.assertEqual(ui.page,2)
        self.assertFalse(self.marker.exists())
        self.assertIsNone(ui.task)
        ui.back.invoke()
        self.assertEqual(ui.guide_code.get(),self.code)
        ui.nav.invoke()
        ui.settings.invoke()
        self.assertEqual(ui.page,"settings")
        ui.options[0].invoke()
        self.assertEqual(ui.options[2]["state"],"disabled")
        ui.next.invoke()
        self.assertEqual(ui.page,"main")
        self.assertIn("自動照合 OFF", ui.summary["text"])
        self.assertIsNone(ui.task)

    async def test_local_xml_and_version_six_do_not_offer_spotify(self):
        ui = self.ui
        self.version = "6.8.5"
        ui.detect()
        self.assertEqual(ui.options[2]["state"],"disabled")
        self.version = "7.3.0"
        ui.detect()
        self.assertEqual(ui.options[2]["state"],"normal")
        with patch("tkinter.filedialog.askopenfilename",return_value="C:/temp/library.xml"):
            ui.choose_xml()
        self.assertEqual(ui.options[2]["state"],"disabled")
        ui.choose_xml()
        self.assertIsNone(ui.collection_xml)
        self.assertEqual(ui.options[2]["state"],"normal")

    async def test_start_mock_monitor_then_stop(self):
        ui = self.ui
        seen = []
        async def transmit(code, status, display, bind, left, spotify, xml):
            seen.append((code,left,spotify,xml))
            bind(SimpleNamespace(local_only=False),None)
            display({"status":"connected","left":127,"right":0,"cross":1}, {
                "rekordbox_connected":True,"side_lock":"screen","tempo_master_deck":2,
                "decks":{"2":{"track":{"artist":"Artist","title":"A"*300},
                              "position":65.4, "playing":True}}})
            await asyncio.Event().wait()
        with patch.object(sender,"transmit",transmit):
            ui.next.invoke()
            ui.invitation.set(self.code)
            ui.next.invoke()
            ui.options[1].invoke()
            ui.next.invoke()
            await asyncio.sleep(0)
            self.assertEqual(ui.page,"main")
            self.assertEqual(seen,[(self.code,2,True,None)])
            self.assertTrue(self.marker.is_file())
            self.assertEqual(ui.settings["state"], "disabled")
            self.assertEqual(ui.decks[1].tags["text"],"MASTER")
            self.assertEqual(ui.decks[1].clock["text"], "01:05")
            self.assertTrue(ui.decks[1].title["text"].endswith("…"))
            self.assertEqual([m.last for m in ui.meters],[0,126,127])
            ui.action.invoke()
            await asyncio.gather(ui.task, return_exceptions=True)
            ui.finish()
            self.assertEqual(ui.settings["state"],"normal")
            self.assertEqual([m.last for m in ui.meters],[None]*3)
            self.assertIsNone(ui.task)
