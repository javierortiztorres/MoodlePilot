# SPDX-License-Identifier: AGPL-3.0-or-later
"""Interfaz web de MoodlePilot — Flask + SSE"""
import io
import os
import subprocess
import sys
import threading
import queue
import uuid
from pathlib import Path
from flask import Flask, render_template, request, Response, redirect, url_for, jsonify, send_file, session
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent.parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(__name__, template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB
app.secret_key = "moodlepilot_secret_123"  # Necesario para habilitar el uso de sesiones


def _get_admin_password() -> str:
    """Lee la contraseña admin desde config.json, con fallback a 'admin123'."""
    from core.config_store import get as cfg_get
    return cfg_get("ADMIN_PASSWORD", "admin123") or "admin123"


@app.context_processor
def inject_institution():
    """Inyecta institution_name en todos los templates."""
    from core.config_store import get as cfg_get
    return {"institution_name": cfg_get("INSTITUTION_NAME", "")}

# job_id -> Queue de líneas de salida
_jobs: dict[str, queue.Queue] = {}
# job_id -> ruta de archivo de salida (para normalize)
_job_outputs: dict[str, str] = {}
# job_id -> ruta del JSON de resultados de verificación multi-aula
_verify_results: dict[str, str] = {}
# job_id -> ruta del JSON de resultados de aulas del alumno
_ucourses_results: dict[str, str] = {}

AUTOMATIONS = {
    "users": {
        "id": "users",
        "title": "Alta masiva de usuarios",
        "icon": "👤",
        "color": "primary",
        "description": "Crea usuarios en Moodle desde un archivo CSV.",
        "note": "El CSV debe tener columnas: DNI, Nombre, Apellido, Mail. La columna Password es opcional (si no está, se usa el DNI como contraseña).",
        "fields": [
            {"name": "csv", "label": "Archivo CSV de usuarios", "type": "file",
             "accept": ".csv", "required": True},
        ],
        "has_mode": True,
    },
    "categories": {
        "id": "categories",
        "title": "Crear categorías",
        "icon": "📁",
        "color": "success",
        "description": "Crea el árbol de categorías a partir de rutas del tipo 'A / B / C'.",
        "note": "Completá la ruta directamente O subí un archivo .txt con múltiples rutas, una por línea.",
        "fields": [
            {"name": "path", "label": "Ruta única (ej: Facultad / Año 2024 / Cuatrimestre 1)",
             "type": "text", "required": False,
             "placeholder": "Facultad / Año 2024 / Primer Cuatrimestre"},
            {"name": "filepath", "label": "O bien, archivo .txt con múltiples rutas",
             "type": "file", "accept": ".txt", "required": False},
        ],
        "has_mode": True,
    },
    "courses": {
        "id": "courses",
        "title": "Duplicar aula",
        "icon": "📋",
        "color": "warning",
        "description": "Copia un aula modelo a una categoría destino con nombre corto generado.",
        "note": "Para el shortname: completá el campo 'Shortname explícito' O los cuatro campos Sede + Carrera + Cohorte + Materia (se genera solo). Uno de los dos es obligatorio.",
        "fields": [
            {"name": "base", "label": "Aula modelo (shortname, ID o URL del botón Copiar)",
             "type": "text", "required": True,
             "placeholder": "Modelo_AulaMixtaSAP  ·  1682  ·  https://moodle.miinstitucion.edu/backup/copy.php?id=1682"},
            {"name": "fullname", "label": "Nombre completo del nuevo aula",
             "type": "text", "required": True, "placeholder": "Programación I — Cohorte 2026 — Comisión A"},
            {"name": "category", "label": "Ruta de la categoría destino",
             "type": "text", "required": True, "placeholder": "SAP / Año 2026 / Primer Cuatrimestre"},
            {"name": "shortname", "label": "Shortname explícito (opcional, dejar vacío para generarlo)",
             "type": "text", "required": False},
            {"name": "sede", "label": "Sede", "type": "text", "required": False, "placeholder": "SAP"},
            {"name": "carrera", "label": "Carrera", "type": "text", "required": False,
             "placeholder": "Ingeniería en Sistemas"},
            {"name": "cohorte", "label": "Cohorte", "type": "text", "required": False,
             "placeholder": "2026"},
            {"name": "materia", "label": "Materia", "type": "text", "required": False,
             "placeholder": "Programación I"},
            {"name": "dpto", "label": "Departamento (opcional)", "type": "text", "required": False},
            {"name": "comision", "label": "Comisión (opcional)", "type": "text", "required": False},
            {"name": "base_category_id", "label": "ID de categoría del aula modelo",
             "type": "text", "required": False, "placeholder": "141"},
        ],
        "has_mode": True,
    },
    "enrollments": {
        "id": "enrollments",
        "title": "Matricular usuarios",
        "icon": "📝",
        "color": "info",
        "description": "Matricula usuarios en un aula de Moodle desde un archivo CSV.",
        "note": "El CSV debe tener una columna 'dni', 'username' o 'mail' con los identificadores de los usuarios (se priorizará la búsqueda por DNI).",
        "fields": [
            {"name": "csv", "label": "Archivo CSV de usuarios",
             "type": "file", "accept": ".csv", "required": True},
            {"name": "course", "label": "Shortname del aula destino",
             "type": "text", "required": True, "placeholder": "SAP_2026_PROG1_A"},
        ],
        "has_mode": True,
    },
    "normalize": {
        "id": "normalize",
        "title": "Normalizar planilla Excel",
        "icon": "✅",
        "color": "secondary",
        "description": "Limpia y valida un Excel de usuarios o aulas antes del procesamiento masivo.",
        "note": "Detecta automáticamente si es planilla de usuarios o de aulas. Genera un Excel de salida con hojas 'Normalizado' y 'Errores'.",
        "fields": [
            {"name": "input", "label": "Archivo Excel a normalizar",
             "type": "file", "accept": ".xlsx,.xls", "required": True},
        ],
        "has_mode": False,
    },
}


def _save_upload(field_name: str, files: dict) -> str | None:
    f = files.get(field_name)
    if f and f.filename:
        dest = UPLOAD_DIR / secure_filename(f.filename)
        f.save(str(dest))
        return str(dest)
    return None


def build_command(automation_id: str, form: dict, files: dict) -> tuple[list[str] | None, str | None]:
    """Construye la lista de argumentos para run.py. Retorna (cmd, error_msg)."""
    cmd = [sys.executable, str(BASE_DIR / "run.py")]
    dry_run = form.get("mode") == "dry-run"

    if automation_id == "users":
        csv_path = _save_upload("csv", files)
        if not csv_path:
            return None, "El archivo CSV es obligatorio."
        cmd += ["users", "--csv", csv_path]
        if dry_run:
            cmd.append("--dry-run")

    elif automation_id == "categories":
        path = form.get("path", "").strip()
        filepath = _save_upload("filepath", files)
        if not path and not filepath:
            return None, "Completá la ruta o subí un archivo .txt."
        cmd += ["categories", "create"]
        if path:
            cmd += ["--path", path]
        elif filepath:
            cmd += ["--file", filepath]
        if dry_run:
            cmd.append("--dry-run")

    elif automation_id == "courses":
        base = form.get("base", "").strip()
        fullname = form.get("fullname", "").strip()
        category = form.get("category", "").strip()
        if not base or not fullname or not category:
            return None, "Los campos Base, Nombre completo y Categoría son obligatorios."
        cmd += ["courses", "duplicate",
                "--base", base, "--fullname", fullname, "--category", category]
        sn      = form.get("shortname", "").strip()
        sede    = form.get("sede",    "").strip()
        carrera = form.get("carrera", "").strip()
        cohorte = form.get("cohorte", "").strip()
        materia = form.get("materia", "").strip()

        if sn:
            cmd += ["--shortname", sn]
        elif all([sede, carrera, cohorte, materia]):
            for f, v in [("sede", sede), ("carrera", carrera),
                         ("cohorte", cohorte), ("materia", materia)]:
                cmd += [f"--{f}", v]
            for f in ["dpto", "comision"]:
                v = form.get(f, "").strip()
                if v:
                    cmd += [f"--{f}", v]
        else:
            return None, (
                "Completá el <strong>Shortname explícito</strong> "
                "O los cuatro campos: <strong>Sede, Carrera, Cohorte y Materia</strong> "
                "para generarlo automáticamente."
            )
        base_cat = form.get("base_category_id", "").strip()
        if base_cat:
            cmd += ["--base-category-id", base_cat]
        if dry_run:
            cmd.append("--dry-run")

    elif automation_id == "enrollments":
        csv_path = _save_upload("csv", files)
        course = form.get("course", "").strip()
        if not csv_path or not course:
            return None, "El CSV y el shortname del aula son obligatorios."
        cmd += ["enrollments", "--csv", csv_path, "--course", course]
        if dry_run:
            cmd.append("--dry-run")

    elif automation_id == "normalize":
        input_path = _save_upload("input", files)
        if not input_path:
            return None, "El archivo Excel es obligatorio."
        cmd += ["normalize", "--input", input_path]
        # Guardar ruta de salida esperada para ofrecer descarga
        p = Path(input_path)
        _job_outputs["_pending"] = str(p.parent / f"{p.stem}_normalizado.xlsx")

    return cmd, None


def _run_jobs_seq(job_id: str, commands: list):
    """Ejecuta una lista de comandos secuencialmente en el mismo job/stream."""
    q = _jobs[job_id]
    overall_code = 0
    for cmd in commands:
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(BASE_DIR),
            )
            for line in proc.stdout:
                q.put(line.rstrip())
            proc.wait()
            if proc.returncode != 0:
                overall_code = proc.returncode
        except Exception as e:
            q.put(f"ERROR interno: {e}")
            overall_code = 1
    q.put(f"__EXIT__{overall_code}")


