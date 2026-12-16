"""Mac VJ devices and the optional in-process sender for a one-Mac set."""
import asyncio

import numpy as np

from server.assist.audio import BLOCK


def devices():
    import sounddevice as sd
    # Check the name as well as the index before opening a device after hotplug.
    for index, info in enumerate(sd.query_devices()):
        if info["max_input_channels"] > 0:
            yield {"id": f'{index}:{info["name"]}', "name": info["name"]}, index, info


def inputs():
    return [item for item, _, _ in devices()]


def capture(device_id, stop, deliver):
    import sounddevice as sd
    selected = next(((idx, info) for item, idx, info in devices() if item["id"] == device_id), None)
    if selected is None:
        raise ValueError("selected device is missing")
    idx, info = selected
    channels = min(2, info["max_input_channels"])
    rate = int(round(info["default_samplerate"]))
    if not 8000 <= rate <= 384000 or rate % 50:
        raise ValueError("unsupported sample rate")
    size = rate // 50
    # Only the analysis tap is mixed down. Audio for OBS stays on its own route.
    source = np.arange(size)
    target = np.arange(BLOCK) * (size / BLOCK)
    with sd.InputStream(device=idx, channels=channels, dtype="float32",
                        samplerate=rate, blocksize=0) as stream:
        while not stop.is_set():
            data, _ = stream.read(size)
            mono = data.mean(axis=1)
            deliver(mono if size == BLOCK else np.interp(target, source, mono))


class VirtualOutput:
    """Create a CoreMIDI source. Never open a physical MIDI destination."""
    def __init__(self, factory=None):
        self.factory = factory
        self.output = None

    def prepare(self):
        if self.output is None:
            if self.factory is None:
                import rtmidi
                self.factory = rtmidi.MidiOut
            try:
                port = self.factory()
                port.open_virtual_port("VJ ASSIST Receive")
                self.output = port
            except Exception as exc:
                raise OSError("CoreMIDIの仮想ポートを作成できません。") from exc
        return self

    def check(self):
        if self.output is None:
            raise OSError("「ポートを準備」を押してください。")

    def _cc7(self, channel, value):
        self.check()
        if not 0 <= channel <= 5 or not 0 <= value <= 127:
            raise ValueError("音量の送信範囲外です。")
        try:
            self.output.send_message([0xb0 | channel, 7, value])
        except Exception as exc:
            self.close()
            raise OSError("SYNCROOMへのMIDI送信に失敗しました。") from exc

    def volume(self, member, value):
        if not 1 <= member <= 5:
            raise ValueError("メンバーは1〜5です。")
        self._cc7(member, value)

    def monitor(self, value):
        self._cc7(0, value)

    def close(self):
        port, self.output = self.output, None
        if port is not None:
            port.close_port()


class Desktop:
    inputs = staticmethod(inputs)
    capture = staticmethod(capture)

    def __init__(self, browse, options):
        self.browse = browse
        self.options = options
        self.midi = VirtualOutput()
        self.ctx = None
        self.reader = None

    async def place(self, item):
        from server.assist.portable_dj import place_stream
        if self.ctx is None:
            raise ValueError("内蔵Bridgeの起動を待ってください。")
        await place_stream(self.ctx, item.deck, item.artist, item.title)

    async def local_sender(self, peer, send):
        from server.assist import dj
        from server.assist.portable_dj import bridge, route_packet, stream_bridge
        from bridge.mac_titles import ScreenTitles

        ocr, left = self.options()
        app = bridge(screen_left=left)
        async with app.router.lifespan_context(app):
            ctx = app.state.ctx
            reader = task = None
            if ocr:
                reader = await asyncio.to_thread(ScreenTitles, ctx.engine, ctx.local_titles, left)
                ctx.title_reader = reader
                task = asyncio.create_task(reader.run())
            self.ctx, self.reader = ctx, reader

            async def publish(packet):
                await send(route_packet(packet, left))

            try:
                await dj.forward(peer, publish, bridge_events=lambda push: stream_bridge(ctx, push))
            finally:
                self.ctx = self.reader = None
                if task:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
