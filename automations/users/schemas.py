# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validación y normalización de filas del CSV de usuarios"""
import re
import subprocess
from dataclasses import dataclass, field
from typing import Optional


# ── Normalización ────────────────────────────────────────────────────────────

def normalizar_username(valor: str) -> str:
    """
    Detecta si el valor es DNI o pasaporte y lo normaliza.

    DNI:       solo dígitos, 7-8 caracteres -> strip de todo lo que no sea dígito
    Pasaporte: contiene letras -> minúsculas, sin guiones/puntos/espacios
    """
    limpio = re.sub(r"[\s.\-]", "", valor.strip())
    if limpio.isdigit():
        return limpio                        # DNI: solo dígitos
    return limpio.lower()                    # Pasaporte: minúsculas


def normalizar_nombre(valor: str) -> str:
    """Primera letra de cada palabra en mayúscula, resto en minúscula."""
    return valor.strip().title()


def normalizar_apellido(valor: str) -> str:
    """Todo en mayúsculas."""
    return valor.strip().upper()


def normalizar_mail(valor: str) -> str:
    """Strip de espacios y minúsculas."""
    return valor.strip().lower()


# ── Validación ───────────────────────────────────────────────────────────────

def _es_dni(username: str) -> bool:
    return bool(re.match(r"^\d{7,8}$", username))


def _es_pasaporte(username: str) -> bool:
    # Letras y dígitos, al menos una letra, entre 6 y 20 caracteres
    return bool(re.match(r"^[a-z0-9]{6,20}$", username) and re.search(r"[a-z]", username))


def _es_mail_valido(mail: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", mail))


# ── Dataclass ────────────────────────────────────────────────────────────────

@dataclass
class UserRow:
    # Valores ya normalizados
    username: str
    password: str
    nombre: str
    apellido: str
    mail: str
    password_autogenerada: bool = False
    # Fila original para reportes
    fila_original: dict = field(default_factory=dict, repr=False)

    def validate(self) -> Optional[str]:
        """Retorna mensaje de error o None si la fila es válida."""
        if not self.username:
            return "DNI/Pasaporte vacío"
        if not _es_dni(self.username) and not _es_pasaporte(self.username):
            return f"DNI/Pasaporte invalido: '{self.username}' (DNI: 7-8 digitos | Pasaporte: 6-20 alfanum.)"
        if not self.mail:
            return "Email vacío"
        if not _es_mail_valido(self.mail):
            return f"Email invalido: '{self.mail}'"
        if not self.nombre:
            return "Nombre vacío"
        if not self.apellido:
            return "Apellido vacío"
        # Solo validar longitud si la contraseña fue ingresada manualmente
        if not self.password_autogenerada and len(self.password) < 8:
            return "Contraseña muy corta (mínimo 8 caracteres)"
        return None


# ── Portapapeles ─────────────────────────────────────────────────────────────

def copiar_al_portapapeles(texto: str):
    """Copia texto al portapapeles en Windows."""
    try:
        subprocess.run(["clip"], input=texto.encode("utf-16"), check=True)
    except Exception:
        pass  # Si falla el portapapeles no interrumpir el flujo


# ── Parseo del CSV ───────────────────────────────────────────────────────────

def parse_csv(path: str) -> tuple[list[tuple[Optional["UserRow"], Optional[str]]], list[dict]]:
    """
    Lee el CSV, normaliza cada campo y valida.

    La columna 'password' es opcional:
    - Si no existe la columna o el valor está vacío, se usa el DNI/pasaporte normalizado como contraseña.

    Retorna:
        - lista de (UserRow, None) si válida, o (None, mensaje_error) si inválida
        - lista de filas con campos vacíos obligatorios (para alerta y portapapeles)
    """
    import pandas as pd

    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str).fillna("")
    df.columns = df.columns.str.lower()

    # Solo dni, nombre, apellido y mail son obligatorios
    required = {"dni", "nombre", "apellido", "mail"}
    missing_cols = required - set(df.columns)
    if missing_cols:
        raise ValueError(f"Columnas faltantes en CSV: {missing_cols}")

    tiene_password = "password" in df.columns

    results = []
    filas_vacias = []

    for idx, row in df.iterrows():
        fila_original = dict(row)
        numero_fila = idx + 2  # +2: encabezado + base 0

        # Detectar campos obligatorios vacíos (password no es obligatorio)
        vacios = [col for col in ["dni", "nombre", "apellido", "mail"]
                  if not str(row[col]).strip()]
        if vacios:
            filas_vacias.append({
                "fila": numero_fila,
                "datos": fila_original,
                "campos_vacios": vacios
            })
            results.append((None, f"Fila {numero_fila}: campos vacios -> {', '.join(vacios)}"))
            continue

        # Normalizar username primero (se necesita para la contraseña por defecto)
        username = normalizar_username(row["dni"])

        # Contraseña: usar la columna si existe y tiene valor, si no usar el username
        password_raw = str(row.get("password", "")).strip() if tiene_password else ""
        if password_raw:
            password = password_raw
            autogenerada = False
        else:
            password = username
            autogenerada = True

        user = UserRow(
            username=username,
            password=password,
            nombre=normalizar_nombre(row["nombre"]),
            apellido=normalizar_apellido(row["apellido"]),
            mail=normalizar_mail(row["mail"]),
            password_autogenerada=autogenerada,
            fila_original=fila_original,
        )

        error = user.validate()
        results.append((None, error) if error else (user, None))

    return results, filas_vacias
