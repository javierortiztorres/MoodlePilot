# ── MoodleBot — Dockerfile ───────────────────────────────────────────────────
# Usa Python 3.13 slim + instala Chromium (Playwright) como root,
# luego ejecuta la app como usuario no-root (moodlebot).
# El usuario no-root evita necesitar --no-sandbox en Chromium.

FROM python:3.13-slim-bookworm

WORKDIR /app

# ── Dependencias de sistema para Chromium ────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Chromium runtime libs
    libnss3 libnspr4 libdbus-1-3 \
    libatk1.0-0 libatk-bridge2.0-0 \
    libcups2 libdrm2 libxkbcommon0 \
    libatspi2.0-0 libx11-6 libxcomposite1 \
    libxdamage1 libxext6 libxfixes3 libxrandr2 \
    libgbm1 libasound2 libpango-1.0-0 libcairo2 \
    libharfbuzz0b libfontconfig1 libfreetype6 \
    libglib2.0-0 libexpat1 libpixman-1-0 \
    # Fuentes y utilidades
    fonts-liberation ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# ── Dependencias Python ───────────────────────────────────────────────────────
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Instalar Chromium en ubicación compartida ─────────────────────────────────
# Se usa /opt/ms-playwright para que sea accesible por el usuario no-root
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
RUN playwright install chromium \
    && chmod -R 755 /opt/ms-playwright

# ── Usuario no-root para ejecución ───────────────────────────────────────────
RUN useradd -m -u 1000 -s /bin/bash moodlebot

# ── Copiar proyecto ───────────────────────────────────────────────────────────
COPY . .
RUN mkdir -p uploads screenshots logs \
    && chown -R moodlebot:moodlebot /app

USER moodlebot

# ── Entorno de ejecución ──────────────────────────────────────────────────────
EXPOSE 5000

ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
ENV HEADLESS=true
ENV SLOW_MO=0
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
