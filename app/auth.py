# Логин/менеджер токена с сохранением в Windows Credential Manager
import logging
import keyring
from typing import Optional, Tuple
from PyQt6.QtWidgets import (
    QDialog, QFormLayout, QLineEdit, QPushButton, QHBoxLayout, QVBoxLayout,
    QLabel, QMessageBox, QTabWidget, QWidget,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from .api import F1TV, F1TVError
from .config import KEYRING_SERVICE, KEYRING_USER_KEY, KEYRING_PASS_KEY, KEYRING_TOKEN_KEY

log = logging.getLogger(__name__)


def kr_get(key: str) -> Optional[str]:
    try:
        return keyring.get_password(KEYRING_SERVICE, key)
    except Exception as e:
        log.warning("keyring get %s: %s", key, e)
        return None


def kr_set(key: str, value: str) -> None:
    try:
        keyring.set_password(KEYRING_SERVICE, key, value)
    except Exception as e:
        log.warning("keyring set %s: %s", key, e)


def kr_del(key: str) -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE, key)
    except Exception:
        pass


class _BrowserLoginThread(QThread):
    """Запускает Playwright-логин в фоне."""
    done = pyqtSignal(object, object)  # (token, error)

    def __init__(self, email: Optional[str]):
        super().__init__()
        self.email = email

    def run(self):
        try:
            from .browser_auth import login_via_browser
            tok = login_via_browser(email=self.email)
            self.done.emit(tok, None)
        except Exception as e:
            self.done.emit(None, e)


class LoginDialog(QDialog):
    """Диалог логина: или email+пароль, или вставить готовый Ascendon-токен."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("F1MultiView — Login")
        self.setMinimumWidth(480)
        self.api: Optional[F1TV] = None
        self.token: Optional[str] = None

        v = QVBoxLayout(self)
        v.addWidget(QLabel("Вход в F1 TV Pro"))

        tabs = QTabWidget()
        v.addWidget(tabs)

        # --- вкладка 1: email + пароль (через встроенный браузер) ---
        w1 = QWidget()
        f1 = QFormLayout(w1)
        info1 = QLabel(
            "F1 защищён PerimeterX и блокирует прямой POST. Откроется окно "
            "Chromium с формой логина F1 — введите там пароль, мы перехватим "
            "токен из ответа и сохраним. Cookies хранятся в профиле, при "
            "следующем запуске пароль вводить не понадобится."
        )
        info1.setWordWrap(True)
        f1.addRow(info1)
        self.email = QLineEdit()
        self.email.setPlaceholderText("you@example.com  (подставится в форму)")
        f1.addRow("Email:", self.email)
        prev_user = kr_get(KEYRING_USER_KEY)
        if prev_user:
            self.email.setText(prev_user)
        self.btn_login = QPushButton("Открыть окно логина F1")
        self.btn_login.clicked.connect(self._do_login)
        f1.addRow(self.btn_login)
        self.lbl_status = QLabel("")
        f1.addRow(self.lbl_status)
        tabs.addTab(w1, "Email + пароль")

        # --- вкладка 2: токен ---
        w2 = QWidget()
        f2 = QFormLayout(w2)
        self.token_in = QLineEdit()
        self.token_in.setPlaceholderText("eyJ... (Ascendon JWT из браузера)")
        prev_token = kr_get(KEYRING_TOKEN_KEY)
        if prev_token:
            self.token_in.setText(prev_token)
        f2.addRow("Token:", self.token_in)
        help_lbl = QLabel(
            "Как взять: F12 на f1tv.formula1.com → Network → любой запрос "
            "к f1tv.formula1.com/2.0/.../ → Request Headers → ascendontoken (или Authorization: Bearer …)"
        )
        help_lbl.setWordWrap(True)
        f2.addRow(help_lbl)
        self.btn_token = QPushButton("Использовать токен")
        self.btn_token.clicked.connect(self._do_token)
        f2.addRow(self.btn_token)
        tabs.addTab(w2, "Готовый токен")

        # --- кнопки внизу ---
        bb = QHBoxLayout()
        bb.addStretch(1)
        self.btn_cancel = QPushButton("Отмена")
        self.btn_cancel.clicked.connect(self.reject)
        bb.addWidget(self.btn_cancel)
        v.addLayout(bb)

    def _do_login(self) -> None:
        email = self.email.text().strip() or None
        self.btn_login.setEnabled(False)
        self.lbl_status.setText("Запускаю Chromium… залогиньтесь в окне.")
        self._t = _BrowserLoginThread(email)
        self._t.done.connect(self._on_browser_login)
        self._t.start()

    def _on_browser_login(self, token, error):
        self.btn_login.setEnabled(True)
        if error:
            self.lbl_status.setText("")
            QMessageBox.critical(
                self, "Ошибка логина",
                f"{error}\n\nМожно вручную: вкладка «Готовый токен» → вставить JWT.",
            )
            return
        # сохраняем
        if self.email.text().strip():
            kr_set(KEYRING_USER_KEY, self.email.text().strip())
        kr_set(KEYRING_TOKEN_KEY, token)
        try:
            api = F1TV(token=token)
            api.set_token(token)
            self.api = api
            self.token = token
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Токен получен, но не работает: {e}")

    def _do_token(self) -> None:
        token = self.token_in.text().strip()
        if not token:
            QMessageBox.warning(self, "F1MultiView", "Вставьте токен")
            return
        self.btn_token.setEnabled(False)
        try:
            api = F1TV(token=token)
            api.set_token(token)
            kr_set(KEYRING_TOKEN_KEY, token)
            self.api = api
            self.token = token
            self.accept()
        except F1TVError as e:
            QMessageBox.critical(self, "Ошибка", f"Токен не работает: {e}")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            self.btn_token.setEnabled(True)


def ensure_login(parent=None) -> Tuple[Optional[F1TV], Optional[str]]:
    """
    Попробовать восстановить сессию из keyring, иначе показать диалог.
    Возвращает (F1TV, token) или (None, None) если отменили.
    """
    # 1) пробуем сохранённый токен
    token = kr_get(KEYRING_TOKEN_KEY)
    if token:
        try:
            api = F1TV(token=token)
            api.set_token(token)
            log.info("auth: token from keyring OK")
            return api, token
        except Exception as e:
            log.info("auth: stored token invalid: %s", e)

    # 2) пробуем сохранённые логин+пароль
    user = kr_get(KEYRING_USER_KEY)
    pwd  = kr_get(KEYRING_PASS_KEY)
    if user and pwd:
        try:
            api = F1TV()
            t = api.authenticate(user, pwd)
            kr_set(KEYRING_TOKEN_KEY, t)
            log.info("auth: re-login by stored creds OK")
            return api, t
        except Exception as e:
            log.info("auth: re-login failed: %s", e)

    # 3) показываем диалог
    dlg = LoginDialog(parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.api, dlg.token
    return None, None
