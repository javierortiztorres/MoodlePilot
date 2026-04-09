# MoodlePilot

Herramienta de automatización de tareas administrativas para **cualquier instancia de Moodle**, diseñada para instituciones que no tienen acceso a la API REST ni a funciones de carga masiva nativa.

Toda la interacción con Moodle se realiza mediante **automatización del navegador** (Playwright), navegando los formularios exactamente como lo haría un administrador humano. Sin plugins, sin configuración especial en el servidor.

---

## ¿Para quién es?

Para administradores de Moodle que necesitan:

- Crear cientos de usuarios de una sola vez
- Duplicar aulas modelo para cada nueva cohorte
- Matricular alumnos en masa desde un Excel
- Verificar si los alumnos están correctamente matriculados
- Hacerlo todo desde una interfaz web simple, un bot de Telegram, o la línea de comandos

---

## Automatizaciones disponibles

| Automatización | Descripción |
|---|---|
| **Alta masiva de usuarios** | Crea o actualiza usuarios desde un CSV (DNI, nombre, apellido, mail) |
| **Crear árbol de categorías** | Crea jerarquías del tipo `Facultad / Año / Cuatrimestre` |
| **Duplicar aulas** | Copia un aula modelo a una categoría destino, con shortname generado automáticamente |
| **Duplicar en lote** | Duplica múltiples aulas en una sola sesión de navegador desde un Excel |
| **Matriculación masiva** | Matricula alumnos en una o varias aulas desde CSV o tabla pegada de Excel |
| **Verificar matrícula** | Confirma si los alumnos están matriculados; exporta matriz Excel con semáforo verde/rojo |
| **Verificar existencia de usuarios** | Comprueba si los usuarios existen en Moodle antes de matricular |
| **Aulas del alumno** | Búsqueda inversa: dado un alumno, lista en qué aulas está inscripto |
| **Normalizar planillas Excel** | Limpia y valida un Excel (mayúsculas, DNI sin puntos, emails) antes del procesamiento |
| **Planilla de alta de aulas** | Genera el Excel de alta de aulas en el formato del proveedor |
| **Planilla de alta de participantes** | Genera el Excel de matriculación masiva para entregar al área de sistemas |

---

## Interfaces

MoodlePilot ofrece cuatro formas de uso según el perfil del operador:

### 🌐 Interfaz web (recomendada)
Panel en el navegador con formularios, salida en tiempo real y descarga de resultados. Incluye sistema de roles y permisos para restringir acceso a operadores no administradores.

```bash
python start_web.py
# Abre http://127.0.0.1:5000
```

### ✈️ Bot de Telegram
Controlá las automatizaciones desde tu teléfono o cualquier PC con Telegram.

```bash
python start_telegram.py   # requiere TELEGRAM_TOKEN en .env
```

### 💻 Terminal interactivo
Menú guiado en la consola, sin necesidad de navegador web.

```bash
python menu.py
```

### 🖥️ Gestor portable (.exe)
GUI de escritorio compilada con PyInstaller. No requiere Python instalado. Ideal para operadores no técnicos en Windows.

```
dist/gestor_app.exe
```

---

## Requisitos

- Python 3.11+
- Chromium (instalado por Playwright)
- Acceso de administrador a tu Moodle (no se requiere API REST)

---

## Instalación

```bash
# 1. Clonar el repositorio
git clone https://github.com/tu-usuario/moodlepilot.git
cd moodlepilot

# 2. Instalar dependencias
pip install -r requirements.txt
playwright install chromium

# 3. Configurar credenciales
cp .env.example .env
# Editar .env con la URL y credenciales de tu Moodle
```

---

## Configuración

### Opción A — archivo `.env`
Recomendado para uso local y despliegues Docker:

```env
MOODLE_URL=https://moodle.miinstitucion.edu
MOODLE_USER=admin
MOODLE_PASSWORD=tu_contraseña
```

### Opción B — pantalla web
Iniciá la interfaz web, ingresá como administrador y accedé a **Configuración** desde el menú. Podés configurar la conexión, el nombre de tu institución, las unidades académicas y las aulas modelo predefinidas sin tocar ningún archivo.

### Variables de entorno disponibles

