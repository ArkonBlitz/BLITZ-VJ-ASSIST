"""The frozen VJ must keep its own settings even with BLITZ PULSE installed."""
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


class PortableDataTest(unittest.TestCase):
    def test_first_launch_and_upgrade(self):
        with TemporaryDirectory() as folder:
            data = Path(folder) / "VJ 設定"
            other = Path(folder) / "old"
            other.mkdir()
            (other / "config.yaml").write_text("server: {}\n", encoding="utf-8")
            check = """
import os, sys
from pathlib import Path
from vj_main import configure_data
os.environ["BLITZ_PULSE_DATA_ROOT"] = sys.argv[2]
root = configure_data(sys.argv[1])
from server.config import REPO_ROOT, load_config
assert REPO_ROOT == root == Path(sys.argv[1]).resolve()
assert load_config().server.open_browser
assert (root / 'data').is_dir()
assert (root / 'videos').is_dir()
assert (root / '.env').is_file()
assert (root / 'config.yaml').is_file()
(root / '.env').write_text('# preserve')
(root / 'config.yaml').write_text('server: {open_browser: false}')
configure_data(root)
assert not load_config().server.open_browser
assert (root / '.env').read_text() == '# preserve'
"""
            subprocess.run([sys.executable, "-c", check, str(data), str(other)],
                           cwd=Path(__file__).resolve().parents[1], check=True)
            self.assertEqual([p.name for p in other.iterdir()], ["config.yaml"])
            self.assertEqual((other / "config.yaml").read_text(), "server: {}\n")
