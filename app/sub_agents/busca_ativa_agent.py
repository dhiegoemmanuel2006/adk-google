"""Etapa 2 do pipeline de consulta: busca ativa no Diario Oficial de Cidade Ocidental."""

from google.adk.agents import LlmAgent

from ..config import MODEL, load_prompt
from ..tools import buscar_diario_oficial

_PROMPT = load_prompt("agente_busca_ativa")

agente_busca_ativa = LlmAgent(
    name=_PROMPT["name"],
    model=MODEL,
    description=_PROMPT["description"],
    instruction=_PROMPT["instruction"],
    tools=[buscar_diario_oficial],
    disallow_transfer_to_parent=True,
    disallow_transfer_to_peers=True,
    output_key="resultado_busca_ativa",
)