| Variable | Descripción | Requerida |
|---|---|---|
| `MOODLE_URL` | URL base de tu Moodle, sin barra final | Sí |
| `MOODLE_USER` | Usuario administrador | Sí |
| `MOODLE_PASSWORD` | Contraseña | Sí |
| `ADMIN_PASSWORD` | Contraseña de la UI web (default: `admin123`) | No |
| `TELEGRAM_TOKEN` | Token del bot, obtenido con @BotFather | No |
| `HEADLESS` | `true` = sin ventana de navegador | No |
| `SLOW_MO` | Milisegundos entre acciones (default: `300`) | No |
| `CHROMIUM_NO_SANDBOX` | `true` en Docker o servidores Linux | No |
| `LOG_LEVEL` | `INFO` / `DEBUG` / `WARNING` | No |

---

## Uso rápido — CLI

```bash
# Alta masiva de usuarios
python run.py users --csv alumnos.csv --dry-run   # simula sin enviar
python run.py users --csv alumnos.csv             # ejecuta

# Crear categorías
python run.py categories create --path "Facultad / Carrera / 2024"
python run.py categories create --file rutas.txt  # múltiples rutas

# Duplicar un aula (shortname explícito)
python run.py courses duplicate \
  --base MODELO_BASE \
  --fullname "Programación I — Cohorte 2024" \
  --category "Facultad / Sistemas / 2024" \
  --shortname FAC_IS_2024_PRO1_A

# Duplicar un aula (shortname generado automáticamente)
python run.py courses duplicate \
  --base MODELO_BASE \
  --fullname "Programación I — Cohorte 2024" \
  --category "Facultad / Sistemas / 2024" \
  --sede FAC --carrera "Ingeniería en Sistemas" \
  --cohorte 2024 --materia "Programación I" --comision A

# Duplicar múltiples aulas desde JSON
python run.py courses duplicate-batch --json lote.json

# Matricular alumnos
python run.py enrollments --csv alumnos.csv --course FAC_IS_2024_PRO1_A

# Verificar matrícula
python run.py verify-enrollments --course FAC_IS_2024_PRO1_A --csv alumnos.csv

# Ver todos los comandos disponibles
python run.py --help
```

### Modos de ejecución

Todos los comandos que interactúan con Moodle aceptan:

| Flag | Comportamiento |
|---|---|
| `--dry-run` | Rellena los formularios pero **no hace submit**. Guarda screenshots en `screenshots/`. |
| `--step` | Pausa antes de cada acción y pide confirmación `[s/n/q]`. |
| *(ninguno)* | Ejecución automática completa. |

---

## Formato de los CSVs

### Usuarios (`users`)
```csv
dni,nombre,apellido,mail,password
12345678,Juan,Pérez,juan.perez@miinstitución.edu,
87654321,María,García,maria.garcia@miinstitución.edu,ClaveManual1!
```
> La columna `password` es opcional. Si está vacía, se usa el DNI como contraseña inicial.

### Alumnos para matriculación (`enrollments`)
```csv
mail,username
juan.perez@miinstitucion.edu,12345678
maria.garcia@miinstitucion.edu,87654321
```
> Se acepta `mail`, `username` o `dni`. La búsqueda se intenta en ese orden.

---

## Docker

```bash
cp .env.example .env
# Completar .env con tus credenciales

docker compose up -d          # levanta web + telegram
docker compose logs -f web    # ver logs de la web
docker compose down           # bajar
```

El servicio `web` queda disponible en `http://localhost:5000`.  
El servicio `telegram` se inicia solo si `TELEGRAM_TOKEN` está configurado.

---

## Restricción de diseño

MoodlePilot está pensado para entornos donde el administrador tiene **permisos limitados**: sin acceso a `course/management.php`, sin API REST habilitada, sin plugins de carga masiva. Todo se hace navegando los formularios estándar de Moodle, igual que haría un humano.

Si tu institución tiene acceso a la API REST de Moodle, existen herramientas más directas para estas tareas.

---

## Tests

```bash
pytest                          # todos los tests
pytest tests/test_shortname.py  # solo generación de shortnames
pytest --cov=automations        # con cobertura
```

---

## Licencia

GNU Affero General Public License v3.0 — ver [LICENSE](LICENSE).

Al ser AGPL, si modificás y distribuís este software (incluso como servicio web), debés publicar el código fuente de tus modificaciones bajo la misma licencia.
