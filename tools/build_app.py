"""Build the packaged Windows app as one file, build/FF4Workshop.exe.

Run with: uv run python tools/build_app.py
Needs a C compiler. Visual Studio 2022 with the C++ tools works.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def main() -> int:
    # Leave half of the processor free, so the computer stays usable.
    jobs = max(1, (os.cpu_count() or 2) // 2)
    command = [
        sys.executable,
        "-m",
        "nuitka",
        "--mode=onefile",
        "--enable-plugin=pyside6",
        "--include-package-data=ff4workshop",
        "--windows-console-mode=attach",
        "--output-dir=build",
        "--output-filename=FF4Workshop.exe",
        f"--jobs={jobs}",
        "packaging/launch.py",
    ]
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
