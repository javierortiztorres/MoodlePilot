# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verificación de matrícula: comprueba si usuarios están en un aula de Moodle"""
import re
import csv
from urllib.parse import quote_plus
from core.browser import MoodleBrowser
from core.logger import get_logger
from core.config import settings

logger = get_logger("enrollments.verify")


def _resolve_course_id(browser: MoodleBrowser, course: str) -> str:
    """Resuelve ID del curso desde URL, número o shortname."""
    m = re.search(r"[?&]id=(\d+)", course)
    if m:
        logger.info(f"Curso resuelto desde URL: id={m.group(1)}")
        return m.group(1)
    if course.strip().isdigit():
        logger.info(f"Curso resuelto desde ID numérico: id={course.strip()}")
        return course.strip()
    from automations.courses.duplicate import get_course_id
    cid = get_course_id(browser, course)
    logger.info(f"Curso '{course}' -> id={cid}")
    return cid


def get_enrolled_users(browser: MoodleBrowser, course_id: str,
                       search: str = "") -> list[dict]:
    """
    Descarga la lista de participantes del aula.
    Si search está presente, filtra por ese término (más rápido para búsqueda individual).
    Retorna lista de {user_id, name, email}.
    """
    base = settings.moodle_url.rstrip("/")
    qs = f"&search={quote_plus(search)}" if search else ""
    url = f"{base}/user/index.php?id={course_id}&perpage=5000{qs}"
    browser.page.goto(url)
    browser.page.wait_for_load_state("networkidle")

    users = browser.page.evaluate(r"""() => {
        const results = [];
        const seenIds = new Set();

        // Buscar filas de tabla con link a perfil de usuario
        const rows = document.querySelectorAll('table tr');
        for (const row of rows) {
            const profileLink = row.querySelector('a[href*="/user/view.php?id="]');
            if (!profileLink) continue;

            const href = profileLink.getAttribute('href') || '';
            const m = href.match(/[?&]id=(\d+)/);
            if (!m) continue;
            const userId = m[1];
            if (seenIds.has(userId)) continue;
            seenIds.add(userId);

            const name = profileLink.textContent.trim();

            let email = '';
            const mailLink = row.querySelector('a[href^="mailto:"]');
            if (mailLink) {
                email = mailLink.href.replace('mailto:', '').toLowerCase().trim();
            } else {
                const emailMatch = row.textContent.match(/[\w.+\-]+@[\w.\-]+\.[a-z]{2,}/i);
                if (emailMatch) email = emailMatch[0].toLowerCase();
            }

            results.push({ userId, name, email });
        }

        // Fallback para temas Moodle que usan cards en lugar de tabla
        if (results.length === 0) {
            const allLinks = document.querySelectorAll('a[href*="/user/view.php?id="]');
            for (const link of allLinks) {
                const href = link.getAttribute('href') || '';
                const m = href.match(/[?&]id=(\d+)/);
                if (!m) continue;
                const userId = m[1];
                if (seenIds.has(userId)) continue;
                seenIds.add(userId);
                results.push({ userId, name: link.textContent.trim(), email: '' });
            }
        }

        return results;
    }""")

    logger.info(f"Participantes encontrados (curso id={course_id}, search={search!r}): {len(users)}")
    return users


def run(course: str, identifier: str = None, csv_path: str = None):
    """
    Punto de entrada.
    - identifier: búsqueda individual (mail o username/DNI)
    - csv_path:   búsqueda masiva desde CSV (columnas: mail, username)
    """
    from core.browser import get_browser

    with get_browser(dry_run=False) as browser:
        print(f"Resolviendo aula: {course}")
        course_id = _resolve_course_id(browser, course)
        print(f"Aula id={course_id}")

        if identifier:
            _run_single(browser, course_id, identifier)
        elif csv_path:
            _run_batch_from_csv(browser, course_id, csv_path)
        else:
            raise ValueError("Se requiere identifier o csv_path")


