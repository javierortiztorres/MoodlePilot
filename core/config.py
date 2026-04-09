# SPDX-License-Identifier: AGPL-3.0-or-later
"""Carga y validación de configuración: .env tiene precedencia sobre config.json"""
import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def _env_or_cfg(env_key: str, cfg_default=None):
    """Devuelve el valor de la variable de entorno si está definida; si no, cae en config.json."""
    val = os.getenv(env_key)
    if val is not None:
        return val
    from core.config_store import get as cfg_get
    return cfg_get(env_key, cfg_default)


@dataclass
class Settings:
    moodle_url: str = field(default_factory=lambda: _env_or_cfg("MOODLE_URL", ""))
    moodle_user: str = field(default_factory=lambda: _env_or_cfg("MOODLE_USER", ""))
    moodle_password: str = field(default_factory=lambda: _env_or_cfg("MOODLE_PASSWORD", ""))
    log_level: str = field(default_factory=lambda: _env_or_cfg("LOG_LEVEL", "INFO"))
    headless: bool = field(
        default_factory=lambda: str(_env_or_cfg("HEADLESS", "false")).lower() == "true"
    )
    slow_mo: int = field(
        default_factory=lambda: int(_env_or_cfg("SLOW_MO", 300))
    )
    chromium_no_sandbox: bool = field(
        default_factory=lambda: str(_env_or_cfg("CHROMIUM_NO_SANDBOX", "false")).lower() == "true"
    )

    def validate(self):
        missing = []
        if not self.moodle_url:
            missing.append("MOODLE_URL")
        if not self.moodle_user:
            missing.append("MOODLE_USER")
        if not self.moodle_password:
            missing.append("MOODLE_PASSWORD")
        if missing:
            raise ValueError(f"Variables de configuración faltantes: {', '.join(missing)}")
        return self


settings = Settings()
