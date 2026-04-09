#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Punto de entrada principal de MoodlePilot — elige la interfaz a usar"""
import sys
import io
import subprocess
import threading
import webbrowser
import os

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt, Confirm
from rich import box
from core.permissions import load_permissions, save_permissions

console = Console()

TITULO = "[bold blue]MoodlePilot[/bold blue] — [dim]Automatizaciones para Moodle[/dim]"


def mostrar_launcher():
    console.clear()
    console.print()
    console.print(Panel(TITULO, expand=False, border_style="blue"))
    console.print()

    tabla = Table(box=box.ROUNDED, show_header=True,
                  header_style="bold white on dark_blue",
                  border_style="blue", expand=False, min_width=62)
    tabla.add_column("#", style="bold", width=3, justify="center")
    tabla.add_column("Interfaz", style="bold", min_width=20)
    tabla.add_column("Descripción", style="dim", min_width=38)

    tabla.add_row(
        "[cyan]1[/cyan]",
        "🌐  [cyan]Interfaz Web[/cyan]",
        "Panel en el navegador — formularios y salida en vivo",
    )
    tabla.add_row(
        "[green]2[/green]",
        "✈️   [green]Bot de Telegram[/green]",
        "Controlá el bot desde tu celular o PC",
    )
    tabla.add_row(
        "[yellow]3[/yellow]",
        "💻  [yellow]Menú en terminal[/yellow]",
        "Panel interactivo en la consola (sin browser)",
    )
    tabla.add_row("", "", "")
    tabla.add_row("[dim]0[/dim]", "[dim]  Salir[/dim]", "[dim]Cerrar[/dim]")

    console.print(tabla)
    console.print()


# ── Interfaz terminal (menú original) ────────────────────────────────────────

from rich.text import Text

OPCIONES_TERMINAL = [
    {"id": "1", "nombre": "Alta masiva de usuarios",    "descripcion": "Crea usuarios en Moodle desde un archivo CSV",           "icono": "👤", "color": "cyan"},
    {"id": "2", "nombre": "Crear categorías",           "descripcion": "Crea el árbol de categorías (A / B / C)",                "icono": "📁", "color": "green"},
    {"id": "3", "nombre": "Duplicar aula",              "descripcion": "Copia un aula modelo con nombre corto generado",         "icono": "📋", "color": "yellow"},
    {"id": "4", "nombre": "Matricular usuarios",        "descripcion": "Matricula usuarios en un aula desde un archivo CSV",     "icono": "📝", "color": "magenta"},
    {"id": "5", "nombre": "Normalizar planilla Excel",  "descripcion": "Limpia y valida un Excel antes del procesamiento",       "icono": "✅", "color": "bright_green"},
]


def mostrar_menu_terminal(rol="admin"):
    console.clear()
    console.print()
    console.print(Panel(TITULO, expand=False, border_style="blue"))
    console.print()

    tabla = Table(box=box.ROUNDED, show_header=True,
                  header_style="bold white on dark_blue",
                  border_style="blue", expand=False, min_width=65)
    tabla.add_column("#",              style="bold",  width=3,  justify="center")
    tabla.add_column("Automatización", style="bold",  min_width=28)
    tabla.add_column("Descripción",    style="dim",   min_width=44)

    perms = load_permissions()
    opciones_validas = []

    for op in OPCIONES_TERMINAL:
        mis_permisos = perms.get(rol, {})
        if rol == "admin" or mis_permisos.get(op["id"], False):
            opciones_validas.append(op)
            tabla.add_row(
                f"[{op['color']}]{op['id']}[/{op['color']}]",
                f"{op['icono']}  [{op['color']}]{op['nombre']}[/{op['color']}]",
                op["descripcion"],
            )

    if rol == "admin":
        tabla.add_row("[cyan]C[/cyan]", "⚙️  [cyan]Configurar Roles y Permisos[/cyan]", "Ajustar o crear nuevos roles de usuario")

    tabla.add_row("", "", "")
    tabla.add_row("[dim]0[/dim]", "[dim]  Volver[/dim]", "[dim]Volver al selector de interfaz[/dim]")

    console.print(tabla)
    console.print()
    return [op["id"] for op in opciones_validas]


def pedir_modo() -> tuple[bool, bool]:
    console.print("\n[bold]Modo de ejecución:[/bold]")
    console.print("  [yellow]dry-run[/yellow]  → Completa los formularios, toma screenshot, [bold]NO envía[/bold]")
    console.print("  [yellow]step[/yellow]     → Pide confirmación antes de cada acción")
    console.print("  [green]normal[/green]   → Ejecución automática completa\n")
    modo = Prompt.ask("  Elegí el modo", choices=["dry-run", "step", "normal"], default="normal")
    return modo == "dry-run", modo == "step"


