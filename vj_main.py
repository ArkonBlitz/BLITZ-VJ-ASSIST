"""Windows entry point. The data folder must be selected before importing config."""
import multiprocessing
import os
from pathlib import Path
import shutil
import sys
import tempfile


def configure_data(root):
    root = Path(root).resolve()
    os.environ["BLITZ_PULSE_DATA_ROOT"] = str(root)
    from server.paths import ensure_data_folders
    from server.config import RESOURCE_ROOT
    root.mkdir(parents=True, exist_ok=True)
    ensure_data_folders(root)
    for template, name in (("config.example.yaml", "config.yaml"), (".env.example", ".env")):
        target = root / name
        if not target.exists():
            try:
                with (RESOURCE_ROOT / template).open("rb") as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
            except FileExistsError:
                pass
    return root


def main():
    mode = sys.argv[1:]
    if mode == ["--self-test"]:
        with tempfile.TemporaryDirectory(prefix="vj-assist-") as tmp:
            root = configure_data(tmp)
            from server.assist.portable_check import check
            check(root)
        return
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    root = configure_data(base / "BLITZ VJ ASSIST")
    from server.assist.language import Language
    lang = Language(root / "data/ui-language.txt")
    print(lang("BLITZ VJ ASSIST  /  保存先"), root, flush=True)
    if mode == ["--bridge"]:
        from bridge.__main__ import main as bridge
        sys.argv = sys.argv[:1]
        bridge()
    elif mode == ["--midi"]:
        from server.assist.midi import configure
        configure()
    elif not mode or mode == ["--auto-decks"]:
        from server.assist.app import main as console
        auto = mode == ["--auto-decks"] or Path(sys.executable).stem.casefold().endswith("-autodeck")
        if auto:
            from server.open_pages import _accepting, open_url
            if _accepting("127.0.0.1", 8770):
                open_url("http://127.0.0.1:8770/")
                return
        print(lang("終了するときは、このウィンドウで Ctrl+C を押してください。"), flush=True)
        console(auto_decks=auto)
    else:
        raise ValueError(lang("起動オプションは --auto-decks / --bridge / --midi / --self-test のみです。"))


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        main()
    except (Exception, SystemExit) as exc:
        if "--self-test" in sys.argv or isinstance(exc, SystemExit) and not exc.code:
            raise
        import traceback
        traceback.print_exc()
        from server.assist.language import Language
        lang = Language(Path(os.environ.get("BLITZ_PULSE_DATA_ROOT", ".")) / "data/ui-language.txt")
        print(lang("起動に失敗しました。別のVJ ASSISTやBridgeが起動中の場合は先に終了してください。"))
        if sys.stdin.isatty():
            input(lang("Enterで閉じます。"))
        sys.exit(1)
