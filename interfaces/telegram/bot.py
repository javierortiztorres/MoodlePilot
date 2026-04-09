# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bot de Telegram para MoodlePilot"""
import asyncio
import subprocess
import sys
import warnings
from pathlib import Path
import os
import json

# Silencia el warning informativo de PTB sobre per_message en ConversationHandler
warnings.filterwarnings("ignore", message=".*per_message.*")

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
UPLOAD_DIR = BASE_DIR / "uploads" / "telegram"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ADMINS_FILE = BASE_DIR / "telegram_admins.json"

def load_admins() -> set:
    if ADMINS_FILE.exists():
        with open(ADMINS_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()

def save_admins(admins: set):
    with open(ADMINS_FILE, "w", encoding="utf-8") as f:
        json.dump(list(admins), f)

ADMIN_CHATS = load_admins()

ROLES_FILE = BASE_DIR / "telegram_roles.json"
def load_user_roles() -> dict:
    if ROLES_FILE.exists():
        with open(ROLES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_user_roles(roles: dict):
    with open(ROLES_FILE, "w", encoding="utf-8") as f:
        json.dump(roles, f)

USER_ROLES = load_user_roles()

# ── Estados de la conversación ────────────────────────────────────────────────
(
    MAIN_MENU,
    USERS_CSV, USERS_MODE,
    CATS_INPUT, CATS_MODE,
    COURSES_BASE, COURSES_FULLNAME, COURSES_CATEGORY,
    COURSES_SN_METHOD, COURSES_SN_EXPLICIT,
    COURSES_SEDE, COURSES_CARRERA, COURSES_COHORTE, COURSES_MATERIA,
    COURSES_DPTO, COURSES_MODE,
    ENROLL_CSV, ENROLL_COURSE, ENROLL_MODE,
    NORM_FILE,
    # Planilla de alta de aulas
    PL_UA, PL_COHORTE, PL_DEPTO,
    PL_COURSE_FN, PL_COURSE_SN, PL_COURSE_CAT,
    PL_MORE,
) = range(27)


# ── Teclados ──────────────────────────────────────────────────────────────────

def main_keyboard(chat_id: int):
    from core.permissions import load_permissions
    perms = load_permissions()
    is_admin = chat_id in ADMIN_CHATS
    rol_usuario = USER_ROLES.get(str(chat_id), "estandar")
    mis_permisos = perms.get(rol_usuario, {})
    
    botones = []
    if is_admin or mis_permisos.get("1", False):
        botones.append([InlineKeyboardButton("👤  Alta masiva de usuarios",    callback_data="start_users")])
    if is_admin or mis_permisos.get("2", False):
        botones.append([InlineKeyboardButton("📁  Crear categorías",           callback_data="start_cats")])
    if is_admin or mis_permisos.get("3", False):
        botones.append([InlineKeyboardButton("📋  Duplicar aula",             callback_data="start_courses")])
    if is_admin or mis_permisos.get("4", False):
        botones.append([InlineKeyboardButton("📝  Matricular usuarios",        callback_data="start_enroll")])
    if is_admin or mis_permisos.get("5", False):
        botones.append([InlineKeyboardButton("✅  Normalizar planilla Excel",  callback_data="start_norm")])
        botones.append([InlineKeyboardButton("📄  Crear planilla de aulas",   callback_data="start_planilla")])
        
    return InlineKeyboardMarkup(botones)


def mode_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️  Normal — ejecutar todo",           callback_data="mode_normal")],
        [InlineKeyboardButton("👁  Dry-run — sin submit, screenshot", callback_data="mode_dry")],
        [InlineKeyboardButton("🏠  Menú principal",                   callback_data="menu")],
    ])


def sn_method_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️  Ingresar shortname directamente", callback_data="sn_explicit")],
        [InlineKeyboardButton("⚙️  Generarlo automáticamente",       callback_data="sn_auto")],
    ])


