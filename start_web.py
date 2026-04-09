#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lanza la interfaz web de MoodlePilot"""
import sys
import io
import threading
import webbrowser

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import click


@click.command()
@click.option("--host", default="127.0.0.1", show_default=True, help="Host del servidor")
@click.option("--port", default=5000, show_default=True, help="Puerto del servidor")
@click.option("--no-browser", is_flag=True, default=False, help="No abrir el navegador automáticamente")
def main(host, port, no_browser):
    """Lanza el panel web de MoodlePilot."""
    from interfaces.web.app import run_server

    url = f"http://{host}:{port}"
    print(f"\n  MoodlePilot — Interfaz Web")
    print(f"  URL : {url}")
    print(f"  Presioná Ctrl+C para detener\n")

    if not no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    run_server(host=host, port=port)


if __name__ == "__main__":
    main()