def _run_single(browser: MoodleBrowser, course_id: str, identifier: str):
    """
    Verifica un único identificador usando la búsqueda de participantes.
    Más rápido que descargar la lista completa.
    """
    print(f"Buscando '{identifier}' en el aula...")
    found_users = get_enrolled_users(browser, course_id, search=identifier)

    # Verificar que alguno de los resultados coincide exactamente (email o nombre)
    ident_low = identifier.strip().lower()
    found = any(
        u["email"] == ident_low or ident_low in u["name"].lower()
        for u in found_users
    )

    status = "matriculado" if found else "faltante"
    print(f"VERIFICAR_STATUS:{identifier}:{status}")
    print(f"\nResultado: {'✓ Matriculado en el aula' if found else '✗ No encontrado en el aula'}")


def _run_batch_from_csv(browser: MoodleBrowser, course_id: str, csv_path: str):
    """
    Verifica múltiples usuarios desde CSV comparando contra la lista completa del aula.
    Emite VERIFICAR_STATUS:identifier:resultado por stdout.
    """
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print(f"Cargando lista completa de participantes...")
    enrolled = get_enrolled_users(browser, course_id)
    print(f"Total matriculados en el aula: {len(enrolled)}")

    # Índice por email para lookup O(1)
    enrolled_by_email = {u["email"]: u for u in enrolled if u["email"]}
    matched_ids = set()
    total = len(rows)
    ok = 0
    faltantes = 0

    print(f"\nVerificando {total} alumnos...")
    print("─" * 50)

    for row in rows:
        mail     = str(row.get("mail", "") or row.get("email", "")).strip().lower()
        username = str(row.get("username", "") or row.get("dni", "")).strip().lower()
        identifier = username or mail

        if not identifier:
            continue

        found_user = None
        # Intento 1: Priorizar DNI / Username
        if username:
            for u in enrolled:
                if username in u["email"] or username in u["name"].lower():
                    found_user = u
                    break
                    
        # Intento 2: Fallback a email exacto
        if not found_user and mail:
            if mail in enrolled_by_email:
                found_user = enrolled_by_email[mail]

        if found_user:
            matched_ids.add(found_user["userId"])
            print(f"VERIFICAR_STATUS:{identifier}:matriculado")
            ok += 1
        else:
            print(f"VERIFICAR_STATUS:{identifier}:faltante")
            faltantes += 1

    # Extras: matriculados en Moodle que no estaban en el CSV de entrada
    extras = [u for u in enrolled if u["userId"] not in matched_ids]
    for u in extras:
        label = u["email"] or u["name"]
        print(f"VERIFICAR_STATUS:{label}:extra")

    print(f"\n{'='*50}")
    print(f"  Total esperados : {total}")
    print(f"  Matriculados    : {ok}")
    print(f"  Faltantes       : {faltantes}")
    print(f"  Extras en aula  : {len(extras)}")
    print("="*50)


# ── Verificación multi-aula ───────────────────────────────────────────────────

