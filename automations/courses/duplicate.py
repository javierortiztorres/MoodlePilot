# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatización 3: Duplicar aulas con nombre corto generado"""
import re
from core.browser import MoodleBrowser
from core.logger import get_logger
from core.config import settings
from automations.courses.shortname import generate_shortname

logger = get_logger("courses.duplicate")


def get_course_id(browser: MoodleBrowser, shortname: str, category_id: int = None) -> str:
    """
    Busca el ID numérico de un curso por su shortname.
    Usa la búsqueda de cursos + verificación en backup/copy.php.
    No requiere acceso a management.php (compatible con rol admin limitado).
    """
    base = settings.moodle_url.rstrip("/")

    # 1. Buscar el curso por shortname
    browser.page.goto(f"{base}/course/search.php?search={shortname}")
    browser.page.wait_for_load_state("networkidle")

    # 2. Recopilar IDs candidatos de los resultados
    candidate_ids = []
    for link in browser.page.query_selector_all("a[href*='/course/view.php?id=']"):
        href = link.get_attribute("href") or ""
        m = re.search(r"id=(\d+)", href)
        if m and m.group(1) not in candidate_ids:
            candidate_ids.append(m.group(1))

    if not candidate_ids:
        raise RuntimeError(
            f"No se encontró ningún curso buscando '{shortname}'. "
            f"Verificá el shortname del aula modelo."
        )

    logger.info(f"Encontrados {len(candidate_ids)} candidato(s) para '{shortname}'")

    # 3. Verificar shortname exacto vía backup/copy.php (tiene el campo shortname pre-cargado)
    for cid in candidate_ids:
        try:
            browser.page.goto(f"{base}/backup/copy.php?id={cid}")
            browser.page.wait_for_load_state("networkidle")
            sn_field = browser.page.query_selector("#id_shortname")
            if sn_field:
                val = sn_field.get_attribute("value") or sn_field.input_value() or ""
                if val.strip().lower() == shortname.strip().lower():
                    logger.info(f"Curso '{shortname}' encontrado: id={cid}")
                    return cid
        except Exception as e:
            logger.warning(f"No se pudo verificar curso id={cid}: {e}")

    raise RuntimeError(
        f"Curso '{shortname}' no encontrado en los resultados de búsqueda. "
        f"Verificá el shortname del aula modelo."
    )


def shortname_exists(browser: MoodleBrowser, shortname: str) -> bool:
    """
    Verifica si ya existe un curso con ese shortname.
    Usa búsqueda de cursos; no requiere acceso a management.php.
    Si no se puede verificar, retorna False con un warning (Moodle rechazará la
    creación si el shortname ya existe de todas formas).
    """
    base = settings.moodle_url.rstrip("/")
    try:
        browser.page.goto(f"{base}/course/search.php?search={shortname}")
        browser.page.wait_for_load_state("networkidle")

        for link in browser.page.query_selector_all("a[href*='/course/view.php?id=']"):
            href = link.get_attribute("href") or ""
            m = re.search(r"id=(\d+)", href)
            if not m:
                continue
            cid = m.group(1)
            try:
                browser.page.goto(f"{base}/backup/copy.php?id={cid}")
                browser.page.wait_for_load_state("networkidle")
                sn_field = browser.page.query_selector("#id_shortname")
                if sn_field:
                    val = sn_field.get_attribute("value") or sn_field.input_value() or ""
                    if val.strip().lower() == shortname.strip().lower():
                        return True
            except Exception:
                pass
        return False
    except Exception as e:
        logger.warning(
            f"No se pudo verificar si '{shortname}' ya existe: {e}. "
            f"Se continuará; Moodle rechazará la creación si el shortname está duplicado."
        )
        return False


def duplicate_course(
    browser: MoodleBrowser,
    base_course_id: str,
    fullname: str,
    cat_id: int,
    shortname: str
) -> str:
    """
    Navega a /backup/copy.php, completa el formulario y ejecuta la copia.
    Retorna el shortname del aula creada, o 'dry-run'.
    """
    base = settings.moodle_url.rstrip("/")
    url = f"{base}/backup/copy.php?id={base_course_id}&returnto=catmanage"
    browser.page.goto(url)
    browser.page.wait_for_load_state("networkidle")
    browser.page.wait_for_timeout(1000)

    # Rellenar nombre completo y nombre corto
    browser.page.fill("#id_fullname", fullname)
    browser.page.fill("#id_shortname", shortname)

    # El select #id_category tiene aria-hidden (autocomplete de Moodle).
    # Se setea el valor directamente via JS y se dispara el evento change.
    try:
        browser.page.evaluate(f"""() => {{
            const sel = document.querySelector('#id_category');
            if (sel) {{
                sel.value = '{cat_id}';
                sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
            }}
        }}""")
        logger.info(f"Categoria seleccionada via JS: id={cat_id}")
    except Exception as e:
        logger.warning(f"No se pudo seleccionar categoria: {e}")

    submitted = browser.submit_or_dryrun(
        "#id_submitreturn",
        f"duplicar aula -> '{shortname}' en categoria id={cat_id}"
    )

    if not submitted:
        return "dry-run"

    browser.page.wait_for_load_state("networkidle")
    logger.info(f"Aula duplicada correctamente: {shortname}")
    return shortname


