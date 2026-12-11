FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_HOME=/app

WORKDIR ${APP_HOME}

# Système : bibliothèques graphiques (WeasyPrint, Pillow), utile si impression PDF et image.
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        libcairo2 \
        libgdk-pixbuf-xlib-2.0-0 \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libglib2.0-0 \
        fonts-noto-cjk \
        fontconfig && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app

# Install dev dependencies only in development (not in production image)
RUN pip install --no-cache-dir -r requirements-dev.txt

# L'utilisateur non-root pour la sécurité.
RUN useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app && \
    mkdir -p /app/uploads && \
    chown appuser:appuser /app/uploads

USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "info"]
