# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Instalar dependencias
pip install -r requirements.txt
playwright install chromium

# Launcher interactivo (elige interfaz)
python menu.py

# CLI directa (todas las automatizaciones)
python run.py --help
python run.py users --csv archivo.csv [--dry-run] [--step]
python run.py categories create --path "A / B / C"
python run.py courses duplicate --base MODELO --fullname "Nombre" --category "Ruta" --sede FI --carrera "Ing. en Sistemas" --cohorte 2026 --materia "Programación 1"
python run.py courses duplicate-batch --json lote.json
python run.py enrollments --csv alumnos.csv --course SHORTNAME
python run.py normalize --input planilla.xlsx
python run.py verify-enrollments --course SHORTNAME --csv alumnos.csv
python run.py cleanup-db --days 30

# Interfaces individuales
python start_web.py [--port 5000] [--no-browser]
python start_telegram.py

# Tests
pytest
pytest tests/test_shortname.py          # un archivo específico
pytest tests/test_shortname.py::TestGenerateShortname::test_ejemplo_fi_sistemas  # un test
pytest --cov=automations --cov=core     # con cobertura
```

## Configuración

La configuración se carga en orden de prioridad: `.env` > `config.json`. Las claves obligatorias son `MOODLE_URL`, `MOODLE_USER`, `MOODLE_PASSWORD`. Se validan al inicio de cada automatización con `settings.validate()`.

`config.json` (en la raíz) persiste configuración editable desde la UI web (`/configuracion`). Incluye claves extendidas como `INSTITUTION_NAME`, `UNIDADES_ACADEMICAS` (lista), `AULAS_MODELO` (lista), `ADMIN_PASSWORD`. El módulo `core/config_store.py` gestiona este archivo.

## Arquitectura

### Tres interfaces, mismas automatizaciones

```
menu.py          ← Launcher: elige entre Web, Telegram o Terminal
start_web.py     ← Arranca Flask (interfaces/web/app.py)
start_telegram.py← Arranca el bot (interfaces/telegram/bot.py)
run.py           ← CLI Click; lo invocan tanto menu.py como la web (subprocess SSE)
```

Las tres interfaces **no ejecutan lógica directamente**. La web y el terminal invoca `run.py` como subprocess; el bot de Telegram también. Toda la lógica vive en `automations/`.

### Core

- **`core/browser.py`** — `MoodleBrowser` encapsula Playwright. Soporta `dry_run` (screenshot, sin submit) y `step` (confirmación interactiva). El context manager `get_browser()` hace login automático. Todos los módulos de automations lo usan.
- **`core/config.py`** — Dataclass `Settings` con `validate()`. Singleton `settings` importable desde cualquier módulo.
- **`core/config_store.py`** — Persistencia de `config.json`. Funciones `load()`, `save()`, `get(key, default)`.
- **`core/database.py`** — SQLite (`moodlepilot.db`). Tablas: `categorias`, `aulas`, `procesos`. Context manager `track_process(name)` registra inicio/fin/status de cada ejecución. Se inicializa al importar.
- **`core/permissions.py`** — Roles y permisos para la interfaz terminal. Persiste en `permissions.json`.

### Automations

Cada módulo expone una función `run(...)` que recibe los parámetros del CLI. El patrón estándar:

```python
def run(..., dry_run=False, step=False):
    with get_browser(dry_run=dry_run, step=step) as browser:
        # navegar Moodle con browser.page (Playwright)
        browser.submit_or_dryrun("#selector", "descripción")