MENU_MSG = "✈️ *MoodlePilot — Panel de control*\n\nSeleccioná la automatización que querés ejecutar:"


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    chat_id = update.effective_chat.id
    if update.message:
        await update.message.reply_text(MENU_MSG, reply_markup=main_keyboard(chat_id), parse_mode="Markdown")
    else:
        await update.callback_query.edit_message_text(
            MENU_MSG, reply_markup=main_keyboard(chat_id), parse_mode="Markdown"
        )
    return MAIN_MENU


async def _download_file(update: Update, context: ContextTypes.DEFAULT_TYPE, ext: str) -> str | None:
    doc = update.message.document
    if not doc:
        return None
    tg_file = await context.bot.get_file(doc.file_id)
    name = doc.file_name or f"upload{ext}"
    dest = UPLOAD_DIR / name
    await tg_file.download_to_drive(str(dest))
    return str(dest)


async def _run_and_reply(context: ContextTypes.DEFAULT_TYPE, chat_id: int,
                         cmd: list[str], output_file: str | None = None):
    """Ejecuta el comando en un executor, envía la salida y (si aplica) el archivo resultado."""
    wait_msg = await context.bot.send_message(
        chat_id, "⏳ Ejecutando... esto puede tardar varios minutos."
    )

    loop = asyncio.get_event_loop()

    def _run_sync():
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(BASE_DIR),
        )
        lines = [line.rstrip() for line in proc.stdout]
        proc.wait()
        return lines, proc.returncode

    lines, code = await loop.run_in_executor(None, _run_sync)

    await context.bot.delete_message(chat_id=chat_id, message_id=wait_msg.message_id)

    status_icon = "✅" if code == 0 else "❌"
    status_text = "Completado" if code == 0 else f"Error (código {code})"

    output = "\n".join(lines) if lines else "(sin salida)"

    # Enviar salida en chunks de 3800 chars (margen para Markdown)
    header = f"{status_icon} *{status_text}*\n```\n"
    footer = "\n```"
    max_chunk = 3800 - len(header) - len(footer)

    chunks = [output[i:i + max_chunk] for i in range(0, len(output), max_chunk)] or ["(sin salida)"]

    for i, chunk in enumerate(chunks):
        prefix = header if i == 0 else "```\n"
        suffix = footer
        try:
            await context.bot.send_message(
                chat_id, prefix + chunk + suffix, parse_mode="Markdown"
            )
        except Exception:
            # Si falla el Markdown (por chars raros), enviar sin formato
            await context.bot.send_message(chat_id, chunk)

    # Enviar el archivo de salida si existe (normalize)
    if output_file:
        p = Path(output_file)
        if p.exists():
            with open(str(p), "rb") as f:
                await context.bot.send_document(
                    chat_id=chat_id,
                    document=f,
                    filename=p.name,
                    caption="📎 Planilla normalizada",
                )

    await context.bot.send_message(chat_id, "¿Qué más querés hacer?", reply_markup=main_keyboard(chat_id))


# ── Handlers de navegación ────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _show_menu(update, context)


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return MAIN_MENU
        
    partes = update.message.text.split()
    if len(partes) < 2:
        await update.message.reply_text("⚠️ Uso: `/admin <contraseña>`", parse_mode="Markdown")
        return MAIN_MENU
        
    password = partes[1]
    admin_pass = os.environ.get("ADMIN_PASSWORD", "admin123")
    
    if password == admin_pass:
        ADMIN_CHATS.add(update.message.chat_id)
        save_admins(ADMIN_CHATS)
        try:
            await update.message.delete()
        except Exception:
            pass
        await update.message.reply_text("✅ *Acceso de Administrador concedido.*\nAhora tienes acceso a todas las automatizaciones.", parse_mode="Markdown")
    else:
        await update.message.reply_text("❌ Contraseña incorrecta.")
        
    return await _show_menu(update, context)

