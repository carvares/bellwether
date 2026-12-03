"""scripts/toggle.sh with a made-up program in the place of the widget: it stops a widget that runs, else it
starts one, and it writes "stopped" or "started" for the Herdr mod."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "scripts"
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="toggle.sh needs a POSIX shell")


def toggle(tmp_path, stop_code: int, link: bool = False) -> subprocess.CompletedProcess:
    """Run a copy of the script in a made-up repository whose program ends `--stop` with `stop_code`.
    `link`: run it through a link in an other folder, as the Herdr mod does."""
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    for name in ("toggle.sh", "start.sh"):
        shutil.copy(SCRIPTS / name, root / "scripts" / name)
    python = root / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\necho "$*" >>"{tmp_path}/calls"\n[ "$3" = "--stop" ] && exit {stop_code}\nexit 0\n',
                      encoding="utf-8")
    python.chmod(0o755)
    script = root / "scripts" / "toggle.sh"
    if link:
        (tmp_path / "mod").mkdir()
        (tmp_path / "mod" / "toggle.sh").symlink_to(script)
        script = tmp_path / "mod" / "toggle.sh"
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path / "state"), "HOME": str(tmp_path / "home")}
    return subprocess.run(["/bin/sh", str(script)], env=env, capture_output=True, text=True, timeout=10)


def calls(tmp_path, count: int) -> list[str]:
    """The arguments of each run of the made-up program. The start is a background process: wait for its line."""
    end = time.monotonic() + 5
    lines = []
    while time.monotonic() < end and len(lines) < count:
        lines = (tmp_path / "calls").read_text(encoding="utf-8").splitlines() if (tmp_path / "calls").exists() else []
        time.sleep(0.02)
    return lines


def test_a_widget_that_runs_is_stopped_and_none_is_started(tmp_path):
    result = toggle(tmp_path, 0)
    assert (result.returncode, result.stdout) == (0, "stopped\n")
    time.sleep(0.2)
    assert calls(tmp_path, 1) == ["-m bellwether --stop"]


def test_with_no_widget_the_start_script_starts_one(tmp_path):
    result = toggle(tmp_path, 3)
    assert (result.returncode, result.stdout) == (0, "started\n")
    assert calls(tmp_path, 2) == ["-m bellwether --stop", "-m bellwether"]


def test_through_a_link_the_script_finds_the_repository(tmp_path):
    result = toggle(tmp_path, 3, link=True)
    assert (result.returncode, result.stdout) == (0, "started\n")
    assert calls(tmp_path, 2) == ["-m bellwether --stop", "-m bellwether"]


@pytest.mark.parametrize("code", [1, 4])
def test_a_stop_that_fails_starts_nothing_and_ends_with_1(tmp_path, code):
    result = toggle(tmp_path, code)
    assert (result.returncode, result.stdout) == (1, "")
    assert "bellwether: the stop failed" in result.stderr
    time.sleep(0.2)
    assert calls(tmp_path, 1) == ["-m bellwether --stop"]


def test_without_the_environment_of_the_checkout_the_script_says_what_to_do(tmp_path):
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPTS / "toggle.sh", root / "scripts" / "toggle.sh")
    result = subprocess.run(["/bin/sh", str(root / "scripts" / "toggle.sh")], capture_output=True, text=True, timeout=10)
    assert result.returncode == 1 and "not found, run uv sync in" in result.stderr
