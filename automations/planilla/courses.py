# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatización 6: Generar planilla de alta de aulas (formato proveedor)"""
from datetime import date
from pathlib import Path
from core.logger import get_logger
from core.config_store import get as cfg_get

logger = get_logger("planilla.courses")


def _get_unidades_academicas() -> list[str]:
    """Retorna la lista de UAs desde config.json, o lista vacía si no está configurada."""
    return cfg_get("UNIDADES_ACADEMICAS", [])


def _get_aulas_modelo() -> list[dict]:
    """Retorna el catálogo de aulas modelo desde config.json, o lista vacía."""
    return cfg_get("AULAS_MODELO", [])


# Mantener estos nombres a nivel módulo por compatibilidad con código que los importe
@property  # type: ignore[misc]
def UNIDADES_ACADEMICAS():  # noqa: N802
    return _get_unidades_academicas()


@property  # type: ignore[misc]
def AULAS_MODELO():  # noqa: N802
    return _get_aulas_modelo()


COLS = [
    "fullname",
    "shortname",
    "category",
    "templatecourse",
    "Ruta de la categoría",
    "Ruta del aula modelo",
    "Nombre largo del aula modelo",
    "Nombre corto del aula modelo",
]


# ── Generación del Excel ──────────────────────────────────────────────────────

def build_excel(
    metadata: dict,
    template: dict,
    course_rows: list[dict],
    output_path: str,
) -> str:
    """
    Genera el Excel de planilla de alta de aulas en el formato exacto del proveedor.

    metadata: {formacion, ua, departamento, cohorte}
    template: {shortname, path, fullname}
    course_rows: lista de {fullname, shortname, category}
    """
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    uas = _get_unidades_academicas()
    default_ua = uas[0] if uas else ""

    aulas = _get_aulas_modelo()
    default_template_sn   = aulas[0]["shortname"] if aulas else ""
    default_template_path = aulas[0]["path"]      if aulas else ""
    default_template_full = aulas[0].get("fullname", "") if aulas else ""

    wb = Workbook()
    ws = wb.active
    ws.title = "Planilla"

    # ── Filas de metadatos (filas 1-4) ────────────────────────────────────────
    meta = [
        ("Formación:",       metadata.get("formacion", "")),
        ("UA:",              metadata.get("ua", default_ua)),
        ("Departamento:",    metadata.get("departamento", "")),
        ("Cohorte/Edición:", metadata.get("cohorte", str(date.today().year))),
    ]
    for label, value in meta:
        ws.append([label, value])
        row_idx = ws.max_row
        ws.cell(row=row_idx, column=1).font = Font(bold=True, size=10)
        ws.cell(row=row_idx, column=2).font = Font(size=10)

    # Fila 5: vacía
    ws.append([])

    # ── Subheader: "Datos de aula" / "Aula modelo" (fila 6) ──────────────────
    ws.append(["Datos de aula", "", "", "Aula modelo", "", "", "", ""])
    sub_row = ws.max_row

    # Merge: A:C = "Datos de aula", D:H = "Aula modelo"
    ws.merge_cells(f"A{sub_row}:C{sub_row}")
    ws.merge_cells(f"D{sub_row}:H{sub_row}")

    for col_ref, label, color in [
        (f"A{sub_row}", "Datos de aula", "1F4E79"),
        (f"D{sub_row}", "Aula modelo",   "375623"),
    ]:
        c = ws[col_ref]
        c.value = label
        c.fill = PatternFill(fill_type="solid", fgColor=color)
        c.font = Font(bold=True, color="FFFFFF", size=10)
        c.alignment = Alignment(horizontal="center", vertical="center")

    ws.row_dimensions[sub_row].height = 18

    # ── Encabezados de columna (fila 7) ──────────────────────────────────────
    ws.append(COLS)
    hdr_row = ws.max_row

    for col_idx, _ in enumerate(COLS, start=1):
        c = ws.cell(row=hdr_row, column=col_idx)
        color = "2E75B6" if col_idx <= 3 else "4E7C31"
        c.fill = PatternFill(fill_type="solid", fgColor=color)
        c.font = Font(bold=True, color="FFFFFF", size=9)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws.row_dimensions[hdr_row].height = 30

    # ── Filas de datos ────────────────────────────────────────────────────────
    template_sn   = template.get("shortname", default_template_sn)
    template_path = template.get("path",      default_template_path)
    template_full = template.get("fullname",  default_template_full)

    thin  = Side(style="thin",   color="BDD7EE")
    border = Border(top=thin, bottom=thin, left=thin, right=thin)
    fill_alt = PatternFill(fill_type="solid", fgColor="DEEAF1")

    data_start = hdr_row + 1

    for i, row in enumerate(course_rows):
        ws.append([
            row.get("fullname",  ""),
            row.get("shortname", ""),
            row.get("category",  ""),
            template_sn,
            row.get("category", ""),
            template_path,
            template_full,
            template_sn,
        ])
        r = ws.max_row
        for col_idx in range(1, len(COLS) + 1):
            c = ws.cell(row=r, column=col_idx)
            c.border = border
            c.font = Font(size=9)
            if i % 2 == 1:
                c.fill = fill_alt

    for col_idx in range(1, len(COLS) + 1):
        ws.cell(row=hdr_row, column=col_idx).border = border

    # ── Ancho de columnas ─────────────────────────────────────────────────────
    widths = [42, 26, 46, 22, 46, 46, 42, 26]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width, 18)
    ws.freeze_panes = f"A{data_start}"

    wb.save(output_path)
    logger.info(f"Planilla generada: {output_path} ({len(course_rows)} cursos)")
    return output_path


# ── Punto de entrada CLI ──────────────────────────────────────────────────────

def run(
    ua: str = None,
    formacion: str = "",
    departamento: str = "",
    cohorte: str = None,
    template_shortname: str = None,
    template_path: str = None,
    template_fullname: str = "",
    courses_csv: str = None,
    empty_rows: int = 5,
    output: str = None,
):
    """Genera la planilla Excel de alta de aulas en formato proveedor."""
    uas = _get_unidades_academicas()
    default_ua = uas[0] if uas else ""

    aulas = _get_aulas_modelo()
    default_template_sn   = aulas[0]["shortname"] if aulas else ""
    default_template_path = aulas[0]["path"]      if aulas else ""

    metadata = {
        "formacion":    formacion,
        "ua":           ua or default_ua,
        "departamento": departamento,
        "cohorte":      cohorte or str(date.today().year),
    }
    template = {
        "shortname": template_shortname or default_template_sn,
        "path":      template_path      or default_template_path,
        "fullname":  template_fullname,
    }

    if courses_csv:
        import pandas as pd
        df = pd.read_csv(courses_csv, dtype=str).fillna("")
        df.columns = df.columns.str.lower().str.strip()
        course_rows = df.to_dict("records")
        logger.info(f"CSV cargado: {len(course_rows)} cursos")
    else:
        course_rows = [{"fullname": "", "shortname": "", "category": ""}
                       for _ in range(empty_rows)]

    if not output:
        ua_tag = (ua or default_ua or "planilla").split("-")[0].strip().replace(" ", "_")
        output = f"planilla_{ua_tag}_{metadata['cohorte']}.xlsx"

    build_excel(metadata, template, course_rows, output)

    print("\n" + "=" * 55)
    print(f"  Planilla  : {output}")
    print(f"  UA        : {metadata['ua']}")
    print(f"  Cohorte   : {metadata['cohorte']}")
    print(f"  Template  : {template['shortname']}")
    print(f"  Cursos    : {len(course_rows)}")
    print("=" * 55)
    return output
