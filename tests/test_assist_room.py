import asyncio
import secrets
import unittest

import websockets

from server.assist.room import PATH, Room, authenticate, clean_event, invite, parse


class RoomTests(unittest.IsolatedAsyncioTestCase):
    def test_invite_is_scoped_and_never_sends_secret_in_url(self):
        key = secrets.token_bytes(16)
        code = invite("local-test-123",key)
        url, actual = parse(code)
        self.assertEqual(url, "wss://local-test-123.trycloudflare.com"+PATH)
        self.assertEqual(actual,key)
        for bad in ("",code+".",code.replace("local-test-123","example.org/"),code[:-2]):
            with self.assertRaises(ValueError):
                parse(bad)

    def test_cannot_forward_control_calls_or_paths(self):
        for invalid in ({"type":"take"},{"type":"faders","status":"connected","left":128},
                        {"type":"deck_play_started","deck":True}):
            with self.assertRaises(ValueError):
                clean_event(invalid)
        raw = dict(type="deck_track_loaded",deck=1,track={"title":"test","path":"private"})
        self.assertNotIn("private",str(clean_event(raw)))

    async def test_pair_disconnect_reconnect_and_reject_replay(self):
        received = asyncio.Queue()
        disconnected = asyncio.Event()
        room = Room(received.put_nowait, disconnected.set)
        async with room.listen() as port:
            url = f"ws://127.0.0.1:{port}"+PATH
            async with websockets.connect(url) as wrong:
                with self.assertRaises(websockets.ConnectionClosed):
                    await authenticate(wrong,secrets.token_bytes(16))
            async with websockets.connect(url) as dj:
                send = await authenticate(dj,room.secret)
                async with websockets.connect(url) as second:
                    with self.assertRaises(websockets.ConnectionClosed):
                        await second.recv()
                frames = []
                original = dj.send
                async def capture(frame):
                    frames.append(frame)
                    await original(frame)
                dj.send = capture
                await send(dict(type="deck_track_loaded",deck=2,track=dict(title="test-track")))
                self.assertEqual((await asyncio.wait_for(received.get(),2))["track"]["title"],"test-track")
                self.assertNotIn(b"test-track",frames[0])
                await original(frames[0])
                await asyncio.wait_for(disconnected.wait(),2)
                self.assertTrue(received.empty())
            async with websockets.connect(url) as dj:
                send = await authenticate(dj,room.secret)
                await send(dict(type="faders",left=5,status="connected"))
                self.assertEqual((await asyncio.wait_for(received.get(),2))["left"],5)
        self.assertTrue(room.closed)
        self.assertFalse(room.code)
