"""UI language is per app. No changes to cue packets, mapping keys or media."""
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from server.assist.locales import MESSAGES

NAMES = {"ja": "日本語", "en": "English", "ko": "한국어"}
# Only for built-in compound status lines (never pass track or file names here).
_PARTS = re.compile("|".join(map(re.escape, sorted(MESSAGES, key=len, reverse=True))))


class Language:
    def __init__(self, path):
        self.path = Path(path)
        try:
            saved = self.path.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            saved = None
        self.code = saved if saved in NAMES else "ja"

    def set(self, code):
        if code not in NAMES:
            raise ValueError("Invalid UI language")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, mode="w", encoding="ascii", delete=False) as f:
            tmp = Path(f.name)
            f.write(code)
        try:
            tmp.replace(self.path)
        finally:
            tmp.unlink(missing_ok=True)
        self.code = code

    def __call__(self, text):
        if self.code == "ja" or not text:
            return text
        pair = MESSAGES.get(text)
        return pair[self.code == "ko"] if pair else text

    def status(self, text):
        if self.code == "ja" or not text or text in MESSAGES:
            return self(text)
        translated = _PARTS.sub(lambda m: self(m[0]), text)
        if self.code == "en":
            translated = re.sub(r"(\d)tracks\b", r"\1 tracks", translated)
            translated = translated.replace("moveCH", "move CH").replace("moveCrossfader", "move Crossfader")
        return translated
