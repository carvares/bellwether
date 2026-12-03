"""Start the Bellwether widget."""
from __future__ import annotations

import logging
import signal
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from . import control, platform
from .answer import Answer
from .backend import Backend
from .client import HerdrClient
from .events import EventSource
from .icons import Icons
from .layouts import UI_PATH
from .options import Options
from .paths import NAME, OLD_NAME, move_old_folders, runtime_dir, state_home
from .sessions import SessionWatch
from .tray import Tray, window_icon

LOG_PATH = state_home() / NAME / f"{NAME}.log"
# The exit codes of `--stop` when it stopped no widget (scripts/toggle.sh reads them).
NO_WIDGET = 3  # no widget runs: the toggle starts one
NO_ANSWER = 4  # a widget runs and does not answer on the control socket: a start would add nothing


class LogFile(RotatingFileHandler):
    """The log file, UTF-8, with one older file. A rotation that fails leaves the file as it is and the line is still
    written: on Windows a file that an other process has open (a second start that writes "already running", a virus
    scanner) cannot be renamed. The next line tries the rotation again."""

    def __init__(self, path) -> None:
        super().__init__(path, maxBytes=512_000, backupCount=1, encoding="utf-8")

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except OSError:
            if self.stream is None:
                self.stream = self._open()


def setup_logging() -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    handler = LogFile(LOG_PATH)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def take_single_instance_lock():
    """Return the open lock files, or None if a different widget process has one of them. The lock of the old name
    is taken too: an old herdr-float widget and a new one never run together."""
    handles = []
    for name in (NAME, OLD_NAME):
        handle = platform.lock(runtime_dir() / f"{name}.lock")
        if handle is None:
            for opened in handles:
                opened.close()
            return None
        handles.append(handle)
    return handles


def stop_running_widget() -> int:
    """`python -m bellwether --stop`: tell the widget that runs to quit. 0: it quit. NO_WIDGET: none runs.
    NO_ANSWER: one runs (it has the lock) and did not answer, for example a widget of a version with no socket."""
    made = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])  # noqa: F841  (the socket needs one)
    if control.stop():
        return 0
    lock = take_single_instance_lock()
    if lock is None:
        print("bellwether: a widget runs but does not answer. Stop it with Quit of its tray icon, then start it "
              "again.", file=sys.stderr)
        return NO_ANSWER
    for handle in lock:
        handle.close()
    return NO_WIDGET


def follow_refresh_rate(window) -> None:
    """Give the QML the refresh rate of the screen of the window: now, when the window changes its screen, and
    when that screen changes its rate. With no screen the rate is 0 (not known)."""
    link = []  # The connection to the current screen. Not the screen: a monitor can go away.

    def update(*_args) -> None:
        screen = window.screen()
        window.setProperty("refreshRate", screen.refreshRate() if screen is not None else 0.0)

    def follow(*_args) -> None:
        if link:
            QObject.disconnect(link.pop())  # Does nothing when the old screen is gone.
        screen = window.screen()
        if screen is not None:
            link.append(screen.refreshRateChanged.connect(update))
        update()

    window.screenChanged.connect(follow)
    follow()


def reserved_part(screen) -> dict:
    """What the system keeps for itself at each edge of the screen (the macOS menu bar and Dock, the panels of an X11
    desktop): the screen less its available geometry, in pixels."""
    whole, free = screen.geometry(), screen.availableGeometry()
    return {"left": free.x() - whole.x(), "top": free.y() - whole.y(),
            "right": whole.x() + whole.width() - free.x() - free.width(),
            "bottom": whole.y() + whole.height() - free.y() - free.height()}


def follow_work_area(window, app) -> None:
    """Give the plain shell the part of each screen that the system keeps (`reserved` of the panel): now, and when a
    screen comes, goes or changes its available geometry. (The layer shell does not need it: the compositor keeps
    its panels free.)"""
    def update(*_args) -> None:
        window.setProperty("reserved", {screen.name(): reserved_part(screen) for screen in app.screens()})

    def watch(screen) -> None:
        screen.availableGeometryChanged.connect(update)
        screen.geometryChanged.connect(update)

    for screen in app.screens():
        watch(screen)
    app.screenAdded.connect(lambda screen: (watch(screen), update()))
    app.screenRemoved.connect(update)
    update()


