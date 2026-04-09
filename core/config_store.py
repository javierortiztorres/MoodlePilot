# SPDX-License-Identifier: AGPL-3.0-or-later
"""Persistencia de configuración en config.json (complementa variables de entorno)"""
import json
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"

# Valores por defecto para cada clave conocida
_DEFAULTS: dict = {
    "MOODLE_URL": "",
    "MOODLE_USER": "",
    "MOODLE_PASSWORD": "",
    "ADMIN_PASSWORD": "",
    "HEADLESS": False,
    "SLOW_MO": 300,
    "CHROMIUM_NO_SANDBOX": False,
    "INSTITUTION_NAME": "",
    "UNIDADES_ACADEMICAS": [],
    "AULAS_MODELO": [],
}


def load() -> dict:
    """Lee config.json y retorna el dict completo (vacío si no existe o es inválido)."""
    if CONFIG_PATH.exists():
        try:
            with CONFIG_PATH.open(encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save(data: dict) -> None:
    """Guarda (merge) las claves de *data* en config.json."""
    current = load()
    current.update(data)
    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump(current, f, indent=2, ensure_ascii=False)


def get(key: str, default=None):
    """Devuelve el valor de *key* en config.json, con fallback a _DEFAULTS o *default*."""
    fallback = default if default is not None else _DEFAULTS.get(key)
    return load().get(key, fallback)
