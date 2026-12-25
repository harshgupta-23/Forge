FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY python_backend/requirements-embed.txt .
RUN pip install --no-cache-dir -r requirements-embed.txt

RUN useradd -u 1000 -m -s /bin/bash forge \
    && mkdir -p /home/forge/.forge /app \
    && chown -R forge:forge /home/forge /app

COPY --chown=forge:forge python_backend/ /app/

USER forge
EXPOSE 8765

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8765/health || exit 1

ENTRYPOINT ["python", "app.py"]