def load_panel(engine) -> str:
    """Load the panel in the window shell of this system and write the shell in the log. Return the shell; the
    panel window is engine.rootObjects()[0] when it loaded."""
    platform.prepare_engine(engine)
    shell = platform.shell(engine)
    logging.getLogger("bellwether").info("shell: %s", shell)
    engine.load(platform.SHELL_FILES[shell])
    return shell


def start_panel(engine, app) -> str:
    """Load the panel (load_panel) and prepare its window: the set-up of the system, the refresh rate, and for the
    plain shell the work area of the screens and opaque answer and options windows. Return the shell."""
    shell = load_panel(engine)
    backend = engine.rootContext().contextProperty("backend")
    if backend is not None:
        backend.opaqueDialogs = shell == "plain"
    if engine.rootObjects():
        window = engine.rootObjects()[0]
        platform.prepare_window(window, "panel")
        follow_refresh_rate(window)
        if shell == "plain":
            follow_work_area(window, app)
    return shell


def main() -> int:
    if sys.argv[1:] == ["--self-test"]:  # made-up agents and the facts of the windows as JSON: see selftest.py
        from .selftest import run  # noqa: PLC0415
        return run(start_panel)
    if sys.argv[1:] == ["--stop"]:  # tell the widget that runs to quit: see stop_running_widget
        return stop_running_widget()
    # The lock comes first: a widget that runs (of the old name too) still uses its folders.
    lock = take_single_instance_lock()
    if lock is None:
        # For start.log: this line is there also when no log folder exists yet.
        print("bellwether: already running", file=sys.stderr)
        # Make no log folder here: it would stop the move of the old one at the next start.
        if LOG_PATH.parent.is_dir():
            setup_logging()
            logging.getLogger("bellwether").info("a widget is already running, exit")
        return 0
    moves = move_old_folders()  # before anything reads or makes the folders
    setup_logging()
    for level, line in moves:
        logging.getLogger("bellwether").log(level, line)

    platform.prepare_environment()
    app = QApplication(sys.argv)
    app.setApplicationName("bellwether")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(window_icon())  # for the taskbar entry of the answer and the options window
    platform.prepare_app(app)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    signal.signal(signal.SIGTERM, signal.SIG_DFL)

    app_path, core_path = platform.find_executables()
    # herdr-core tells of each change, so a change shows at once. Without herdr-core: one read each second.
    events = (lambda wake: EventSource([core_path, "events", "--json"], wake)) if core_path else None
    client = HerdrClient(app_path, core_path)
    backend = Backend(client, icons=Icons(), events=events, sessions=SessionWatch(client))
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    shell = start_panel(engine, app)
    if not engine.rootObjects():
        logging.getLogger("bellwether").error(
            "the QML interface did not load (shell: %s)%s", shell,
            f": it needs {platform.SHELL_NEEDS}" if shell == "layer" else "")
        return 1

    logging.getLogger("bellwether").info("screen refresh rate: %.0f Hz", engine.rootObjects()[0].property("refreshRate"))

    answer = Answer(engine, backend)  # the answer window, at the "Answer" control of a blocked agent row
    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = Tray(backend, engine.rootObjects()[0], app, Options(engine).open)
    else:
        logging.getLogger("bellwether").warning("no system tray, the widget has no tray icon")

    listener = control.Control(app.quit)  # `--stop` of a second process (scripts/toggle.sh) quits this widget
    app.aboutToQuit.connect(listener.close)
    backend.start()
    app.aboutToQuit.connect(backend.stop)
    logging.getLogger("bellwether").info("started")
    code = app.exec()
    # The tray first: its options entry holds the engine. Then the QML engine (and its windows), before the
    # backend: the bindings of the engine read the backend until they are gone.
    del tray
    del listener
    del answer
    del engine
    del backend
    return code


if __name__ == "__main__":
    sys.exit(main())
