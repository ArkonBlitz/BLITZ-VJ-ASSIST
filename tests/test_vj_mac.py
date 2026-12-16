"""Mac-specific console tests with simulated devices and an in-memory Bridge."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

import numpy as np

from server.assist import mac_vj, room
from server.assist.app import build
from server.assist.portable_dj import bridge
from server.config import AppConfig


class DeviceTests(unittest.TestCase):
    def test_capture_44100_and_48000(self):
        for rate in (44100, 48000):
            sd = MagicMock()
            sd.query_devices.return_value = [
                dict(name="output", max_input_channels=0),
                dict(name="SYNCROOM", max_input_channels=2, default_samplerate=rate)]
            stop = threading.Event()
            samples = np.tile([.1, .5], (rate // 50, 1))
            stream = sd.InputStream.return_value.__enter__.return_value
            stream.read.return_value = samples, False
            result = []

            def receive(data):
                result.append(data)
                stop.set()

            with patch.dict("sys.modules", sounddevice=sd):
                self.assertEqual(mac_vj.inputs(), [{"id": "1:SYNCROOM", "name": "SYNCROOM"}])
                with self.assertRaises(ValueError):
                    mac_vj.capture("1:old device", stop, receive)
                sd.InputStream.assert_not_called()
                mac_vj.capture("1:SYNCROOM", stop, receive)
                sd.InputStream.assert_called_once_with(device=1, channels=2, dtype="float32",
                                                        samplerate=rate, blocksize=0)
            self.assertEqual(result[0].shape, (960,))
            np.testing.assert_allclose(result[0], .3)

    def test_virtual_port_cc7(self):
        port = Mock()
        midi = mac_vj.VirtualOutput(lambda: port)
        with self.assertRaises(OSError):
            midi.check()
        midi.prepare()
        midi.prepare()
        port.open_virtual_port.assert_called_once_with("VJ ASSIST Receive")
        port.open_port.assert_not_called()
        midi.monitor(74)
        midi.volume(1, 0)
        midi.volume(5, 127)
        self.assertEqual([args[0][0] for args in port.send_message.call_args_list],
                         [[176,7,74],[177,7,0],[181,7,127]])
        with self.assertRaises(ValueError):
            midi.volume(0, 0)
        midi.close()
        port.close_port.assert_called_once()

    def test_finder_path(self):
        with patch.dict(room.os.environ, LOCALAPPDATA=""), patch.object(room.sys, "platform", "darwin"), patch.object(
                room.shutil, "which", side_effect=[None, "/usr/local/bin/cloudflared"]):
            self.assertEqual(room.executable(), "/usr/local/bin/cloudflared")


class LocalDJ(unittest.IsolatedAsyncioTestCase):
    async def test_sender_without_external_port(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "videos").mkdir()
            config = AppConfig()
            config.resolve_path = lambda path: root / path
            host = mac_vj.Desktop(None, lambda: (False, 1))
            app = build(config, desktop=host)
            desk = app.state.console
            self.assertIs(desk.audio.capture_fn, mac_vj.capture)
            cues = desk.cues
            mock = bridge(mock=True)

            async def until(condition):
                for _ in range(200):
                    if condition():
                        return
                    await asyncio.sleep(.015)
                self.fail(cues.status)

            with patch("server.assist.portable_dj.bridge", return_value=mock), patch(
                    "server.assist.dj.faders", new=lambda send: asyncio.sleep(30)):
                cues.connect("", "", loopback=True)
                task = cues.task
                try:
                    await until(lambda: host.ctx is not None)
                    await host.place(SimpleNamespace(deck=2, artist="DJ", title="Test"))
                    await host.ctx.engine.flush_settles()
                    await until(lambda: cues.loaded.get(2) == ("DJ", "Test"))
                    self.assertIsNone(host.reader)
                    self.assertFalse(cues.playing)
                finally:
                    cues.stop()
                    await asyncio.gather(task, return_exceptions=True)
                self.assertIsNone(host.ctx)
