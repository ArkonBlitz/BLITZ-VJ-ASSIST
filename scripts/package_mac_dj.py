"""Build the DJ Sender or VJ app on a native macOS runner, then verify the exported app."""
import ast
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from add_dj_notices import main as collect_notices

ROOT = Path(__file__).resolve().parents[1]
VJ_FILES = ("config.example.yaml", ".env.example", "vj_mac.py", "vj_main.py",
            "bridge/web/diagnostic.html", "bridge/web/diagnostic.js") + tuple(
    "server/web/static/" + name for name in (
        "assist.html", "assist.css", "assist.js", "assist_lang.js", "assist_output.html", "assist_output.js",
        "fx_admin.js", "live_fx.js", "visuals.js", "youtube_preview.js", "niconico.js"))


def run(*args, **options):
    subprocess.run(args, check=True, timeout=600, **options)


def audit(manifest, *, vj):
    # Analysis also records excluded module names. Only TOC triples describe
    # actual payloads, including external binaries and package data.
    def entries(node):
        if isinstance(node, (tuple, list)):
            if (len(node) == 3 and all(isinstance(s, str) for s in node)
                    and Path(node[1]).is_absolute()):
                yield node
            else:
                for child in node:
                    yield from entries(child)

    payloads = list(entries(ast.literal_eval(manifest.read_text(encoding="utf-8"))))
    if not payloads:
        raise SystemExit("PyInstaller input list is empty")
    for name, source, kind in payloads:
        path = Path(source).resolve()
        if path.is_relative_to(ROOT):
            rel = path.relative_to(ROOT)
            if vj and rel.as_posix() in VJ_FILES:
                continue
            if rel.parts[0] not in ("server", "bridge", ".venv", ".venv-mac"):
                raise SystemExit("Unexpected project input: " + str(rel))
            if rel.parts[0] in ("server", "bridge") and path.suffix != ".py":
                raise SystemExit("Unexpected project asset: " + str(rel))
    text = repr(payloads)
    forbidden = (r"bridge\.(?:windows_process|file_watch|observation|providers\.direct_memory|apple_titles)",
                 r"[/\\](?:tools|scripts[/\\]observe_[^/\\]*)[/\\]", r"[/\\]winrt[/\\]",
                 r"[/\\](?:config\.yaml|mapping\.json|blacklist\.json|\.env|assist-midi\.json)'",
                 r"[/\\](?:data|logs|videos)[/\\][^']*\.(?:sqlite3?|db|log|mp4|webm)'")
    for pattern in forbidden:
        if re.search(pattern, text, re.I):
            raise SystemExit("Unexpected Windows, diagnostic or user input in analysis: " + pattern)
    for name in ("bridge.mac_open_files", "server.assist.mac_midi", "rtmidi", "certifi"):
        if name not in text:
            raise SystemExit("Missing module: " + name)


def main(*, vj=False):
    name = "BLITZ-VJ-ASSIST" if vj else "BLITZ-VJ-ASSIST-DJ-Sender"
    bundle_id = "com.blitzpulse.vjassist" if vj else "com.blitzpulse.djsender"
    arch = platform.machine()
    if sys.platform != "darwin" or arch not in ("arm64", "x86_64"):
        raise SystemExit("Run on a Mac with native Python 3.11.")
    os.chdir(ROOT)
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mac-dj-") as tmp:
        work = Path(tmp)
        stage = work / name
        stage.mkdir()
        args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed",
                "--onedir", "--noupx", "--name", name, "--log-level", "WARN",
                "--target-architecture", arch, "--osx-bundle-identifier", bundle_id,
                "--paths", str(ROOT), "--distpath", str(work / "out"),
                "--specpath", str(work), "--workpath", str(work / "build"),
                "--collect-submodules", "websockets", "--collect-all", "pyrekordbox",
                "--collect-all", "sqlcipher3", "--collect-all", "rtmidi",
                "--collect-data", "certifi", "--hidden-import", "_cffi_backend"]
        if vj:
            for path in VJ_FILES:
                if not path.endswith(".py"):
                    args.extend(["--add-data", f"{ROOT / path}:{Path(path).parent.as_posix()}"])
            args.extend(["--collect-all", "av", "--collect-submodules", "uvicorn",
                         "--collect-data", "shazamio", "--copy-metadata", "shazamio",
                         "--hidden-import", "_sounddevice"])
        else:
            args.extend(["--exclude-module", "shazamio", "--exclude-module", "av"])
        for module in ("bridge.observation", "bridge.providers.direct_memory", "bridge.windows_process",
                       "bridge.file_watch", "bridge.access_poll", "bridge.master_indicator",
                       "bridge.auto_sides", "bridge.apple_titles", "winrt",
                       "scipy", "pandas", "matplotlib", "tkinter.test", "tests"):
            args.extend(["--exclude-module", module])
        run(*args, str(ROOT / ("vj_mac.py" if vj else "server/assist/portable_dj.py")))
        audit(work / "build" / name / "Analysis-00.toc", vj=vj)
        bundle = stage / (name + ".app")
        shutil.move(work / "out" / bundle.name, bundle)
        if vj:
            plist = bundle / "Contents/Info.plist"
            fields = plistlib.loads(plist.read_bytes())
            fields["NSMicrophoneUsageDescription"] = "選択した音声入力から曲名・音量・テンポを解析します。"
            fields["LSMinimumSystemVersion"] = "14.0"
            plist.write_bytes(plistlib.dumps(fields))
        native = bundle / "Contents/Frameworks/MacDeckVision.dylib"
        run("/usr/bin/xcrun", "swiftc", "-swift-version", "5", "-O", "-target",
            f"{arch}-apple-macos14.0", "-emit-library", "scripts/MacDeckVision.swift", "-o", native)
        run("/usr/bin/codesign", "--force", "--deep", "--sign", "-", "--timestamp=none", bundle)
        for source in ("LICENSE", "THIRD_PARTY_NOTICES.md", "docs/VJ_Mac.txt" if vj else "docs/DJ_Mac.txt"):
            shutil.copy2(ROOT / source, stage)
        notices = work / "licenses.zip"
        collect_notices(notices)
        with zipfile.ZipFile(notices) as archive:
            archive.extractall(stage)
        cpu = "AppleSilicon" if arch == "arm64" else "Intel"
        target = out / f"{name}-macOS-{cpu}.zip"
        run("/usr/bin/ditto", "-c", "-k", "--keepParent", "--norsrc", stage, target)
        unpack = work / "check 日本語"
        run("/usr/bin/ditto", "-x", "-k", target, unpack)
        app = unpack / stage.name / bundle.name
        exe = app / "Contents/MacOS" / name
        run("/usr/bin/codesign", "--verify", "--deep", "--strict", app)
        run("/usr/bin/lipo", exe, "-verify_arch", arch)
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON","DYLD_","TCL_","TK_"))}
        clean["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        run(exe, "--self-test", cwd=unpack, env=clean)
        print("Verified", target.name, target.stat().st_size)


if __name__ == "__main__":
    main(vj="--vj" in sys.argv)
