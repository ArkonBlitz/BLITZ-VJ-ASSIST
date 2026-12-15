"""One physical alignment per transport session. No fader-level guesses."""
import asyncio
import json
import logging
import time
from collections import deque

import websockets

log = logging.getLogger("bridge.sides")


class AutoSides:
    def __init__(self, engine, left, screen, port):
        self.engine = engine
        self.left = left
        self.screen = screen
        self.port = port
        self.presses = deque(maxlen=5)
        self.locked = None
        self.reset()

    def reset(self):
        self.presses.clear()
        self.sample = None
        self.count = 0
        self.next_check = 0
        self.conflict = False
        self.engine.side_lock = "pending"

    def begin(self, state):
        self.reset()
        if self.locked:
            pid, labels, method = self.locked
            # Keep the lock only for the same confirmed transport, never by PID alone.
            if pid == state.pid and any(
                state.deck_of(block) == number and block not in state._unconfirmed
                for block, number in labels.items()
            ):
                self.engine.side_lock = method
            else:
                self.locked = None

    async def finish(self, state, method):
        self.locked = (state.pid, state.confirmed_numbers(), method)
        self.engine.side_lock = method
        log.info("Physical sides fixed by %s: left=%d right=%d", method, self.left, 3-self.left)
        await self.engine._emit("deck_sides_locked", source_timestamp=None,
                                received_timestamp=time.time())

    async def listen(self):
        # Share the existing WinMM handle even if OBS isn't open yet.
        while True:
            try:
                if self.engine.side_lock != "pending":
                    await asyncio.sleep(.4)
                    continue
                async with websockets.connect(
                    f"ws://127.0.0.1:{self.port}/ws/faders?pair=1",
                    open_timeout=2, close_timeout=1, max_size=2048
                ) as ws:
                    async for raw in ws:
                        if self.engine.side_lock != "pending":
                            break
                        msg = json.loads(raw)
                        if msg.get("type") == "physical-play" and msg.get("side") in (1, 2):
                            at = float(msg["at"])
                            if 0 <= time.monotonic() - at < .35:
                                self.presses.append((at, msg["side"]))
            except (OSError, ValueError, KeyError, TypeError, AttributeError, TimeoutError, websockets.WebSocketException):
                await asyncio.sleep(1)

    def midi_match(self, now):
        presses = [(at, side) for at, side in self.presses if 0 <= now-at <= 1.2]
        if len(presses) != 1:
            return None
        at, side = presses[0]
        if not .55 <= now-at <= .9:
            return None
        starts = [(n, start) for n, start in self.engine._deck_started_at.items()
                  if at-.25 <= start <= now]
        if len(starts) != 1:
            return None
        n, start = starts[0]
        if (n in (1, 2) and at <= start <= at+.45 and self.engine._deck_moving.get(n)
                and now-self.engine._last_progress_at.get(n, 0) < .2):
            return n, side

    async def tick(self, provider, master, positions):
        state = provider._state
        if self.engine.side_lock != "pending" or state is None or self.conflict:
            return
        now = time.monotonic()
        if (master is None or master not in positions or master != provider._current_master_block
                or provider._new_master_block is not None or master in state._unconfirmed
                or state.deck_of(master) not in (1, 2) or state.confirmed_deck_count > 2):
            self.count = 0
            self.sample = None
            return
        number = state.deck_of(master)
        if number != self.engine.tempo_master_deck:
            self.sample, self.count = None, 0
            return
        if self.screen and now >= self.next_check:
            self.next_check = now + .22
            try:
                from bridge.master_indicator import read_side
                side = await asyncio.to_thread(read_side, state.pid)
            except Exception as exc:
                log.warning("MASTER indicator unavailable: %s", type(exc).__name__)
                side = None
                self.next_check = now + 2
            if self.engine.side_lock != "pending" or state is not provider._state:
                return
            sample = (master, number, side) if side else None
            self.count = self.count+1 if sample and sample == self.sample else int(bool(sample))
            self.sample = sample
        if self.sample and self.sample[:2] != (master, number):
            self.sample, self.count = None, 0
        midi = self.midi_match(now)
        if self.sample:
            _, previous, side = self.sample
            method = "screen"
            if midi and (midi[0] == previous) != (midi[1] == side):
                self.conflict = True
                log.warning("MASTER display and FLX4 disagree; awaiting manual calibration")
                self.engine.side_lock = "conflict"
                await self.engine._emit("deck_sides_conflict", source_timestamp=None,
                                        received_timestamp=time.time())
                return
            if self.count < 4:
                return
        elif midi:
            previous, side = midi
            method = "midi"
        else:
            return
        assigned = self.left if side == 1 else 3-self.left
        target = next((block for block in positions if state.deck_of(block) == previous
                       and block not in state._unconfirmed), None)
        if target is None:
            return
        if previous != assigned:
            state.assign_number(target, assigned)
            await self.engine.swap_deck_labels(1, 2)
        await self.finish(state, method)