def run(
    base: str,
    fullname: str,
    category: str,
    base_category_id: int = None,
    shortname: str = None,
    sede: str = None,
    carrera: str = None,
    cohorte: str = None,
    materia: str = None,
    dpto: str = "",
    comision: str = "",
    dry_run: bool = False,
    step: bool = False
):
    """Punto de entrada de la automatización de duplicación de aulas."""
    from core.browser import get_browser
    from automations.categories.create_path import create_path

    # Generar shortname si no se pasó explícito
    if not shortname:
        if not all([sede, carrera, cohorte, materia]):
            raise ValueError(
                "Si no se provee --shortname, son obligatorios: --sede, --carrera, --cohorte, --materia"
            )
        shortname = generate_shortname(
            sede=sede, carrera=carrera, cohorte=cohorte,
            materia=materia, dpto=dpto, comision=comision
        )
        logger.info(f"Shortname generado: {shortname}")

    with get_browser(dry_run=dry_run, step=step) as browser:

        # 1. Verificar que no exista el shortname destino
        if shortname_exists(browser, shortname):
            raise ValueError(f"Ya existe un aula con shortname '{shortname}'")

        # 2. Resolver ID del curso base:
        #    - URL tipo backup/copy.php?id=1682 o course/view.php?id=1682 → extraer id
        #    - Número puro → usar directamente
        #    - Shortname → buscar con get_course_id()
        url_match = re.search(r"[?&]id=(\d+)", base)
        if url_match:
            course_id = url_match.group(1)
            logger.info(f"Curso base resuelto desde URL: id={course_id}")
        elif base.strip().isdigit():
            course_id = base.strip()
            logger.info(f"Curso base resuelto desde ID numérico: id={course_id}")
        else:
            course_id = get_course_id(browser, base, category_id=base_category_id)
            logger.info(f"Curso base '{base}' -> id={course_id}")

        # 3. Resolver o crear la categoría destino
        logger.info(f"Resolviendo categoria: {category}")
        cat_id = create_path(browser, category)
        if cat_id == -1:
            logger.info("[DRY-RUN] No se resolvio la categoria destino")
            print("\n[DRY-RUN] Operacion no ejecutada")
            return

        # 4. Duplicar
        result = duplicate_course(
            browser,
            base_course_id=course_id,
            fullname=fullname,
            cat_id=cat_id,
            shortname=shortname
        )
        
        if result != "dry-run":
            from core.database import log_aula
            log_aula(shortname, fullname, category, base)

    print("\n" + "="*50)
    print(f"  Resultado  : {result}")
    print(f"  Shortname  : {shortname}")
    print(f"  Fullname   : {fullname}")
    print(f"  Categoria  : {category}")
    print("="*50)


def run_batch(rows: list, dry_run: bool = False, step: bool = False):
    """
    Duplica múltiples aulas en una única sesión de browser.
    Cada elemento de `rows` debe tener: base, fullname, shortname, category.
    """
    from core.browser import get_browser
    from automations.categories.create_path import create_path

    total = len(rows)
    ok = 0
    skipped = 0
    errors = 0

    with get_browser(dry_run=dry_run, step=step) as browser:
        for i, row in enumerate(rows, 1):
            base      = str(row.get("base", "")).strip()
            fullname  = str(row.get("fullname", "")).strip()
            shortname = str(row.get("shortname", "")).strip()
            category  = str(row.get("category", "")).strip()

            print(f"\n{'─'*50}")
            print(f"[{i}/{total}] {fullname}  →  {shortname}")
            print(f"{'─'*50}")

            if not base or not fullname or not shortname or not category:
                print(f"  SKIP: fila incompleta (base={base!r}, fullname={fullname!r}, "
                      f"shortname={shortname!r}, category={category!r})")
                skipped += 1
                continue

            try:
                # 1. Verificar que el shortname no exista ya
                if shortname_exists(browser, shortname):
                    print(f"  SKIP: ya existe '{shortname}'")
                    skipped += 1
                    continue

                # 2. Resolver ID del curso base
                url_match = re.search(r"[?&]id=(\d+)", base)
                if url_match:
                    course_id = url_match.group(1)
                    logger.info(f"Curso base resuelto desde URL: id={course_id}")
                elif base.strip().isdigit():
                    course_id = base.strip()
                    logger.info(f"Curso base resuelto desde ID numérico: id={course_id}")
                else:
                    course_id = get_course_id(browser, base)
                    logger.info(f"Curso base '{base}' -> id={course_id}")

                # 3. Resolver o crear la categoría destino
                cat_id = create_path(browser, category)
                if cat_id == -1:
                    print(f"  [DRY-RUN] Categoría no resuelta")
                    ok += 1
                    continue

                # 4. Duplicar
                result = duplicate_course(
                    browser,
                    base_course_id=course_id,
                    fullname=fullname,
                    cat_id=cat_id,
                    shortname=shortname,
                )
                
                if result != "dry-run":
                    from core.database import log_aula
                    log_aula(shortname, fullname, category, base)
                    
                print(f"  OK: {result}")
                ok += 1

            except Exception as e:
                logger.error(f"Error en fila {i} ({shortname}): {e}")
                print(f"  ERROR: {e}")
                errors += 1

    print(f"\n{'='*50}")
    print(f"  Total   : {total}")
    print(f"  OK      : {ok}")
    print(f"  Saltados: {skipped}")
    print(f"  Errores : {errors}")
    print("="*50)
