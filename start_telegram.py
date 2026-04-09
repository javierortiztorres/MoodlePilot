#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lanza el bot de Telegram de MoodlePilot"""
import sys
import io
import os
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

token = os.getenv("TELEGRAM_TOKEN", "").strip()

if not token:
    print("\n  [Telegram] TELEGRAM_TOKEN no configurado — servicio deshabilitado.")
    print("  Para activarlo:")
    print("    1. Hablá con @BotFather en Telegram y creá un bot con /newbot")
    print("    2. Agregá TELEGRAM_TOKEN=tu_token al archivo .env")
    print("    3. Reiniciá con: docker compose restart telegram\n")
    sys.exit(0)  # Salida limpia: Docker no reiniciará el contenedor (restart: on-failure)

print(f"\n  MoodlePilot — Bot de Telegram")
print(f"  Presioná Ctrl+C para detener\n")
print(f"  Abrí Telegram, buscá tu bot y escribí /start\n")

from interfaces.telegram.bot import run
run(token)
