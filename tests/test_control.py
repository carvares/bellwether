"""The control socket: a second process tells the widget that runs to quit (`python -m bellwether --stop`)."""
import subprocess
import sys
import time
import uuid
from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket

import bellwether.__main__ as program
from bellwether import control, platform

ROOT = Path(__file__).parent.parent
# A made-up widget: it listens on the socket of argv[1], and a "quit" ends it as the tray entry "Quit" does.
WIDGET = """
import sys
from PySide6.QtCore import QCoreApplication
from bellwether.control import Control
app = QCoreApplication([])
listener = Control(app.quit, sys.argv[1])
print("listening" if listener.listening else "not listening", flush=True)
sys.exit(app.exec())
"""


def socket_name(tmp_path) -> str:
    """A socket that no other test and no real widget uses: a file on POSIX, a pipe name on Windows."""
    return f"bellwether-test-{uuid.uuid4().hex}" if sys.platform == "win32" else str(tmp_path / "w.sock")


def send(name: str, data: bytes) -> QLocalSocket:
    socket = QLocalSocket()
    socket.connectToServer(name)
    assert socket.waitForConnected(2000)
    socket.write(data)
    socket.flush()
    return socket


def turn(done, seconds: float = 2.0) -> None:
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.005)


def test_the_socket_is_a_file_beside_the_lock_files_and_on_windows_a_pipe_name_of_the_user(tmp_path):
    from bellwether.platform import posix, windows
    assert posix.socket_name(tmp_path, "bellwether") == str(tmp_path / "bellwether.sock")
    pipe = windows.socket_name(tmp_path, "bellwether")
    assert pipe.startswith("bellwether-") and len(pipe) == len("bellwether-") + 16 and not set(pipe) & set("\\/:")
    assert pipe == windows.socket_name(tmp_path, "bellwether") != windows.socket_name(tmp_path / "other", "bellwether")
    assert control.socket_name() == platform.socket_name(control.runtime_dir(), "bellwether")


def test_a_quit_line_calls_the_quit_of_the_widget(app, tmp_path):
    calls, name = [], socket_name(tmp_path)
    listener = control.Control(lambda: calls.append("quit"), name)
    assert listener.listening
    socket = send(name, b"quit\n")
    turn(lambda: calls)
    assert calls == ["quit"]
    socket.close()
    listener.close()


def test_a_line_that_is_not_quit_and_a_part_of_a_line_do_nothing(app, tmp_path):
    calls, name = [], socket_name(tmp_path)
    listener = control.Control(lambda: calls.append("quit"), name)
    first, second = send(name, b"hello\n"), send(name, b"qui")
    turn(lambda: calls, 0.3)
    assert calls == []
    second.write(b"t\n")  # the rest of the line comes later
    second.flush()
    turn(lambda: calls)
    assert calls == ["quit"]
    first.close()
    second.close()
    listener.close()


def test_the_listener_takes_the_place_of_a_socket_file_that_a_dead_widget_left(app, tmp_path):
    name = socket_name(tmp_path)
    if sys.platform != "win32":
        Path(name).write_bytes(b"")  # what a killed widget leaves
    listener = control.Control(lambda: None, name)
    assert listener.listening
    listener.close()


def test_stop_with_no_widget_says_that_none_runs(app, tmp_path):
    assert control.stop(socket_name(tmp_path)) is False


def test_stop_ends_a_widget_of_an_other_process_and_returns_after_its_end(app, tmp_path):
    name = socket_name(tmp_path)
    widget = subprocess.Popen([sys.executable, "-c", WIDGET, name], cwd=ROOT, stdout=subprocess.PIPE, text=True,
                              env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"})
    try:
        assert widget.stdout.readline().strip() == "listening"
        assert control.stop(name) is True
        assert widget.wait(timeout=5) == 0
        assert control.stop(name) is False  # the widget is gone: nothing answers
    finally:
        widget.kill()
        widget.wait()


# ----- python -m bellwether --stop: the exit code tells the toggle script what was there -----

def stop_command(monkeypatch, stopped: bool, lock) -> int:
    monkeypatch.setattr(program.sys, "argv", ["bellwether", "--stop"])
    monkeypatch.setattr(program.control, "stop", lambda: stopped)
    monkeypatch.setattr(program, "take_single_instance_lock", lambda: lock)
    return program.main()


class Handle:
    closed = False

    def close(self):
        self.closed = True


def test_the_stop_command_ends_with_0_when_it_stopped_a_widget(app, monkeypatch):
    assert stop_command(monkeypatch, True, None) == 0


def test_the_stop_command_ends_with_3_when_no_widget_runs_and_gives_the_lock_back(app, monkeypatch):
    handles = [Handle(), Handle()]
    assert stop_command(monkeypatch, False, handles) == program.NO_WIDGET == 3
    assert [handle.closed for handle in handles] == [True, True]


def test_the_stop_command_ends_with_4_when_a_widget_runs_that_does_not_answer(app, monkeypatch, capsys):
    """A widget of an older version has the lock and no socket. A start would add nothing, so the toggle must say it."""
    assert stop_command(monkeypatch, False, None) == program.NO_ANSWER == 4
    assert "a widget runs but does not answer" in capsys.readouterr().err
