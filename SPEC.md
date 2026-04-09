# MoodlePilot — Especificación Técnica

**Versión:** 1.2  
**Fecha:** 2026-04-09  
**Licencia:** GNU AGPL v3  

---

## 1. Descripción general

MoodlePilot es una herramienta de automatización de tareas administrativas en plataformas Moodle. Está diseñada para instituciones educativas que cuentan con un rol de administrador limitado, sin acceso a la API REST ni a las funciones de carga masiva nativa de Moodle.

Toda la interacción con Moodle se realiza mediante **automatización de navegador** (Playwright), navegando formularios web exactamente como lo haría un administrador humano.

---

## 2. Motivación y restricciones de diseño

| Restricción | Implicación de diseño |
|---|---|
| Sin API REST de Moodle | Playwright navega formularios HTML |
| Sin acceso a `course/management.php` | Búsqueda vía `/course/search.php` + `/backup/copy.php` |
| Sin plugins ni carga masiva web | Operaciones una a una, formulario por formulario |
| Rol de admin limitado | Toda ruta crítica tiene alternativa sin `management.php` |

---

## 3. Stack tecnológico

| Componente | Tecnología |
|---|---|
| Automatización web | Python 3.13 + Playwright (sync API) |
| CLI | Click |
| Procesamiento de datos | Pandas + openpyxl |
| Interfaz web | Flask + SSE (Server-Sent Events) |
| Bot Telegram | python-telegram-bot v21+ |
| GUI de escritorio | Tkinter (compilable a .exe con PyInstaller) |
| Configuración | `.env` + `python-dotenv` + `config.json` |
| Contenerización | Docker + docker-compose |

---

## 4. Arquitectura

```
moodlepilot/
├── menu.py                # Launcher interactivo: elige entre Web, Telegram, Terminal o Gestor
├── run.py                 # CLI entry point (Click) — invocado por todas las interfaces
├── start_web.py           # Arranca Flask
├── start_telegram.py      # Arranca bot (sys.exit(0) si no hay TELEGRAM_TOKEN)
├── gestor_app.py          # GUI Tkinter portable (compilada a .exe con PyInstaller)
│
├── core/
│   ├── config.py          # Settings desde .env > config.json (MOODLE_URL, etc.)
│   ├── config_store.py    # Persistencia de config.json (load/save/get)
│   ├── browser.py         # MoodleBrowser: Playwright wrapper con dry_run / step
│   ├── logger.py          # Logger centralizado
│   ├── database.py        # Registro de procesos en SQLite (moodlepilot.db)
│   └── permissions.py     # Control de acceso por roles (permissions.json)
│
├── automations/
│   ├── users/
│   │   ├── bulk_create.py # Alta masiva de usuarios
│   │   └── schemas.py     # Normalización: DNI, Apellido, Nombre
│   ├── categories/
│   │   └── create_path.py # Crear árbol de categorías
│   ├── courses/
│   │   ├── duplicate.py   # Duplicar aulas (individual y en lote)
│   │   └── shortname.py   # Generación automática de shortname
│   ├── enrollments/
│   │   ├── bulk_enroll.py # Matriculación masiva
│   │   └── verify.py      # Verificación de matrícula, existencia de usuario y aulas del alumno
│   ├── normalize/
│   │   └── excel_normalize.py  # Normalización de planillas Excel
│   └── planilla/
│       ├── courses.py     # Generación Excel alta de aulas
│       └── participants.py # Generación Excel alta de participantes
│
├── interfaces/
│   ├── web/
│   │   ├── app.py         # Flask app con todas las rutas
│   │   └── templates/     # Jinja2 templates (Bootstrap 5)
│   └── telegram/
│       └── bot.py         # Bot Telegram con ConversationHandler (27+ estados)
```

### Flujo de ejecución

```
Usuario → Web UI / Telegram / CLI terminal / Gestor GUI
                    ↓
              run.py (Click)
                    ↓
         automations/<módulo>/
                    ↓
         core/browser.py → Playwright → Moodle (formularios HTML)
```

Web, Telegram y el Gestor Tkinter **no ejecutan lógica de automatización directamente**: lanzan `run.py` como subprocess (web y Telegram) o importan las funciones `run()` directamente (Gestor Tkinter).

### Comunicación en tiempo real (Web)

```
POST /execute/<id>  →  job_id
GET  /stream/<job_id>  →  SSE (líneas de stdout del subproceso)
```

El proceso hijo (`subprocess.Popen`) emite líneas por stdout. Flask las re-emite como eventos SSE. El JS del cliente actualiza la UI en tiempo real. Para operaciones multi-aula (matriculación batch), se usa `_run_jobs_seq` que encadena múltiples comandos en un solo stream.

---

## 5. Automatizaciones implementadas

