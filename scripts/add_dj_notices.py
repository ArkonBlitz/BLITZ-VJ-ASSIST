"""Append dependency notices from the clean Windows build environment."""
from importlib.metadata import distributions
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED


def main(target):
    seen = set()
    with ZipFile(target, "a", compression=ZIP_DEFLATED) as archive:
        seen.update(archive.namelist())
        for dist in distributions():
            for file in dist.files or ():
                if not file.parts[0].endswith(".dist-info"):
                    continue
                if not file.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "AUTHORS")):
                    continue
                if ".." in file.parts or file.suffix.lower() not in ("", ".md", ".txt", ".rst", ".apache", ".bsd", ".mit"):
                    continue
                name = "licenses/" + file.as_posix()
                if name not in seen:
                    archive.write(dist.locate_file(file), name)
                    seen.add(name)
        license_file = Path(sys.base_prefix) / "LICENSE.txt"
        if license_file.is_file() and "licenses/Python.txt" not in seen:
            archive.write(license_file, "licenses/Python.txt")


if __name__ == "__main__":
    main(sys.argv[1])
