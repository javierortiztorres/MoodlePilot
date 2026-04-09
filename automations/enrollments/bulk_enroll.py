# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatización 4: Matriculación masiva de usuarios en un aula"""
import csv
from datetime import datetime
from pathlib import Path
from core.browser import MoodleBrowser
from core.logger import get_logger
from core.config import settings

logger = get_logger("enrollments.bulk_enroll")

# Roles disponibles para matriculación (etiquetas tal como aparecen en Moodle)
ROLES_MATRICULACION: list[str] = [
    "Gestor",
    "Profesor",
    "Profesor sin permiso de edición",
    "Estudiante",
]


def _screenshot(page, tag: str):
    """Guarda captura de pantalla para debug."""
    try:
        Path("screenshots").mkdir(exist_ok=True)
        path = f"screenshots/enroll_{tag}_{datetime.now().strftime('%H%M%S')}.png"
        page.screenshot(path=path)
        logger.info(f"Screenshot: {path}")
    except Exception:
        pass


def enroll_user(browser: MoodleBrowser, course_id: str, search_term: str,
                role: str = None) -> str:
    """
    Matricula un usuario en el aula usando el formulario de participantes.
    search_term: mail, username o DNI — lo que se escribe en el buscador del modal.
    role: etiqueta del rol tal como aparece en Moodle (ej. 'Estudiante').
    Retorna 'matriculado', 'ya_matriculado', 'no_encontrado' o 'dry-run'.
    """
    base = settings.moodle_url.rstrip("/")
    page = browser.page

    # ── Navegar a la página de participantes ──────────────────────────────────
    page.goto(f"{base}/user/index.php?id={course_id}")
    page.wait_for_load_state("networkidle")
    _screenshot(page, f"01_participants_{course_id}")

    # ── Buscar y hacer click en botón "Matricular usuarios" ───────────────────
    enroll_btn = None
    btn_selectors = [
        "a[href*='enrol/users.php']",
        "[data-action='enrol-users']",
        "button[data-action='enrol-users']",
        "a[data-action='enrol-users']",
        "[data-action='enrol-user']",
        "button[data-action='enrol-user']",
    ]
    for sel in btn_selectors:
        enroll_btn = page.query_selector(sel)
        if enroll_btn:
            logger.info(f"Botón matriculación encontrado con: {sel}")
            break

    if not enroll_btn:
        for label in ["Matricular usuarios", "Enrol users", "Matricular"]:
            try:
                btn = page.get_by_role("link", name=label).first
                if btn.count():
                    enroll_btn = btn
                    break
                btn = page.get_by_role("button", name=label).first
                if btn.count():
                    enroll_btn = btn
                    break
            except Exception:
                pass

    if not enroll_btn:
        _screenshot(page, f"02_no_btn_{course_id}")
        raise RuntimeError("No se encontró el botón de matriculación en el aula")

    enroll_btn.click()

    # ── Esperar modal ─────────────────────────────────────────────────────────
    try:
        page.wait_for_selector(".modal-dialog", timeout=6000)
    except Exception:
        page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)
    _screenshot(page, f"03_modal_{course_id}")

    # ── Campo de búsqueda ─────────────────────────────────────────────────────
    search_input = None
    search_selectors = [
        "[data-region='searchtext']",
        "input[name='userlist']",
        "input[name='searchtext']",
        "[data-action='search'] input",
        ".modal-body input[type='text']:not([type='hidden'])",
        ".modal-dialog input[type='text']:not([type='hidden'])",
        "input[placeholder*='Buscar']",
        "input[placeholder*='Search']",
        "#addusersearch",
        "[data-region='user-search'] input",
        "form.mform input[type='text']",
    ]
    for sel in search_selectors:
        try:
            el = page.query_selector(sel)
            if el and el.is_visible():
                search_input = el
                logger.info(f"Campo búsqueda encontrado con: {sel}")
                break
        except Exception:
            pass

    if not search_input:
        _screenshot(page, f"04_no_search_{course_id}")
        raise RuntimeError(
            "No se encontró el campo de búsqueda en el modal de matriculación. "
            "Revisá screenshots/ para ver el estado del modal."
        )

    # Escribir en el campo del autocomplete de Moodle
    search_input.click()
    page.wait_for_timeout(200)
    search_input.fill(search_term)
    page.wait_for_timeout(2000)
    _screenshot(page, f"05_results_{search_term[:20]}")

    # ── Seleccionar resultado ─────────────────────────────────────────────────
    # Moodle form_autocomplete: los resultados aparecen como <li role="option">
    # dentro de ul.form-autocomplete-suggestions
    result_clicked = False
    result_selectors = [
        # Moodle form_autocomplete (Moodle 3.x / 4.x)
        ".form-autocomplete-suggestions li[role='option']",
        "ul[role='listbox'] li[role='option']",
        "ul.form-autocomplete-suggestions li",
        # Legacy / otras versiones
        f"[data-value='{search_term}']",
        "[data-region='user-summary-container'] [data-action='select']",
        "[data-region='user-list'] li",
        ".modal-body .list-group-item [data-action='select']",
        "[data-region='user-result']",
        ".potentialidp",
        "tr.r0 td a",
    ]
    for sel in result_selectors:
        try:
            loc = page.locator(sel).first
            loc.wait_for(state="attached", timeout=1500)
            loc.click(timeout=2000)
            result_clicked = True
            logger.info(f"Resultado clickeado con: {sel}")
            page.wait_for_timeout(500)
            break
        except Exception:
            pass

    if not result_clicked:
        _screenshot(page, f"06_no_result_{search_term[:20]}")
        logger.warning(f"Usuario no encontrado en búsqueda: {search_term}")
        for sel in [
            ".modal-header button[data-dismiss]",
            "button[data-action='cancel']",
            ".btn-secondary",
            "button.close",
        ]:
            close = page.query_selector(sel)
            if close and close.is_visible():
                close.click()
                break
        return "no_encontrado"

    # ── Asignar rol ───────────────────────────────────────────────────────────
    if role:
        for sel in [
            "select[name='roletoassign']",
            "select[id$='roletoassign']",
            ".modal-dialog select",
            ".modal-body select",
            "[data-region='role-selector'] select",
        ]:
            role_sel = page.query_selector(sel)
            if role_sel and role_sel.is_visible():
                try:
                    role_sel.select_option(label=role)
                    logger.info(f"Rol asignado: {role}")
                except Exception as e:
                    logger.warning(f"No se pudo asignar rol '{role}': {e}")
                break

    # ── Guardar ───────────────────────────────────────────────────────────────
    # Buscar el botón de confirmar (varía según versión de Moodle)
    save_selector = None
    for sel in [
        "[data-action='save']",
        "button:has-text('Matricular cohortes y usuarios seleccionados')",
        "button:has-text('Matricular usuarios')",
        ".modal-footer button.btn-primary",
        ".modal-dialog button.btn-primary",
        "button[type='submit'].btn-primary",
    ]:
        try:
            btn = page.query_selector(sel)
            if btn and btn.is_visible():
                save_selector = sel
                logger.info(f"Botón guardar encontrado con: {sel}")
                break
        except Exception:
            pass

    if not save_selector:
        _screenshot(page, f"07_no_save_{search_term[:20]}")
        raise RuntimeError("No se encontró el botón de confirmar matriculación")

    submitted = browser.submit_or_dryrun(
        save_selector,
        f"matricular {search_term} en curso {course_id}"
    )

    if not submitted:
        return "dry-run"
    return "matriculado"


