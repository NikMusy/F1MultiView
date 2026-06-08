"""F1MultiView — мульти-стрим клиент F1 TV Pro."""
import sys
import os
import logging

# libmpv-2.dll рядом со скриптом
_HERE = os.path.dirname(os.path.abspath(__file__))
if hasattr(os, "add_dll_directory"):
    try:
        os.add_dll_directory(_HERE)
    except (FileNotFoundError, OSError):
        pass
os.environ["PATH"] = _HERE + os.pathsep + os.environ.get("PATH", "")

from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from app.config import LOG_FILE, APP_NAME  # noqa: E402
from app.auth   import ensure_login         # noqa: E402
from app.main_window import MainWindow      # noqa: E402


def setup_logging():
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    logging.basicConfig(
        level=logging.INFO,
        format=fmt,
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def main() -> int:
    setup_logging()
    log = logging.getLogger("main")
    log.info("starting %s", APP_NAME)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)

    api, token = ensure_login()
    if api is None:
        log.info("login cancelled")
        return 0

    w = MainWindow(api)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
