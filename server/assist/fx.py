"""Shared BLITZ PULSE effects, with a separate session and clock for ASSIST."""
import time

from server.state import AppState


class AssistFX(AppState):
    def __init__(self, desk):
        super().__init__()
        self.desk = desk
        self.live_fx["visual_mode"] = "overlay"
        self.transport = None
        self.estimate = None

    async def broadcast(self, message):
        # /live already broadcasts the settings and timing to every output.
        if message.get("type") == "fx_clock":
            self.transport = message

    def visual_settings(self):
        cues = self.desk.cues
        self.link_connected = bool(cues.task and cues.mode in ("test","local"))
        if self.live_fx["visual"] == "random":
            deck = cues.audible_deck() or cues.master
            pair = cues.loaded.get(deck) if deck in cues.playing else None
            track = self.desk.audio.track
            if not pair and track:
                pair = track.get("artist",""), track.get("title","")
            self.tempo_master_deck = deck or 1
            self.decks = {str(self.tempo_master_deck):dict(
                playing=True,artist=pair[0],title=pair[1])} if pair else {}
        return super().visual_settings()

    def sample(self):
        if self.live_fx["sync"] != "deck":
            return None
        now = round(time.time()*1000)
        if (self.link_connected and self.transport and self.transport.get("bpm")
                and 0 <= now-self.transport["at"] < 850):
            return self.transport
        bpm = self.desk.audio.meter["bpm"]
        if not bpm:
            self.estimate = None
            return None
        old = self.estimate
        if not old or old["bpm"] != bpm or now-old["at"] >= 200:
            beat = old["beat"]+(now-old["at"])*old["bpm"]/60000 if old else 0
            self.estimate = dict(bpm=float(bpm),beat=beat,at=now,estimated=True)
        return self.estimate
