"""The SageBox window.

The window is deliberately thin. It starts the web server on a background thread, loads its address in a Qt WebEngine view and
does nothing else: every feature is behind the HTTP and WebSocket API, so the shell can be replaced without touching the product.

Locked down on purpose: an off-the-record profile (nothing is written to disk by the browser engine), navigation limited to the
local server, links to other sites open in the system browser, new windows are never created, and every permission request
(camera, microphone, location, notifications) is denied.
"""

from __future__ import annotations

import logging
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import QLockFile, QSettings, Qt, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox

from sagebox import __version__, paths
from sagebox.server import RunningServer, start_server
from sagebox.state import build_state

log = logging.getLogger(__name__)

APP_TITLE = "SageBox"


class LocalPage(QWebEnginePage):
    """A page that only ever shows the local server. Everything else goes to the system browser or is refused."""

    def __init__(self, profile: QWebEngineProfile, origin: str, parent: QMainWindow | None = None) -> None:
        super().__init__(profile, parent)
        self._origin = origin
        self.permissionRequested.connect(lambda permission: permission.deny())

    def _is_local(self, url: QUrl) -> bool:
        return f"{url.scheme()}://{url.host()}:{url.port()}" == self._origin

    def acceptNavigationRequest(self, url: QUrl | str, nav_type: QWebEnginePage.NavigationType, is_main_frame: bool) -> bool:
        target = url if isinstance(url, QUrl) else QUrl(url)
        if self._is_local(target):
            return True
        if is_main_frame and urlparse(target.toString()).scheme in ("http", "https"):
            webbrowser.open(target.toString())  # a link to another site: the user's browser, not this window
        return False

    def createWindow(self, window_type: QWebEnginePage.WebWindowType) -> QWebEnginePage:
        # target=_blank and window.open never create another window. Qt treats a null page as "refuse".
        return None  # type: ignore[return-value]

    def javaScriptConsoleMessage(
        self, level: QWebEnginePage.JavaScriptConsoleMessageLevel, message: str, line: int, source: str
    ) -> None:
        log.debug("ui console [%s] %s (%s:%s)", level.name, message, source, line)


class MainWindow(QMainWindow):
    def __init__(self, server: RunningServer) -> None:
        super().__init__()
        self._server = server
        self.setWindowTitle(APP_TITLE if not server.state.demo else f"{APP_TITLE} (demo)")
        self.resize(1360, 860)

        self.profile = QWebEngineProfile(self)  # no storage name: off the record
        self.page = LocalPage(self.profile, server.base_url, self)
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        settings = self.page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)  # the Copy button on code
        self.setCentralWidget(self.view)
        self._build_menu()
        self._restore_geometry()
        self.view.load(QUrl(server.url))

    def _build_menu(self) -> None:
        bar = self.menuBar()

        file_menu = bar.addMenu("&File")
        quit_action = QAction("&Quit", self, shortcut=QKeySequence(QKeySequence.StandardKey.Quit))
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        view_menu = bar.addMenu("&View")
        reload_action = QAction("&Reload", self, shortcut=QKeySequence(QKeySequence.StandardKey.Refresh))
        reload_action.triggered.connect(self.view.reload)
        view_menu.addAction(reload_action)
        for label, key, delta in (
            ("Zoom &in", QKeySequence.StandardKey.ZoomIn, 0.1),
            ("Zoom &out", QKeySequence.StandardKey.ZoomOut, -0.1),
        ):
            action = QAction(label, self, shortcut=QKeySequence(key))
            action.triggered.connect(
                lambda _checked=False, d=delta: self.view.setZoomFactor(max(0.4, min(3.0, self.view.zoomFactor() + d)))
            )
            view_menu.addAction(action)
        reset = QAction("&Actual size", self, shortcut=QKeySequence("Ctrl+0"))
        reset.triggered.connect(lambda: self.view.setZoomFactor(1.0))
        view_menu.addAction(reset)
        full = QAction("&Full screen", self, shortcut=QKeySequence(QKeySequence.StandardKey.FullScreen))
        full.triggered.connect(lambda: self.showNormal() if self.isFullScreen() else self.showFullScreen())
        view_menu.addAction(full)

        help_menu = bar.addMenu("&Help")
        browser = QAction("Open in the &browser", self)
        browser.triggered.connect(lambda: webbrowser.open(self._server.url))
        help_menu.addAction(browser)
        about = QAction("&About SageBox", self)
        about.triggered.connect(
            lambda: QMessageBox.about(
                self,
                "About SageBox",
                f"SageBox {__version__}\nAn AI-native desktop manager for MikroTik RouterOS.\n\n"
                "MikroTik, RouterOS and WinBox are trademarks of MikroTik. Not affiliated with or endorsed by MikroTik.",
            )
        )
        help_menu.addAction(about)

    def _restore_geometry(self) -> None:
        geometry = QSettings("WireSage", "SageBox").value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

    def closeEvent(self, event: QCloseEvent) -> None:
        QSettings("WireSage", "SageBox").setValue("window/geometry", self.saveGeometry())
        super().closeEvent(event)


def acquire_single_instance() -> QLockFile | None:
    """One SageBox per user: a second launch tells the user and exits instead of fighting over the database."""
    lock = QLockFile(str(Path(paths.data_dir()) / "sagebox.lock"))
    lock.setStaleLockTime(10_000)
    return lock if lock.tryLock(200) else None


def run_desktop(*, demo: bool = False) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("SageBox")
    app.setOrganizationName("WireSage")
    app.setApplicationVersion(__version__)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings, True)

    lock = None if demo else acquire_single_instance()
    if not demo and lock is None:
        QMessageBox.information(None, APP_TITLE, "SageBox is already running.")
        return 0

    state = build_state(demo=demo)
    server = start_server(state)
    window = MainWindow(server)
    window.show()
    try:
        return app.exec()
    finally:
        server.stop()
        if lock is not None:
            lock.unlock()