def _run_job(job_id: str, cmd: list[str]):
    q = _jobs[job_id]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(BASE_DIR),
        )
        for line in proc.stdout:
            q.put(line.rstrip())
        proc.wait()
        q.put(f"__EXIT__{proc.returncode}")
    except Exception as e:
        q.put(f"ERROR interno: {e}")
        q.put("__EXIT__1")


# ── Rutas ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    from core.permissions import load_permissions
    perms = load_permissions()
    rol = session.get("rol", "estandar")
    
    PERM_MAPPING = {"users": "1", "categories": "2", "courses": "3", "enrollments": "4", "normalize": "5"}
    mis_permisos = perms.get(rol, {}) if rol != "admin" else {}
    
    opciones_permitidas = {}
    for key, auto in AUTOMATIONS.items():
        perm_id = PERM_MAPPING.get(key)
        if rol == "admin" or (perm_id and mis_permisos.get(perm_id, False)):
            opciones_permitidas[key] = auto
            
    return render_template("index.html", automations=opciones_permitidas, rol=rol, mis_permisos=mis_permisos)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        password = request.form.get("password", "")
        # Variables de entorno tienen precedencia; si no, leer config.json
        admin_pass = os.environ.get("ADMIN_PASSWORD") or _get_admin_password()
        if password == admin_pass:
            session["rol"] = "admin"
            return redirect(url_for("index"))
        return render_template("login.html", error="Contraseña incorrecta")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop("rol", None)
    return redirect(url_for("index"))


