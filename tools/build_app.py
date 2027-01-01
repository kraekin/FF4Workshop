"""Build the packaged Windows app as one file, build/FF4Workshop.exe.

Run with: uv run python tools/build_app.py
Needs a C compiler. Visual Studio 2022 with the C++ tools works.
While the app is open its file cannot be replaced. Then the new one is build/FF4Workshop-new.exe.
"""

import os
import subprocess
import sys
from pathlib import Path

from ff4workshop import __version__

ROOT = Path(__file__).parents[1]
TARGET = ROOT / "build/FF4Workshop.exe"
LEFT_OUT = ROOT / "build/launch.dist/ff4workshop/data/test_sheets.json"


def output_name() -> str:
    try:
        with TARGET.open("r+b"):
            return TARGET.name
    except FileNotFoundError:
        return TARGET.name
    except PermissionError:
        name = f"{TARGET.stem}-new.exe"
        print(f"{TARGET.name} is open, so the new one is called {name}")
        return name


def main() -> int:
    # Leave half of the processor free, so the computer stays usable.
    jobs = max(1, (os.cpu_count() or 2) // 2)
    command = [
        sys.executable,
        "-m",
        "nuitka",
        "--mode=onefile",
        # Virus scanners take fewer programs for a virus that are not compressed, and that do not
        # unpack themselves into the folder for temporary files at each start. Unpacking once, into
        # a folder of its own, also makes every later start faster. Nuitka checks the files there.
        "--onefile-no-compression",
        "--onefile-cache-mode=cached",
        "--onefile-tempdir-spec={CACHE_DIR}/{PRODUCT}/program {VERSION}",
        "--deployment",
        # Python files next to the program, or in PYTHONPATH, are not loaded.
        "--python-flag=isolated",
        "--enable-plugin=pyside6",
        "--include-package-data=ff4workshop",
        # Only for tests from the source.
        "--noinclude-data-files=ff4workshop/data/test_sheets.json",
        "--windows-console-mode=attach",
        "--company-name=Kraekin",
        "--product-name=FF4Workshop",
        "--file-description=FF4Workshop, an editor for Final Fantasy IV",
        "--copyright=Created by Kraekin. Free software under the GPL 3.0",
        f"--file-version={__version__}",
        f"--product-version={__version__}",
        "--output-dir=build",
        f"--output-filename={output_name()}",
        f"--jobs={jobs}",
        "packaging/launch.py",
    ]
    result = subprocess.call(command, cwd=ROOT)
    if result == 0 and LEFT_OUT.exists():
        print(f"{LEFT_OUT.name} should not be in the program. Do not publish this one")
        return 1
    return result


if __name__ == "__main__":
    sys.exit(main())
