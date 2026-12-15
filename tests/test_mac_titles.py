"""Synthetic Mac deck headers only. Tests must never request screen recording."""
import asyncio
from collections import deque
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
from bridge.mac_titles import ScreenTitles, master_row
from bridge.mac_vision import Vision
from server.assist.portable_dj import bridge, place_stream, stream_bridge
from server.assist.room import clean_event


def fixture():
    image = np.zeros((840, 3200, 3), dtype=np.uint8)
    for x, color in [(126,(249,38,80)), (1838,(26,230,99))]:
        image[530:558,x+4:x+32] = color
        image[534:554,x+42:x+260] = 250
        image[569:590,x:x+128] = 143
    for edge, color in [(1472,(28,120,244)),(3182,(113,113,113))]:
        for y in (576,600):
            image[y:y+2,edge-136:edge] = color
        image[584:592,edge-90:edge-46] = 255
    return image


class FakeOCR:
    def __init__(self):
        self.texts = deque(["Ghost Sequence","Artist A","Deep In Abyss","Artist B"]*2)

    def text(self, crop):
        return self.texts.popleft()


class MacTitles(unittest.IsolatedAsyncioTestCase):
    async def test_apple_and_spotify_no_transport_and_reload(self):
        app = bridge(mock=True)
        ctx = app.state.ctx
        reader = ScreenTitles(ctx.engine, [], 1)
        reader.vision = FakeOCR()
        ctx.title_reader = reader
        async with app.router.lifespan_context(app):
            packets = []

            async def receive(packet):
                packets.append(clean_event(packet))

            task = asyncio.create_task(stream_bridge(ctx, receive))
            try:
                await asyncio.sleep(0)
                image = fixture()
                self.assertIn(master_row(image),(576,577))
                first = reader.scan(image)
                self.assertEqual(first,{1:("Apple Music", ("Artist A","Ghost Sequence")),
                                        2:("Spotify", ("Artist B","Deep In Abyss"))})
                await reader.apply(first)
                self.assertFalse(ctx.engine.decks[1].track)
                await reader.apply(reader.scan(image))
                await ctx.engine.flush_settles()
                await asyncio.sleep(.02)
                self.assertEqual(ctx.engine.decks[1].track.title,"Ghost Sequence")
                self.assertEqual(ctx.engine.decks[2].track.title,"Deep In Abyss")
                self.assertEqual(reader.scan(image),first)
                self.assertFalse(reader.vision.texts)
                self.assertEqual({p["deck"] for p in packets if p["type"]=="deck_track_loaded"}, {1,2})
                await place_stream(ctx,2,"Artist B","Corrected")
                await ctx.engine.flush_settles()
                for _ in range(3):
                    await reader.apply(first)
                self.assertEqual(ctx.engine.decks[2].track.title,"Corrected")
                next_song = {2:("Spotify",("米津玄師","ピースサイン"))}
                await reader.apply(next_song)
                await reader.apply({})
                await reader.apply(next_song)
                self.assertEqual(ctx.engine.decks[2].track.title,"Corrected")
                await reader.apply(next_song)
                await ctx.engine.flush_settles()
                self.assertEqual(ctx.engine.decks[2].track.title,"ピースサイン")
                self.assertFalse(any(p["type"]=="deck_play_started" for p in packets))
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    def test_reverse_and_unrecognized_layout(self):
        reader = ScreenTitles(None, [], 2)
        reader.vision = FakeOCR()
        self.assertEqual(reader.scan(fixture())[2][1][1],"Ghost Sequence")
        self.assertEqual(reader.scan(np.zeros_like(fixture())),{})

    def test_truncation_private_and_ambiguous_labels(self):
        reader = ScreenTitles(None,[("Artist Name","Song"),("Artist Other","Song")],1)
        for field in ("$A7:v1:blob","BP1.example.secret","/Users/someone/music.mp3","https://example.org","Ghost…",""):
            self.assertIsNone(reader.identify("Spotify",field,"DJ"))
        self.assertIsNone(reader.identify("Spotify","Song","Artist…"))
        self.assertIsNone(reader.identify("","Not in library","Someone"))
        self.assertEqual(reader.identify("","Song","Artist N…"), ("Artist Name","Song"))

    async def test_permission_denied_falls_back(self):
        with patch("bridge.mac_titles.platform.mac_ver",return_value=("14.0",(), "")), \
                patch("bridge.mac_titles.Vision") as vision:
            vision.return_value.access.return_value = False
            reader = ScreenTitles(None,[],1)
            await reader.run()
            self.assertIn("許可",reader.status)
            vision.return_value.capture.assert_not_called()

    @unittest.skipUnless(sys.platform=="darwin" and Path("build/MacDeckVision.dylib").exists(),
                         "Native OCR requires a compiled Mac library")
    def test_native_ocr_and_paired_headers(self):
        reader = ScreenTitles(None, [], 1)
        reader.vision = Vision()
        image = fixture()
        for x,kind in ((126,1),(1838,2)):
            for start,y,h,k in ((x+42,526,37,kind),(x,566,29,2)):
                source = np.zeros((96,900),np.uint8)
                reader.vision.lib.vj_fixture(source.ctypes.data,k)
                width = 200 if h == 29 else 300
                strip = 255-source[np.arange(h)*96//h,:][:,::3][:,:width]
                image[y:y+h,start:start+width] = strip[:,:,None]
        rows = reader.scan(image)
        self.assertEqual(set(rows),{1,2})
        self.assertEqual(rows[1][1][1].replace(" ","").lower(),"ghostsequence")
        self.assertEqual(rows[2][1][1].replace(" ","").lower(),"bluebird")
