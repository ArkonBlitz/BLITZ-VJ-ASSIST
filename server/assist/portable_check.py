"""Offline checks for the actual frozen VJ build. No microphone or DJ connection."""
import asyncio
from contextlib import contextmanager
import json
import re
import socket
import threading
import time
from urllib.request import build_opener, ProxyHandler, Request
import wave


@contextmanager
def serve(app):
    import uvicorn
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = "127.0.0.1:" + str(sock.getsockname()[1])
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", log_config=None))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                if not worker.is_alive():
                    raise RuntimeError("Server exited early")
                time.sleep(.05)
            if not server.started:
                raise RuntimeError("Startup timeout")
            yield base
        finally:
            server.should_exit = True
            worker.join(8)
            if worker.is_alive():
                raise RuntimeError("Shutdown timeout")


async def output(base):
    import websockets
    async with websockets.connect("ws://" + base + "/live?view=output&mix=2&fx=1&player=3",
                                  origin="http://" + base, open_timeout=4) as ws:
        frame = json.loads(await asyncio.wait_for(ws.recv(), 4))
        assert "program" in frame and "mix" in frame


def check(root, *, desktop=None):
    import numpy as np
    import sqlcipher3.dbapi2
    from tkinter import filedialog
    from shazamio import Shazam
    if desktop is None:
        import soundcard
        from winrt.windows.media.ocr import OcrEngine
    else:
        import sounddevice
        import rtmidi
        assert sounddevice.get_portaudio_version()
        assert rtmidi.API_MACOSX_CORE in rtmidi.get_compiled_api()
    from bridge.app import build_bridge_app
    from server.assist import app
    from server.assist.library import decode
    from server.config import load_config, REPO_ROOT
    from server.detection.rekordbox_history import _import_pyrekordbox
    from server.web.routes_admin import _extract_video_id

    assert root == REPO_ROOT and (root / "config.yaml").is_file() and (root / ".env").is_file()
    _import_pyrekordbox()
    cfg = load_config()
    track = root / "test - audio.wav"
    with wave.open(str(track), "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", ""))
        wav.writeframes(np.random.default_rng(123).integers(-12000, 12000, 24000, dtype="<i2").tobytes())
    assert decode(track)[2]
    print("PASS audio / metadata / OCR imports and PyAV decoding", flush=True)
    opener = build_opener(ProxyHandler({}))

    def read(base, url):
        with opener.open("http://" + base + url, timeout=5) as response:
            return response.read().decode("utf-8")

    with serve(build_bridge_app(cfg, mock=True)) as bridge:
        assert read(bridge, "/") and read(bridge, "/diagnostic.js")
        assert json.loads(read(bridge, "/api/status"))
        app.LOCAL = "ws://" + bridge + "/events"
        with serve(app.build(cfg, desktop=desktop)) as base:
            if desktop:
                assert isinstance(json.loads(read(base, "/devices")), list)
            pages = read(base, "/") + read(base, "/output")
            assets = set(re.findall(r'(?:src|href)="(/static/[^"]+)"', pages))
            assert len(assets) >= 9
            assert "한국어" in pages and "blitzLocale" in read(base, "/ui-language.js")
            for code in ("en", "ko", "ja"):
                req = Request(f"http://{base}/language?code={code}", data=b"{}",
                              headers={"Origin": "http://" + base, "X-Assist": "1",
                                       "Content-Type": "application/json"})
                with opener.open(req, timeout=5) as response:
                    assert json.load(response)["language"] == code
                assert json.loads(read(base, "/status"))["language"] == code
                assert (root / "data/ui-language.txt").read_text("ascii") == code
            print("PASS console language ja / en / ko", flush=True)
            for path in assets:
                assert read(base, path)
            assert "dj_roster" in json.loads(read(base, "/status"))
            asyncio.run(output(base))
    assert (root / "data/assist-v1.sqlite3").is_file()
    print("PASS Bridge / VJ console / OBS websocket / static files / SQLite", flush=True)
