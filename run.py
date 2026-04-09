#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Entry point CLI de MoodlePilot"""
import sys
import io
# Forzar UTF-8 en la consola de Windows para evitar errores con caracteres especiales
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import click
from core.config import settings


@click.group()
def cli():
    """MoodlePilot — Automatizaciones para Moodle"""
    pass


@cli.command()
@click.option("--csv", "csv_path", required=True, help="Ruta al archivo CSV de usuarios")
@click.option("--dry-run", is_flag=True, default=False, help="No ejecutar acciones reales")
@click.option("--step", is_flag=True, default=False, help="Confirmar cada acción antes de ejecutar")
def users(csv_path, dry_run, step):
    """Alta masiva de usuarios desde CSV."""
    settings.validate()
    from automations.users.bulk_create import run
    from core.database import track_process
    name = "users (dry-run)" if dry_run else "users"
    with track_process(name):
        run(csv_path=csv_path, dry_run=dry_run, step=step)


@cli.group()
def categories():
    """Gestión de categorías."""
    pass


@categories.command(name="create")
@click.option("--path", "path", default=None, help="Ruta de categoría (ej: 'A / B / C')")
@click.option("--file", "filepath", default=None, help="Archivo con rutas (una por línea)")
@click.option("--dry-run", is_flag=True, default=False)
@click.option("--step", is_flag=True, default=False)
def categories_create(path, filepath, dry_run, step):
    """Crear árbol de categorías por ruta."""
    settings.validate()
    from automations.categories.create_path import run
    from core.database import track_process
    name = "categories_create (dry-run)" if dry_run else "categories_create"
    with track_process(name):
        run(path=path, filepath=filepath, dry_run=dry_run, step=step)


@cli.group()
def courses():
    """Gestión de aulas."""
    pass


@courses.command(name="duplicate")
@click.option("--base", required=True, help="Shortname del aula base a duplicar")
@click.option("--base-category-id", default=None, show_default=True,
              help="ID de la categoría donde buscar el aula base (opcional, mejora la búsqueda)")
@click.option("--fullname", required=True, help="Nombre completo del nuevo aula")
@click.option("--category", required=True, help="Ruta de la categoría destino")
@click.option("--shortname", default=None, help="Nombre corto explícito (opcional)")
@click.option("--sede", default=None)
@click.option("--carrera", default=None)
@click.option("--cohorte", default=None)
@click.option("--materia", default=None)
@click.option("--dpto", default="")
@click.option("--comision", default="")
@click.option("--dry-run", is_flag=True, default=False)
@click.option("--step", is_flag=True, default=False)
def courses_duplicate(base, base_category_id, fullname, category, shortname, sede, carrera,
                      cohorte, materia, dpto, comision, dry_run, step):
    """Duplicar un aula con nombre corto generado o explícito."""
    settings.validate()
    from automations.courses.duplicate import run
    from core.database import track_process
    name = "courses_duplicate (dry-run)" if dry_run else "courses_duplicate"
    with track_process(name):
        run(
            base=base, base_category_id=base_category_id,
            fullname=fullname, category=category,
            shortname=shortname, sede=sede, carrera=carrera,
            cohorte=cohorte, materia=materia, dpto=dpto,
            comision=comision, dry_run=dry_run, step=step
        )


@courses.command(name="duplicate-batch")
@click.option("--json", "json_path", required=True,
              help="Ruta al JSON con lista de aulas a duplicar")
@click.option("--dry-run", is_flag=True, default=False)
@click.option("--step", is_flag=True, default=False)
def courses_duplicate_batch(json_path, dry_run, step):
    """Duplicar múltiples aulas desde un archivo JSON en una sola sesión."""
    import json as _json
    settings.validate()
    with open(json_path, encoding="utf-8") as f:
        rows = _json.load(f)
    from automations.courses.duplicate import run_batch
    from core.database import track_process
    name = "courses_duplicate_batch (dry-run)" if dry_run else "courses_duplicate_batch"
    with track_process(name):
        run_batch(rows=rows, dry_run=dry_run, step=step)


@cli.command()
@click.option("--csv", "csv_path", required=True, help="CSV con columna 'dni', 'username' o 'mail'")
@click.option("--course", "course_shortname", default=None, help="Shortname del aula destino")
@click.option("--course-id", "course_id", default=None, help="ID numérico del aula destino")
@click.option("--role", default=None, help="Rol a asignar (ej. 'Estudiante')")
@click.option("--dry-run", is_flag=True, default=False)
@click.option("--step", is_flag=True, default=False)
def enrollments(csv_path, course_shortname, course_id, role, dry_run, step):
    """Matriculación masiva de usuarios en un aula."""
    if not course_shortname and not course_id:
        raise click.UsageError("Requerido: --course (shortname) o --course-id (ID numérico)")
    settings.validate()
    from automations.enrollments.bulk_enroll import run
    from core.database import track_process
    name = "enrollments (dry-run)" if dry_run else "enrollments"
    with track_process(name):
        run(csv_path=csv_path, course_shortname=course_shortname,
            course_id=course_id, role=role, dry_run=dry_run, step=step)


@cli.command()
@click.option("--input", "input_path", required=True, help="Ruta al Excel a normalizar")
@click.option("--output", "output_path", default=None,
              help="Ruta del Excel de salida (default: <input>_normalizado.xlsx)")
def normalize(input_path, output_path):
    """Normalizar planilla Excel de usuarios o aulas antes del procesamiento masivo."""
    from automations.normalize.excel_normalize import run
    from core.database import track_process
    with track_process("normalize"):
        run(input_path=input_path, output_path=output_path)


