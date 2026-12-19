"""Explicit device capture. Only a short rolling buffer lives in memory."""
from __future__ import annotations

import asyncio
import io
import threading
import time
import wave
from collections import deque

import numpy as np

from server.assist.library import RATE
from server.web.spectrum import bands

BLOCK = 960
FPS = 48000 // BLOCK
# Filter before decimation, otherwise high hats alias into the fingerprint.
REDUCTION = 48000 // RATE
FILTER = np.sinc(np.arange(-48, 49)*.155)*np.hanning(97)
FILTER /= FILTER.sum()


def inputs():
    import soundcard as sc

    return [{"id": d.id, "name": d.name} for d in sc.all_microphones()]


def capture(device_id, stop, deliver):
    import soundcard as sc

    device = next((d for d in sc.all_microphones() if d.id == device_id), None)
    if device is None:
        raise ValueError("selected device is missing")
    # The default single WASAPI period drops packets on the Yamaha WDM
    # endpoint. Allow 100 ms of headroom, still consume 20 ms at a time.
    with device.recorder(samplerate=48000, blocksize=5*BLOCK) as recorder:
        while not stop.is_set():
            deliver(recorder.record(numframes=BLOCK).mean(axis=1))


def tempo(onsets):
    if len(onsets) < 4*FPS:
        return None
    x = np.asarray(onsets)
    x = x - x.mean()
    corr = np.correlate(x, x, mode="full")[len(x)-1:]
    if corr[0] < 1e-6:
        return None
    lag = 16 + int(corr[16:41].argmax())
    if corr[lag] < .18*corr[0]:
        return None
    left, middle, right = corr[lag-1:lag+2]
    shift = .5*(right-left)/max(1e-9, 2*middle-left-right)
    return round(60*FPS/(lag+np.clip(shift, -.5, .5)), 1)


class Listener:
    """All state except the capture event is owned by the asyncio loop."""

    def __init__(self, library):
        self.library = library
        self.capture_fn = capture
        self.stop_event = threading.Event()
        self.stop_event.set()
        self.error = ""
        self.device = ""
        self.revision = 0
        self.on_match = None
        self.on_sound = None
        self.on_stop = None
        self.audible = False
        self.quiet = 0
        self.video_library = None
        self.video_ids = frozenset()
        self.track = None
        self.reset()

    def reset(self):
        self.revision += 1
        self.track = self.previous = self.clip = self.previous_clip = None
        self.blocks = deque(maxlen=6*FPS)
        self.tail = np.zeros(len(FILTER)-1)
        self.onsets = deque(maxlen=10*FPS)
        self.meter = dict(db=-90, bpm=None, pulse=0, bands=[0]*48)
        self.low = self.silent = self.frames = 0
        self.busy = False
        if self.on_match:
            self.on_match()

    def _close_input(self):
        self.stop_event.set()
        self.audible = False
        self.quiet = 0
        self.device = self.error = ""
        self.reset()

    def stop(self):
        self._close_input()
        if self.on_stop:
            self.on_stop()

    def start(self, device):
        self._close_input()
        loop = asyncio.get_running_loop()
        self.stop_event = event = threading.Event()
        self.device = device

        def receive(data):
            if event.is_set():
                return
            if data is None:
                self._close_input()
                self.error = "入力を開けないか、切断されました。機器を確認して再開してください。"
            else:
                self.feed(data)

        def worker():
            try:
                self.capture_fn(device, event, lambda data: loop.call_soon_threadsafe(receive, data))
            except Exception:
                if not event.is_set() and not loop.is_closed():
                    loop.call_soon_threadsafe(receive, None)

        threading.Thread(target=worker, daemon=True, name="assist-input").start()

    def feed(self, mono):
        self.frames += 1
        db = max(-90, round(10*np.log10(np.mean(mono**2)+1e-10)))
        self.meter["db"] = db
        # This timer survives recognition resets and starts only after actual audio.
        self.quiet = self.quiet+1 if db < -65 else 0
        if (not self.audible and db >= -55) or (self.audible and self.quiet >= 2*FPS):
            self.audible = db >= -55
            if self.on_sound:
                self.on_sound(self.audible)
        if db < -55:
            self.silent += 1
            if self.silent >= FPS:
                if self.silent == FPS:
                    self.reset()
                    self.silent = FPS
                return
        else:
            self.silent = 0
        joined = np.concatenate((self.tail, mono))
        self.tail = joined[-(len(FILTER)-1):].copy()
        self.blocks.append(np.convolve(joined, FILTER, mode="valid")[::REDUCTION].copy())
        spectrum = bands(mono)
        low = max(spectrum[:3])
        onset = max(0., low - self.low)
        self.low = low
        self.onsets.append(onset)
        self.meter.update(bands=spectrum, pulse=min(1., max(self.meter["pulse"]*.84, onset*3)))
        if self.frames % FPS == 0:
            self.meter["bpm"] = tempo(self.onsets)
        window, period = (3, 1) if self.video_ids else (6, 2)
        if len(self.blocks) >= window*FPS and self.frames % (period*FPS) == 0 and not self.busy:
            self.busy = True
            self.pending = asyncio.create_task(self.identify(self.revision, self.frames, time.monotonic()))

    async def identify(self, revision, frame, captured=None):
        try:
            samples = np.concatenate(self.blocks)
            ids = self.video_ids
            clip = (await asyncio.to_thread(self.video_library.match, samples[-3*RATE:], ids)
                    if ids else None)
            if clip:
                clip["captured"] = captured if captured is not None else time.monotonic()
            hit = (await asyncio.to_thread(self.library.match, samples)
                   if not ids or len(samples) >= 6*RATE else None)
            if revision == self.revision:
                if captured is not None and time.monotonic() - captured > 2:
                    hit = clip = None
                self.error = ""
                self.observe(hit, frame, clip)
        except Exception:
            if revision == self.revision:
                self.observe(None, frame)
                self.error = "指紋DBを照合できません。"
        finally:
            if revision == self.revision:
                self.busy = False

    @staticmethod
    def consistent(hit, previous, frame):
        if hit and previous:
            old, at = previous
            elapsed = (frame - at) / FPS
            if (hit["id"] == old["id"] and 0 < elapsed <= 4 and
                    abs(hit["position"] - old["position"] - elapsed) < .45):
                return hit
        return None

    def observe(self, hit, frame, clip=None):
        confirmed = self.consistent(hit, self.previous, frame)
        video = self.consistent(clip, self.previous_clip, frame)
        # Separate ID spaces let video-only libraries work without song registration.
        if not confirmed and video:
            confirmed = dict(video, id=-video["id"])
        self.previous_clip = (clip, frame) if clip else None
        self.previous = (hit, frame) if hit else None
        if ((self.track or {}).get("id") != (confirmed or {}).get("id")
                or (self.clip or {}).get("id") != (video or {}).get("id")):
            self.revision += 1
            self.busy = False
        self.clip = video
        self.track = confirmed
        if self.on_match:
            self.on_match()

    async def external(self):
        """One explicit lookup. No background uploads or temporary audio files."""
        from shazamio import Shazam

        data = io.BytesIO()
        with wave.open(data, "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", ""))
            wav.writeframes((np.clip(np.concatenate(self.blocks), -1, 1)*32767).astype("<i2").tobytes())
        result = await asyncio.wait_for(Shazam().recognize(data.getvalue()), timeout=12)
        track = result.get("track") or {}
        return {"artist": track.get("subtitle", ""), "title": track.get("title", "")}
