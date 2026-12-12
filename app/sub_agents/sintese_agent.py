"""Etapa 3 do pipeline de consulta: sintese fiel ao RAG e ao Diario Oficial."""

from google.adk.agents import LlmAgent

from ..config import MODEL, load_prompt

_PROMPT = load_prompt("agente_sintese")

agente_sintese = LlmAgent(
    name=_PROMPT["name"],
    model=MODEL,
    description=_PROMPT["description"],
    instruction=_PROMPT["instruction"],
    disallow_transfer_to_parent=True,
    disallow_transfer_to_peers=True,
    output_key="resposta_final",
)
