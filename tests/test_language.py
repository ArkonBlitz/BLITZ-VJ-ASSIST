from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from server.assist.language import Language, MESSAGES


class LanguageTests(unittest.TestCase):
    def test_invalid_setting_and_independent_apps(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "vj" / "ui-language.txt"
            vj = Language(path)
            self.assertEqual(vj.code, "ja")
            vj.set("en")
            self.assertEqual(Language(path)("映像検索"), "Video search")
            self.assertEqual(Language(path.with_name("dj.txt")).code, "ja")
            with self.assertRaises(ValueError):
                vj.set("bad")
            self.assertEqual(Language(path).code, "en")
            path.write_bytes(b"\xff")
            self.assertEqual(Language(path).code, "ja")

    def test_catalog(self):
        for original, pair in MESSAGES.items():
            with self.subTest(original=original):
                self.assertTrue(original.strip())
                self.assertEqual(len(pair), 2)
                self.assertTrue(all(s.strip() for s in pair))
