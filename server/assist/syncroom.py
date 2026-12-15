"""SYNCROOM member volumes on the local VJ's PC only. No audio is transported."""
import asyncio
import ctypes as c
import sys
import time

from pydantic import BaseModel, Field, StrictBool, StrictInt

from server.assist import midi_loopback

# Assignment IDs only. Zero still means unassigned in existing clients.
SELF = -1


class Routing(BaseModel):
    # Position is DJ number minus one. Do not infer SYNCROOM order from join order.
    members: list[StrictInt] = Field(min_length=6, max_length=6)
    volumes: list[StrictInt] = Field(min_length=6, max_length=6)
    self_monitor: StrictBool = False
    # Following a restart, invitations have to reconnect before a live DJ can
    # be selected. Restore the last mix as a fade baseline without sending it.
    previous_live: StrictInt | None = None

    def routes(self):
        if any(not SELF <= m <= 5 for m in self.members) or any(not 1 <= v <= 127 for v in self.volumes):
            raise ValueError("自分またはメンバー1〜5を選び、音量は1〜127で指定してください。")
        used = [m for m in self.members if m]
        if not used or len(set(used)) != len(used):
            raise ValueError("自分と各メンバーはそれぞれ1枠までです。1人以上割り当ててください。")
        if self.self_monitor and SELF not in used:
            raise ValueError("モニター連動には「自分（このPC）」の割り当てが必要です。")
        return {dj: (m, self.volumes[dj-1]) for dj, m in enumerate(self.members, 1) if m}


def output_id(api):
    ports = []
    for i in range(api.midiOutGetNumDevs()):
        caps = c.create_string_buffer(84)
        if not api.midiOutGetDevCapsW(c.c_size_t(i), caps, len(caps)):
            name = c.wstring_at(c.addressof(caps)+8, 32).split("\0")[0]
            if name == midi_loopback.OUT:
                ports.append(i)
    if len(ports) != 1:
        raise OSError("専用MIDIポートがありません。「ポートを準備」を押してください。")
    return ports[0]


def prepare():
    if sys.platform != "win32":
        raise OSError("Windows MIDI サービスが必要です。")
    api = c.WinDLL("winmm")
    try:
        output_id(api)
    except OSError:
        midi_loopback.create()
        for _ in range(20):
            time.sleep(.1)
            try:
                output_id(api)
                return
            except OSError:
                pass
        output_id(api)


class MidiOut:
    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Windows専用です。")
        self.api = c.WinDLL("winmm")
        self.handle = c.c_void_p()
        self.index = output_id(self.api)
        if self.api.midiOutOpen(c.byref(self.handle), self.index, 0, 0, 0):
            raise OSError("VJ ASSIST Send を開けません。")

    def check(self):
        if output_id(self.api) != self.index:
            raise OSError("MIDI機器が変わりました。連動を設定し直してください。")

    def volume(self, member, value):
        # Yamaha PC manual 7-5-1. Remote members use MIDI channels 2..6.
        if not 1 <= member <= 5 or not 0 <= value <= 127:
            raise ValueError("音量の送信範囲外です。")
        self._cc7(member, value)

    def monitor(self, value):
        # CH1 controls local monitoring only. Never change input (13) or master (16).
        self._cc7(0, value)

    def _cc7(self, channel_index, value):
        if not 0 <= channel_index <= 5 or not 0 <= value <= 127:
            raise ValueError("音量の送信範囲外です。")
        if self.api.midiOutShortMsg(self.handle, (0xB0 | channel_index) | (7 << 8) | (value << 16)):
            raise OSError("SYNCROOMへのMIDI送信に失敗しました。")

    def close(self):
        self.api.midiOutClose(self.handle)