def run_multi_batch(batch_path: str, results_path: str = None):
    """
    Verifica múltiples alumnos contra múltiples aulas en una sola sesión.

    batch_path:   JSON con {"courses": [{ref, label}, ...], "students": [{mail, username, apellido, nombre}, ...]}
    results_path: dónde guardar la matriz resultado (para descarga en Excel)

    Emite por stdout: VERIFICAR_MULTI_STATUS:{identifier}:{course_label}:{status}
    Status posibles: matriculado | faltante | extra
    """
    import json as _json
    from core.browser import get_browser

    with open(batch_path, encoding="utf-8") as f:
        data = _json.load(f)

    courses  = data.get("courses", [])   # [{ref, label}]
    students = data.get("students", [])  # [{mail, username, apellido, nombre}]

    if not courses:
        raise ValueError("La lista de aulas está vacía.")
    if not students:
        raise ValueError("La lista de alumnos está vacía.")

    with get_browser(dry_run=False) as browser:

        # 1. Resolver IDs de cada aula
        resolved = []
        for c in courses:
            ref   = str(c.get("ref", "")).strip()
            label = str(c.get("label", ref)).strip() or ref
            try:
                cid = _resolve_course_id(browser, ref)
                resolved.append({"ref": ref, "label": label, "id": cid})
                print(f"✓ Aula '{label}' → id={cid}")
            except Exception as e:
                logger.error(f"No se pudo resolver aula '{ref}': {e}")
                print(f"✗ Aula '{ref}': {e}")

        if not resolved:
            raise RuntimeError("No se pudo resolver ninguna de las aulas indicadas.")

        # 2. Construir índice de alumnos
        course_labels = [c["label"] for c in resolved]
        stud_index = {}   # normalized_key → row dict
        key_order  = []   # para preservar el orden original

        for s in students:
            mail     = (s.get("mail") or s.get("email") or "").strip().lower()
            username = (s.get("username") or s.get("dni") or "").strip().lower()
            key = username or mail
            if not key:
                continue
            if key not in stud_index:
                stud_index[key] = {
                    "mail":     mail,
                    "username": username,
                    "apellido": s.get("apellido", ""),
                    "nombre":   s.get("nombre", ""),
                    **{lbl: None for lbl in course_labels},
                }
                key_order.append(key)

        # 3. Por cada aula: cargar participantes y cruzar
        extras_all = []

        for c_info in resolved:
            print(f"\nCargando participantes de '{c_info['label']}'...")
            enrolled = get_enrolled_users(browser, c_info["id"])
            print(f"  Total matriculados en el aula: {len(enrolled)}")

            enrolled_by_email = {u["email"]: u for u in enrolled if u["email"]}
            matched_ids = set()

            for key in key_order:
                row  = stud_index[key]
                mail = row["mail"]
                uname = row["username"]

                found = None
                # Intento 1: Priorizar DNI / Username
                if uname:
                    for u in enrolled:
                        if uname in u.get("email", "") or uname in u.get("name", "").lower():
                            found = u
                            break
                            
                # Intento 2: Fallback a email exacto
                if not found and mail:
                    if mail in enrolled_by_email:
                        found = enrolled_by_email[mail]

                status = "matriculado" if found else "faltante"
                if found:
                    matched_ids.add(found["userId"])
                row[c_info["label"]] = status
                print(f"VERIFICAR_MULTI_STATUS:{key}:{c_info['label']}:{status}")

            # Extras: matriculados en Moodle que no están en la lista
            for u in enrolled:
                if u["userId"] not in matched_ids:
                    ident = u["email"] or u["name"]
                    extras_all.append({"course": c_info["label"], "identifier": ident})
                    print(f"VERIFICAR_MULTI_STATUS:{ident}:{c_info['label']}:extra")

        # 4. Guardar resultados para la descarga Excel
        if results_path:
            results = {
                "courses":  course_labels,
                "students": [stud_index[k] for k in key_order],
                "extras":   extras_all,
            }
            with open(results_path, "w", encoding="utf-8") as f:
                _json.dump(results, f, ensure_ascii=False)
            print(f"RESULTS_FILE:{results_path}")

        # Resumen
        print(f"\n{'='*50}")
        print(f"  Alumnos verificados : {len(key_order)}")
        print(f"  Aulas procesadas    : {len(resolved)}")
        for lbl in course_labels:
            mat = sum(1 for k in key_order if stud_index[k].get(lbl) == "matriculado")
            fal = sum(1 for k in key_order if stud_index[k].get(lbl) == "faltante")
            print(f"  {lbl}: {mat} matriculados, {fal} faltantes")
        print("="*50)


# ── Verificación de existencia de usuarios ────────────────────────────────────

