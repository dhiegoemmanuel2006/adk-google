"""Entry point HTTP do agente ADK (local e Cloud Run)."""

import os
from urllib.parse import urlparse

import uvicorn
from google.adk.cli.fast_api import get_fast_api_app

RAIZ = os.path.dirname(os.path.abspath(__file__))
AGENTS_DIR = RAIZ

SESSION_SERVICE_URI = os.getenv("SESSION_SERVICE_URI", "memory://")
ARTIFACT_SERVICE_URI = os.getenv("ARTIFACT_SERVICE_URI", "memory://")


def _garantir_diretorio_sqlite(uri: str) -> None:
    if not uri.startswith("sqlite"):
        return
    parsed = urlparse(uri)
    caminho = parsed.path
    if not caminho or caminho == "/:memory:":
        return
    # Em URIs relativas (ex.: sqlite:///./data/adk.db), urlparse.path comeca com "/./data/..."
    if caminho.startswith("/./"):
        caminho = caminho[1:]
    pasta = os.path.dirname(caminho)
    if pasta:
        os.makedirs(pasta, exist_ok=True)


_garantir_diretorio_sqlite(SESSION_SERVICE_URI)

_ORIGENS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]

app = get_fast_api_app(
    agents_dir=AGENTS_DIR,
    session_service_uri=SESSION_SERVICE_URI,
    artifact_service_uri=ARTIFACT_SERVICE_URI,
    allow_origins=_ORIGENS or None,
    web=False,
)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
