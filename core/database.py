# SPDX-License-Identifier: AGPL-3.0-or-later
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from core.logger import get_logger

logger = get_logger("database")
BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "moodlepilot.db"

def init_db():
    """Inicializa la base de datos solo con tablas estructurales (sin usuarios)."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        
        # Tabla de categorías
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS categorias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ruta TEXT NOT NULL,
                moodle_id INTEGER,
                creado_el TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Tabla de aulas (cursos)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS aulas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shortname TEXT NOT NULL UNIQUE,
                fullname TEXT NOT NULL,
                categoria TEXT NOT NULL,
                base_course TEXT NOT NULL,
                creado_el TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Tabla de procesos ejecutados
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS procesos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                automation TEXT NOT NULL,
                status TEXT NOT NULL,
                inicio TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                fin TIMESTAMP
            )
        """)
        conn.commit()

def log_aula(shortname: str, fullname: str, categoria: str, base_course: str):
    """Guarda el registro de un aula duplicada."""
    with sqlite3.connect(DB_PATH) as conn:
        # Usamos INSERT OR IGNORE por si se relanza un batch y el shortname ya estaba registrado
        conn.execute("""
            INSERT OR IGNORE INTO aulas (shortname, fullname, categoria, base_course) 
            VALUES (?, ?, ?, ?)
        """, (shortname, fullname, categoria, base_course))
        
def log_categoria(ruta: str, moodle_id: int):
    """Guarda el registro de una categoría creada o resuelta."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("INSERT INTO categorias (ruta, moodle_id) VALUES (?, ?)", (ruta, moodle_id))

def start_process(automation: str) -> int:
    """Registra el inicio de una automatización."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("INSERT INTO procesos (automation, status) VALUES (?, ?)", (automation, "running"))
        conn.commit()
        return cursor.lastrowid

def end_process(process_id: int, status: str):
    """Registra el fin de una automatización y su estado final."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE procesos SET status = ?, fin = CURRENT_TIMESTAMP WHERE id = ?", (status, process_id))
        conn.commit()

@contextmanager
def track_process(automation_name: str):
    """Context manager para envolver la ejecución de una automatización y registrarla."""
    process_id = start_process(automation_name)
    status = "error"
    try:
        yield
        status = "success"
    except Exception as e:
        status = "error"
        logger.error(f"Error en proceso {process_id} ({automation_name}): {e}")
        raise
    finally:
        end_process(process_id, status)

def cleanup_old_processes(days: int = 30) -> int:
    """Elimina los procesos más antiguos que la cantidad de días especificada."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM procesos WHERE inicio < datetime('now', ?)",
            (f'-{days} days',)
        )
        conn.commit()
        deleted = cursor.rowcount
        logger.info(f"Limpieza de BD: {deleted} procesos eliminados (>{days} días).")
        return deleted

# Inicializar el esquema automáticamente al importar el módulo
init_db()