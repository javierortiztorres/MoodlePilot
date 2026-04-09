# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automatización 2: Crear árbol de categorías por ruta en Moodle"""
import unicodedata
from core.browser import MoodleBrowser
from core.logger import get_logger
from core.config import settings


def _norm(texto: str) -> str:
    """Normaliza a minúsculas sin tildes para comparaciones flexibles."""
    normalizado = unicodedata.normalize("NFD", texto.lower()).encode("ascii", "ignore").decode("ascii")
    return " ".join(normalizado.split())

logger = get_logger("categories.create_path")


def _cargar_categorias(browser: MoodleBrowser, category_id: int = 0) -> list[dict]:
    """
    Carga las subcategorías visibles bajo category_id usando course/index.php.
    Retorna lista de {id, name}.
    """
    base = settings.moodle_url.rstrip("/")
    if category_id == 0:
        url = f"{base}/course/index.php"
    else:
        url = f"{base}/course/index.php?categoryid={category_id}"
    browser.page.goto(url)
    browser.page.wait_for_load_state("networkidle")

    cats = browser.page.evaluate("""() => {
        const links = document.querySelectorAll('a[href*="course/index.php?categoryid="]');
        const seen = new Set();
        const result = [];
        for (const a of links) {
            const m = a.href.match(/categoryid=(\d+)/);
            if (!m) continue;
            const id = parseInt(m[1]);
            const name = a.textContent.trim();
            if (id && name && !seen.has(id)) {
                seen.add(id);
                result.push({id, name});
            }
        }
        return result;
    }""")
    logger.debug(f"Categorias cargadas bajo parent_id={category_id}: {[(c['id'], c['name']) for c in cats]}")
    return cats


def _buscar_categoria(browser: MoodleBrowser, nombre: str, parent_id: int) -> int | None:
    """
    Busca una categoría por nombre exacto (case-insensitive) bajo el parent dado.
    Retorna el ID si existe, None si no.
    """
    cats = _cargar_categorias(browser, parent_id)
    nombre_norm = _norm(nombre)
    for cat in cats:
        if _norm(cat["name"]) == nombre_norm:
            return cat["id"]
    return None


def _crear_categoria(browser: MoodleBrowser, nombre: str, parent_id: int) -> int:
    """
    Navega al formulario y crea la categoría bajo el parent dado.
    Retorna el ID de la categoría creada, o -1 en dry-run.
    """
    base = settings.moodle_url.rstrip("/")
    url = f"{base}/course/editcategory.php?parent={parent_id}"
    browser.page.goto(url)
    browser.page.wait_for_load_state("networkidle")

    # Detectar redirección a página de error (permisos insuficientes)
    current_url = browser.page.url
    if "editcategory.php" not in current_url:
        raise PermissionError(
            f"No se pudo acceder a editcategory.php (redirigido a: {current_url}). "
            "Verificar permisos para crear categorías."
        )

    try:
        browser.page.wait_for_selector("#id_name", timeout=15000)
    except Exception:
        raise PermissionError(
            f"El formulario de categoria no cargó en {url}. "
            "Posible falta de permisos para crear categorías aquí."
        )

    browser.page.fill("#id_name", nombre)

    submitted = browser.submit_or_dryrun(
        "#id_submitbutton",
        f"crear categoria '{nombre}' (parent_id={parent_id})"
    )

    if not submitted:
        return -1  # dry-run

    # Después del submit Moodle redirige a management.php?categoryid={nuevo_id}
    browser.page.wait_for_load_state("networkidle")
    import re
    m = re.search(r"categoryid=(\d+)", browser.page.url)
    if m:
        cat_id = int(m.group(1))
        logger.info(f"Categoria creada: '{nombre}' (id={cat_id})")
        return cat_id

    raise RuntimeError(f"No se pudo obtener el ID de la categoria creada '{nombre}'")


def get_or_create_category(browser: MoodleBrowser, nombre: str, parent_id: int = 0) -> int:
    """
    Busca la categoría por nombre bajo el parent. Si no existe la crea.
    Retorna el ID de la categoría (o -1 en dry-run).
    """
    existing_id = _buscar_categoria(browser, nombre, parent_id)
    if existing_id is not None:
        logger.info(f"Categoria ya existe: '{nombre}' (id={existing_id})")
        return existing_id

    logger.info(f"Categoria no encontrada, creando: '{nombre}' bajo parent_id={parent_id}")
    return _crear_categoria(browser, nombre, parent_id)


def create_path(browser: MoodleBrowser, path: str) -> int:
    """
    Crea todas las categorías de la ruta si no existen.
    Formato: 'Raiz / Subcategoria / Sub-sub'
    Separador: ' / ' (barra con espacios).
    Retorna el ID de la categoría hoja (o -1 en dry-run).
    """
    partes = [p.strip() for p in path.split("/") if p.strip()]
    if not partes:
        raise ValueError(f"Ruta vacía: '{path}'")

    logger.info(f"Procesando ruta: {' > '.join(partes)}")
    parent_id = 0
    for parte in partes:
        cat_id = get_or_create_category(browser, parte, parent_id)
        if cat_id == -1:
            logger.info(f"[DRY-RUN] Ruta '{path}' no ejecutada completamente")
            return -1
        parent_id = cat_id

    logger.info(f"Ruta completa. Categoria hoja id={parent_id}")
    return parent_id


def run_from_file(filepath: str, dry_run: bool = False, step: bool = False):
    """Procesa múltiples rutas desde archivo de texto (una por línea)."""
    from core.browser import get_browser
    from pathlib import Path

    lines = Path(filepath).read_text(encoding="utf-8").splitlines()
    paths = [l.strip() for l in lines if l.strip() and not l.startswith("#")]
    logger.info(f"Archivo cargado: {len(paths)} rutas")

    resultados = []
    with get_browser(dry_run=dry_run, step=step) as browser:
        for i, path in enumerate(paths, 1):
            logger.info(f"[{i}/{len(paths)}] {path}")
            try:
                cat_id = create_path(browser, path)
                resultados.append((path, cat_id, None))
            except Exception as e:
                logger.error(f"Error en ruta '{path}': {e}")
                resultados.append((path, None, str(e)))

    print("\n" + "="*50)
    print("  RESUMEN — Creacion de categorias")
    for path, cat_id, error in resultados:
        if error:
            status = f"ERROR: {error}"
        elif cat_id == -1:
            status = "dry-run"
        else:
            status = f"id={cat_id}"
        print(f"  {path} -> {status}")
    print("="*50)


def run(path: str = None, filepath: str = None, dry_run: bool = False, step: bool = False):
    """Punto de entrada. Acepta --path (ruta única) o --file (archivo de rutas)."""
    if filepath:
        run_from_file(filepath, dry_run=dry_run, step=step)
    elif path:
        from core.browser import get_browser
        with get_browser(dry_run=dry_run, step=step) as browser:
            cat_id = create_path(browser, path)
        if cat_id > 0:
            print(f"\nCategoria hoja creada/encontrada: id={cat_id}")
        elif cat_id == -1:
            print("\n[DRY-RUN] Ruta procesada sin cambios reales")
    else:
        raise ValueError("Debes proveer --path o --file")