def _user_exists_on_page(browser: MoodleBrowser, identifier: str) -> bool:
    """
    Busca un identificador (DNI/username o email) en /admin/user.php.
    Usa un TreeWalker sobre todos los nodos de texto del DOM para no depender
    de la estructura de tabla (funciona con <table> y con div-tables de temas Bootstrap).
    Devuelve True si algún nodo de texto es exactamente igual al identificador.
    """
    base = settings.moodle_url.rstrip("/")
    browser.page.goto(f"{base}/admin/user.php?search={quote_plus(identifier)}&perpage=30")
    browser.page.wait_for_load_state("networkidle")
    browser.page.wait_for_timeout(400)

    found = browser.page.evaluate(r"""(ident) => {
        const identLow = ident.toLowerCase().trim();
        // TreeWalker recorre todos los nodos de texto del DOM independientemente
        // de si la tabla usa <table>, <div> u otro elemento contenedor.
        const walker = document.createTreeWalker(
            document.body, NodeFilter.SHOW_TEXT, null, false
        );
        let node;
        while ((node = walker.nextNode())) {
            if (node.textContent.trim().toLowerCase() === identLow) return true;
        }
        return false;
    }""", identifier)

    return bool(found)


def run_check_users_batch(batch_path: str):
    """
    Verifica si los usuarios de la lista existen en Moodle buscando en /admin/user.php.

    batch_path: JSON con [{mail, username, apellido, nombre}, ...]
    Emite: VERIFICAR_USUARIO:{identifier}:{existe|no_existe}
    """
    import json as _json
    from core.browser import get_browser

    with open(batch_path, encoding="utf-8") as f:
        students = _json.load(f)

    total      = len(students)
    encontrado = 0
    faltante   = 0

    with get_browser(dry_run=False) as browser:
        print(f"Verificando {total} usuarios en Moodle...")
        print("─" * 50)

        for i, s in enumerate(students, 1):
            mail     = (s.get("mail") or s.get("email") or "").strip()
            username = (s.get("username") or s.get("dni") or "").strip()

            # Buscar primero por DNI/username, luego por email como fallback
            identifier = username or mail
            if not identifier:
                continue

            found = _user_exists_on_page(browser, identifier)

            # Si no encontró por DNI y tenemos email, intentar por email
            if not found and mail and mail.lower() != identifier.lower():
                found = _user_exists_on_page(browser, mail)
                if found:
                    identifier = mail  # reportar por el ident que funcionó

            status = "existe" if found else "no_existe"
            if found:
                encontrado += 1
            else:
                faltante += 1

            print(f"VERIFICAR_USUARIO:{username or mail}:{status}")
            logger.info(f"[{i}/{total}] {identifier}: {status}")

        print(f"\n{'='*50}")
        print(f"  Total verificados : {total}")
        print(f"  Existen en Moodle : {encontrado}")
        print(f"  No encontrados    : {faltante}")
        print("="*50)


# ── Aulas del alumno ──────────────────────────────────────────────────────────

def _get_user_id_from_search(browser: MoodleBrowser, identifier: str):
    """
    Busca el identificador en /admin/user.php y retorna el ID interno de Moodle
    del primer usuario encontrado, o None si no hay resultados.
    """
    base = settings.moodle_url.rstrip("/")
    browser.page.goto(f"{base}/admin/user.php?search={quote_plus(identifier)}&perpage=30")
    browser.page.wait_for_load_state("networkidle")
    browser.page.wait_for_timeout(400)

    return browser.page.evaluate(r"""(ident) => {
        const identLow = ident.toLowerCase().trim();

        // Buscar el nodo de texto exacto del identificador y subir por el DOM
        // hasta encontrar el link al perfil del usuario en la misma fila.
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
        let node;
        while ((node = walker.nextNode())) {
            if (node.textContent.trim().toLowerCase() !== identLow) continue;
            let el = node.parentElement;
            for (let d = 0; d < 8 && el && el.tagName !== 'BODY'; d++) {
                const link = el.querySelector('a[href*="/user/view.php"]');
                if (link) {
                    const m = link.href.match(/[?&]id=(\d+)/);
                    if (m && m[1] !== '0') return m[1];
                }
                el = el.parentElement;
            }
        }

        // Fallback: primer link de perfil en la página (la búsqueda sólo devuelve al usuario buscado)
        for (const link of document.querySelectorAll('a[href*="/user/view.php"]')) {
            const m = link.href.match(/[?&]id=(\d+)/);
            if (m && m[1] !== '0') return m[1];
        }
        return null;
    }""", identifier)


