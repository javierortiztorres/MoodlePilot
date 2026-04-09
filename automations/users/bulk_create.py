# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatización 1: Alta masiva de usuarios desde CSV vía formulario web de Moodle"""
import csv
from datetime import datetime
from pathlib import Path
from typing import Optional
from core.browser import MoodleBrowser
from core.logger import get_logger
from automations.users.schemas import parse_csv, UserRow, copiar_al_portapapeles

logger = get_logger("users.bulk_create")

def user_exists(browser: MoodleBrowser, username: str) -> Optional[str]:
    """
    Busca un usuario por username en Moodle.
    Retorna el ID del usuario si existe, None si no.
    """
    from core.config import settings
    url = f"{settings.moodle_url.rstrip('/')}/admin/user.php?search={username}"
    browser.page.goto(url)
    browser.page.wait_for_load_state("networkidle")

    # Buscar link con el username exacto en la tabla de resultados
    row = browser.page.query_selector(f"table.admintable td a[href*='user/editadvanced']")
    if row:
        href = row.get_attribute("href")
        import re
        m = re.search(r"id=(\d+)", href)
        if m:
            return m.group(1)
    return None


def create_user(browser: MoodleBrowser, user: UserRow) -> str:
    """Navega al formulario de creación y completa los campos. Retorna 'creado', 'actualizado' o 'error'."""
    from core.config import settings

    existing_id = user_exists(browser, user.username)

    if existing_id:
        url = f"{settings.moodle_url.rstrip('/')}/user/editadvanced.php?id={existing_id}"
        action_log = "actualizar"
        action_result = "actualizado"
    else:
        url = f"{settings.moodle_url.rstrip('/')}/user/editadvanced.php?id=-1"
        action_log = "crear"
        action_result = "creado"

    browser.page.goto(url)
    browser.page.wait_for_load_state("networkidle")

    # Rellenar formulario
    browser.page.fill("#id_username", user.username)
    browser.page.fill("#id_firstname", user.nombre)
    browser.page.fill("#id_lastname", user.apellido)
    browser.page.fill("#id_email", user.mail)

    if not existing_id:
        # Moodle usa un widget "passwordunmask": el <input> real tiene d-none siempre.
        # Para escribir hay que hacer click en el link de edición del widget primero.
        edit_link = browser.page.query_selector(
            '[data-passwordunmaskid="id_newpassword"] [data-passwordunmask="edit"]'
        )
        if edit_link:
            edit_link.click()
            browser.page.wait_for_timeout(300)
        # Luego del click el input queda visible y editable
        browser.page.fill("#id_newpassword", user.password)

    submitted = browser.submit_or_dryrun(
        "#id_submitbutton",
        f"{action_log} usuario {user.username} ({user.nombre} {user.apellido})"
    )

    if not submitted:
        return "dry-run"
    return action_result


def run(csv_path: str, dry_run: bool = False, step: bool = False):
    """Punto de entrada de la automatización de usuarios."""
    from core.browser import get_browser

    rows, filas_vacias = parse_csv(csv_path)
    total = len(rows)
    logger.info(f"CSV cargado: {total} filas")

    # ── Alerta de campos vacíos ──────────────────────────────────────────────
    if filas_vacias:
        print("\n" + "!"*50)
        print(f"  ALERTA: {len(filas_vacias)} fila(s) con campos vacíos")
        print("!"*50)
        lineas_portapapeles = ["FILAS CON CAMPOS VACÍOS — MoodlePilot\n"]
        for f in filas_vacias:
            msg = (f"  Fila {f['fila']}: campos vacios -> {', '.join(f['campos_vacios'])} "
                   f"| datos: {f['datos']}")
            print(msg)
            logger.warning(msg.strip())
            lineas_portapapeles.append(msg.strip())
        print("!"*50)
        copiar_al_portapapeles("\n".join(lineas_portapapeles))
        print("  (detalle copiado al portapapeles)\n")
        resp = input("  ¿Continuar de todas formas con las filas válidas? [s/n]: ").strip().lower()
        if resp != "s":
            print("  Operación cancelada.")
            return

    contadores = {"creado": 0, "actualizado": 0, "error": 0, "skipeado": 0, "dry-run": 0,
                  "pass_autogenerada": 0, "pass_manual": 0}
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = Path("logs") / f"users_{ts}.csv"
    Path("logs").mkdir(exist_ok=True)

    with get_browser(dry_run=dry_run, step=step) as browser:
        with open(log_path, "w", newline="", encoding="utf-8") as logfile:
            writer = csv.writer(logfile)
            writer.writerow(["username", "nombre", "apellido", "mail", "resultado", "password_origen", "detalle"])

            for i, (user, error) in enumerate(rows, 1):
                prefix = f"[{i}/{total}]"
                if error:
                    logger.warning(f"{prefix} Skipeado — {error}")
                    writer.writerow(["", "", "", "", "skipeado", "", error])
                    contadores["skipeado"] += 1
                    continue

                pass_origen = "autogenerada" if user.password_autogenerada else "manual"
                contadores[f"pass_{pass_origen}"] += 1
                logger.info(f"{prefix} Procesando {user.username} — {user.nombre} {user.apellido} [pass: {pass_origen}]")

                print(f"USUARIO_STATUS:{user.username}:procesando", flush=True)
                try:
                    resultado = create_user(browser, user)
                    contadores[resultado] = contadores.get(resultado, 0) + 1
                    writer.writerow([user.username, user.nombre, user.apellido, user.mail, resultado, pass_origen, ""])
                    print(f"USUARIO_STATUS:{user.username}:{resultado}", flush=True)
                except Exception as e:
                    logger.error(f"{prefix} Error: {e}")
                    contadores["error"] += 1
                    writer.writerow([user.username, user.nombre, user.apellido, user.mail, "error", pass_origen, str(e)])
                    print(f"USUARIO_STATUS:{user.username}:error", flush=True)

    # Resumen final
    print("\n" + "="*50)
    print(f"  RESUMEN — Alta de usuarios")
    print(f"  Total procesados : {total}")
    print(f"  Creados          : {contadores.get('creado', 0)}")
    print(f"  Actualizados     : {contadores.get('actualizado', 0)}")
    print(f"  Con error        : {contadores['error']}")
    print(f"  Skipeados        : {contadores['skipeado']}")
    if dry_run:
        print(f"  Dry-run          : {contadores.get('dry-run', 0)}")
    print(f"  ---")
    print(f"  Pass. autogenerada (DNI/pasaporte) : {contadores['pass_autogenerada']}")
    print(f"  Pass. manual (columna CSV)         : {contadores['pass_manual']}")
    print(f"  Log guardado en  : {log_path}")
    print("="*50)
