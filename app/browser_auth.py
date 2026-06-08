"""Логин через настоящий Chromium (Playwright) - обходит PerimeterX.

Открываем видимое окно, прокидываем email (если есть) в форму, ждём пока
пользователь введёт пароль/пройдёт капчу. Параллельно слушаем network
и перехватываем subscriptionToken из ответа authenticate-by-password.
"""
import logging
import os
from typing import Optional
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
from .config import CONFIG_DIR

log = logging.getLogger(__name__)

PROFILE_DIR = os.path.join(CONFIG_DIR, "browser_profile")
os.makedirs(PROFILE_DIR, exist_ok=True)

# У F1 hash-роутинг + ещё пара вариантов; пробуем по очереди
LOGIN_URLS = [
    "https://account.formula1.com/#/en/login",
    "https://account.formula1.com/#/en/register/select-plan",
    "https://f1tv.formula1.com/",  # фоллбэк - F1TV сам редиректит на логин
]
AUTH_PATH  = "/account/subscriber/authenticate/by-password"


def login_via_browser(email: Optional[str] = None, prefilled_password: Optional[str] = None,
                      timeout_sec: int = 180) -> str:
    """
    Открыть Chromium, дать юзеру залогиниться, вернуть subscriptionToken.

    Использует persistent context - cookies/storage сохраняются между запусками,
    при следующем логине можно даже не вводить пароль если сессия не истекла.
    """
    token: Optional[str] = None

    def _on_response(response):
        nonlocal token
        if AUTH_PATH in response.url and response.status == 200:
            try:
                data = response.json()
                t = (data.get("data") or {}).get("subscriptionToken")
                if t:
                    token = t
                    log.info("captured subscriptionToken (len=%d)", len(t))
            except Exception as e:
                log.warning("auth resp parse: %s", e)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE_DIR,
            headless=False,
            viewport={"width": 1100, "height": 800},
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.on("response", _on_response)

        # 1) Если уже залогинен в этом профиле, токен прилетит сам когда
        #    откроем главную f1tv - там фронт сразу дёрнет authenticate
        # 2) Иначе показываем форму логина
        loaded = False
        for url in LOGIN_URLS:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                # дать SPA время отрендерить hash-роут
                page.wait_for_timeout(1500)
                if "404" not in (page.title() or "") and "Not Found" not in page.content()[:500]:
                    loaded = True
                    log.info("login page loaded: %s", url)
                    break
                log.info("URL gave 404, trying next: %s", url)
            except PWTimeout:
                log.warning("login page %s slow", url)
        if not loaded:
            log.warning("none of the login URLs loaded clean; proceeding anyway")

        # Попробуем подставить email если дали
        if email:
            try:
                page.wait_for_selector('input[type="email"], input[name="Login"], input[name="username"]',
                                       timeout=10000)
                # пробуем разные селекторы
                for sel in ('input[type="email"]', 'input[name="Login"]', 'input[name="username"]'):
                    try:
                        if page.locator(sel).count() > 0:
                            page.locator(sel).first.fill(email)
                            log.info("prefilled email into %s", sel)
                            break
                    except Exception:
                        pass
            except Exception as e:
                log.info("could not prefill email: %s", e)

        # Ждём пока юзер залогинится и токен будет перехвачен
        deadline = page.evaluate("Date.now()") + timeout_sec * 1000
        while token is None:
            try:
                page.wait_for_timeout(500)
            except Exception:
                break
            if page.evaluate("Date.now()") > deadline:
                break
            # если страница ушла на f1tv.formula1.com и токен ещё не пойман,
            # подождём ещё - там тоже триггерится authenticate
            if "f1tv.formula1.com" in page.url and token is None:
                page.wait_for_timeout(2000)

        ctx.close()

    if not token:
        raise RuntimeError(
            "Не удалось перехватить токен. Возможные причины: не залогинились "
            "в окне браузера, окно закрыли слишком рано, или F1 поменяли API."
        )
    return token
