"""Etapa 1 do pipeline de consulta: busca na base local indexada (RAG)."""

from google.adk.agents import LlmAgent

from ..config import MODEL, load_prompt
from ..tools import consultar_convocacoes_rag

_PROMPT = load_prompt("agente_rag")

agente_rag = LlmAgent(
    name=_PROMPT["name"],
    model=MODEL,
    description=_PROMPT["description"],
    instruction=_PROMPT["instruction"],
    tools=[consultar_convocacoes_rag],
    disallow_transfer_to_parent=True,
    disallow_transfer_to_peers=True,
    output_key="resultado_rag",
)
