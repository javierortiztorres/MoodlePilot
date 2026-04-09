# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gestor del navegador Playwright con soporte dry-run y step-by-step"""
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime
from playwright.sync_api import sync_playwright, Page, Browser
from core.config import settings
from core.logger import get_logger

logger = get_logger("browser")

class MoodleBrowser:
    """Encapsula el navegador y el modo de ejecución."""

    def __init__(self, dry_run: bool = False, step: bool = False):
        self.dry_run = dry_run
        self.step = step
        self._playwright = None
        self._browser: Browser = None
        self.page: Page = None

    def start(self):
        self._playwright = sync_playwright().start()
        launch_args = ["--no-sandbox"] if settings.chromium_no_sandbox else []
        self._browser = self._playwright.chromium.launch(
            headless=settings.headless,
            slow_mo=settings.slow_mo,
            args=launch_args,
        )
        self.page = self._browser.new_page()
        logger.info(f"Navegador iniciado | dry_run={self.dry_run} | step={self.step}")

    def stop(self):
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
        logger.info("Navegador cerrado")

    def login(self):
        """Inicia sesión en Moodle."""
        url = settings.moodle_url.rstrip("/") + "/login/index.php"
        logger.info(f"Iniciando sesión en {url}")
        self.page.goto(url)
        self.page.fill("#username", settings.moodle_user)
        self.page.fill("#password", settings.moodle_password)
        self.page.click("#loginbtn")
        self.page.wait_for_load_state("networkidle")

        if "login" in self.page.url:
            raise RuntimeError("Login fallido — verificá usuario y contraseña en .env")
        logger.info("Sesión iniciada correctamente")

    def screenshot(self, name: str):
        """Guarda screenshot en screenshots/"""
        screenshots_dir = Path("screenshots")
        screenshots_dir.mkdir(exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        import re as _re
        safe_name = _re.sub(r'[<>:"/\\|?*\']', "", name).replace(" ", "_")[:60]
        path = screenshots_dir / f"{ts}_{safe_name}.png"
        self.page.screenshot(path=str(path))
        logger.info(f"Screenshot guardado: {path}")
        return path

    def confirm_step(self, description: str) -> bool:
        """
        En modo step: muestra descripción y pide confirmación.
        Retorna True para continuar, False para saltear, lanza SystemExit para salir.
        """
        if not self.step:
            return True
        print(f"\n  Acción: {description}")
        resp = input("  ¿Confirmar? [s/n/q para salir]: ").strip().lower()
        if resp == "q":
            logger.info("Ejecución detenida por el usuario")
            raise SystemExit(0)
        return resp == "s"

    def submit_or_dryrun(self, selector: str, description: str) -> bool:
        """
        Hace click en el selector de submit.
        En dry-run: toma screenshot y NO hace click.
        En step: pide confirmación antes de hacer click.
        Retorna True si se ejecutó, False si se salteo.
        """
        if self.dry_run:
            self.screenshot(f"dryrun_{description.replace(' ', '_')[:40]}")
            logger.info(f"[DRY-RUN] Omitiría submit: {description}")
            return False

        if self.step:
            if not self.confirm_step(description):
                logger.info(f"[STEP] Salteado: {description}")
                return False

        self.page.click(selector)
        self.page.wait_for_load_state("networkidle")
        logger.info(f"Submit ejecutado: {description}")
        return True


@contextmanager
def get_browser(dry_run: bool = False, step: bool = False):
    """Context manager que inicia el navegador, hace login y lo cierra al terminar."""
    browser = MoodleBrowser(dry_run=dry_run, step=step)
    try:
        browser.start()
        browser.login()
        yield browser
    finally:
        browser.stop()