def get_course_id_by_shortname(browser: MoodleBrowser, shortname: str) -> str:
    """
    Busca el ID de un curso por su shortname.
    Estrategia 1: API AJAX core_course_search_courses (busca exactamente por shortname).
    Estrategia 2: Fallback con scraping de /course/management.php.
    """
    import re as _re

    base = settings.moodle_url.rstrip("/")
    browser.page.goto(f"{base}/course/management.php")
    browser.page.wait_for_load_state("networkidle")

    # ── Estrategia 1: API AJAX (soporta criterianame=shortname) ──────────────
    course_id = browser.page.evaluate("""
        async (sn) => {
            try {
                const payload = [{"index": 0, "methodname": "core_course_search_courses",
                    "args": {"criterianame": "shortname", "criteriavalue": sn, "page": 0, "perpage": 5}}];
                const resp = await fetch(
                    M.cfg.wwwroot + '/lib/ajax/service.php?sesskey=' + M.cfg.sesskey,
                    {method: 'POST', headers: {'Content-Type': 'application/json'},
                     body: JSON.stringify(payload)}
                );
                const data = await resp.json();
                if (data?.[0]?.data?.courses?.length > 0)
                    return String(data[0].data.courses[0].id);
            } catch(e) {}
            return null;
        }
    """, shortname)

    if course_id:
        return course_id

    # ── Estrategia 2: scraping del buscador de management.php ────────────────
    browser.page.fill("input[name='search']", shortname)
    browser.page.press("input[name='search']", "Enter")
    browser.page.wait_for_load_state("networkidle")
    browser.page.wait_for_timeout(500)

    link = browser.page.query_selector("a[href*='/course/view.php?id=']")
    if link:
        href = link.get_attribute("href") or ""
        m = _re.search(r"id=(\d+)", href)
        if m:
            return m.group(1)

    raise RuntimeError(f"Curso no encontrado: '{shortname}'")


