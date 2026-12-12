"""Entry point HTTP do Monitor de Convocacoes — Cidade Ocidental (Google ADK)."""

import os
from urllib.parse import urlparse

from dotenv import load_dotenv
from google.adk.cli.fast_api import get_fast_api_app
import uvicorn

load_dotenv()

from app.config import RAG_DB_PATH  # noqa: E402
from app.tools.rag import indexar_base_rag  # noqa: E402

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
    if caminho.startswith("/./"):
        caminho = caminho[1:]
    pasta = os.path.dirname(caminho)
    if pasta:
        os.makedirs(pasta, exist_ok=True)


_garantir_diretorio_sqlite(SESSION_SERVICE_URI)
if not RAG_DB_PATH.exists():
    indexar_base_rag()

_ORIGENS = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()
]

app = get_fast_api_app(
    agents_dir=AGENTS_DIR,
    session_service_uri=SESSION_SERVICE_URI,
    artifact_service_uri=ARTIFACT_SERVICE_URI,
    allow_origins=_ORIGENS or None,
    web=os.getenv("ADK_WEB", "false").lower() == "true",
)

if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", os.getenv("ADK_PORT", "8000"))),
    )
