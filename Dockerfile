FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --no-create-home --shell /usr/sbin/nologin agente \
    && chown -R agente:agente /srv

COPY --chown=agente:agente app ./app
COPY --chown=agente:agente configs ./configs
COPY --chown=agente:agente data/base_convocacoes.json ./data/base_convocacoes.json
COPY --chown=agente:agente main.py .

USER agente

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT}"]