def pedir_archivo(label: str, extensiones: list[str] = None) -> str:
    from pathlib import Path
    while True:
        ruta = Prompt.ask(f"  {label}").strip().strip('"')
        p = Path(ruta)
        if p.exists():
            if extensiones and p.suffix.lower() not in extensiones:
                console.print(f"  [red]El archivo debe ser {' o '.join(extensiones)}[/red]")
                continue
            return str(p)
        console.print(f"  [red]Archivo no encontrado: {ruta}[/red]")


def ejecutar_comando(args: list[str]):
    cmd = [sys.executable, "run.py"] + args
    console.print(f"\n[dim]Ejecutando: {' '.join(cmd)}[/dim]\n")
    console.rule("[dim]Salida[/dim]")
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrumpido por el usuario.[/yellow]")
    console.rule()


def flujo_usuarios():
    console.print(Panel("[bold cyan]👤 Alta masiva de usuarios[/bold cyan]", border_style="cyan"))
    csv = pedir_archivo("Ruta al archivo CSV de usuarios", [".csv"])
    dry_run, step = pedir_modo()
    args = ["users", "--csv", csv]
    if dry_run: args.append("--dry-run")
    if step:    args.append("--step")
    ejecutar_comando(args)


def flujo_categorias():
    console.print(Panel("[bold green]📁 Crear categorías[/bold green]", border_style="green"))
    modo = Prompt.ask("  Tipo de entrada", choices=["ruta", "archivo"], default="ruta")
    if modo == "ruta":
        ruta = Prompt.ask("  Ruta de categoría (ej: Facultad / Año 2024 / Cuatrimestre 1)").strip()
        dry_run, step = pedir_modo()
        args = ["categories", "create", "--path", ruta]
    else:
        archivo = pedir_archivo("Ruta al archivo de rutas (.txt)", [".txt"])
        dry_run, step = pedir_modo()
        args = ["categories", "create", "--file", archivo]
    if dry_run: args.append("--dry-run")
    if step:    args.append("--step")
    ejecutar_comando(args)


def flujo_duplicate():
    console.print(Panel("[bold yellow]📋 Duplicar aula[/bold yellow]", border_style="yellow"))
    base     = Prompt.ask("  Shortname del aula modelo (ej: Modelo_AulaMixtaSAP)").strip()
    fullname = Prompt.ask("  Nombre completo del nuevo aula").strip()
    category = Prompt.ask("  Ruta de la categoría destino").strip()
    usar_sn  = Confirm.ask("  ¿Ingresás el shortname explícitamente?", default=False)
    args = ["courses", "duplicate", "--base", base, "--fullname", fullname, "--category", category]
    if usar_sn:
        args += ["--shortname", Prompt.ask("  Shortname").strip()]
    else:
        for field, label in [("sede","Sede"), ("carrera","Carrera"), ("cohorte","Cohorte"), ("materia","Materia")]:
            args += [f"--{field}", Prompt.ask(f"  {label}").strip()]
        dpto     = Prompt.ask("  Departamento (Enter para omitir)", default="").strip()
        comision = Prompt.ask("  Comisión (Enter para omitir)", default="").strip()
        if dpto:     args += ["--dpto", dpto]
        if comision: args += ["--comision", comision]
    base_cat = Prompt.ask("  ID de categoría del aula modelo (Enter para omitir)", default="").strip()
    if base_cat:
        args += ["--base-category-id", base_cat]
    dry_run, step = pedir_modo()
    if dry_run: args.append("--dry-run")
    if step:    args.append("--step")
    ejecutar_comando(args)


def flujo_matricular():
    console.print(Panel("[bold magenta]📝 Matricular usuarios[/bold magenta]", border_style="magenta"))
    csv    = pedir_archivo("Ruta al archivo CSV de usuarios", [".csv"])
    course = Prompt.ask("  Shortname del aula destino").strip()
    dry_run, step = pedir_modo()
    args = ["enrollments", "--csv", csv, "--course", course]
    if dry_run: args.append("--dry-run")
    if step:    args.append("--step")
    ejecutar_comando(args)


def flujo_normalizar():
    console.print(Panel("[bold bright_green]✅ Normalizar planilla Excel[/bold bright_green]", border_style="bright_green"))
    entrada = pedir_archivo("Ruta al archivo Excel a normalizar", [".xlsx", ".xls"])
    usar_salida = Confirm.ask("  ¿Especificás la ruta del archivo de salida?", default=False)
    salida = None
    if usar_salida:
        salida = Prompt.ask("  Ruta del Excel de salida").strip().strip('"')
    args = ["normalize", "--input", entrada]
    if salida: args += ["--output", salida]
    ejecutar_comando(args)


FLUJOS_TERMINAL = {
    "1": flujo_usuarios,
    "2": flujo_categorias,
    "3": flujo_duplicate,
    "4": flujo_matricular,
    "5": flujo_normalizar,
}