### 5.1 Alta masiva de usuarios
- **CLI:** `run.py users --csv <path> [--dry-run]`
- **Web:** `/usuarios`
- **Entrada:** CSV con columnas `dni, apellido, nombre, mail, password`
- **Proceso:** Navegación formulario `/user/editadvanced.php` (crear o actualizar)
- **Salida stdout:** `USUARIO_STATUS:{username}:{resultado}` (`creado` / `actualizado`)
- **Detalle técnico:** Widget `passwordunmask` requiere click en `[data-passwordunmask="edit"]` antes de `fill()`

### 5.2 Crear árbol de categorías
- **CLI:** `run.py categories create --path "A / B / C" [--file rutas.txt]`
- **Web:** `/categorias`
- **Entrada:** Ruta tipo `Nivel1 / Nivel2 / Nivel3` (o archivo .txt con múltiples rutas)

### 5.3 Duplicar aulas
- **CLI:** `run.py courses duplicate --base <sn|id|url> --fullname ... --category ...`
- **CLI lote:** `run.py courses duplicate-batch --json lote.json`
- **Web:** `/duplicar-masivo` (lote con generación de shortname desde contexto)
- **Shortname:** Explícito O generado desde `sede + carrera + cohorte + materia`
  - `generate_shortname()`: formato `SEDE_[DPTO_]CARRERA_COHORTE_MATERIA[_COMISION]`
  - `generate_shortname_from_fields()`: para lotes sin shortname explícito, usa nombre del aula → `SEDE_[DPTO_]COHORTE_[CARRERA_]AULA`
- **Búsqueda de curso base:** `/course/search.php` + verificación en `/backup/copy.php?id=N`

### 5.4 Matriculación masiva
- **CLI:** `run.py enrollments --csv <path> --course <sn|id|url> --role <rol>`
- **Web:** `/matricular` (soporta tabla dinámica con aula por fila, agrupación y ejecución secuencial)
- **Búsqueda de usuario:** mail (primario) → username → DNI
- **Salida stdout:** `MATRICULA_STATUS:{sid}:{resultado}`

### 5.5 Verificar matrícula
- **CLI:** `run.py verify-enrollments --course <ref> [--identifier <id>|--csv <path>]`
- **CLI multi-aula:** `run.py verify-enrollments-multi --json <path> [--results <path>]`
- **CLI existencia de usuarios:** `run.py check-users --json <path>`
- **CLI aulas del alumno:** `run.py user-courses --json <path> [--results <path>] [--year 2026]`
- **Web:** `/verificar-matricula` (modos: individual, un aula con lista, multi-aula batch, existencia de usuarios, aulas del alumno)
- **Exportación:** Excel con semáforo verde/rojo por alumno × aula (generado en `app.py`)

### 5.6 Normalizar planillas Excel
- **CLI:** `run.py normalize --input <path>`
- **Detecta tipo:** usuarios (tiene DNI) o aulas (tiene fullname + shortname)
- **Salida:** `<nombre>_normalizado.xlsx` con hojas Normalizado / Errores / Metadatos

### 5.7 Crear planilla de alta de aulas (Excel)
- **CLI:** `run.py planilla courses [opciones]`
- **Web:** `/planilla`
- **Entrada:** UA, cohorte, aula modelo, lista de cursos
- **Salida:** Excel con formato proveedor (metadatos, subheader combinado, estilos)
- **UAs y aulas modelo:** se leen desde `config.json` (`UNIDADES_ACADEMICAS`, `AULAS_MODELO`)

### 5.8 Crear planilla de alta de participantes (Excel)
- **Web:** `/planilla-participantes`
- **Entrada:** función/rol, ruta de categoría, lista de aulas, lista de participantes
- **Salida:** Excel con columnas Moodle, cross-product participante × aula
- **Transformaciones:** DNI sin puntos/guiones, Apellido UPPERCASE, Nombre Title Case, shortname UPPERCASE

---

## 6. Configuración

### 6.1 Prioridad de configuración

`.env` tiene **precedencia** sobre `config.json`. Flujo en `core/config.py`:

```
os.getenv(key) → config_store.get(key) → default
```

Esto permite que los despliegues Docker usen variables de entorno, mientras que las instalaciones locales usen `config.json` (editable desde la UI web).

### 6.2 Variables / claves de configuración

| Clave | Descripción | Requerida |
|---|---|---|
| `MOODLE_URL` | URL base de la instancia Moodle | Sí |
| `MOODLE_USER` | Usuario administrador | Sí |
| `MOODLE_PASSWORD` | Contraseña del administrador | Sí |
| `ADMIN_PASSWORD` | Contraseña de la UI web (default: `admin123`) | No |
| `TELEGRAM_TOKEN` | Token del bot de Telegram | No |
| `HEADLESS` | Ejecutar navegador sin ventana (`true`/`false`) | No |
| `SLOW_MO` | Delay entre acciones en ms (default: `300`) | No |
| `CHROMIUM_NO_SANDBOX` | Modo sin sandbox para Docker (`true`/`false`) | No |
| `LOG_LEVEL` | Nivel de log (`INFO`, `DEBUG`, `WARNING`) | No |
| `INSTITUTION_NAME` | Nombre de la institución (aparece en el header web) | No |
| `UNIDADES_ACADEMICAS` | Lista de UAs para planilla de aulas | No |
| `AULAS_MODELO` | Lista de aulas modelo predefinidas `[{shortname, path, fullname}]` | No |

