# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Generación automática de nombre corto para aulas de Moodle.
Formato: [SEDE]_[DPTO_][CARRERA]_[COHORTE]_[MATERIA][_COMISION]
"""
import re
import unicodedata

ARTICULOS = {"el", "la", "los", "las", "un", "una", "de", "del", "en", "y", "e", "a"}

# Palabras del nombre del aula que se conservan completas (sin truncar a 3 letras)
PALABRAS_ESPECIALES_AULA = {"s1", "s2", "anual", "virtual"}


def _normalizar(texto: str) -> str:
    """Convierte caracteres acentuados a su equivalente ASCII (á→a, é→e, etc.)"""
    return unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode("ascii")


def siglas_carrera(nombre: str) -> str:
    """
    Primera letra de cada palabra del nombre de la carrera,
    omitiendo artículos.
    Ej: 'Ingeniería en Sistemas' → 'IS'
        'Licenciatura en Administración' → 'LA'
    """
    palabras = nombre.strip().split()
    siglas = [p[0].upper() for p in palabras if p.lower() not in ARTICULOS and p]
    return "".join(siglas)


def abrev_materia(nombre: str) -> str:
    """
    Primeras 3 letras de CADA palabra significativa del nombre de la materia,
    omitiendo artículos. Los números se incluyen tal cual.
    Ej: 'Programación 1'                      → 'PRO1'
        'Cálculo 2'                            → 'CAL2'
        'Matemática'                           → 'MAT'
        'Resistencia de Materiales'            → 'RESMAT'
        'Gestión de la Calidad en Turismo'     → 'GESCALTUR'
        'Introducción a la Programación'       → 'INTPRO'
    """
    tokens = nombre.strip().split()
    partes = []

    for token in tokens:
        if token.lower() in ARTICULOS:
            continue
        if re.match(r"^\d+$", token):
            partes.append(token)
        else:
            only_letters = re.sub(r"[^a-zA-Z]", "", _normalizar(token))
            chunk = only_letters[:3].upper()
            if chunk:
                partes.append(chunk)

    return "".join(partes).upper()


def generate_shortname(
    sede: str,
    carrera: str,
    cohorte: str,
    materia: str,
    dpto: str = "",
    comision: str = ""
) -> str:
    """
    Genera el nombre corto del aula.

    Args:
        sede:     Siglas de la sede (ej: 'FI', 'FRSF')
        carrera:  Nombre completo de la carrera
        cohorte:  Año de 4 dígitos (ej: '2024')
        materia:  Nombre de la materia
        dpto:     Siglas del departamento (opcional)
        comision: Código de comisión (opcional)

    Returns:
        Nombre corto en mayúsculas (ej: 'FI_IS_2024_PRO1_A')
    """
    partes = [sede.upper().strip()]

    if dpto:
        partes.append(dpto.upper().strip())

    partes.append(siglas_carrera(carrera))
    partes.append(str(cohorte).strip())
    partes.append(abrev_materia(materia))

    if comision:
        partes.append(comision.upper().strip())

    return "_".join(p for p in partes if p)


# ── Funciones para duplicación en lote ───────────────────────────────────────

def siglas_sede(nombre: str) -> str:
    """
    Extrae las siglas de la sede desde su nombre completo.
    Toma la parte ANTES de ':' y usa la primera letra de cada palabra.
    Ej: 'Sede Regional Morteros: María Justa Moyano de Ezpeleta' → 'SRM'
        'Sede Córdoba'                                            → 'SC'
    """
    parte = nombre.split(":")[0].strip()
    return "".join(p[0].upper() for p in parte.split() if p)


def abrev_aula(nombre: str) -> str:
    """
    Arma la abreviatura del nombre del aula para el shortname de lote.

    Reglas:
    - Usa la parte ANTES de ':' si el nombre tiene dos secciones.
    - Omite artículos y conectores (ARTICULOS).
    - Palabras especiales (S1, S2, ANUAL, VIRTUAL) se conservan completas.
    - El resto → primeras 3 letras en mayúsculas.
    - Las partes se unen con '-'.

    Ej: 'Escuela, corrientes y sistemas de la psicología - Anual'
            → 'ESC-COR-SIS-PSI-ANUAL'
        'Atelier Virtual'
            → 'ATE-VIRTUAL'
    """
    parte = nombre.split(":")[0].strip() if ":" in nombre else nombre.strip()
    tokens = re.split(r"[\s\-,;]+", parte)
    partes = []
    for token in tokens:
        t = token.strip()
        if not t:
            continue
        if t.lower() in ARTICULOS:
            continue
        if t.lower() in PALABRAS_ESPECIALES_AULA:
            partes.append(t.upper())
        else:
            limpio = re.sub(r"[^a-zA-Z0-9]", "", _normalizar(t))
            chunk = limpio[:3].upper()
            if chunk:
                partes.append(chunk)
    return "-".join(partes)


def generate_shortname_from_fields(
    fullname: str,
    cohorte: str = "",
    sede: str = "",
    dpto: str = "",
    carrera: str = "",
) -> str:
    """
    Genera el nombre corto desde el contexto del lote (cuando la fila no trae shortname).
    Formato: SEDE_[DPTO_]COHORTE_[CARRERA_]AULA

    Ejemplos:
        sede='Sede Regional Morteros: ...', dpto='LP', cohorte='2026', carrera='',
        fullname='Escuela, corrientes y sistemas de la psicología - Anual'
        → 'SRM_LP_2026_ESC-COR-SIS-PSI-ANUAL'

        sede='Sede Regional Morteros: ...', dpto='', cohorte='2026',
        carrera='Licenciatura en Administración de Empresas',
        fullname='Atelier Virtual: Gestión y Comunicación Institucional'
        → 'SRM_2026_LAE_ATE-VIRTUAL'
    """
    partes = []
    if sede:
        partes.append(siglas_sede(sede))
    if dpto:
        partes.append(dpto.upper().strip())
    if cohorte:
        partes.append(str(cohorte).strip())
    if carrera:
        partes.append(siglas_carrera(carrera))
    partes.append(abrev_aula(fullname))
    return "_".join(p for p in partes if p)
