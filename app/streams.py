# Диалог выбора стрима: сначала событие, затем канал
import logging
from typing import Optional, Dict, Any, List
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QPushButton, QLabel, QMessageBox, QSplitter, QWidget, QComboBox,
)
from .api import F1TV, F1TVError

log = logging.getLogger(__name__)


class _Loader(QThread):
    done = pyqtSignal(object, object)  # (result, error)

    def __init__(self, fn, *args, **kw):
        super().__init__()
        self.fn, self.args, self.kw = fn, args, kw

    def run(self):
        try:
            r = self.fn(*self.args, **self.kw)
            self.done.emit(r, None)
        except Exception as e:
            self.done.emit(None, e)


class StreamPickerDialog(QDialog):
    """
    Левая колонка - live + архив (бандлы). Правая - каналы выбранного события.
    OK -> возвращает {content_id, channel_id, title, stream_type}.
    """

    def __init__(self, api: F1TV, parent=None):
        super().__init__(parent)
        self.api = api
        self.setWindowTitle("Выбор стрима")
        self.resize(900, 560)

        v = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Качество:"))
        self.fmt = QComboBox()
        for s in ("BIG_SCREEN_HLS", "WEB_HLS", "TABLET_HLS", "MOBILE_HLS"):
            self.fmt.addItem(s)
        top.addWidget(self.fmt)
        top.addStretch(1)
        self.btn_refresh = QPushButton("Обновить список")
        self.btn_refresh.clicked.connect(self._load_events)
        top.addWidget(self.btn_refresh)
        v.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)
        v.addWidget(split, 1)

        # левая - события
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("События (LIVE сверху):"))
        self.events = QListWidget()
        self.events.itemSelectionChanged.connect(self._on_event_selected)
        ll.addWidget(self.events, 1)
        split.addWidget(left)

        # правая - каналы
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.addWidget(QLabel("Каналы / камеры:"))
        self.channels = QListWidget()
        rl.addWidget(self.channels, 1)
        split.addWidget(right)
        split.setSizes([350, 550])

        bb = QHBoxLayout()
        bb.addStretch(1)
        self.btn_ok = QPushButton("Открыть")
        self.btn_ok.clicked.connect(self._accept)
        self.btn_cancel = QPushButton("Отмена")
        self.btn_cancel.clicked.connect(self.reject)
        bb.addWidget(self.btn_ok)
        bb.addWidget(self.btn_cancel)
        v.addLayout(bb)

        self._event_items: List[Dict[str, Any]] = []
        self._current_channels: List[Dict[str, Any]] = []
        self._loader: Optional[_Loader] = None

        self.result_data: Optional[Dict[str, Any]] = None

        self._load_events()

    # --- загрузка событий ---

    def _load_events(self):
        self.events.clear()
        self.channels.clear()
        self.events.addItem("Загрузка…")
        self._loader = _Loader(self._fetch_events)
        self._loader.done.connect(self._on_events_loaded)
        self._loader.start()

    def _fetch_events(self):
        live = self.api.get_live_sessions()
        archive = self.api.get_archive_events()
        return {"live": live, "archive": archive}

    def _on_events_loaded(self, data, err):
        self.events.clear()
        if err:
            QMessageBox.critical(self, "Ошибка", f"{err}")
            return
        self._event_items = []
        # LIVE
        for ev in data["live"]:
            meta = ev.get("metadata", {})
            title = meta.get("title") or meta.get("longDescription") or "LIVE"
            it = QListWidgetItem(f"🔴 LIVE  {title}")
            it.setData(Qt.ItemDataRole.UserRole, ("video", meta.get("contentId"), title))
            self.events.addItem(it)
            self._event_items.append({"type": "video", "meta": meta})
        # Bundles (события / Гран-при)
        for ev in data["archive"]:
            meta = ev.get("metadata", {})
            emf  = meta.get("emfAttributes", {}) or {}
            title = (
                emf.get("Meeting_Name") or emf.get("Global_Meeting_Name") or
                meta.get("title") or "Event"
            )
            page_id = emf.get("PageID")
            if not page_id:
                # это может быть launcher с action href - пока пропустим
                continue
            it = QListWidgetItem(f"📁  {title}")
            it.setData(Qt.ItemDataRole.UserRole, ("bundle", page_id, title))
            self.events.addItem(it)
            self._event_items.append({"type": "bundle", "meta": meta})

    # --- выбор события ---

    def _on_event_selected(self):
        items = self.events.selectedItems()
        if not items:
            return
        kind, ident, title = items[0].data(Qt.ItemDataRole.UserRole)
        self.channels.clear()
        self.channels.addItem("Загрузка…")
        if kind == "video":
            self._loader = _Loader(self.api.get_channels, int(ident))
            self._loader.done.connect(self._on_channels_loaded)
            self._loader.start()
        elif kind == "bundle":
            # для бандла нужно открыть его страницу и взять видео
            self._loader = _Loader(self._fetch_bundle_videos, int(ident))
            self._loader.done.connect(self._on_bundle_loaded)
            self._loader.start()

    def _fetch_bundle_videos(self, page_id: int):
        page = self.api.get_page(page_id)
        videos = []
        for top in (page.get("resultObj", {}).get("containers") or []):
            ri = top.get("retrieveItems", {}).get("resultObj", {}).get("containers") or []
            for c in ri:
                meta = c.get("metadata", {})
                if meta.get("contentType") == "VIDEO":
                    videos.append(meta)
        return videos

    def _on_bundle_loaded(self, videos, err):
        self.channels.clear()
        if err:
            QMessageBox.critical(self, "Ошибка", f"{err}")
            return
        self._current_channels = []
        for meta in videos:
            title = meta.get("title") or "video"
            it = QListWidgetItem(f"🎬  {title}")
            it.setData(Qt.ItemDataRole.UserRole, {
                "content_id": meta.get("contentId"),
                "channel_id": None,
                "title": title,
            })
            self.channels.addItem(it)
            self._current_channels.append(meta)

    def _on_channels_loaded(self, channels, err):
        self.channels.clear()
        if err:
            QMessageBox.critical(self, "Ошибка", f"{err}")
            return
        items = self.events.selectedItems()
        if not items:
            return
        _, content_id, event_title = items[0].data(Qt.ItemDataRole.UserRole)
        self._current_channels = channels
        for ch in channels:
            label_parts = []
            if ch.get("type") == "MAIN":
                label_parts.append("📺  TV Feed (основная)")
            else:
                name = " ".join(x for x in [ch.get("driverFirstName", ""), ch.get("driverLastName", "")] if x).strip()
                if name:
                    num = ch.get("racingNumber", "")
                    label_parts.append(f"🚗  #{num} {name}  — {ch.get('title','onboard')}")
                else:
                    label_parts.append(f"🎙  {ch.get('title','channel')}")
            label = label_parts[0]
            it = QListWidgetItem(label)
            it.setData(Qt.ItemDataRole.UserRole, {
                "content_id": int(content_id),
                "channel_id": ch.get("channelId"),
                "title": f"{event_title} — {ch.get('title','')}".strip(" —"),
            })
            self.channels.addItem(it)

    # --- OK ---

    def _accept(self):
        items = self.channels.selectedItems()
        if not items:
            QMessageBox.warning(self, "F1MultiView", "Выберите канал")
            return
        data = items[0].data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict):
            return
        data["stream_type"] = self.fmt.currentText()
        self.result_data = data
        self.accept()