def _get_courses_for_user(browser: MoodleBrowser, user_id: str, year_filter: str = "2026") -> list:
    """
    Navega al perfil del usuario (/user/view.php?id=X&course=1) y extrae
    la lista de aulas en las que está inscripto cuyo nombre contiene year_filter.
    Retorna lista de {id, name}.
    """
    base = settings.moodle_url.rstrip("/")
    browser.page.goto(f"{base}/user/view.php?id={user_id}&course=1")
    browser.page.wait_for_load_state("networkidle")

    return browser.page.evaluate(r"""(yearFilter) => {
        const results = [];
        const seen    = new Set();

        function add(courseId, name) {
            if (!courseId || courseId === '1' || seen.has(courseId)) return;
            if (!name || (yearFilter && !name.includes(yearFilter))) return;
            seen.add(courseId);
            results.push({ id: courseId, name });
        }

        // Links /user/view.php?id=X&course=Y  (sección "Course profiles")
        for (const a of document.querySelectorAll('a[href*="user/view.php"][href*="course="]')) {
            const m = a.href.match(/[?&]course=(\d+)/);
            if (m) add(m[1], a.textContent.trim());
        }

        // Links directos /course/view.php?id=Y
        for (const a of document.querySelectorAll('a[href*="/course/view.php"]')) {
            const m = a.href.match(/\/course\/view\.php\?id=(\d+)/);
            if (m) add(m[1], a.textContent.trim());
        }

        return results;
    }""", year_filter)


def run_user_courses_batch(batch_path: str, results_path: str = None, year_filter: str = "2026"):
    """
    Para cada alumno, busca en Moodle las aulas en las que está inscripto
    cuyo nombre contenga year_filter.

    batch_path:   JSON con [{mail, username, apellido, nombre}, ...]
    results_path: donde guardar el resultado para la descarga Excel
    year_filter:  texto a buscar en el nombre del aula (ej: '2026')

    Emite por stdout: USER_COURSES:{identifier}:{json_array}
    """
    import json as _json
    from core.browser import get_browser

    with open(batch_path, encoding="utf-8") as f:
        students = _json.load(f)

    total   = len(students)
    results = []

    with get_browser(dry_run=False) as browser:
        print(f"Buscando aulas ({year_filter}) para {total} alumnos...")
        print("─" * 50)

        for i, s in enumerate(students, 1):
            username   = (s.get("username") or s.get("dni") or "").strip()
            mail       = (s.get("mail") or s.get("email") or "").strip()
            identifier = username or mail
            if not identifier:
                continue

            # 1. Obtener ID interno de Moodle
            user_id = _get_user_id_from_search(browser, identifier)

            if not user_id:
                print(f"USER_COURSES:{identifier}:[]")
                print(f"[{i}/{total}] {identifier}: no encontrado en Moodle")
                results.append({
                    "username": username, "mail": mail,
                    "apellido": s.get("apellido", ""), "nombre": s.get("nombre", ""),
                    "found": False, "courses": [],
                })
                continue

            # 2. Obtener aulas del perfil
            courses = _get_courses_for_user(browser, user_id, year_filter)
            print(f"USER_COURSES:{identifier}:{_json.dumps(courses, ensure_ascii=False)}")
            print(f"[{i}/{total}] {identifier}: {len(courses)} aula(s)")

            results.append({
                "username": username, "mail": mail,
                "apellido": s.get("apellido", ""), "nombre": s.get("nombre", ""),
                "found": True, "courses": courses,
            })

        if results_path:
            with open(results_path, "w", encoding="utf-8") as f:
                _json.dump({"year_filter": year_filter, "students": results}, f, ensure_ascii=False)
            print(f"RESULTS_FILE:{results_path}")

        found_c       = sum(1 for r in results if r["found"])
        total_enroll  = sum(len(r["courses"]) for r in results)
        print(f"\n{'='*50}")
        print(f"  Alumnos procesados    : {total}")
        print(f"  Encontrados           : {found_c}")
        print(f"  Total matriculaciones : {total_enroll}")
        print("="*50)
