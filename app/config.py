# Конфиг приложения
import os

APP_NAME    = "F1MultiView"
APP_VERSION = "0.1.0"

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR  = os.path.join(os.environ.get("APPDATA", PROJECT_DIR), APP_NAME)
os.makedirs(CONFIG_DIR, exist_ok=True)

CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
LOG_FILE    = os.path.join(CONFIG_DIR, "app.log")

# F1TV API
API_KEY      = "fCUCjWrKPu9ylJwRAv8BpGLEgiAuThx7"
AUTH_URL     = "https://api.formula1.com/v2/account/subscriber/authenticate/by-password"
BASE_URL     = "https://f1tv.formula1.com"
# Браузерный UA - сервер F1 блокирует "RaceControl"/"f1viewer" сигнатуры
USER_AGENT   = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

# Keyring
KEYRING_SERVICE  = "f1multiview"
KEYRING_USER_KEY = "username"
KEYRING_PASS_KEY = "password"
KEYRING_TOKEN_KEY = "ascendon_token"

# Доступные раскладки сетки: (cols, rows)
LAYOUTS = {
    "1x1": (1, 1),
    "2x1": (2, 1),
    "1x2": (1, 2),
    "2x2": (2, 2),
    "3x2": (3, 2),
    "3x3": (3, 3),
}