@app.route("/automation/<automation_id>")
def automation_page(automation_id):
    if automation_id not in AUTOMATIONS:
        return redirect(url_for("index"))
    return render_template("automation.html", auto=AUTOMATIONS[automation_id])


@app.route("/execute/<automation_id>", methods=["POST"])
def execute(automation_id):
    if automation_id not in AUTOMATIONS:
        return jsonify({"error": "Automatización no encontrada"}), 404
        
    # Validación de permisos
    from core.permissions import load_permissions
    perms = load_permissions()
    PERM_MAPPING = {"users": "1", "categories": "2", "courses": "3", "enrollments": "4", "normalize": "5"}
    perm_id = PERM_MAPPING.get(automation_id)
    
    rol_actual = session.get("rol", "estandar")
    mis_permisos = perms.get(rol_actual, {})
    
    if rol_actual != "admin" and perm_id and not mis_permisos.get(perm_id, False):
        return jsonify({"error": "No tenés permisos para ejecutar esta automatización."}), 403

    cmd, err = build_command(automation_id, request.form, request.files)
    if err:
        return jsonify({"error": err}), 400

    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = queue.Queue()

    # Si hay output pendiente (normalize), asociarlo al job
    if "_pending" in _job_outputs:
        _job_outputs[job_id] = _job_outputs.pop("_pending")

    threading.Thread(target=_run_job, args=(job_id, cmd), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/stream/<job_id>")
def stream(job_id):
    if job_id not in _jobs:
        return Response("data: ERROR: job no encontrado\n\n", mimetype="text/event-stream")

    def generate():
        q = _jobs[job_id]
        while True:
            line = q.get()
            if line.startswith("__EXIT__"):
                code = line.replace("__EXIT__", "")
                # Notificar si hay archivo de salida descargable
                output_file = _job_outputs.get(job_id, "")
                yield f"event: done\ndata: {code}|{output_file}\n\n"
                _jobs.pop(job_id, None)
                _job_outputs.pop(job_id, None)
                break
            safe = line.replace("\n", " ")
            yield f"data: {safe}\n\n"

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.route("/download")
def download():
    path = request.args.get("path", "")
    p = Path(path)
    # Seguridad: solo archivos dentro de uploads/
    if not p.exists() or UPLOAD_DIR not in p.parents:
        return "Archivo no encontrado", 404
    return send_file(str(p), as_attachment=True, download_name=p.name)


# ── Configuración de Permisos ────────────────────────────────────────────────

@app.route("/permisos")
def permisos_page():
    if session.get("rol") != "admin":
        return redirect(url_for("index"))
        
    from core.permissions import load_permissions
    perms = load_permissions()
    
    PERM_MAPPING = {"users": "1", "categories": "2", "courses": "3", "enrollments": "4", "normalize": "5"}
    roles = list(perms.keys())
    rol_edit = request.args.get("rol")
    
    if (not rol_edit or rol_edit not in roles) and roles:
        rol_edit = roles[0]
        
    permisos_rol_actual = perms.get(rol_edit, {})
    
    lista_permisos = []
    for key, auto in AUTOMATIONS.items():
        perm_id = PERM_MAPPING.get(key)
        lista_permisos.append({
            "web_id": key,
            "perm_id": perm_id,
            "title": auto["title"],
            "acceso": permisos_rol_actual.get(perm_id, False) if perm_id else False
        })
        
    # Calcular espacio de la carpeta de uploads
    total_bytes = sum(f.stat().st_size for f in UPLOAD_DIR.rglob('*') if f.is_file())
    size_str = f"{total_bytes} B"
    for unit in ['B', 'KB', 'MB', 'GB']:
        if total_bytes < 1024.0:
            size_str = f"{total_bytes:.1f} {unit}"
            break
        total_bytes /= 1024.0
        
    return render_template("permisos.html", permisos=lista_permisos, roles=roles, rol_edit=rol_edit, uploads_size=size_str)

@app.route("/permisos/nuevo_rol", methods=["POST"])
def permisos_nuevo_rol():
    if session.get("rol") != "admin":
        return redirect(url_for("index"))
        
    from core.permissions import load_permissions, save_permissions
    perms = load_permissions()
    nuevo = request.form.get("nuevo_rol", "").strip().lower()
    
    if nuevo and nuevo not in perms and nuevo != "admin":
        perms[nuevo] = {"1": False, "2": False, "3": False, "4": False, "5": False}
        save_permissions(perms)
        
    return redirect(url_for("permisos_page", rol=nuevo))

@app.route("/permisos/actualizar", methods=["POST"])
def permisos_actualizar():
    if session.get("rol") != "admin":
        return jsonify({"success": False, "message": "No autorizado."}), 403
        
    from core.permissions import load_permissions, save_permissions
    perms = load_permissions()
    datos = request.json or {}
    rol_edit = datos.get("rol")
    
    if not rol_edit or rol_edit not in perms:
        return jsonify({"success": False, "message": "Rol inválido."}), 400
    
    for perm_id, estado in datos.get("permisos", {}).items():
        perms[rol_edit][str(perm_id)] = bool(estado)
        
    save_permissions(perms)
    return jsonify({"success": True, "message": f"Permisos actualizados para '{rol_edit}'."})

@app.route("/admin/cleanup-uploads", methods=["POST"])
def admin_cleanup_uploads():
    if session.get("rol") != "admin":
        return jsonify({"success": False, "message": "No autorizado."}), 403
        
    import time
    days = request.json.get("days", 7) if request.json else 7
    cutoff = time.time() - (int(days) * 86400)
    deleted = 0
    
    for file_path in UPLOAD_DIR.rglob("*"):
        if file_path.is_file() and file_path.stat().st_mtime < cutoff:
            try:
                file_path.unlink()
                deleted += 1
            except Exception:
                pass
                
    return jsonify({"success": True, "message": f"Limpieza completada: se eliminaron {deleted} archivos (más antiguos a {days} días)."})

# ── Planilla de alta de aulas ────────────────────────────────────────────────

@app.route("/planilla")
def planilla_page():
    from automations.planilla.courses import _get_unidades_academicas, _get_aulas_modelo
    from datetime import date
    aulas = _get_aulas_modelo()
    default_sn   = aulas[0]["shortname"] if aulas else ""
    default_path = aulas[0]["path"]      if aulas else ""
    return render_template(
        "planilla.html",
        unidades_academicas=_get_unidades_academicas(),
        aulas_modelo=aulas,
        default_template_sn=default_sn,
        default_template_path=default_path,
        current_year=str(date.today().year),
    )


@app.route("/planilla/generate", methods=["POST"])
def planilla_generate():
    import json
    import tempfile
    from automations.planilla.courses import build_excel, _get_unidades_academicas, _get_aulas_modelo
    from datetime import date

    uas   = _get_unidades_academicas()
    aulas = _get_aulas_modelo()
    default_ua   = uas[0]              if uas   else ""
    default_sn   = aulas[0]["shortname"] if aulas else ""
    default_path = aulas[0]["path"]      if aulas else ""

    form = request.form
    ua = form.get("ua", default_ua).strip()
    metadata = {
        "formacion":    form.get("formacion",    "").strip(),
        "ua":           ua,
        "departamento": form.get("departamento", "").strip(),
        "cohorte":      form.get("cohorte",      str(date.today().year)).strip(),
    }
    template = {
        "shortname": form.get("template_shortname", default_sn).strip(),
        "path":      form.get("template_path",      default_path).strip(),
        "fullname":  form.get("template_fullname",  "").strip(),
    }

    courses_json = form.get("courses_json", "[]")
    try:
        course_rows = json.loads(courses_json)
    except Exception:
        return jsonify({"error": "JSON de cursos inválido"}), 400

    if not course_rows:
        return jsonify({"error": "Agregá al menos un curso antes de generar."}), 400

    ua_tag = ua.split("-")[0].strip().replace(" ", "_")[:20]
    filename = f"planilla_{ua_tag}_{metadata['cohorte']}.xlsx"
    output_path = UPLOAD_DIR / filename

    try:
        build_excel(metadata, template, course_rows, str(output_path))
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    return send_file(
        str(output_path),
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/matricular")
def matricular_page():
    from automations.enrollments.bulk_enroll import ROLES_MATRICULACION
    return render_template("matricular.html", roles=ROLES_MATRICULACION)


@app.route("/matricular/execute", methods=["POST"])
def matricular_execute():
    import json
    import csv as csv_module
    import re as _re

    users_json    = request.form.get("users_json", "[]")
    global_course = request.form.get("course_shortname", "").strip()
    role          = request.form.get("role", "").strip()
    dry_run       = request.form.get("mode") == "dry-run"

    try:
        users = json.loads(users_json)
    except Exception:
        return jsonify({"error": "JSON inválido"}), 400

    if not users:
        return jsonify({"error": "La lista está vacía"}), 400

    # Agrupar usuarios por aula efectiva (por fila o fallback global)
    groups: dict[str, list] = {}
    for u in users:
        course = (u.get("course") or "").strip() or global_course
        if not course:
            return jsonify({"error": "Hay usuarios sin aula asignada y no hay aula global de fallback."}), 400
        groups.setdefault(course, []).append(u)

    def _resolve_course_arg(ref: str) -> list:
        m = _re.search(r"[?&]id=(\d+)", ref)
        if m:
            return ["--course-id", m.group(1)]
        return ["--course-id", ref] if ref.isdigit() else ["--course", ref]

    commands = []
    for course_ref, course_users in groups.items():
        filename = f"enroll_{str(uuid.uuid4())[:8]}.csv"
        csv_path = UPLOAD_DIR / filename
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv_module.DictWriter(f, fieldnames=["mail", "username"])
            writer.writeheader()
            for u in course_users:
                writer.writerow({"mail": u.get("mail", ""), "username": u.get("username", "")})

        cmd = [sys.executable, str(BASE_DIR / "run.py"),
               "enrollments", "--csv", str(csv_path)] + _resolve_course_arg(course_ref)
        if role:
            cmd += ["--role", role]
        if dry_run:
            cmd.append("--dry-run")
        commands.append(cmd)

    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = queue.Queue()
    threading.Thread(target=_run_jobs_seq, args=(job_id, commands), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/duplicar-masivo")
def duplicar_masivo_page():
    from datetime import date
    return render_template("duplicar_masivo.html", current_year=str(date.today().year))


@app.route("/duplicar-masivo/execute", methods=["POST"])
def duplicar_masivo_execute():
    import json as _json

    rows_json = request.form.get("rows_json", "[]")
    try:
        rows = _json.loads(rows_json)
    except Exception:
        return jsonify({"error": "JSON inválido"}), 400

    if not rows:
        return jsonify({"error": "La lista está vacía"}), 400

    # Parámetros opcionales para generar shortname cuando la fila no lo trae
    sede    = request.form.get("sede", "").strip()
    dpto    = request.form.get("dpto", "").strip()
    carrera = request.form.get("carrera", "").strip()
    cohorte = request.form.get("cohorte", "").strip()

    if any([sede, dpto, carrera, cohorte]):
        from automations.courses.shortname import generate_shortname_from_fields
        for row in rows:
            if not row.get("shortname"):
                fn = row.get("fullname", "").strip()
                if fn:
                    row["shortname"] = generate_shortname_from_fields(
                        fullname=fn,
                        cohorte=cohorte,
                        sede=sede,
                        dpto=dpto,
                        carrera=carrera,
                    )

    filename = f"batch_{str(uuid.uuid4())[:8]}.json"
    json_path = UPLOAD_DIR / filename
    with open(json_path, "w", encoding="utf-8") as f:
        _json.dump(rows, f, ensure_ascii=False)

    dry_run = request.form.get("mode") == "dry-run"
    cmd = [sys.executable, str(BASE_DIR / "run.py"),
           "courses", "duplicate-batch", "--json", str(json_path)]
    if dry_run:
        cmd.append("--dry-run")

    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = queue.Queue()
    threading.Thread(target=_run_job, args=(job_id, cmd), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/categorias")
def categorias_page():
    return render_template("categorias.html")


@app.route("/categorias/execute", methods=["POST"])
def categorias_execute():
    import tempfile

    paths_text = request.form.get("paths_text", "").strip()
    if not paths_text:
        return jsonify({"error": "No se recibieron rutas."}), 400

    valid_paths = [
        l.strip() for l in paths_text.splitlines()
        if l.strip() and not l.strip().startswith("#")
    ]
    if not valid_paths:
        return jsonify({"error": "No hay rutas válidas (las líneas con # son comentarios)."}), 400

    filename = f"categorias_{str(uuid.uuid4())[:8]}.txt"
    txt_path = UPLOAD_DIR / filename
    txt_path.write_text("\n".join(valid_paths), encoding="utf-8")

    dry_run = request.form.get("mode") == "dry-run"
    cmd = [sys.executable, str(BASE_DIR / "run.py"),
           "categories", "create", "--file", str(txt_path)]
    if dry_run:
        cmd.append("--dry-run")

    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = queue.Queue()
    threading.Thread(target=_run_job, args=(job_id, cmd), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/usuarios")
def usuarios_page():
    return render_template("usuarios.html")


@app.route("/usuarios/execute", methods=["POST"])
def usuarios_execute():
    import json
    import csv as csv_module

    users_json = request.form.get("users_json", "[]")
    try:
        users = json.loads(users_json)
    except Exception:
        return jsonify({"error": "JSON inválido"}), 400

    if not users:
        return jsonify({"error": "La lista está vacía"}), 400

    filename = f"usuarios_{str(uuid.uuid4())[:8]}.csv"
    csv_path = UPLOAD_DIR / filename
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv_module.DictWriter(
            f, fieldnames=["dni", "nombre", "apellido", "mail", "password"]
        )
        writer.writeheader()
        for u in users:
            writer.writerow({
                "dni":      u.get("dni",      ""),
                "nombre":   u.get("nombre",   ""),
                "apellido": u.get("apellido", ""),
                "mail":     u.get("mail",     ""),
                "password": u.get("password", ""),
            })

    dry_run = request.form.get("mode") == "dry-run"
    cmd = [sys.executable, str(BASE_DIR / "run.py"), "users", "--csv", str(csv_path)]
    if dry_run:
        cmd.append("--dry-run")

    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = queue.Queue()
    threading.Thread(target=_run_job, args=(job_id, cmd), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/verificar-matricula")
def verificar_matricula_page():
    return render_template("verificar_matricula.html")


@app.route("/verificar-matricula/execute", methods=["POST"])
def verificar_matricula_execute():
    import json as _json
    import csv as csv_module

    courses_json = request.form.get("courses_json", "").strip()
    rows_json    = request.form.get("rows_json", "")
    course       = request.form.get("course", "").strip()
    identifier   = request.form.get("identifier", "").strip()

    # ── Modo multi-aula (batch) ───────────────────────────────────────────────
    if courses_json:
        try:
            courses  = _json.loads(courses_json)
            students = _json.loads(rows_json) if rows_json else []
        except Exception:
            return jsonify({"error": "JSON inválido"}), 400
        if not courses:
            return jsonify({"error": "Agregá al menos un aula."}), 400
        if not students:
            return jsonify({"error": "La lista de alumnos está vacía."}), 400

        uid = str(uuid.uuid4())[:8]
        batch_path   = UPLOAD_DIR / f"verify_batch_{uid}.json"
        results_path = UPLOAD_DIR / f"verify_results_{uid}.json"

        with open(batch_path, "w", encoding="utf-8") as f:
            _json.dump({"courses": courses, "students": students}, f, ensure_ascii=False)

        job_id = uid
        _verify_results[job_id] = str(results_path)
        cmd = [sys.executable, str(BASE_DIR / "run.py"),
               "verify-enrollments-multi",
               "--json", str(batch_path),
               "--results", str(results_path)]
        _jobs[job_id] = queue.Queue()
        threading.Thread(target=_run_job, args=(job_id, cmd), daemon=True).start()
        return jsonify({"job_id": job_id})

    # ── Modo individual / un aula ─────────────────────────────────────────────
    if not course:
        return jsonify({"error": "El aula es obligatoria."}), 400

    cmd = [sys.executable, str(BASE_DIR / "run.py"),
           "verify-enrollments", "--course", course]

    if identifier:
        cmd += ["--identifier", identifier]
    elif rows_json:
        try:
            rows = _json.loads(rows_json)
        except Exception:
            return jsonify({"error": "JSON inválido"}), 400
        if not rows:
            return jsonify({"error": "La lista está vacía."}), 400
        filename = f"verify_{str(uuid.uuid4())[:8]}.csv"
        csv_path = UPLOAD_DIR / filename
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv_module.DictWriter(f, fieldnames=["mail", "username"])
            writer.writeheader()
            for r in rows:
                writer.writerow({"mail": r.get("mail", ""), "username": r.get("username", "")})
        cmd += ["--csv", str(csv_path)]
    else:
        return jsonify({"error": "Completá el identificador o pegá una lista de alumnos."}), 400

    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = queue.Queue()
    threading.Thread(target=_run_job, args=(job_id, cmd), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/verificar-matricula/check-users", methods=["POST"])
def verificar_check_users():
    """Verifica si los usuarios de la lista existen en Moodle."""
    import json as _json

    rows_json = request.form.get("rows_json", "")
    try:
        students = _json.loads(rows_json) if rows_json else []
    except Exception:
        return jsonify({"error": "JSON inválido"}), 400
    if not students:
        return jsonify({"error": "La lista de alumnos está vacía."}), 400

    uid        = str(uuid.uuid4())[:8]
    batch_path = UPLOAD_DIR / f"check_users_{uid}.json"
    with open(batch_path, "w", encoding="utf-8") as f:
        _json.dump(students, f, ensure_ascii=False)

    cmd = [sys.executable, str(BASE_DIR / "run.py"),
           "check-users", "--json", str(batch_path)]

    job_id = uid
    _jobs[job_id] = queue.Queue()
    threading.Thread(target=_run_job, args=(job_id, cmd), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/verificar-matricula/export/<job_id>")
def verificar_matricula_export(job_id):
    """Genera y devuelve el Excel de resultados de verificación multi-aula."""
    import json as _json
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment
    from openpyxl.utils import get_column_letter

    results_path = _verify_results.get(job_id)
    if not results_path or not Path(results_path).exists():
        return jsonify({"error": "Resultados no encontrados. Volvé a ejecutar la verificación."}), 404

    with open(results_path, encoding="utf-8") as f:
        results = _json.load(f)

    courses  = results.get("courses", [])
    students = results.get("students", [])
    extras   = results.get("extras", [])

    wb = Workbook()
    ws = wb.active
    ws.title = "Verificación"

    fill_ok  = PatternFill("solid", fgColor="C6EFCE")
    fill_bad = PatternFill("solid", fgColor="FFC7CE")
    fill_hdr = PatternFill("solid", fgColor="2F5496")
    font_hdr = Font(bold=True, color="FFFFFF")
    align_c  = Alignment(horizontal="center", vertical="center")
    align_l  = Alignment(horizontal="left",   vertical="center")

    headers = ["Mail", "DNI / Username", "Apellido", "Nombre"] + courses
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill = fill_hdr
        cell.font = font_hdr
        cell.alignment = align_c

    for row_i, s in enumerate(students, 2):
        ws.cell(row=row_i, column=1, value=s.get("mail",     "")).alignment = align_l
        ws.cell(row=row_i, column=2, value=s.get("username", "")).alignment = align_l
        ws.cell(row=row_i, column=3, value=s.get("apellido", "")).alignment = align_l
        ws.cell(row=row_i, column=4, value=s.get("nombre",   "")).alignment = align_l
        for col_i, course in enumerate(courses, 5):
            status = s.get(course)
            cell = ws.cell(row=row_i, column=col_i)
            if status == "matriculado":
                cell.value = "Matriculado"
                cell.fill  = fill_ok
            elif status == "faltante":
                cell.value = "Faltante"
                cell.fill  = fill_bad
            else:
                cell.value = "—"
            cell.alignment = align_c

    col_widths = [32, 18, 20, 20] + [max(len(c) + 4, 16) for c in courses]
    for col_i, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(col_i)].width = w
    ws.freeze_panes = "A2"

    if extras:
        ws2 = wb.create_sheet("Extras en aulas")
        ws2.cell(row=1, column=1, value="Aula").font        = Font(bold=True)
        ws2.cell(row=1, column=2, value="Identificador").font = Font(bold=True)
        for i, ex in enumerate(extras, 2):
            ws2.cell(row=i, column=1, value=ex.get("course",      ""))
            ws2.cell(row=i, column=2, value=ex.get("identifier",  ""))
        ws2.column_dimensions["A"].width = 30
        ws2.column_dimensions["B"].width = 36

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"verificacion_{job_id}.xlsx",
    )


@app.route("/verificar-matricula/user-courses", methods=["POST"])
def verificar_user_courses():
    """Busca las aulas 2026 de cada alumno en Moodle (búsqueda inversa)."""
    import json as _json

    rows_json   = request.form.get("rows_json", "")
    year_filter = request.form.get("year_filter", "2026").strip() or "2026"

    try:
        students = _json.loads(rows_json) if rows_json else []
    except Exception:
        return jsonify({"error": "JSON inválido"}), 400
    if not students:
        return jsonify({"error": "La lista de alumnos está vacía."}), 400

    uid          = str(uuid.uuid4())[:8]
    batch_path   = UPLOAD_DIR / f"ucourses_batch_{uid}.json"
    results_path = UPLOAD_DIR / f"ucourses_results_{uid}.json"

    with open(batch_path, "w", encoding="utf-8") as f:
        _json.dump(students, f, ensure_ascii=False)

    _ucourses_results[uid] = str(results_path)
    cmd = [sys.executable, str(BASE_DIR / "run.py"),
           "user-courses",
           "--json",    str(batch_path),
           "--results", str(results_path),
           "--year",    year_filter]

    job_id = uid
    _jobs[job_id] = queue.Queue()
    threading.Thread(target=_run_job, args=(job_id, cmd), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/verificar-matricula/user-courses/export/<job_id>")
def verificar_user_courses_export(job_id):
    """Genera y devuelve el Excel de aulas por alumno."""
    import json as _json
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment
    from openpyxl.utils import get_column_letter

    results_path = _ucourses_results.get(job_id)
    if not results_path or not Path(results_path).exists():
        return jsonify({"error": "Resultados no encontrados. Volvé a ejecutar la búsqueda."}), 404

    with open(results_path, encoding="utf-8") as f:
        data = _json.load(f)

    year_filter = data.get("year_filter", "2026")
    students    = data.get("students", [])

    wb = Workbook()
    ws = wb.active
    ws.title = f"Aulas {year_filter}"

    fill_hdr = PatternFill("solid", fgColor="2F5496")
    fill_ok  = PatternFill("solid", fgColor="C6EFCE")
    fill_bad = PatternFill("solid", fgColor="FFC7CE")
    font_hdr = Font(bold=True, color="FFFFFF")
    align_c  = Alignment(horizontal="center", vertical="top")
    align_l  = Alignment(horizontal="left",   vertical="top", wrap_text=True)

    headers = ["Mail", "DNI / Username", "Apellido", "Nombre",
               "Encontrado", f"Aulas {year_filter} (cant.)", f"Aulas {year_filter} (detalle)"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill = fill_hdr
        cell.font = font_hdr
        cell.alignment = align_c

    for row_i, s in enumerate(students, 2):
        courses  = s.get("courses", [])
        found    = s.get("found", False)
        detalle  = "\n".join(f"{c['id']}: {c['name']}" for c in courses) if courses else ""

        ws.cell(row=row_i, column=1, value=s.get("mail",     "")).alignment = align_l
        ws.cell(row=row_i, column=2, value=s.get("username", "")).alignment = align_l
        ws.cell(row=row_i, column=3, value=s.get("apellido", "")).alignment = align_l
        ws.cell(row=row_i, column=4, value=s.get("nombre",   "")).alignment = align_l

        cell_found = ws.cell(row=row_i, column=5, value="Sí" if found else "No")
        cell_found.fill = fill_ok if found else fill_bad
        cell_found.alignment = align_c

        ws.cell(row=row_i, column=6, value=len(courses)).alignment = align_c
        ws.cell(row=row_i, column=7, value=detalle).alignment = align_l

    widths = [32, 18, 20, 20, 12, 18, 60]
    for col_i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(col_i)].width = w
    ws.freeze_panes = "A2"

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"aulas_alumno_{year_filter}_{job_id}.xlsx",
    )


# ── Planilla de alta de participantes ────────────────────────────────────────

@app.route("/planilla-participantes")
def planilla_participantes_page():
    return render_template("planilla_participantes.html")


@app.route("/planilla-participantes/generate", methods=["POST"])
def planilla_participantes_generate():
    import json as _json
    from automations.planilla.participants import build_excel_participantes
    from datetime import date

    form = request.form
    config = {
        "nombre_archivo": form.get("nombre_archivo", "Planilla_Participantes").strip() or "Planilla_Participantes",
        "funcion_rol":    form.get("funcion_rol", "Estudiante").strip(),
        "ruta_categoria": form.get("ruta_categoria", "").strip(),
    }

    try:
        courses      = _json.loads(form.get("courses_json", "[]"))
        participants = _json.loads(form.get("participants_json", "[]"))
    except Exception:
        return jsonify({"error": "JSON inválido"}), 400

    if not courses:
        return jsonify({"error": "Agregá al menos un curso."}), 400
    if not participants:
        return jsonify({"error": "Agregá al menos un participante."}), 400

    filename = secure_filename(f"{config['nombre_archivo']}_{date.today().strftime('%Y%m%d')}.xlsx")
    output_path = UPLOAD_DIR / filename

    try:
        build_excel_participantes(config, courses, participants, str(output_path))
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    return send_file(
        str(output_path),
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ── Configuración de la aplicación ──────────────────────────────────────────

@app.route("/configuracion", methods=["GET", "POST"])
def configuracion_page():
    if session.get("rol") != "admin":
        return redirect(url_for("login"))

    from core.config_store import load as cfg_load, save as cfg_save
    from automations.planilla.courses import _get_unidades_academicas, _get_aulas_modelo
    import json as _json

    success = None
    error = None

    if request.method == "POST":
        data: dict = {}

        for field in ("MOODLE_URL", "MOODLE_USER", "MOODLE_PASSWORD", "ADMIN_PASSWORD", "INSTITUTION_NAME"):
            val = request.form.get(field, "").strip()
            if val:
                data[field] = val

        data["HEADLESS"]            = request.form.get("HEADLESS") == "1"
        data["CHROMIUM_NO_SANDBOX"] = request.form.get("CHROMIUM_NO_SANDBOX") == "1"
        slow_mo = request.form.get("SLOW_MO", "300").strip()
        data["SLOW_MO"] = int(slow_mo) if slow_mo.isdigit() else 300

        uas_raw = request.form.get("UNIDADES_ACADEMICAS", "").strip()
        data["UNIDADES_ACADEMICAS"] = [
            l.strip() for l in uas_raw.splitlines() if l.strip()
        ]

        aulas_raw = request.form.get("AULAS_MODELO_JSON", "[]").strip()
        try:
            data["AULAS_MODELO"] = _json.loads(aulas_raw)
        except _json.JSONDecodeError:
            error = "El JSON de Aulas Modelo no es válido."
            data.pop("AULAS_MODELO", None)

        if not error:
            cfg_save(data)
            success = "Configuración guardada correctamente."

    cfg = cfg_load()
    return render_template(
        "configuracion.html",
        cfg=cfg,
        unidades_academicas=_get_unidades_academicas(),
        aulas_modelo=_get_aulas_modelo(),
        success=success,
        error=error,
    )


@app.route("/configuracion/test", methods=["POST"])
def configuracion_test():
    """Prueba la conexión a Moodle con las credenciales del formulario."""
    if session.get("rol") != "admin":
        return jsonify({"ok": False, "message": "No autorizado."}), 403

    url      = request.json.get("MOODLE_URL", "").strip().rstrip("/")
    user     = request.json.get("MOODLE_USER", "").strip()
    password = request.json.get("MOODLE_PASSWORD", "").strip()

    if not url or not user or not password:
        return jsonify({"ok": False, "message": "Completá URL, usuario y contraseña antes de probar."})

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            page = browser.new_page()
            page.goto(f"{url}/login/index.php", timeout=15000)
            page.fill("#username", user)
            page.fill("#password", password)
            page.click("#loginbtn")
            page.wait_for_load_state("networkidle", timeout=15000)
            ok = "login" not in page.url
            browser.close()
        if ok:
            return jsonify({"ok": True, "message": "Conexión exitosa. Login correcto."})
        return jsonify({"ok": False, "message": "Login fallido. Verificá usuario y contraseña."})
    except Exception as exc:
        return jsonify({"ok": False, "message": f"Error al conectar: {exc}"})


def run_server(host="127.0.0.1", port=5000, debug=False):
    app.run(host=host, port=port, debug=debug, threaded=True)