async def cmd_rol(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return MAIN_MENU
        
    from core.permissions import load_permissions
    perms = load_permissions()
    roles_disp = list(perms.keys())
    partes = update.message.text.split()
    
    if len(partes) < 2:
        await update.message.reply_text(f"💡 Uso: `/rol <nombre_rol>`\nRoles disponibles: {', '.join(roles_disp)}", parse_mode="Markdown")
        return MAIN_MENU
        
    nuevo = partes[1].lower()
    if nuevo in perms:
        USER_ROLES[str(update.message.chat_id)] = nuevo
        save_user_roles(USER_ROLES)
        await update.message.reply_text(f"✅ Tu rol se ha cambiado a: *{nuevo.title()}*", parse_mode="Markdown")
    else:
        await update.message.reply_text("❌ Ese rol no existe.")
        
    return await _show_menu(update, context)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _show_menu(update, context)


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()

    routes = {
        "start_users":    (users_start,    None),
        "start_cats":     (cats_start,     None),
        "start_courses":  (courses_start,  None),
        "start_enroll":   (enroll_start,   None),
        "start_norm":     (norm_start,     None),
        "start_planilla": (planilla_start, None),
        "menu":           (None,           None),
    }

    # Validar permisos en base al botón pulsado
    req_perms = {
        "start_users": "1", "start_cats": "2", 
        "start_courses": "3", "start_enroll": "4",
        "start_norm": "5", "start_planilla": "5",
    }
    
    if q.data in req_perms:
        from core.permissions import load_permissions
        is_admin = update.effective_chat.id in ADMIN_CHATS
        perms = load_permissions()
        rol_usuario = USER_ROLES.get(str(update.effective_chat.id), "estandar")
        if not is_admin and not perms.get(rol_usuario, {}).get(req_perms[q.data], False):
            await q.edit_message_text("⛔ No tenés permisos para ejecutar esta acción.")
            return MAIN_MENU

    if q.data == "menu":
        return await _show_menu(update, context)

    handler, _ = routes.get(q.data, (None, None))
    if handler:
        return await handler(update, context)

    return MAIN_MENU


# ── Flujo: Usuarios ───────────────────────────────────────────────────────────

async def users_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "👤 *Alta masiva de usuarios*\n\nEnviame el archivo CSV de usuarios.\n\n"
        "_Columnas requeridas: DNI, Nombre, Apellido, Mail_",
        parse_mode="Markdown",
    )
    return USERS_CSV


async def users_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    path = await _download_file(update, context, ".csv")
    if not path:
        await update.message.reply_text("Por favor enviame el archivo CSV.")
        return USERS_CSV
    context.user_data["users_csv"] = path
    await update.message.reply_text("Archivo recibido ✓\n\n¿Qué modo de ejecución querés?",
                                    reply_markup=mode_keyboard())
    return USERS_MODE


async def users_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.data == "menu":
        return await _show_menu(update, context)
    dry_run = q.data == "mode_dry"
    cmd = [sys.executable, str(BASE_DIR / "run.py"), "users",
           "--csv", context.user_data["users_csv"]]
    if dry_run:
        cmd.append("--dry-run")
    label = "👁 Dry-run" if dry_run else "▶️ Normal"
    await q.edit_message_text(f"{label} — iniciando automatización...")
    await _run_and_reply(context, q.message.chat_id, cmd)
    return MAIN_MENU


# ── Flujo: Categorías ─────────────────────────────────────────────────────────

async def cats_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "📁 *Crear categorías*\n\n"
        "Escribí la ruta de la categoría:\n"
        "`Facultad / Año 2024 / Primer Cuatrimestre`\n\n"
        "O enviame un archivo `.txt` con múltiples rutas, una por línea.",
        parse_mode="Markdown",
    )
    return CATS_INPUT


async def cats_input_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["cat_path"] = update.message.text.strip()
    await update.message.reply_text("Ruta recibida ✓\n\n¿Qué modo?", reply_markup=mode_keyboard())
    return CATS_MODE


async def cats_input_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    path = await _download_file(update, context, ".txt")
    if not path:
        await update.message.reply_text("Por favor enviame un archivo .txt.")
        return CATS_INPUT
    context.user_data["cat_file"] = path
    await update.message.reply_text("Archivo recibido ✓\n\n¿Qué modo?", reply_markup=mode_keyboard())
    return CATS_MODE


