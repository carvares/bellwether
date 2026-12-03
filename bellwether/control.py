"""The control socket of the widget: a second process tells the widget that runs to quit.

The widget listens on a local socket of the user (a Unix socket on Linux and macOS, a named pipe on Windows). The
command `python -m bellwether --stop` sends the line "quit", and the widget quits as with "Quit" of its tray menu.
The lock files tell that a widget runs; they cannot carry a message."""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from . import platform
from .paths import NAME, runtime_dir

QUIT = b"quit\n"


def socket_name() -> str:
    """The socket of this user: a file beside the lock files, or on Windows a pipe name (platform.socket_name)."""
    return platform.socket_name(runtime_dir(), NAME)


class Control(QObject):
    """Listen on the socket and call `on_quit` for each line "quit". Make it only with the single-instance lock:
    it takes the place of a socket file that a dead widget left. `listening` is False when the socket did not open
    (the widget runs on, but a toggle cannot stop it)."""

    def __init__(self, on_quit, name: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self._on_quit = on_quit
        self._sockets = []  # the open connections: the Python objects must live as long as their signals
        name = name or socket_name()
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)  # only this user
        self._server.newConnection.connect(self._accept)
        QLocalServer.removeServer(name)
        self.listening = self._server.listen(name)
        if not self.listening:
            logging.getLogger("bellwether").warning("the control socket did not open (%s): a toggle cannot stop "
                                                    "this widget", self._server.errorString())

    def _accept(self) -> None:
        while (socket := self._server.nextPendingConnection()) is not None:
            self._sockets.append(socket)
            socket.readyRead.connect(self._read)
            socket.disconnected.connect(self._drop)
        self._read()  # a line can be there before the connection of the signal

    def _read(self) -> None:
        for socket in list(self._sockets):
            while socket.canReadLine():  # a part of a line stays in the socket until its end comes
                if bytes(socket.readLine().data()) == QUIT:
                    logging.getLogger("bellwether").info("quit: asked through the control socket")
                    self._on_quit()

    def _drop(self) -> None:
        for socket in list(self._sockets):
            if socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                self._sockets.remove(socket)
                socket.deleteLater()

    def close(self) -> None:
        """Stop to listen. On POSIX this removes the socket file."""
        self._server.close()


def stop(name: str | None = None, wait_ms: int = 5000) -> bool:
    """Tell the widget that runs to quit, and wait until it closed the connection (its process ended). False when
    no widget listens. Needs a Qt application object."""
    socket = QLocalSocket()
    socket.connectToServer(name or socket_name())
    if not socket.waitForConnected(1000):
        return False
    socket.write(QUIT)
    socket.flush()
    if socket.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        socket.waitForDisconnected(wait_ms)
    return True
