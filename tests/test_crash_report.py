"""Reports of errors: they help to find a bug, and say nothing about a person or a computer."""

import getpass
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import ff4workshop
from ff4workshop import __version__
from ff4workshop.errors import DataError
from ff4workshop.project.document import Project
from ff4workshop.rom.image import RomImage
from ff4workshop.services import crash_report
from ff4workshop.services.crash_report import of_error, of_sudden_end, save
from ff4workshop.services.crash_watch import CrashWatch

SECRET = "Jane Doe"
PLACE = (
    r"(?:[a-z0-9_]+(?:\.[a-z0-9_]+)*, line \d+, in (?:[A-Za-z_][A-Za-z0-9_]*|<[a-z]+>|a function))"
)
LINES = re.compile(
    rf"""FF4Workshop crash report

This says where in the editor's code an error happened\. It holds nothing
about you, your computer, your ROM or your project\.

Version: {re.escape(__version__)}
What happened: (?:The editor ran into an error and kept running|The editor closed by itself)\.

(?:(?:Error|While handling this error): [A-Za-z ']+
(?:  (?:{PLACE}|outside of the editor's code|\.\.\.|place not known)
)+\n?)+"""
)
"""All that a report can say. Whatever is added to it has to be added here, too."""


def check(report: str) -> str:
    """Nothing but the few things that are allowed, and nothing of this computer."""
    assert LINES.fullmatch(report), report
    private = {
        SECRET, "Jane", "Doe", getpass.getuser(), socket.gethostname(), platform.version(),
        platform.release() + " ", str(Path.home()), os.environ.get("COMPUTERNAME", SECRET),
    }  # fmt: skip
    for word in private:
        assert word.lower() not in report.lower(), word
    assert not re.search(r"[\\/:@]\S|0x|\d{4,}", report.replace(__version__, "")), report
    return report


def caught(work) -> BaseException:
    try:
        work()
    except BaseException as error:  # noqa: BLE001
        return error
    raise AssertionError("There was no error")


def test_a_missing_file_is_not_named():
    path = Path(f"C:/Users/{SECRET}/Games/My ROM.sfc")
    error = caught(lambda: RomImage.load(path))
    assert SECRET in str(error)
    report = check(of_error(error))
    assert "RomError" in report and "rom.image, line" in report and "in load" in report
    assert "While handling this error: FileNotFoundError" in report and "ROM.sfc" not in report


def test_names_that_somebody_chose_are_left_out():
    made = type(SECRET, (Exception,), {})
    others = type("Jane", (Exception,), {"__module__": "jane_doe.tools"})
    code = "def Jane():\n    raise error\nJane()"
    for kind in (made, others):
        for file in (f"C:\\{SECRET}\\x.py", rf"C:\ff4workshop\{SECRET}\x.py", f"<{SECRET}>"):
            for name in ("jane_doe", "ff4workshop.jane", "ff4workshop.ui.app", SECRET, None):
                names = {"error": kind(SECRET), "__name__": name}
                error = caught(lambda n=names, f=file: exec(compile(code, f, "exec"), n))
                assert "outside of the editor's code" in check(of_error(error))


def test_whatever_an_error_holds_stays_out():
    class Loud(DataError):
        def __str__(self):
            return SECRET

    def work():
        try:
            {}[SECRET]
        except KeyError as error:
            error.add_note(SECRET)
            raise Loud(SECRET, Path.home()) from error

    report = check(of_error(caught(work)))
    assert "KeyError" in report


def test_long_and_circular_errors_come_to_an_end():
    def deeper():
        deeper()

    assert len(check(of_error(caught(deeper))).splitlines()) < 60
    first, second = ValueError(), TypeError()
    first.__cause__, second.__cause__ = second, first
    assert check(of_error(first)).count("rror: ") == 2


