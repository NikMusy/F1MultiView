# Клиент F1TV API
import logging
from typing import Optional, List, Dict, Any
# curl-cffi имитирует TLS-handshake Chrome - обходит PerimeterX/HUMAN
from curl_cffi import requests as cffi_requests
from .config import API_KEY, AUTH_URL, BASE_URL, USER_AGENT

# профиль браузера для TLS-фингерпринта
IMPERSONATE = "chrome131"

log = logging.getLogger(__name__)


class F1TVError(Exception):
    pass


class F1TV:
    """Минимальный клиент F1TV: логин + получение страниц + URL плейбэка."""

    def __init__(self, token: Optional[str] = None):
        self.token: Optional[str] = token
        # curl-cffi сессия с TLS-фингерпринтом Chrome 131
        self.session = cffi_requests.Session(impersonate=IMPERSONATE)
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
            "Origin": "https://account.formula1.com",
            "Referer": "https://account.formula1.com/",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-site",
        })

    # ---------- Авторизация ----------

    def _warmup(self) -> None:
        """Прогрев: открыть страницу логина чтобы PerimeterX выдал cookies."""
        for url in (
            "https://account.formula1.com/en/login",
            "https://f1tv.formula1.com/",
        ):
            try:
                self.session.get(url, timeout=15, allow_redirects=True)
            except Exception as e:
                log.warning("warmup %s: %s", url, e)

    def authenticate(self, login: str, password: str) -> str:
        """Логин по паролю. Возвращает subscriptionToken (Ascendon)."""
        # Сначала "разогреваем" сессию - получаем cookies PerimeterX
        self._warmup()
        log.info("cookies after warmup: %s", list(self.session.cookies.keys()))

        headers = {
            "apiKey": API_KEY,
            "Content-Type": "application/json",
            "Origin":  "https://account.formula1.com",
            "Referer": "https://account.formula1.com/en/login",
        }
        body = {"Login": login, "Password": password}

        # Пробуем несколько TLS-фингерпринтов по очереди
        attempts = ["chrome131", "chrome124", "chrome120", "chrome116", "safari17_0"]
        last_status = None
        last_text = ""
        for imp in attempts:
            try:
                r = self.session.post(
                    AUTH_URL, json=body, headers=headers,
                    timeout=20, impersonate=imp,
                )
            except Exception as e:
                log.warning("auth attempt %s crashed: %s", imp, e)
                continue
            last_status = r.status_code
            last_text = r.text[:300]
            log.info("auth attempt impersonate=%s -> %d", imp, r.status_code)
            if r.status_code == 200:
                try:
                    data = r.json()
                except Exception as e:
                    raise F1TVError(f"Bad JSON: {e}: {r.text[:200]}") from e
                sub    = (data.get("data") or {}).get("subscriptionToken")
                status = (data.get("data") or {}).get("subscriptionStatus")
                log.info("auth status=%s", status)
                if not sub:
                    err = data.get("detail") or data.get("message") or r.text[:300]
                    raise F1TVError(f"No subscription token (status={status}): {err}")
                self.token = sub
                return sub
            if r.status_code in (401, 403) and "Pardon Our Interruption" not in r.text:
                # креды/доступ невалидны - дальше пробовать смысла нет
                raise F1TVError(f"Auth rejected ({r.status_code}): {r.text[:300]}")

        raise F1TVError(
            f"Bad auth response (status {last_status}): {last_text}"
        )

    def set_token(self, token: str) -> bool:
        """Установить готовый токен. Проверяет валидность лёгким запросом."""
        self.token = token
        # пробный запрос - получаем главную страницу
        self.get_page(395)
        return True

    # ---------- Контент ----------

    def get_page(self, page_id: int, stream_type: str = "WEB_DASH") -> Dict[str, Any]:
        url = f"{BASE_URL}/2.0/R/ENG/{stream_type}/ALL/PAGE/{page_id}/F1_TV_Pro_Annual/14"
        r = self.session.get(url, timeout=20)
        if r.status_code >= 300:
            raise F1TVError(f"page {page_id} -> {r.status_code}: {r.text[:200]}")
        return r.json()

    def content_details(self, content_id: int, stream_type: str = "BIG_SCREEN_HLS") -> Dict[str, Any]:
        url = f"{BASE_URL}/3.0/R/ENG/{stream_type}/ALL/CONTENT/VIDEO/{content_id}/F1_TV_Pro_Annual/14"
        r = self.session.get(url, timeout=20)
        if r.status_code >= 300:
            raise F1TVError(f"content {content_id} -> {r.status_code}: {r.text[:200]}")
        return r.json()

    def get_live_sessions(self) -> List[Dict[str, Any]]:
        """Найти live-сессии на главной странице."""
        page = self.get_page(395)
        live = []
        seen = set()
        for top in (page.get("resultObj", {}).get("containers") or []):
            ri = top.get("retrieveItems", {}).get("resultObj", {}).get("containers") or []
            for c in ri:
                meta = c.get("metadata", {})
                if meta.get("contentSubtype") == "LIVE":
                    cid = meta.get("contentId")
                    if cid and cid not in seen:
                        seen.add(cid)
                        live.append(c)
        return live

    def get_archive_events(self) -> List[Dict[str, Any]]:
        """Список бандлов (Гран-при) с главной."""
        page = self.get_page(395)
        bundles = []
        for top in (page.get("resultObj", {}).get("containers") or []):
            ri = top.get("retrieveItems", {}).get("resultObj", {}).get("containers") or []
            for c in ri:
                meta = c.get("metadata", {})
                if meta.get("contentType") in ("BUNDLE", "LAUNCHER"):
                    bundles.append(c)
        return bundles

    def get_channels(self, content_id: int) -> List[Dict[str, Any]]:
        """
        Получить список доп. каналов (TV, onboards, Pit Lane и т.д.) для контента.
        """
        details = self.content_details(content_id)
        containers = details.get("resultObj", {}).get("containers") or []
        if not containers:
            return []
        meta = containers[0].get("metadata", {})
        emf = meta.get("additionalStreams") or []
        # помимо additionalStreams есть базовый "World Feed" - это сам contentId
        out = []
        # основной стрим (без channelId)
        out.append({
            "title": meta.get("title", "World Feed"),
            "type": "MAIN",
            "channelId": None,
            "driverFirstName": "",
            "driverLastName": "",
        })
        for s in emf:
            out.append({
                "title": s.get("title", ""),
                "type": s.get("type", ""),
                "channelId": s.get("channelId"),
                "driverFirstName": s.get("driverFirstName", ""),
                "driverLastName": s.get("driverLastName", ""),
                "racingNumber": s.get("racingNumber", ""),
                "teamName": s.get("teamName", ""),
                "hex": s.get("hex", ""),
            })
        return out

    # ---------- Плейбэк ----------

    def get_playback_url(self, content_id: int, channel_id: Optional[int] = None,
                         stream_type: str = "BIG_SCREEN_HLS") -> str:
        if not self.token:
            raise F1TVError("No token set")
        url = f"{BASE_URL}/2.0/R/ENG/{stream_type}/ALL/CONTENT/PLAY"
        params = {"contentId": str(content_id)}
        if channel_id is not None:
            params["channelId"] = str(channel_id)
        headers = {
            "ascendontoken": self.token,
            "User-Agent": USER_AGENT,
        }
        r = self.session.get(url, params=params, headers=headers, timeout=20)
        try:
            data = r.json()
        except Exception:
            raise F1TVError(f"Bad playback response {r.status_code}: {r.text[:200]}")
        ro = data.get("resultObj") or {}
        play_url = ro.get("url")
        if not play_url:
            msg = data.get("message") or data.get("errorDescription") or r.text[:200]
            raise F1TVError(f"No playback URL ({r.status_code}): {msg}")
        return play_url