### 6.3 Pantalla de configuración web

**Rutas Flask:**
- `GET /configuracion` — muestra el formulario (requiere rol admin)
- `POST /configuracion` — guarda los valores en `config.json`
- `POST /configuracion/test` — intenta login en Moodle y responde JSON `{ok, message}`

**Campos expuestos:** todos los de la tabla anterior excepto `TELEGRAM_TOKEN`.

---

## 7. Interfaces de usuario

### 7.1 Web (Flask — puerto 5000)

| Ruta | Descripción |
|---|---|
| `/` | Panel de control con tarjetas por automatización |
| `/login` | Login con contraseña (sesión Flask) |
| `/logout` | Cierra sesión |
| `/usuarios` | Alta masiva de usuarios (tabla dinámica) |
| `/matricular` | Matriculación con tabla dinámica y SSE |
| `/categorias` | Crear árbol de categorías |
| `/duplicar-masivo` | Duplicación en lote con shortname generado desde contexto |
| `/verificar-matricula` | Verificación de matrícula, existencia de usuarios y aulas del alumno |
| `/planilla` | Generación de planilla de aulas |
| `/planilla-participantes` | Generación de planilla de participantes |
| `/automation/<id>` | Formularios genéricos para automatizaciones estándar |
| `/permisos` | Gestión de roles y permisos (solo admin) |
| `/configuracion` | Configuración de conexión Moodle y parámetros del sistema (solo admin) |
| `/download` | Descarga de archivos generados desde `uploads/` |
| `/stream/<job_id>` | SSE: stream de salida de un proceso en ejecución |
| `/admin/cleanup-uploads` | Limpia archivos temporales de `uploads/` (POST, solo admin) |

### 7.2 Telegram

- ConversationHandler con 27+ estados
- Flujos: usuarios, categorías, duplicar, matricular, planillas
- `start_telegram.py` sale silenciosamente si no hay `TELEGRAM_TOKEN`
- Admins: `telegram_admins.json`; roles: `telegram_roles.json`

### 7.3 CLI

- Entry point: `run.py` (Click)
- Subcomandos: `users`, `categories create`, `courses duplicate`, `courses duplicate-batch`, `enrollments`, `normalize`, `planilla courses`, `verify-enrollments`, `verify-enrollments-multi`, `check-users`, `user-courses`, `cleanup-db`, `cleanup-uploads`
- Flags transversales: `--dry-run`, `--step`

### 7.4 Gestor GUI (Tkinter / .exe)

- Entry point: `gestor_app.py` — compilado a `dist/gestor_app.exe` con PyInstaller (`gestor_app.spec`)
- Pestañas: Configuración, Duplicar Aulas, Matricular Alumnos, Verificar Matrícula
- Acepta datos pegados desde Excel (TSV) o cargados desde CSV
- Guarda credenciales en `gestor_config.json` (independiente de `config.json`)
- Redirige stdout al widget de consola integrado

---

## 8. Roles y permisos (Web)

- Roles definidos en `permissions.json`, editables desde `/permisos`
- El rol `admin` tiene acceso total; otros roles tienen permisos granulares por automatización
- La sesión Flask guarda el rol en `session["rol"]`
- `menu.py` (terminal) también implementa roles con contraseña para `admin`

---

## 9. Detalles técnicos Moodle

| Situación | Solución |
|---|---|
| Widget `passwordunmask` en formulario de usuario | Click en `[data-passwordunmask="edit"]` antes de `fill("#id_newpassword", ...)` |
| Autocomplete select `#id_category` (copy.php) | Setear valor via JS + `dispatchEvent('change')` (está oculto por aria-hidden) |
| Buscar curso sin `management.php` | `/course/search.php?search={shortname}` → lista de IDs → verificar en `/backup/copy.php?id=N` |
| Modal de matriculación (selectores variables) | Múltiples selectores con fallback + screenshots automáticos en `screenshots/` |
| `management.php` bloqueado (ERR_ABORTED) | Nunca usar este endpoint; usar flujo alternativo |

---

## 10. Pendientes y limitaciones conocidas

| Ítem | Estado |
|---|---|
| Pantalla de configuración web | ✅ Implementada (`/configuracion`) |
| Generalización UAs / aulas modelo | ✅ Implementada (desde `config.json`) |
| Licencia AGPL-3.0 | ✅ Implementada (`LICENSE` + headers SPDX) |
| Gestor GUI portable (.exe) | ✅ Implementado (`gestor_app.py`) |
| Selectores del modal de matriculación | Pendiente validar contra Moodle real |
| Pruebas de duplicación en producción | Ajustado pero sin validar en producción |
| Tests de integración con Moodle real | No implementados (requieren acceso) |
| Rate limiting / reintentos en Playwright | No implementado |
| Tests unitarios para verify.py y bulk_enroll.py | No implementados |