def run(csv_path: str, course_id: str = None, course_shortname: str = None,
        role: str = None, dry_run: bool = False, step: bool = False):
    """
    Punto de entrada. Lee CSV con columna 'username' o 'dni' o 'mail'
    y matricula cada usuario en el aula indicada.
    """
    import pandas as pd
    from core.browser import get_browser

    df = pd.read_csv(csv_path, encoding="utf-8-sig", dtype=str).fillna("")
    df.columns = df.columns.str.lower()

    # Determinar columna de identificación (dni > username > mail)
    has_mail     = "mail" in df.columns
    has_username = "username" in df.columns
    has_dni      = "dni" in df.columns

    if not has_mail and not has_username and not has_dni:
        raise ValueError("El CSV debe tener columna 'mail', 'username' o 'dni'")

    # Construir lista de (status_id, search_term, fallback)
    # status_id: lo que se emite en MATRICULA_STATUS (dni si hay, si no username/mail)
    # search_term: lo que se escribe en el modal de Moodle (dni preferido)
    # fallback: email en caso de que la búsqueda principal no devuelva resultados
    entries = []
    for _, row in df.iterrows():
        mail     = str(row["mail"]).strip()     if has_mail     else ""
        username = str(row["username"]).strip() if has_username else ""
        dni      = str(row["dni"]).strip()      if has_dni      else ""
        search   = dni or username or mail
        sid      = dni or username or mail
        fallback = mail if mail and mail.lower() != search.lower() else ""
        if search:
            entries.append((sid, search, fallback))

    total = len(entries)
    logger.info(f"CSV cargado: {total} usuarios a matricular")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = Path("logs") / f"enrollments_{ts}.csv"
    Path("logs").mkdir(exist_ok=True)

    contadores = {"matriculado": 0, "no_encontrado": 0, "error": 0, "dry-run": 0}

    with get_browser(dry_run=dry_run, step=step) as browser:
        # Resolver course_id si se pasó shortname
        if not course_id and course_shortname:
            course_id = get_course_id_by_shortname(browser, course_shortname)
            logger.info(f"Curso '{course_shortname}' → id={course_id}")

        with open(log_path, "w", newline="", encoding="utf-8") as logfile:
            writer = csv.writer(logfile)
            writer.writerow(["identificador", "search_term", "resultado", "detalle"])

            for i, (sid, search_term, fallback) in enumerate(entries, 1):
                logger.info(f"[{i}/{total}] Matriculando {search_term}")
                print(f"MATRICULA_STATUS:{sid}:procesando", flush=True)
                try:
                    resultado = enroll_user(browser, course_id, search_term, role=role)
                    
                    if resultado == "no_encontrado" and fallback:
                        logger.info(f"[{i}/{total}] Reintentando con email: {fallback}")
                        print(f"MATRICULA_STATUS:{sid}:reintentando", flush=True)
                        resultado = enroll_user(browser, course_id, fallback, role=role)
                        search_term = f"{search_term} (fallback: {fallback})"
                        
                    contadores[resultado] = contadores.get(resultado, 0) + 1
                    writer.writerow([sid, search_term, resultado, ""])
                    print(f"MATRICULA_STATUS:{sid}:{resultado}", flush=True)
                except Exception as e:
                    logger.error(f"Error con {search_term}: {e}")
                    contadores["error"] += 1
                    writer.writerow([sid, search_term, "error", str(e)])
                    print(f"MATRICULA_STATUS:{sid}:error", flush=True)

    print("\n" + "="*50)
    print(f"  RESUMEN — Matriculación")
    print(f"  Total procesados  : {total}")
    print(f"  Matriculados      : {contadores['matriculado']}")
    print(f"  No encontrados    : {contadores['no_encontrado']}")
    print(f"  Con error         : {contadores['error']}")
    if dry_run:
        print(f"  Dry-run           : {contadores['dry-run']}")
    print(f"  Log guardado en   : {log_path}")
    print("="*50)
