# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatización: Generar planilla de alta de participantes (formato proveedor Moodle)"""
from core.logger import get_logger

logger = get_logger("planilla.participants")

COLUMNS = [
    "DNI",
    "Apellido",
    "Nombre",
    "Mail",
    "Curso/materia/Aula (shortname)",
    "Función/ROL",
    "Curso/materia/Aula",
    "Ruta de la categoría",
]


def _normalize_dni(raw: str) -> str:
    """Elimina puntos y guiones del DNI."""
    return str(raw).replace(".", "").replace("-", "").strip()


def _normalize_apellido(raw: str) -> str:
    return str(raw).upper().strip()


def _normalize_nombre(raw: str) -> str:
    return " ".join(
        w[0].upper() + w[1:].lower() if w else ""
        for w in str(raw).strip().split()
    )


def _normalize_shortname(raw: str) -> str:
    return str(raw).upper().strip()


def build_excel_participantes(
    config: dict,
    courses: list,
    participants: list,
    output_path: str,
) -> str:
    """
    Genera la planilla Excel de alta de participantes en formato Moodle.

    config:       {nombre_archivo, funcion_rol, ruta_categoria}
    courses:      [{shortname, nombre_completo}, ...]
    participants: [{dni, apellido, nombre, mail}, ...]
    """
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Planilla"

    funcion_rol    = config.get("funcion_rol", "Estudiante").strip()
    ruta_categoria = config.get("ruta_categoria", "").strip()

    # ── Encabezados ───────────────────────────────────────────────────────────
    ws.append(COLUMNS)
    hdr_row = ws.max_row

    thin   = Side(style="thin", color="BDD7EE")
    border = Border(top=thin, bottom=thin, left=thin, right=thin)

    for col_idx in range(1, len(COLUMNS) + 1):
        c = ws.cell(row=hdr_row, column=col_idx)
        c.fill      = PatternFill(fill_type="solid", fgColor="1F4E79")
        c.font      = Font(bold=True, color="FFFFFF", size=10)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border    = border

    ws.row_dimensions[hdr_row].height = 26

    # ── Filas de datos: participante × curso ──────────────────────────────────
    fill_alt = PatternFill(fill_type="solid", fgColor="DEEAF1")
    row_idx  = 0

    for participant in participants:
        dni      = _normalize_dni(participant.get("dni", ""))
        apellido = _normalize_apellido(participant.get("apellido", ""))
        nombre   = _normalize_nombre(participant.get("nombre", ""))
        mail     = str(participant.get("mail", "")).strip()

        for course in courses:
            shortname      = _normalize_shortname(course.get("shortname", ""))
            nombre_completo = str(course.get("nombre_completo", "")).strip()

            ws.append([
                dni,
                apellido,
                nombre,
                mail,
                shortname,
                funcion_rol,
                nombre_completo,
                ruta_categoria,
            ])
            r = ws.max_row
            for col in range(1, len(COLUMNS) + 1):
                c = ws.cell(row=r, column=col)
                c.font   = Font(size=9)
                c.border = border
                if row_idx % 2 == 1:
                    c.fill = fill_alt
            row_idx += 1

    # ── Ancho de columnas ─────────────────────────────────────────────────────
    widths = [14, 24, 24, 32, 28, 20, 42, 46]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws.freeze_panes = "A2"

    wb.save(output_path)
    total = len(participants) * len(courses)
    logger.info(f"Planilla participantes: {output_path} ({total} filas)")
    return output_path
