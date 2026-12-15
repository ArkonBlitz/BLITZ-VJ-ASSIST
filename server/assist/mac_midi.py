"""CoreMIDI input for the sender. No output ports, virtual devices or callbacks."""
import time

from server.assist.midi import FLX4, FLX_PORT, MidiInput


class MacMidiInput(MidiInput):
    def __init__(self, factory=None):
        super().__init__(profile={})
        self.controls = FLX4
        self._input = None
        self._factory = factory

    def _refresh(self):
        if self._input is None:
            if self._factory is None:
                import rtmidi
                self._factory = rtmidi.MidiIn
            self._input = self._factory()
        matches = [(i, name) for i, name in enumerate(self._input.get_ports())
                   if FLX_PORT.search(name)]
        if len(matches) != 1:
            self.close()
            if matches:
                self.status = "busy"
            return
        index, name = matches[0]
        if self.name == name and self._device == index and self._input.is_port_open():
            return
        if self.name is not None:
            self.close()
            return
        self._input.open_port(index, "BLITZ DJ Sender")
        self.name, self._device = name, index
        self.flx10 = FLX_PORT.search(name)[1] == "10"
        self.status = "connected"

    def poll(self):
        now = time.monotonic()
        try:
            if now >= self._next_check:
                self._next_check = now + 1
                self._refresh()
            if self.name is None:
                return
            # Bound work per tick so a busy controller cannot starve the network.
            for _ in range(256):
                event = self._input.get_message()
                if event is None:
                    break
                data, _ = event
                if len(data) == 3:
                    self._message(None, 0x3C3, 0, int.from_bytes(bytes(data), "little"), 0)
        except Exception:
            # CoreMIDI may disappear mid-read. Keep track delivery independent.
            self.close()
            self.status = "busy"
            self._next_check = now + 3

    def close(self):
        device, self._input = self._input, None
        self.name = None
        self.flx10 = False
        super().close()
        if device is not None:
            try:
                device.close_port()
            except Exception:
                pass