async def cats_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.data == "menu":
        return await _show_menu(update, context)
    dry_run = q.data == "mode_dry"
    cmd = [sys.executable, str(BASE_DIR / "run.py"), "categories", "create"]
    if "cat_path" in context.user_data:
        cmd += ["--path", context.user_data["cat_path"]]
    else:
        cmd += ["--file", context.user_data["cat_file"]]
    if dry_run:
        cmd.append("--dry-run")
    label = "👁 Dry-run" if dry_run else "▶️ Normal"
    await q.edit_message_text(f"{label} — iniciando automatización...")
    await _run_and_reply(context, q.message.chat_id, cmd)
    return MAIN_MENU


# ── Flujo: Duplicar aula ──────────────────────────────────────────────────────

async def courses_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "📋 *Duplicar aula*\n\nEnviame el shortname del *aula modelo* a duplicar:\n"
        "_Ej: Modelo\\_AulaMixtaSAP_",
        parse_mode="Markdown",
    )
    return COURSES_BASE


async def courses_base(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["course_base"] = update.message.text.strip()
    await update.message.reply_text("Nombre *completo* del nuevo aula:", parse_mode="Markdown")
    return COURSES_FULLNAME


async def courses_fullname(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["course_fullname"] = update.message.text.strip()
    await update.message.reply_text(
        "Ruta de la *categoría destino*:\n_Ej: SAP / Año 2026 / Primer Cuatrimestre_",
        parse_mode="Markdown",
    )
    return COURSES_CATEGORY


async def courses_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["course_category"] = update.message.text.strip()
    await update.message.reply_text(
        "¿Cómo definimos el shortname del nuevo aula?",
        reply_markup=sn_method_keyboard(),
    )
    return COURSES_SN_METHOD


async def courses_sn_method(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.data == "sn_explicit":
        await q.edit_message_text("Ingresá el shortname:")
        return COURSES_SN_EXPLICIT
    else:
        await q.edit_message_text("Sede (ej: SAP, FES, FAD):")
        return COURSES_SEDE


async def courses_sn_explicit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["course_sn"] = update.message.text.strip()
    await update.message.reply_text("¿Qué modo?", reply_markup=mode_keyboard())
    return COURSES_MODE


async def courses_sede(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["course_sede"] = update.message.text.strip()
    await update.message.reply_text("Carrera (nombre completo):")
    return COURSES_CARRERA


async def courses_carrera(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["course_carrera"] = update.message.text.strip()
    await update.message.reply_text("Cohorte (ej: 2026):")
    return COURSES_COHORTE


async def courses_cohorte(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["course_cohorte"] = update.message.text.strip()
    await update.message.reply_text("Materia (nombre):")
    return COURSES_MATERIA


async def courses_materia(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["course_materia"] = update.message.text.strip()
    await update.message.reply_text(
        "Departamento y comisión (opcional).\n"
        "Escribí en formato: `DPTO / Comision`\n"
        "O escribí `-` para omitir.",
        parse_mode="Markdown",
    )
    return COURSES_DPTO


async def courses_dpto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if text != "-":
        parts = [p.strip() for p in text.split("/")]
        context.user_data["course_dpto"] = parts[0] if parts else ""
        context.user_data["course_comision"] = parts[1] if len(parts) > 1 else ""
    await update.message.reply_text("¿Qué modo?", reply_markup=mode_keyboard())
    return COURSES_MODE


async def courses_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.data == "menu":
        return await _show_menu(update, context)
    dry_run = q.data == "mode_dry"
    ud = context.user_data
    cmd = [
        sys.executable, str(BASE_DIR / "run.py"),
        "courses", "duplicate",
        "--base", ud["course_base"],
        "--fullname", ud["course_fullname"],
        "--category", ud["course_category"],
    ]
    if ud.get("course_base_cat_id"):
        cmd += ["--base-category-id", ud["course_base_cat_id"]]
    if "course_sn" in ud:
        cmd += ["--shortname", ud["course_sn"]]
    else:
        for key, flag in [
            ("course_sede", "sede"), ("course_carrera", "carrera"),
            ("course_cohorte", "cohorte"), ("course_materia", "materia"),
            ("course_dpto", "dpto"), ("course_comision", "comision"),
        ]:
            val = ud.get(key, "").strip()
            if val:
                cmd += [f"--{flag}", val]
    if dry_run:
        cmd.append("--dry-run")
    label = "👁 Dry-run" if dry_run else "▶️ Normal"
    await q.edit_message_text(f"{label} — iniciando automatización...")
    await _run_and_reply(context, q.message.chat_id, cmd)
    return MAIN_MENU


# ── Flujo: Matriculación ──────────────────────────────────────────────────────

async def enroll_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "📝 *Matricular usuarios*\n\nEnviame el archivo CSV de usuarios.",
        parse_mode="Markdown",
    )
    return ENROLL_CSV


async def enroll_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    path = await _download_file(update, context, ".csv")
    if not path:
        await update.message.reply_text("Por favor enviame el archivo CSV.")
        return ENROLL_CSV
    context.user_data["enroll_csv"] = path
    await update.message.reply_text("Archivo recibido ✓\n\nShortname del aula destino:")
    return ENROLL_COURSE


async def enroll_course(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["enroll_course"] = update.message.text.strip()
    await update.message.reply_text("¿Qué modo?", reply_markup=mode_keyboard())
    return ENROLL_MODE


async def enroll_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.data == "menu":
        return await _show_menu(update, context)
    dry_run = q.data == "mode_dry"
    cmd = [
        sys.executable, str(BASE_DIR / "run.py"),
        "enrollments",
        "--csv", context.user_data["enroll_csv"],
        "--course", context.user_data["enroll_course"],
    ]
    if dry_run:
        cmd.append("--dry-run")
    label = "👁 Dry-run" if dry_run else "▶️ Normal"
    await q.edit_message_text(f"{label} — iniciando automatización...")
    await _run_and_reply(context, q.message.chat_id, cmd)
    return MAIN_MENU


# ── Flujo: Normalizar ─────────────────────────────────────────────────────────

async def norm_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "✅ *Normalizar planilla Excel*\n\n"
        "Enviame el archivo Excel (`.xlsx`) a normalizar.\n\n"
        "_Detecta automáticamente si es planilla de usuarios o de aulas._",
        parse_mode="Markdown",
    )
    return NORM_FILE


async def norm_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    path = await _download_file(update, context, ".xlsx")
    if not path:
        await update.message.reply_text("Por favor enviame el archivo Excel (.xlsx).")
        return NORM_FILE

    p = Path(path)
    output_path = str(p.parent / f"{p.stem}_normalizado.xlsx")
    cmd = [sys.executable, str(BASE_DIR / "run.py"), "normalize", "--input", path]

    await update.message.reply_text("Archivo recibido ✓ — normalizando...")
    await _run_and_reply(context, update.message.chat_id, cmd, output_file=output_path)
    return MAIN_MENU


# ── Flujo: Planilla de alta de aulas ─────────────────────────────────────────

def _pl_ua_keyboard():
    from automations.planilla.courses import UNIDADES_ACADEMICAS
    rows = [[InlineKeyboardButton(ua, callback_data=f"pl_ua|{ua}")] for ua in UNIDADES_ACADEMICAS]
    rows.append([InlineKeyboardButton("✏️  Ingresar manualmente", callback_data="pl_ua|__manual__")])
    return InlineKeyboardMarkup(rows)

def _pl_more_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕  Agregar otro curso",  callback_data="pl_more")],
        [InlineKeyboardButton("📥  Generar Excel ahora", callback_data="pl_generate")],
        [InlineKeyboardButton("🏠  Menú principal",      callback_data="menu")],
    ])

async def planilla_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    context.user_data["pl_courses"] = []
    context.user_data["pl_meta"] = {}
    await q.edit_message_text(
        "📄 *Crear planilla de alta de aulas*\n\nSeleccioná la Unidad Académica:",
        reply_markup=_pl_ua_keyboard(),
        parse_mode="Markdown",
    )
    return PL_UA

async def pl_ua_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    _, ua_val = q.data.split("|", 1)
    if ua_val == "__manual__":
        await q.edit_message_text("Ingresá el nombre de la Unidad Académica:")
        return PL_UA
    context.user_data["pl_meta"]["ua"] = ua_val
    await q.edit_message_text(f"UA: *{ua_val}*\n\nCohorte / Edición (ej: 2026):", parse_mode="Markdown")
    return PL_COHORTE

async def pl_ua_manual(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["pl_meta"]["ua"] = update.message.text.strip()
    await update.message.reply_text("Cohorte / Edición (ej: 2026):")
    return PL_COHORTE

async def pl_cohorte(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["pl_meta"]["cohorte"] = update.message.text.strip()
    await update.message.reply_text(
        "Departamento (opcional). Escribí `-` para omitir:",
    )
    return PL_DEPTO

async def pl_depto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    val = update.message.text.strip()
    context.user_data["pl_meta"]["departamento"] = "" if val == "-" else val
    n = len(context.user_data["pl_courses"]) + 1
    await update.message.reply_text(
        f"*Curso {n}* — Nombre completo del aula:",
        parse_mode="Markdown",
    )
    return PL_COURSE_FN

async def pl_course_fn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["_pl_current"] = {"fullname": update.message.text.strip()}
    await update.message.reply_text("Shortname (opcional, escribí `-` para omitir):")
    return PL_COURSE_SN

async def pl_course_sn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    val = update.message.text.strip()
    context.user_data["_pl_current"]["shortname"] = "" if val == "-" else val
    await update.message.reply_text(
        "Ruta de la categoría destino:\n_Ej: SAP - Secretaría Académica y de Posgrado / Año 2026 / Primer Cuatrimestre_",
        parse_mode="Markdown",
    )
    return PL_COURSE_CAT

async def pl_course_cat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["_pl_current"]["category"] = update.message.text.strip()
    context.user_data["pl_courses"].append(context.user_data.pop("_pl_current"))
    total = len(context.user_data["pl_courses"])
    await update.message.reply_text(
        f"✓ Curso agregado ({total} en total).\n\n¿Qué hacemos ahora?",
        reply_markup=_pl_more_keyboard(),
    )
    return PL_MORE

async def pl_more_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()

    if q.data == "menu":
        return await _show_menu(update, context)

    if q.data == "pl_more":
        n = len(context.user_data["pl_courses"]) + 1
        await q.edit_message_text(f"*Curso {n}* — Nombre completo del aula:", parse_mode="Markdown")
        return PL_COURSE_FN

    # pl_generate
    from automations.planilla.courses import (
        build_excel, DEFAULT_UA, DEFAULT_TEMPLATE_SN, DEFAULT_TEMPLATE_PATH
    )
    from datetime import date

    meta = context.user_data.get("pl_meta", {})
    metadata = {
        "formacion":    "",
        "ua":           meta.get("ua",           DEFAULT_UA),
        "departamento": meta.get("departamento", ""),
        "cohorte":      meta.get("cohorte",      str(date.today().year)),
    }
    template = {
        "shortname": DEFAULT_TEMPLATE_SN,
        "path":      DEFAULT_TEMPLATE_PATH,
        "fullname":  "",
    }
    courses = context.user_data.get("pl_courses", [])
    ua_tag  = metadata["ua"].split("-")[0].strip().replace(" ", "_")[:20]
    fname   = f"planilla_{ua_tag}_{metadata['cohorte']}.xlsx"
    out     = str(UPLOAD_DIR / fname)

    await q.edit_message_text("⏳ Generando planilla...")
    try:
        build_excel(metadata, template, courses, out)
    except Exception as e:
        await context.bot.send_message(q.message.chat_id, f"❌ Error: {e}")
        return MAIN_MENU

    with open(out, "rb") as f:
        await context.bot.send_document(
            chat_id=q.message.chat_id,
            document=f,
            filename=fname,
            caption=f"📄 *Planilla generada*\nUA: {metadata['ua']}\nCohorte: {metadata['cohorte']}\nCursos: {len(courses)}",
            parse_mode="Markdown",
        )

    await context.bot.send_message(q.message.chat_id, "¿Qué más querés hacer?", reply_markup=main_keyboard(q.message.chat_id))
    return MAIN_MENU


# ── Construcción de la app ────────────────────────────────────────────────────

def build_app(token: str) -> Application:
    application = Application.builder().token(token).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            CommandHandler("menu", start),
            CommandHandler("admin", cmd_admin),
            CommandHandler("rol", cmd_rol),
        ],
        per_message=False,
        states={
            MAIN_MENU: [
                CallbackQueryHandler(menu_callback,
                    pattern="^(start_users|start_cats|start_courses|start_enroll|start_norm|start_planilla|menu)$"),
            ],
            USERS_CSV:  [MessageHandler(filters.Document.ALL, users_csv)],
            USERS_MODE: [CallbackQueryHandler(users_mode, pattern="^mode_|^menu$")],

            CATS_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, cats_input_text),
                MessageHandler(filters.Document.ALL, cats_input_file),
            ],
            CATS_MODE: [CallbackQueryHandler(cats_mode, pattern="^mode_|^menu$")],

            COURSES_BASE:      [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_base)],
            COURSES_FULLNAME:  [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_fullname)],
            COURSES_CATEGORY:  [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_category)],
            COURSES_SN_METHOD: [CallbackQueryHandler(courses_sn_method, pattern="^sn_")],
            COURSES_SN_EXPLICIT: [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_sn_explicit)],
            COURSES_SEDE:      [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_sede)],
            COURSES_CARRERA:   [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_carrera)],
            COURSES_COHORTE:   [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_cohorte)],
            COURSES_MATERIA:   [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_materia)],
            COURSES_DPTO:      [MessageHandler(filters.TEXT & ~filters.COMMAND, courses_dpto)],
            COURSES_MODE:      [CallbackQueryHandler(courses_mode, pattern="^mode_|^menu$")],

            ENROLL_CSV:    [MessageHandler(filters.Document.ALL, enroll_csv)],
            ENROLL_COURSE: [MessageHandler(filters.TEXT & ~filters.COMMAND, enroll_course)],
            ENROLL_MODE:   [CallbackQueryHandler(enroll_mode, pattern="^mode_|^menu$")],

            NORM_FILE: [MessageHandler(filters.Document.ALL, norm_file)],

            PL_UA: [
                CallbackQueryHandler(pl_ua_callback, pattern="^pl_ua\\|"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, pl_ua_manual),
            ],
            PL_COHORTE:    [MessageHandler(filters.TEXT & ~filters.COMMAND, pl_cohorte)],
            PL_DEPTO:      [MessageHandler(filters.TEXT & ~filters.COMMAND, pl_depto)],
            PL_COURSE_FN:  [MessageHandler(filters.TEXT & ~filters.COMMAND, pl_course_fn)],
            PL_COURSE_SN:  [MessageHandler(filters.TEXT & ~filters.COMMAND, pl_course_sn)],
            PL_COURSE_CAT: [MessageHandler(filters.TEXT & ~filters.COMMAND, pl_course_cat)],
            PL_MORE: [CallbackQueryHandler(pl_more_callback, pattern="^(pl_more|pl_generate|menu)$")],
        },
        fallbacks=[
            CommandHandler("start", start),
            CommandHandler("cancelar", cancel),
            CommandHandler("menu", start),
            CommandHandler("admin", cmd_admin),
            CommandHandler("rol", cmd_rol),
        ],
        allow_reentry=True,
    )

    application.add_handler(conv)
    return application


def run(token: str):
    application = build_app(token)
    print("  Bot iniciado. Abrí Telegram y escribí /start")
    application.run_polling(allowed_updates=Update.ALL_TYPES)
