"""ScreenCaptureKit and Vision run in the Sender process on macOS 14+."""
import ctypes as c
import sys
from pathlib import Path
import numpy as np


class Vision:
    def __init__(self, library=None):
        base = (Path(sys.executable).parent.parent / "Frameworks" if getattr(sys, "frozen", False)
                else Path(__file__).resolve().parents[1] / "build")
        self.lib = c.CDLL(str(library or base / "MacDeckVision.dylib"))
        i, p = c.c_int32, c.c_void_p
        self.lib.vj_access.argtypes = [i]
        self.lib.vj_capture.argtypes = [i, p, i]
        self.lib.vj_recognize.argtypes = [p, i, i, p, i]
        self.lib.vj_fixture.argtypes = [p, i]
        self.lib.vj_fixture.restype = None

    def access(self, prompt=False):
        return bool(self.lib.vj_access(int(prompt)))

    def capture(self, pid):
        pixels = np.empty(10240 * 840 * 4, np.uint8)
        width = self.lib.vj_capture(pid, pixels.ctypes.data, pixels.size)
        if width > 0:
            return pixels[:width*840*4].reshape(840, width, 4)[:, :, :3]

    def text(self, pixels):
        pixels = np.ascontiguousarray(pixels, dtype=np.uint8)
        h, w = pixels.shape
        out = c.create_string_buffer(2048)
        n = self.lib.vj_recognize(pixels.ctypes.data, w, h, out, len(out))
        self.result = n
        return out.raw[:n].decode("utf-8").strip() if n > 0 else ""

    def check(self):
        for kind, expected in ((1, "ghostsequence"), (2, "bluebird"), (3, "ピースサイン")):
            pixels = np.zeros((96, 900), np.uint8)
            self.lib.vj_fixture(pixels.ctypes.data, kind)
            assert (pixels < 128).sum() > 250, "Missing synthetic glyphs"
            text = self.text(pixels)
            if "".join(text.lower().split()) != expected:
                raise RuntimeError(f"Vision synthetic text mismatch: {text!r} status={self.result}, fixture={kind}")
        print("PASS Vision OCR, no screen access requested")
