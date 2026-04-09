# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatización 5: Normalizar planillas Excel antes del procesamiento masivo"""
import re
import unicodedata
import subprocess
from pathlib import Path
from core.logger import get_logger

logger = get_logger("normalize.excel")


# ── Utilidades ───────────────────────────────────────────────────────────────

def _norm_col(texto: str) -> str:
    """Normaliza nombre de columna a minúsculas sin tildes para comparación."""
    texto = unicodedata.normalize("NFD", str(texto).lower())
    return texto.encode("ascii", "ignore").decode("ascii").strip()


def _find_header_row(df_raw) -> int:
    """
    Detecta la fila donde están los encabezados reales de la planilla.
    Busca la primera fila que contenga al menos 2 de los campos clave conocidos.

    Retorna el índice de fila (0-based) o lanza ValueError si no se encuentra.
    """
    # Palabras clave que aparecen en los encabezados de cada tipo de planilla
    KEYWORDS = {
        "dni", "apellido", "nombre", "mail", "email",
        "fullname", "shortname", "category", "funcion", "rol",
        "curso", "materia", "aula"
    }

    for i, row in df_raw.iterrows():
        cells = [_norm_col(v) for v in row.values if str(v).strip()]
        hits = sum(1 for c in cells if any(kw in c for kw in KEYWORDS))
        if hits >= 2:
            return i

    raise ValueError(
        "No se encontró la fila de encabezados. "
        "Verificá que el archivo tenga columnas como DNI, Apellido, Nombre, Mail o fullname, shortname."
    )


def _detect_type(columns: list[str]) -> str:
    """
    Detecta el tipo de planilla según las columnas normalizadas.
    Retorna 'users' o 'courses'.
    """
    norm_cols = [_norm_col(c) for c in columns]

    has_dni = any("dni" in c for c in norm_cols)
    has_fullname = any("fullname" in c or "nombre largo" in c for c in norm_cols)
    has_shortname = any("shortname" in c or "nombre corto" in c for c in norm_cols)

    if has_fullname and has_shortname:
        return "courses"
    if has_dni:
        return "users"

    raise ValueError(
        f"No se pudo detectar el tipo de planilla. Columnas encontradas: {columns}"
    )


def _copiar_al_portapapeles(texto: str):
    """Copia texto al portapapeles en Windows."""
    try:
        subprocess.run(["clip"], input=texto.encode("utf-16"), check=True)
    except Exception:
        pass


# ── Normalización de usuarios ─────────────────────────────────────────────────

def _normalizar_username(valor: str) -> str:
    limpio = re.sub(r"[\s.\-]", "", str(valor).strip())
    if limpio.isdigit():
        return limpio
    return limpio.lower()


def _es_username_valido(u: str) -> bool:
    es_dni = bool(re.match(r"^\d{7,8}$", u))
    es_pasaporte = bool(re.match(r"^[a-z0-9]{6,20}$", u) and re.search(r"[a-z]", u))
    return es_dni or es_pasaporte