class Syncroom:
    def __init__(self, factory=MidiOut):
        self.factory = factory
        self.port = self.task = None
        self.resends = []
        self.routes = {}
        self.self_monitor = False
        self.values = {}
        self.error = ""
        self.revision = 0

    def status(self):
        return dict(enabled=bool(self.routes), self_monitor=self.self_monitor,
                    error=self.error, revision=self.revision,
                    fading=self.task is not None, levels=self.values.copy(),
                    members=[self.routes.get(i, (0, 74))[0] for i in range(1,7)],
                    volumes=[self.routes.get(i, (0, 74))[1] for i in range(1,7)])

    def cancel(self):
        for handle in self.resends:
            handle.cancel()
        self.resends.clear()
        if self.task:
            self.task.cancel()
            self.task = None

    def stop(self):
        self.cancel()
        if self.port:
            self.port.close()
            self.port = None
        self.routes = {}
        self.self_monitor = False
        self.values = {}
        self.error = ""
        self.revision += 1

    def failed(self, exc):
        self.cancel()
        if self.port:
            self.port.close()
            self.port = None
        self.error = str(exc) or "専用MIDIポートを確認してください。"
        self.revision += 1

    def apply(self, config, live):
        routes = config.routes()
        if config.previous_live is not None and (live is not None or config.previous_live not in routes):
            raise ValueError("復元は本番DJ未選択時に割り当て済みのDJを指定してください。")
        if live and live not in routes:
            raise ValueError("本番DJにもメンバーを割り当ててください。")
        port = self.port or self.factory()
        self.cancel()
        self.port, self.routes, self.values = port, routes, {}
        self.self_monitor = config.self_monitor
        self.error = ""
        self.revision += 1
        if config.previous_live is not None:
            self.values = self.targets(config.previous_live)
        else:
            self.switch(live, "cut", 0)

    def targets(self, live):
        return {m: v if dj == live else 0 for dj, (m,v) in self.routes.items()
                if m != SELF or self.self_monitor}

    def write(self, targets, force=False):
        for m, value in sorted(targets.items(), key=lambda pair: pair[1]):
            if force or self.values.get(m) != value:
                if m == SELF:
                    self.port.monitor(value)
                else:
                    self.port.volume(m, value)
                self.values[m] = value

    def finish(self, target):
        # WinMM accepting a CC does not mean SYNCROOM applied it. Leave a gap
        # between channels and repeat the endpoints even if rounding reached
        # the last value early. A new take or OFF cancels the entire batch.
        self.write(target, force=True)
        if not target:
            return
        loop = asyncio.get_running_loop()
        channels = sorted(target.items(), key=lambda pair: pair[1])
        for index, (member, volume) in enumerate(channels * 3, 1):
            delay = index * (.18 if len(channels) == 1 else .09)
            self.resends.append(loop.call_later(delay, self.resend, member, volume))

    def resend(self, member, volume):
        if not self.port or self.values.get(member) != volume:
            return
        try:
            self.port.check()
            self.write({member: volume}, force=True)
        except OSError as exc:
            self.failed(exc)

    def switch(self, live, style, ms):
        if not self.routes:
            return
        if live and live not in self.routes:
            raise ValueError("このDJのSYNCROOMメンバーが未設定です。連動設定を確認してください。")
        if self.error:
            raise ValueError(self.error)
        self.cancel()
        target = self.targets(live)
        try:
            self.port.check()
            if style == "cut" or not ms or target == self.values:
                self.finish(target)
            else:
                self.write(self.values.copy(), force=True)
                self.task = asyncio.create_task(self.fade(target, style, ms / 1000))
        except OSError as exc:
            self.failed(exc)
            raise ValueError(self.error) from exc

    async def fade(self, target, style, duration):
        start = time.monotonic()
        initial = self.values.copy()
        try:
            while True:
                t = min(1., (time.monotonic()-start)/duration)
                if t >= 1:
                    self.finish(target)
                    break
                out, incoming = (max(0,1-2*t), max(0,2*t-1)) if style=="fade" else (1-t,t)
                self.write({m: round(initial[m]*out + end*incoming) for m,end in target.items()})
                await asyncio.sleep(.02)
        except OSError as exc:
            self.task = None
            self.failed(exc)
        finally:
            if self.task is asyncio.current_task():
                self.task = None
