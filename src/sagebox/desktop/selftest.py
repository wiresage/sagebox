"""The window part of the self-test: load the UI in a Qt WebEngine view and wait until React has rendered something."""

from __future__ import annotations

import sys
from typing import Any

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

_RENDERED = "(function(){var r=document.getElementById('root');return r && r.children.length>0 ? document.title : '';})()"


def load_ui(url: str, timeout: float) -> str | None:
    app = QApplication.instance() or QApplication(sys.argv)
    view = QWebEngineView()
    view.resize(1100, 760)
    state: dict[str, Any] = {"problem": "timed out", "loaded": False}

    def finish(problem: str | None) -> None:
        state["problem"] = problem
        app.quit()

    def poll() -> None:
        if not state["loaded"]:
            return

        def got(title: object) -> None:
            if title:
                finish(None if title == "SageBox" else f"unexpected page title {title!r}")

        view.page().runJavaScript(_RENDERED, got)

    def loaded(ok: bool) -> None:
        if not ok:
            finish("the page did not load")
        state["loaded"] = True

    view.loadFinished.connect(loaded)
    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(300)
    QTimer.singleShot(int(timeout * 1000), lambda: finish("timed out waiting for the UI to render"))
    view.load(QUrl(url))
    view.show()
    app.exec()
    timer.stop()
    view.deleteLater()
    result = state["problem"]
    return None if result is None else str(result)
