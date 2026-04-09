# MoodleBot — Makefile
.PHONY: install test lint help \
        build rebuild up down \
        web telegram \
        logs logs-web logs-telegram \
        shell run uploads \
        clean clean-volumes

# ── Local ─────────────────────────────────────────────────────────────────────

install:
	pip install -r requirements.txt
	playwright install chromium

test:
	pytest

lint:
	ruff check . || flake8 .

# Ejecuciones locales de prueba
users-dry:
	python run.py users --csv tests/fixtures/users_sample.csv --dry-run

categories-dry:
	python run.py categories create --file tests/fixtures/category_paths_sample.txt --dry-run

# ── Docker — Build ────────────────────────────────────────────────────────────

build:
	@echo "Construyendo imagen Docker..."
	docker compose build

rebuild:
	@echo "Reconstruyendo imagen sin cache..."
	docker compose build --no-cache

# ── Docker — Iniciar servicios ────────────────────────────────────────────────

up:
	@echo "Iniciando web + Telegram en segundo plano..."
	docker compose up -d
	@echo "Web: http://localhost:5000"

down:
	docker compose down

web:
	docker compose up web

telegram:
	docker compose up telegram

# ── Docker — Logs ─────────────────────────────────────────────────────────────

logs:
	docker compose logs -f

logs-web:
	docker compose logs -f web

logs-telegram:
	docker compose logs -f telegram

# ── Docker — Utilidades ───────────────────────────────────────────────────────

shell:
	@echo "Abriendo shell en el contenedor web..."
	docker compose run --rm web bash

# Ejecutar un comando puntual dentro del contenedor:
#   make run CMD="normalize --input uploads/planilla.xlsx"
#   make run CMD="categories create --path 'SAP / Año 2026'"
run:
	docker compose run --rm web python run.py $(CMD)

uploads:
	docker compose run --rm web ls -lh uploads/

# ── Docker — Limpieza ─────────────────────────────────────────────────────────

clean:
	docker compose down
	docker image rm $$(docker images -q moodlebot* 2>/dev/null) 2>/dev/null || true

clean-volumes:
	@echo "ATENCION: Esto borra uploads, screenshots y logs del contenedor."
	docker compose down -v

# ── Ayuda ─────────────────────────────────────────────────────────────────────

help:
	@echo ""
	@echo "  MoodleBot — Comandos disponibles"
	@echo ""
	@echo "  --- Local ---"
	@echo "  make install          Instalar dependencias Python"
	@echo "  make test             Correr tests"
	@echo ""
	@echo "  --- Docker ---"
	@echo "  make build            Construir imagen Docker"
	@echo "  make rebuild          Reconstruir sin cache"
	@echo ""
	@echo "  make up               Iniciar web + Telegram juntos (segundo plano)"
	@echo "  make down             Detener todo"
	@echo "  make web              Solo interfaz web"
	@echo "  make telegram         Solo bot de Telegram"
	@echo ""
	@echo "  make logs             Ver logs en tiempo real"
	@echo "  make shell            Abrir shell en el contenedor"
	@echo ""
	@echo "  make run CMD='...'    Ejecutar un comando puntual"
	@echo "  Ejemplos:"
	@echo "    make run CMD='normalize --input uploads/planilla.xlsx'"
	@echo "    make run CMD='categories create --path SAP/Ano2026'"
	@echo ""
	@echo "  make clean            Eliminar contenedores e imagen"
	@echo ""
