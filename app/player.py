# Виджет встроенного MPV-плеера для PyQt6
import os
import logging

# libmpv-2.dll лежит рядом с проектом - подсунем его в DLL search path
_PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if hasattr(os, "add_dll_directory"):
    try:
        os.add_dll_directory(_PROJECT_DIR)
    except (FileNotFoundError, OSError):
        pass
os.environ["PATH"] = _PROJECT_DIR + os.pathsep + os.environ.get("PATH", "")

import mpv  # noqa: E402
from PyQt6.QtCore import Qt, pyqtSignal  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
)

log = logging.getLogger(__name__)


class MpvSurface(QWidget):
    """Просто HWND-поверхность, в которую mpv рендерит видео."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setStyleSheet("background: black;")
        self.setMinimumSize(160, 90)


class PlayerCell(QFrame):
    """Ячейка сетки: панель сверху + видеоповерхность."""

    request_pick = pyqtSignal(int)  # cell index
    request_focus_audio = pyqtSignal(int)
    request_clear = pyqtSignal(int)

    def __init__(self, index: int, parent=None):
        super().__init__(parent)
        self.index = index
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "QFrame { background: #111; border: 1px solid #333; }"
            "QLabel { color: #ddd; }"
            "QPushButton { background: #222; color: #ddd; border: 1px solid #444; padding: 2px 8px; }"
            "QPushButton:hover { background: #2a2a2a; }"
        )
        self._url: str = ""
        self._title: str = ""
        self._muted: bool = True  # по умолчанию все приглушены, звук на фокусной

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(4, 2, 4, 2)
        self.lbl = QLabel(f"#{index+1}  (пусто)")
        bar.addWidget(self.lbl, 1)

        self.btn_pick = QPushButton("Выбрать стрим…")
        self.btn_pick.clicked.connect(lambda: self.request_pick.emit(self.index))
        bar.addWidget(self.btn_pick)

        self.btn_focus = QPushButton("Звук сюда")
        self.btn_focus.clicked.connect(lambda: self.request_focus_audio.emit(self.index))
        bar.addWidget(self.btn_focus)

        self.btn_clear = QPushButton("✕")
        self.btn_clear.setFixedWidth(28)
        self.btn_clear.clicked.connect(lambda: self.request_clear.emit(self.index))
        bar.addWidget(self.btn_clear)

        v.addLayout(bar)

        self.surface = MpvSurface(self)
        v.addWidget(self.surface, 1)

        # MPV создаём после того как окно стало native
        self.player: mpv.MPV | None = None

    def init_mpv(self) -> None:
        if self.player is not None:
            return
        wid = int(self.surface.winId())
        log.info("cell %d: creating mpv wid=%s", self.index, wid)
        self.player = mpv.MPV(
            wid=str(wid),
            log_handler=lambda lvl, comp, msg: log.debug("mpv[%s/%s] %s", self.index, comp, msg),
            input_default_bindings=False,
            input_vo_keyboard=False,
            osc=False,
            keep_open="yes",
            hwdec="auto-safe",
            profile="low-latency",
            cache="yes",
            demuxer_max_bytes="50M",
        )
        self.player.mute = True

    def play(self, url: str, title: str = "") -> None:
        self.init_mpv()
        self._url = url
        self._title = title
        self.lbl.setText(f"#{self.index+1}  {title}" if title else f"#{self.index+1}")
        try:
            self.player.play(url)
        except Exception as e:
            log.exception("play failed: %s", e)

    def stop(self) -> None:
        if self.player:
            try:
                self.player.stop()
            except Exception:
                pass
        self._url = ""
        self._title = ""
        self.lbl.setText(f"#{self.index+1}  (пусто)")

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        if self.player:
            self.player.mute = muted

    def shutdown(self) -> None:
        if self.player:
            try:
                self.player.terminate()
            except Exception:
                pass
            self.player = None