```

Módulos relevantes:
- `automations/courses/shortname.py` — Generación de shortnames. `generate_shortname(sede, carrera, cohorte, materia, dpto, comision)` y `generate_shortname_from_fields(fullname, cohorte, sede, dpto, carrera)` para lotes. Formato: `SEDE_[DPTO_]CARRERA_COHORTE_MATERIA[_COMISION]`.
- `automations/courses/duplicate.py` — Duplicación individual y `run_batch(rows)` para lotes desde JSON.
- `automations/enrollments/verify.py` — Verificación de matrícula individual, masiva (`run_multi_batch`) y búsqueda inversa de aulas del alumno (`run_user_courses_batch`).
- `automations/planilla/` — Generación de planillas Excel (sin Playwright, solo pandas/openpyxl).

### Interfaz Web (Flask + SSE)

`interfaces/web/app.py`: cada automatización se lanza como subprocess de `run.py`. La salida se transmite en tiempo real vía Server-Sent Events (SSE). Los archivos subidos se guardan en `uploads/`. El diccionario `AUTOMATIONS` en `app.py` define los formularios de la UI genéricamente.

La ruta `/configuracion` permite editar `config.json` desde el navegador.

### Interfaz Telegram

`interfaces/telegram/bot.py`: usa `python-telegram-bot` v21 con `ConversationHandler`. Admins y roles se persisten en `telegram_admins.json` y `telegram_roles.json` (en la raíz).

## Estructura del proyecto

```
AutomatizacionesMoodle/
├── menu.py                        # Launcher interactivo (elige interfaz)
├── run.py                         # CLI Click — punto de entrada de todas las automatizaciones
├── start_web.py                   # Arranca Flask
├── start_telegram.py              # Arranca el bot de Telegram
├── gestor_app.py                  # Entry point para el ejecutable .exe (PyInstaller)
├── gestor_app.spec                # Spec de PyInstaller
├── construir_app.bat              # Script para compilar el .exe
│
├── core/
│   ├── browser.py                 # MoodleBrowser + get_browser() context manager (Playwright)
│   ├── config.py                  # Settings dataclass; singleton `settings`
│   ├── config_store.py            # Persistencia de config.json
│   ├── database.py                # SQLite: categorias, aulas, procesos; track_process()
│   ├── logger.py                  # Logger configurado por LOG_LEVEL
│   └── permissions.py             # Roles/permisos para la interfaz terminal
│
├── automations/
│   ├── categories/
│   │   └── create_path.py         # Crear árbol de categorías navegando Moodle
│   ├── courses/
│   │   ├── duplicate.py           # Duplicar aula (individual y run_batch para lotes)
│   │   └── shortname.py           # Generación de shortnames; generate_shortname / generate_shortname_from_fields
│   ├── enrollments/
│   │   ├── bulk_enroll.py         # Matriculación masiva desde CSV
│   │   └── verify.py              # Verificación de matrícula (individual, multi-aula, inversa)
│   ├── normalize/
│   │   └── excel_normalize.py     # Limpieza y validación de Excel (sin Playwright)
│   ├── planilla/
│   │   ├── courses.py             # Generación de planilla Excel de alta de aulas
│   │   └── participants.py        # Generación de planilla Excel de alta de participantes
│   └── users/
│       ├── bulk_create.py         # Alta masiva de usuarios desde CSV
│       └── schemas.py             # Validación de filas del CSV de usuarios
│
├── interfaces/
│   ├── web/
│   │   ├── app.py                 # Flask app; rutas SSE; dict AUTOMATIONS con definición de formularios
│   │   └── templates/
│   │       ├── base.html
│   │       ├── index.html
│   │       ├── configuracion.html
│   │       ├── duplicar_masivo.html
│   │       ├── matricular.html
│   │       ├── verificar_matricula.html
│   │       ├── planilla.html
│   │       ├── planilla_participantes.html
│   │       └── ...                # Un template por pantalla
│   └── telegram/
│       └── bot.py                 # Bot con ConversationHandler; admins en telegram_admins.json
│
├── tests/
│   ├── fixtures/                  # CSV y TXT de ejemplo para tests
│   ├── test_shortname.py          # Tests de generación de shortnames
│   └── test_schemas.py            # Tests de validación de schemas CSV
│
├── docs/
│   └── architecture.md
├── requirements.txt
├── pyproject.toml                 # Configuración de pytest y herramientas
├── Dockerfile
└── docker-compose.yml
```

## Archivos generados en runtime

| Archivo/carpeta | Contenido |
|---|---|
| `moodlepilot.db` | SQLite con historial de procesos, aulas y categorías |
| `config.json` | Configuración persistida desde la UI |
| `uploads/` | Archivos CSV/Excel subidos por la web o Telegram |
| `screenshots/` | Capturas de pantalla en modo dry-run |
| `logs/` | Logs de ejecución |
| `permissions.json` | Roles y permisos para la interfaz terminal |
| `telegram_admins.json` | IDs de chat admins del bot |
| `telegram_roles.json` | Roles de usuarios del bot |