def _es_mail_valido(mail: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", mail))


def _normalizar_fila_usuario(row: dict, col_map: dict) -> tuple[dict, list[str]]:
    """
    Normaliza una fila de usuario. Retorna (fila_normalizada, errores).
    col_map: mapeo nombre_normalizado -> nombre_original_columna
    """
    errores = []
    out = dict(row)  # copia con todas las columnas originales

    def get(key):
        col = col_map.get(key)
        return str(row.get(col, "")).strip() if col else ""

    def set_val(key, val):
        col = col_map.get(key)
        if col:
            out[col] = val

    # DNI
    dni_raw = get("dni")
    if not dni_raw:
        errores.append("DNI/Pasaporte vacío")
    else:
        username = _normalizar_username(dni_raw)
        set_val("dni", username)
        if not _es_username_valido(username):
            errores.append(f"DNI/Pasaporte inválido: '{username}' (DNI: 7-8 dígitos | Pasaporte: 6-20 alfanum.)")

    # Apellido
    apellido_raw = get("apellido")
    if not apellido_raw:
        errores.append("Apellido vacío")
    else:
        set_val("apellido", apellido_raw.upper())

    # Nombre
    nombre_raw = get("nombre")
    if not nombre_raw:
        errores.append("Nombre vacío")
    else:
        set_val("nombre", nombre_raw.title())

    # Mail / Email
    mail_raw = get("mail") or get("email")
    mail_col = col_map.get("mail") or col_map.get("email")
    if not mail_raw:
        errores.append("Email vacío")
    else:
        mail_norm = mail_raw.lower()
        if mail_col:
            out[mail_col] = mail_norm
        if not _es_mail_valido(mail_norm):
            errores.append(f"Email inválido: '{mail_norm}'")

    return out, errores


def _normalizar_usuarios(df):
    """
    Normaliza planilla de usuarios.
    Retorna (df_ok, df_errores) con DataFrames pandas.
    """
    import pandas as pd

    # Construir mapeo clave_norm -> nombre_columna_original
    col_map = {}
    for col in df.columns:
        nc = _norm_col(col)
        if "dni" in nc:
            col_map["dni"] = col
        elif "apellido" in nc:
            col_map["apellido"] = col
        elif "nombre" in nc and "corto" not in nc and "largo" not in nc:
            col_map["nombre"] = col
        elif "mail" in nc or "email" in nc:
            col_map["mail"] = col

    logger.info(f"Mapeo de columnas usuarios: {col_map}")

    rows_ok = []
    rows_err = []

    for idx, row in df.iterrows():
        fila_dict = dict(row)
        fila_norm, errores = _normalizar_fila_usuario(fila_dict, col_map)
        if errores:
            fila_norm["_errores"] = " | ".join(errores)
            rows_err.append(fila_norm)
        else:
            rows_ok.append(fila_norm)

    df_ok = pd.DataFrame(rows_ok, columns=list(df.columns)) if rows_ok else pd.DataFrame(columns=list(df.columns))
    err_cols = list(df.columns) + ["_errores"]
    df_err = pd.DataFrame(rows_err, columns=err_cols) if rows_err else pd.DataFrame(columns=err_cols)

    return df_ok, df_err


# ── Normalización de aulas ────────────────────────────────────────────────────

def _normalizar_fila_aula(row: dict, col_map: dict) -> tuple[dict, list[str]]:
    """Normaliza una fila de aula. Retorna (fila_normalizada, errores)."""
    errores = []
    out = dict(row)

    def get(key):
        col = col_map.get(key)
        return str(row.get(col, "")).strip() if col else ""

    def set_val(key, val):
        col = col_map.get(key)
        if col:
            out[col] = val

    # fullname: obligatorio
    fullname_raw = get("fullname")
    if not fullname_raw:
        errores.append("Nombre completo (fullname) vacío")

    # shortname: obligatorio
    shortname_raw = get("shortname")
    if not shortname_raw:
        errores.append("Nombre corto (shortname) vacío")

    # category / ruta categoría: obligatorio
    category_raw = get("category") or get("ruta_categoria")
    if not category_raw:
        errores.append("Categoría vacía")

    # templatecourse / aula modelo: recomendado pero no bloqueante
    template_raw = get("templatecourse") or get("ruta_aula_modelo")
    if not template_raw:
        logger.debug("Fila sin templatecourse (no bloqueante)")

    return out, errores


def _normalizar_aulas(df):
    """
    Normaliza planilla de aulas.
    Retorna (df_ok, df_errores) con DataFrames pandas.
    """
    import pandas as pd

    col_map = {}
    for col in df.columns:
        nc = _norm_col(col)
        if nc == "fullname" or "nombre largo" in nc:
            col_map["fullname"] = col
        elif nc == "shortname" or "nombre corto" in nc:
            col_map["shortname"] = col
        elif nc == "category" or "ruta de la categoria" in nc or "ruta categoria" in nc:
            col_map["category"] = col
        elif nc == "templatecourse" or "ruta del aula" in nc or "ruta aula" in nc:
            col_map["templatecourse"] = col

    logger.info(f"Mapeo de columnas aulas: {col_map}")

    rows_ok = []
    rows_err = []

    for idx, row in df.iterrows():
        fila_dict = dict(row)
        fila_norm, errores = _normalizar_fila_aula(fila_dict, col_map)
        if errores:
            fila_norm["_errores"] = " | ".join(errores)
            rows_err.append(fila_norm)
        else:
            rows_ok.append(fila_norm)

    df_ok = pd.DataFrame(rows_ok, columns=list(df.columns)) if rows_ok else pd.DataFrame(columns=list(df.columns))
    err_cols = list(df.columns) + ["_errores"]
    df_err = pd.DataFrame(rows_err, columns=err_cols) if rows_err else pd.DataFrame(columns=err_cols)

    return df_ok, df_err


# ── Escritura del Excel de salida ─────────────────────────────────────────────

def _escribir_excel(output_path: Path, df_ok, df_err, planilla_tipo: str, header_row_idx: int, df_meta):
    """
    Escribe el Excel de salida con:
    - Hoja 'Normalizado': filas correctas
    - Hoja 'Errores': filas con problemas (si las hay)
    - Hoja 'Metadatos': las filas de encabezado original (si las hay)
    """
    import pandas as pd
    from openpyxl.styles import PatternFill, Font, Alignment
    from openpyxl.utils import get_column_letter

    with pd.ExcelWriter(str(output_path), engine="openpyxl") as writer:
        # Hoja principal: datos normalizados
        df_ok.to_excel(writer, sheet_name="Normalizado", index=False)

        # Hoja de errores (si hay)
        if not df_err.empty:
            df_err.to_excel(writer, sheet_name="Errores", index=False)

        # Hoja de metadatos originales (las filas de cabecera del Excel original)
        if df_meta is not None and not df_meta.empty:
            df_meta.to_excel(writer, sheet_name="Metadatos", index=False, header=False)

        wb = writer.book

        # Estilo hoja Normalizado
        ws_ok = wb["Normalizado"]
        _estilizar_hoja(ws_ok, header_color="4472C4")

        # Estilo hoja Errores
        if "Errores" in wb.sheetnames:
            ws_err = wb["Errores"]
            _estilizar_hoja(ws_err, header_color="C00000")
            # Colorear celda _errores
            err_col_idx = df_err.columns.get_loc("_errores") + 1
            for row in ws_err.iter_rows(min_row=2, min_col=err_col_idx, max_col=err_col_idx):
                for cell in row:
                    cell.fill = PatternFill(fill_type="solid", fgColor="FFE0E0")


def _estilizar_hoja(ws, header_color: str = "4472C4"):
    """Aplica estilo básico a los encabezados y ajusta ancho de columnas."""
    from openpyxl.styles import PatternFill, Font, Alignment
    from openpyxl.utils import get_column_letter

    header_fill = PatternFill(fill_type="solid", fgColor=header_color)
    header_font = Font(bold=True, color="FFFFFF")

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    # Auto-ancho aproximado
    for col in ws.columns:
        max_len = max((len(str(cell.value or "")) for cell in col), default=10)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max_len + 4, 60)


