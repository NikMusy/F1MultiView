# Главное окно: сетка плееров + toolbar
import logging
from typing import List, Optional
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QGridLayout, QToolBar, QComboBox, QLabel,
    QMessageBox, QStatusBar,
)
from .api import F1TV, F1TVError
from .player import PlayerCell
from .streams import StreamPickerDialog
from .config import LAYOUTS, APP_NAME, APP_VERSION

log = logging.getLogger(__name__)


class _PlaybackLoader(QThread):
    done = pyqtSignal(int, object, object, object)  # cell, url, title, error

    def __init__(self, api: F1TV, cell: int, content_id: int,
                 channel_id, title: str, stream_type: str):
        super().__init__()
        self.api, self.cell = api, cell
        self.content_id, self.channel_id, self.title = content_id, channel_id, title
        self.stream_type = stream_type

    def run(self):
        try:
            url = self.api.get_playback_url(
                self.content_id, self.channel_id, self.stream_type,
            )
            self.done.emit(self.cell, url, self.title, None)
        except Exception as e:
            self.done.emit(self.cell, None, self.title, e)


class MainWindow(QMainWindow):
    def __init__(self, api: F1TV):
        super().__init__()
        self.api = api
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1600, 900)

        self.cells: List[PlayerCell] = []
        self.audio_cell: int = -1
        self._loaders: list[_PlaybackLoader] = []

        # --- toolbar ---
        tb = QToolBar("Main", self)
        tb.setMovable(False)
        self.addToolBar(tb)

        tb.addWidget(QLabel("  Раскладка: "))
        self.layout_box = QComboBox()
        for name in LAYOUTS.keys():
            self.layout_box.addItem(name)
        self.layout_box.setCurrentText("2x2")
        self.layout_box.currentTextChanged.connect(self._build_grid)
        tb.addWidget(self.layout_box)

        tb.addSeparator()
        act_logout = QAction("Logout", self)
        act_logout.triggered.connect(self._logout)
        tb.addAction(act_logout)

        # --- central grid ---
        self.central = QWidget()
        self.grid = QGridLayout(self.central)
        self.grid.setContentsMargins(2, 2, 2, 2)
        self.grid.setSpacing(2)
        self.setCentralWidget(self.central)

        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Готово")

        self._build_grid("2x2")

    # ---------- сетка ----------

    def _clear_cells(self):
        for c in self.cells:
            c.shutdown()
            c.setParent(None)
            c.deleteLater()
        self.cells.clear()
        # снести оставшиеся child items
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w:
                w.setParent(None)

    def _build_grid(self, name: str):
        if name not in LAYOUTS:
            return
        cols, rows = LAYOUTS[name]
        self._clear_cells()
        n = cols * rows
        for i in range(n):
            cell = PlayerCell(i)
            cell.request_pick.connect(self._pick_stream)
            cell.request_focus_audio.connect(self._focus_audio)
            cell.request_clear.connect(self._clear_cell)
            self.cells.append(cell)
            r, c = divmod(i, cols)
            self.grid.addWidget(cell, r, c)
        self.audio_cell = -1
        for cell in self.cells:
            cell.init_mpv()

    # ---------- действия ----------

    def _pick_stream(self, cell_index: int):
        dlg = StreamPickerDialog(self.api, self)
        if dlg.exec() and dlg.result_data:
            d = dlg.result_data
            self.statusBar().showMessage(f"Запрос плейбэка: {d['title']}…")
            loader = _PlaybackLoader(
                self.api, cell_index,
                int(d["content_id"]),
                int(d["channel_id"]) if d.get("channel_id") is not None else None,
                d["title"], d["stream_type"],
            )
            loader.done.connect(self._on_playback)
            self._loaders.append(loader)
            loader.start()

    def _on_playback(self, cell: int, url, title, error):
        if error:
            QMessageBox.critical(self, "F1MultiView", f"Не получилось получить URL:\n{error}")
            self.statusBar().showMessage(f"Ошибка: {error}", 8000)
            return
        if cell < 0 or cell >= len(self.cells):
            return
        log.info("playing cell=%d url=%s", cell, url)
        self.cells[cell].play(url, title)
        self.statusBar().showMessage(f"Играет: {title}", 5000)
        if self.audio_cell == -1:
            self._focus_audio(cell)

    def _focus_audio(self, cell: int):
        self.audio_cell = cell
        for i, c in enumerate(self.cells):
            c.set_muted(i != cell)
        self.statusBar().showMessage(f"Звук: ячейка #{cell+1}", 3000)

    def _clear_cell(self, cell: int):
        if 0 <= cell < len(self.cells):
            self.cells[cell].stop()
            if self.audio_cell == cell:
                self.audio_cell = -1

    def _logout(self):
        from .auth import kr_del, KEYRING_TOKEN_KEY, KEYRING_PASS_KEY, KEYRING_USER_KEY
        kr_del(KEYRING_TOKEN_KEY)
        kr_del(KEYRING_PASS_KEY)
        kr_del(KEYRING_USER_KEY)
        QMessageBox.information(self, "F1MultiView", "Выход выполнен. Перезапустите приложение.")

    def closeEvent(self, e):
        for c in self.cells:
            c.shutdown()
        super().closeEvent(e)
