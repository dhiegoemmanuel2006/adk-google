"""Subagente de validacao e cadastro de alertas automaticos por e-mail."""

from google.adk.agents import LlmAgent

from ..config import MODEL, load_prompt
from ..tools import registrar_alerta_email

_PROMPT = load_prompt("agente_alertas")

agente_alertas = LlmAgent(
    name=_PROMPT["name"],
    model=MODEL,
    description=_PROMPT["description"],
    instruction=_PROMPT["instruction"],
    tools=[registrar_alerta_email],
    output_key="resultado_alerta",
)