@cli.group()
def planilla():
    """Generación de planillas Excel."""
    pass


@planilla.command(name="courses")
@click.option("--ua",                default=None,  help="Unidad Académica")
@click.option("--formacion",         default="",    help="Formación (opcional)")
@click.option("--departamento",      default="",    help="Departamento (opcional)")
@click.option("--cohorte",           default=None,  help="Cohorte / Edición (ej: 2026)")
@click.option("--template-shortname",default=None,  help="Shortname del aula modelo")
@click.option("--template-path",     default=None,  help="Ruta de la categoría del aula modelo")
@click.option("--template-fullname", default="",    help="Nombre largo del aula modelo")
@click.option("--courses-csv",       default=None,  help="CSV con columnas: fullname, shortname, category")
@click.option("--empty-rows",        default=5,     show_default=True,
              help="Filas vacías si no se provee CSV")
@click.option("--output",            default=None,  help="Ruta del Excel de salida")
def planilla_courses(ua, formacion, departamento, cohorte,
                     template_shortname, template_path, template_fullname,
                     courses_csv, empty_rows, output):
    """Generar planilla de alta de aulas en formato proveedor."""
    from automations.planilla.courses import run
    run(
        ua=ua, formacion=formacion, departamento=departamento, cohorte=cohorte,
        template_shortname=template_shortname, template_path=template_path,
        template_fullname=template_fullname,
        courses_csv=courses_csv, empty_rows=empty_rows, output=output,
    )


@cli.command("verify-enrollments")
@click.option("--course",     required=True, help="Shortname, ID numérico o URL del aula")
@click.option("--identifier", default=None,  help="Mail o username/DNI (búsqueda individual)")
@click.option("--csv", "csv_path", default=None, help="CSV con columnas mail y username (búsqueda masiva)")
def verify_enrollments(course, identifier, csv_path):
    """Verificar si uno o varios alumnos están matriculados en un aula."""
    if not identifier and not csv_path:
        raise click.UsageError("Requerido: --identifier (individual) o --csv (masivo)")
    settings.validate()
    from automations.enrollments.verify import run
    from core.database import track_process
    with track_process("verify_enrollments"):
        run(course=course, identifier=identifier, csv_path=csv_path)


@cli.command("verify-enrollments-multi")
@click.option("--json", "json_path", required=True,
              help="JSON con {courses: [{ref, label}], students: [{mail, username, apellido, nombre}]}")
@click.option("--results", "results_path", default=None,
              help="Ruta donde guardar la matriz resultado (para descarga Excel)")
def verify_enrollments_multi(json_path, results_path):
    """Verificar matrícula de alumnos en múltiples aulas simultáneamente."""
    settings.validate()
    from automations.enrollments.verify import run_multi_batch
    from core.database import track_process
    with track_process("verify_enrollments_multi"):
        run_multi_batch(batch_path=json_path, results_path=results_path)


@cli.command("check-users")
@click.option("--json", "json_path", required=True,
              help="JSON con [{mail, username, apellido, nombre}, ...]")
def check_users(json_path):
    """Verificar si los usuarios existen en Moodle (/admin/user.php)."""
    settings.validate()
    from automations.enrollments.verify import run_check_users_batch
    from core.database import track_process
    with track_process("check_users"):
        run_check_users_batch(batch_path=json_path)


@cli.command("user-courses")
@click.option("--json", "json_path", required=True,
              help="JSON con [{mail, username, apellido, nombre}, ...]")
@click.option("--results", "results_path", default=None,
              help="Ruta donde guardar los resultados (para descarga Excel)")
@click.option("--year", "year_filter", default="2026", show_default=True,
              help="Texto a buscar en el nombre del aula (ej: '2026')")
def user_courses(json_path, results_path, year_filter):
    """Buscar aulas del alumno en Moodle (búsqueda inversa)."""
    settings.validate()
    from automations.enrollments.verify import run_user_courses_batch
    from core.database import track_process
    with track_process("user_courses"):
        run_user_courses_batch(batch_path=json_path, results_path=results_path,
                               year_filter=year_filter)


@cli.command("cleanup-db")
@click.option("--days", default=30, show_default=True, help="Eliminar procesos más antiguos que esta cantidad de días")
def cleanup_db(days):
    """Limpia los registros antiguos de la base de datos para no saturarla."""
    from core.database import cleanup_old_processes
    deleted = cleanup_old_processes(days=days)
    click.echo(f"Limpieza completada: se eliminaron {deleted} procesos más antiguos a {days} días.")


@cli.command("cleanup-uploads")
@click.option("--days", default=7, show_default=True, help="Eliminar archivos temporales más antiguos que esta cantidad de días")
def cleanup_uploads(days):
    """Limpia archivos Excel/CSV antiguos en la carpeta de uploads."""
    import time
    from pathlib import Path
    from core.logger import get_logger
    
    logger = get_logger("cleanup")
    base_dir = Path(__file__).resolve().parent
    uploads_dir = base_dir / "uploads"
    
    if not uploads_dir.exists():
        click.echo("La carpeta de uploads no existe. No hay nada que limpiar.")
        return
        
    cutoff = time.time() - (days * 86400)  # 86400 segundos = 1 día
    deleted = 0
    
    for file_path in uploads_dir.rglob("*"):
        if file_path.is_file() and file_path.stat().st_mtime < cutoff:
            try:
                file_path.unlink()
                deleted += 1
            except Exception as e:
                logger.error(f"No se pudo eliminar {file_path.name}: {e}")
                
    click.echo(f"Limpieza de archivos completada: se eliminaron {deleted} archivos más antiguos a {days} días.")


if __name__ == "__main__":
    cli()
