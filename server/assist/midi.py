"""WinMM input only. Normalize the three faders before sending them to the VJ."""
from __future__ import annotations

import ctypes as c
import json
import re
import time
from collections import deque

from server.config import REPO_ROOT
from server.realtime.flx4 import FaderInput

PROFILES = REPO_ROOT / "data/assist-midi.json"
LABELS = ("左の縦フェーダー", "右の縦フェーダー", "横フェーダー")
# DDJ-FLX2 M7/M8 and DDJ-FLX4 3-7/3-8 share MSBs. Ignore fine CC51/63.
FLX4 = [[0, 19, False], [1, 19, False], [6, 31, False]]
FLX_PORT = re.compile(r"(?<![A-Z0-9])DDJ[- ]?FLX[- ]?([24]|10)(?![A-Z0-9])", re.I)
ASSIGN_NOTES = {22: "A", 24: "B", 29: "THRU"}


def cross_gain(faders, deck):
    """Use the conventional A/B routing until each switch sends its position."""
    route = faders.get("assign", (None, None))[deck-1] or ("A", "B")[deck-1]
    cross = faders.get("cross")
    if route == "THRU" or cross is None:
        return 1.0
    return (127-cross if route == "A" else cross)/127


def devices(api):
    if not api:
        return {}
    caps = c.create_string_buffer(76)
    result = {}
    for index in range(api.midiInGetNumDevs()):
        if not api.midiInGetDevCapsW(c.c_size_t(index), caps, len(caps)):
            result[index] = c.wstring_at(c.addressof(caps)+8, 32).split("\0")[0]
    return result


def learn(messages):
    """A single, directional sweep. Reject crosstalk and paired fine CCs."""
    series = {}
    for channel, cc, value in messages:
        series.setdefault((channel, cc), []).append(value)
    choices = []
    for (channel, cc), values in series.items():
        if 32 <= cc < 64 and (channel, cc-32) in series:
            continue
        if len(set(values)) < 5 or abs(values[-1]-values[0]) < 80:
            continue
        travel = sum(abs(a-b) for a,b in zip(values, values[1:]))
        if travel <= 1.5*abs(values[-1]-values[0]):
            choices.append([channel, cc, values[-1] < values[0]])
    return choices[0] if len(choices) == 1 else None


class MidiInput(FaderInput):
    def __init__(self, profile=None):
        super().__init__()
        self.name = None
        self.flx10 = False
        self.assign = [None, None]
        self.cross = None
        self.collect = None
        self.profile = profile
        if profile is None and PROFILES.exists():
            try:
                self.profile = json.loads(PROFILES.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.profile = {}
        self.controls = []

    def _find(self):
        ports = devices(self._api)
        if self.profile is None:
            matches = [i for i, name in ports.items() if FLX_PORT.search(name)]
            self.controls = FLX4
        elif isinstance(self.profile, dict):
            matches = [i for i, name in ports.items() if self.profile.get("name") == name]
            self.controls = self.profile.get("controls", [])
        else:
            return None
        if len(matches) != 1:
            self.name = None
            self.flx10 = False
            return None
        self.name = ports[matches[0]]
        model = FLX_PORT.search(self.name)
        self.flx10 = self.profile is None and bool(model and model[1] == "10")
        return matches[0]

    @property
    def play_supported(self):
        model = FLX_PORT.search(self.name or "")
        return bool(model and model[1] == "4")

    def _message(self, handle, message, user, data, stamp):
        if message != 0x3C3:
            return
        channel, cc, value = data & 15, (data >> 8) & 127, (data >> 16) & 127
        if data & 0xf0 != 0xb0:
            if self.play_supported:
                # Reuse the FLX4 PLAY note decoder, without overriding the
                # user's fader profile or opening another MIDI device.
                super()._message(handle, message, user, data, stamp)
            # FLX10 M11 sends a group of three notes, only one active.
            if (self.flx10 and data & 255 in (0x90, 0x91)
                    and value == 127 and cc in ASSIGN_NOTES):
                self.assign[channel] = ASSIGN_NOTES[cc]
            return
        collection = self.collect
        if collection is not None:
            collection.append((channel, cc, value))
        for i, control in enumerate(self.controls):
            if control and [channel, cc] == control[:2]:
                level = 127-value if control[2] else value
                if i == 2:
                    self.cross = level
                elif i < 2:
                    self.levels[i] = level

    def close(self):
        super().close()
        self.cross = None
        self.assign = [None, None]

    def packet(self):
        self.poll()
        packet = dict(type="faders", status=self.status, left=self.levels[0],
                      right=self.levels[1], cross=self.cross)
        if self.flx10:
            packet["assign"] = self.assign.copy()
        return packet


def configure():
    reader = MidiInput()
    ports = devices(reader._api)
    if not ports:
        print("MIDI入力がありません。")
        return
    for index, name in ports.items():
        print(index, name)
    pick = input("使う機器の番号を入力 > ").strip()
    if not pick.isdecimal() or int(pick) not in ports:
        return
    name = ports[int(pick)]
    controls = []
    reader.profile = dict(name=name, controls=controls)
    reader.poll()
    if reader.status != "connected":
        print("機器を開けません。同名の機器が複数あるか、別アプリが使用中です。")
        return
    try:
        for label in LABELS:
            while True:
                action = input(f"{label}を下端（横は左端）にし、Enterで開始。sで省略 > ")
                if action.strip().lower() == "s":
                    controls.append(None)
                    break
                print("今から5秒以内に、反対側まで一度だけ動かしてください。", flush=True)
                data = reader.collect = deque(maxlen=4096)
                time.sleep(5)
                reader.collect = None
                key = learn(data)
                if key and not any(prev and prev[:2] == key[:2] for prev in controls):
                    controls.append(key)
                    print(f"CH {key[0]+1} / CC {key[1]}　反転 {key[2]}")
                    break
                print("信号を特定できません。もう一度試してください。")
        if any(controls) and input("この機器の割り当てを保存しますか？ y/N > ").lower() == "y":
            PROFILES.parent.mkdir(parents=True, exist_ok=True)
            PROFILES.write_text(json.dumps(reader.profile, ensure_ascii=False),encoding="utf-8")
            print("保存しました。DJ接続または送信アプリを起動し直してください。")
    finally:
        reader.close()


if __name__ == "__main__":
    configure()