def menu_configurar_permisos():
    while True:
        console.clear()
        perms = load_permissions()
        roles = list(perms.keys())
        
        console.print(Panel("[bold cyan]⚙️ Gestión de Roles y Permisos[/bold cyan]", border_style="cyan"))
        console.print(f"Roles registrados: [bold]{', '.join(roles)}[/bold]\n")
        
        rol_editar = Prompt.ask("Ingresá el nombre del rol a editar (o 0 para volver al menú)", default="0").strip().lower()
        if rol_editar == "0":
            break
            
        if rol_editar not in roles:
            crear = Confirm.ask(f"El rol '{rol_editar}' no existe. ¿Querés crearlo?")
            if crear:
                perms[rol_editar] = {op["id"]: False for op in OPCIONES_TERMINAL}
                save_permissions(perms)
            else:
                continue

        while True:
            console.clear()
            console.print(Panel(f"[bold cyan]⚙️ Permisos del rol: {rol_editar.upper()}[/bold cyan]", border_style="cyan"))
            
            tabla = Table(box=box.ROUNDED, show_header=True, header_style="bold white")
            tabla.add_column("ID", justify="center")
            tabla.add_column("Automatización")
            tabla.add_column("Acceso Permitido", justify="center")

            for op in OPCIONES_TERMINAL:
                tiene_acceso = perms[rol_editar].get(op["id"], False)
                estado = "[green]Sí[/green]" if tiene_acceso else "[red]No[/red]"
                tabla.add_row(op["id"], op["nombre"], estado)

            console.print(tabla)
            console.print("\n[dim]Ingresá el ID de la automatización para cambiar su estado. Ingresá 0 para volver.[/dim]")

            opcion = Prompt.ask("ID a modificar", default="0").strip()
            if opcion == "0":
                break
            if opcion in [op["id"] for op in OPCIONES_TERMINAL]:
                perms[rol_editar][opcion] = not perms[rol_editar].get(opcion, False)
                save_permissions(perms)
                console.print("[green]Permiso actualizado.[/green]")


def run_terminal():
    perms = load_permissions()
    roles_disp = ["admin"] + list(perms.keys())
    rol = Prompt.ask("\n[bold]Seleccioná tu rol para esta sesión[/bold]", choices=roles_disp, default="estandar")
    
    if rol == "admin":
        admin_pass = os.environ.get("ADMIN_PASSWORD", "admin123")
        password = Prompt.ask("🔑 [bold]Ingresá la contraseña de administrador[/bold]", password=True)
        if password != admin_pass:
            console.print("[red]Contraseña incorrecta. Iniciando sesión como usuario Estándar.[/red]\n")
            rol = "estandar"
        else:
            console.print("[green]Acceso concedido.[/green]\n")
            
    while True:
        valid_ids = mostrar_menu_terminal(rol)
        choices = ["0"] + valid_ids
        if rol == "admin":
            choices += ["C", "c"]

        opcion = Prompt.ask("[bold]Elegí una opción[/bold]",
                            choices=choices, show_choices=False).upper()
        if opcion == "0":
            break
        elif opcion == "C" and rol == "admin":
            menu_configurar_permisos()
            continue

        console.print()
        try:
            FLUJOS_TERMINAL[opcion]()
        except KeyboardInterrupt:
            console.print("\n[yellow]Operación cancelada.[/yellow]")
        console.print()
        Prompt.ask("[dim]Presioná Enter para volver al menú[/dim]", default="")


# ── Lanzadores de web y telegram ──────────────────────────────────────────────

def run_web():
    console.print("\n[cyan]Iniciando interfaz web...[/cyan]")
    port = Prompt.ask("  Puerto", default="5000").strip()
    url  = f"http://127.0.0.1:{port}"
    console.print(f"\n  Abriendo [link={url}]{url}[/link] en el navegador")
    console.print("  [dim]Cerrá esta ventana (Ctrl+C) para detener el servidor[/dim]\n")
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    subprocess.run([sys.executable, "start_web.py", "--port", port, "--no-browser"])


def run_telegram():
    console.print("\n[green]Iniciando bot de Telegram...[/green]")
    console.print("  [dim]Cerrá esta ventana (Ctrl+C) para detener el bot[/dim]\n")
    subprocess.run([sys.executable, "start_telegram.py"])


# ── Loop principal ────────────────────────────────────────────────────────────

def main():
    while True:
        mostrar_launcher()
        opcion = Prompt.ask("[bold]Elegí una interfaz[/bold]",
                            choices=["0","1","2","3"], show_choices=False)
        if opcion == "0":
            console.print("\n[dim]Hasta luego.[/dim]\n")
            break
        console.print()
        try:
            if opcion == "1":
                run_web()
            elif opcion == "2":
                run_telegram()
            elif opcion == "3":
                run_terminal()
        except KeyboardInterrupt:
            console.print("\n[yellow]Detenido.[/yellow]")
        console.print()


if __name__ == "__main__":
    main()