# ── Punto de entrada ──────────────────────────────────────────────────────────

def run(input_path: str, output_path: str = None):
    """
    Normaliza un Excel de usuarios o aulas.

    - Detecta automáticamente el tipo (usuarios / aulas)
    - Salta filas de metadatos al inicio
    - Genera Excel de salida con hoja 'Normalizado' y hoja 'Errores'
    - Copia errores al portapapeles si los hay
    """
    import pandas as pd

    input_file = Path(input_path)
    if not input_file.exists():
        raise FileNotFoundError(f"Archivo no encontrado: {input_path}")

    # Construir ruta de salida si no se especificó
    if not output_path:
        output_file = input_file.parent / f"{input_file.stem}_normalizado.xlsx"
    else:
        output_file = Path(output_path)

    logger.info(f"Leyendo: {input_file}")

    # Leer sin encabezados para detectar la fila de headers
    df_raw = pd.read_excel(str(input_file), header=None, dtype=str).fillna("")

    header_idx = _find_header_row(df_raw)
    logger.info(f"Fila de encabezados detectada: fila {header_idx + 1} (0-based: {header_idx})")

    # Metadatos: filas antes del header
    df_meta = df_raw.iloc[:header_idx] if header_idx > 0 else None

    # Datos reales: desde header_idx en adelante, usando esa fila como encabezado
    df_data = df_raw.iloc[header_idx:].reset_index(drop=True)
    df_data.columns = df_data.iloc[0]
    df_data = df_data.iloc[1:].reset_index(drop=True)
    df_data = df_data.fillna("")

    # Eliminar filas completamente vacías
    df_data = df_data[df_data.apply(lambda r: any(str(v).strip() for v in r), axis=1)]

    tipo = _detect_type(list(df_data.columns))
    logger.info(f"Tipo de planilla detectado: {tipo} | {len(df_data)} filas de datos")

    if tipo == "users":
        df_ok, df_err = _normalizar_usuarios(df_data)
    else:
        df_ok, df_err = _normalizar_aulas(df_data)

    _escribir_excel(output_file, df_ok, df_err, tipo, header_idx, df_meta)

    # Resumen
    total = len(df_ok) + len(df_err)
    print("\n" + "="*55)
    print(f"  Archivo     : {input_file.name}")
    print(f"  Tipo        : {tipo}")
    print(f"  Total filas : {total}")
    print(f"  Correctas   : {len(df_ok)}")
    print(f"  Con errores : {len(df_err)}")
    print(f"  Salida      : {output_file}")
    print("="*55)

    if not df_err.empty:
        # Mostrar errores en consola
        print("\n  FILAS CON ERRORES:")
        for _, row in df_err.iterrows():
            id_val = next(
                (str(row.get(c, "")) for c in df_err.columns
                 if any(k in _norm_col(str(c)) for k in ["dni", "shortname", "fullname"])),
                "?"
            )
            print(f"    [{id_val}] {row.get('_errores', '')}")

        # Copiar al portapapeles
        clipboard_text = "FILAS CON ERRORES\n"
        for _, row in df_err.iterrows():
            clipboard_text += f"{dict(row)}\n"
        _copiar_al_portapapeles(clipboard_text)
        print("\n  (Errores copiados al portapapeles)")

    logger.info(f"Normalización completada -> {output_file}")
    return str(output_file)
