# SPDX-License-Identifier: AGPL-3.0-or-later
import json
from pathlib import Path

CONFIG_FILE = Path("permissions.json")

# Por defecto, un esquema multi-rol
DEFAULT_PERMISSIONS = {
    "estandar": {
        "1": False, # Alta masiva
        "2": False, # Crear categorías
        "3": False, # Duplicar aula
        "4": True,  # Matricular
        "5": True,  # Normalizar
    },
    "invitado": {
        "1": False, "2": False, "3": False,
        "4": False, "5": True, 
    }
}

def load_permissions() -> dict:
    """Carga los permisos desde el archivo JSON o crea uno con los valores por defecto."""
    if not CONFIG_FILE.exists():
        save_permissions(DEFAULT_PERMISSIONS)
        return DEFAULT_PERMISSIONS
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_permissions(perms: dict):
    """Guarda los permisos en el archivo JSON."""
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(perms, f, indent=4)