RAW = f"""Windows fatal exception: code 0x8001010d

Current thread 0x00001234 (most recent call first):
  File "C:\\Users\\{SECRET}\\ff4workshop\\ui\\main_window.py", line 5 in noise
Windows fatal exception: access violation

Thread 0x00005678 (most recent call first):
  File "C:\\Python\\threading.py", line 9 in wait
Current thread 0x00001234 (most recent call first):
  File "D:\\ff4workshop\\{SECRET}\\src\\ff4workshop\\ui\\map_canvas.py", line 12 in paintEvent
  File "D:\\ff4workshop\\{SECRET}\\jane.py", line 34 in doe
  File "C:\\Users\\{SECRET}\\ff4workshop\\ui\\app.py", line 56 in run
  File "C:\\Users\\{SECRET}\\ff4workshop\\ui\\app.py", line 56 in {SECRET}
"""


def test_a_sudden_end_says_where_it_was():
    report = check(of_sudden_end(RAW))
    assert "Error: access violation" in report and "0x" not in report and "noise" not in report
    first = report.index("ui.app, line 56, in run")
    assert first < report.index("outside of") < report.index("ui.map_canvas, line 12")


@pytest.mark.parametrize(
    "raw", ["", SECRET, RAW.partition("Windows fatal exception: access")[0], "\0" * 50]
)
def test_what_is_no_crash_makes_no_report(raw):
    assert of_sudden_end(raw) is None


def test_a_crash_without_a_place_is_still_reported():
    assert "place not known" in check(of_sudden_end("Fatal Python error: Aborted\n\n"))


def test_reports_are_numbered_and_the_same_one_is_kept_once(tmp_path):
    folder = tmp_path / "reports"
    first = save("one", folder)
    assert first.name == "crash report 1.txt" and save("one", folder) == first
    (folder / "my own notes.txt").write_text("keep")
    for number in range(2, 30):
        assert save(str(number), folder).name == f"crash report {number}.txt"
    assert len(list(folder.iterdir())) == crash_report._KEPT + 1
    assert (folder / "my own notes.txt").exists() and not first.exists()


def test_a_report_that_cannot_be_written_is_no_new_error(tmp_path):
    (tmp_path / "file").write_text("")
    assert save("one", tmp_path / "file") is None


def test_the_watch_leaves_nothing_after_a_normal_end(tmp_path):
    first, second = CrashWatch(tmp_path), CrashWatch(tmp_path)
    first.start()
    assert second.reports() == [] and list(tmp_path.iterdir())
    first.stop()
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(sys.platform != "win32", reason="the editor is for Windows")
@pytest.mark.parametrize("way", ["faulthandler._read_null()", "os.abort()"])
def test_a_real_crash_is_reported_without_the_folders(tmp_path, way):
    """The program really ends, in a folder that has a private name."""
    source, home = Path(ff4workshop.__file__).parent, tmp_path / "ff4workshop" / SECRET
    for part in ("__init__.py", "errors.py", "services/__init__.py"):
        (home / "ff4workshop" / part).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source / part, home / "ff4workshop" / part)
    for name in ("crash_report.py", "crash_watch.py"):
        shutil.copy(source / "services" / name, home / "ff4workshop/services" / name)
    (home / "ff4workshop/errors.py").write_text(
        f"import faulthandler, os\ndef {SECRET.split()[0]}():\n    {way}\n"
    )
    start = (
        "import sys; from pathlib import Path; from ff4workshop.services.crash_watch import "
        "CrashWatch; import ff4workshop.errors as errors; "
        "CrashWatch(Path(sys.argv[1])).start(); errors.Jane()"
    )
    kept = tmp_path / "kept"
    result = subprocess.run(
        [sys.executable, "-c", start, str(kept)], env={**os.environ, "PYTHONPATH": str(home)},
        cwd=home, capture_output=True, timeout=60,
    )  # fmt: skip
    assert result.returncode != 0 and SECRET.encode() in b"".join(
        file.read_bytes() for file in kept.iterdir()
    )
    (report,) = CrashWatch(kept).reports()
    assert not list(kept.iterdir())
    assert "errors, line 3, in Jane" in report
    check(report.replace("in Jane", "in function"))


def test_projects_can_be_named_without_being_reported():
    project = Project(SECRET, f"C:/{SECRET}.sfc", {})
    report = check(of_error(caught(lambda: project.document(None).missing)))
    assert "AttributeError" in report
