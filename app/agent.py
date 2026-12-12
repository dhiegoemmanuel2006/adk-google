"""Orquestracao multiagente do Monitor de Convocacoes — Cidade Ocidental (Google ADK)."""

from typing import Any
import uuid

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

from .config import APP_NAME, MODEL, load_prompt
from .sub_agents import (
    agente_alertas,
    agente_busca_ativa,
    agente_rag,
    agente_sintese,
)

_TRIAGEM_PROMPT = load_prompt("triagem")

pipeline_consulta = SequentialAgent(
    name="pipeline_consulta",
    description=(
        "Executa o pipeline sequencial de consulta de convocacoes: "
        "(1) consulta base local RAG, (2) busca ativa no Diario Oficial quando "
        "nao houver cobertura e (3) sintese fiel aos documentos."
    ),
    sub_agents=[agente_rag, agente_busca_ativa, agente_sintese],
)

root_agent = LlmAgent(
    name=_TRIAGEM_PROMPT["name"],
    model=MODEL,
    description=_TRIAGEM_PROMPT["description"],
    instruction=_TRIAGEM_PROMPT["instruction"],
    sub_agents=[pipeline_consulta, agente_alertas],
)


def _extrair_texto_evento(content: types.Content | None) -> str:
    if not content or not content.parts:
        return ""
    partes = [p.text for p in content.parts if getattr(p, "text", None)]
    return "\n".join(partes).strip()


async def executar_workflow(
    mensagem: str,
    user_id: str = "cli",
    session_id: str | None = None,
) -> dict[str, Any]:
    """Executa um turno completo no workflow ADK e retorna resposta e rastros de ferramentas.

    Mantem execucao desacoplada de provedores externos de tracing para integracao
    futura com LangSmith e avaliacao automatizada via DeepEval.
    """
    runner = InMemoryRunner(agent=root_agent, app_name=APP_NAME)
    sid = session_id or f"sess_{uuid.uuid4().hex[:12]}"

    sessao = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=sid
    )
    if sessao is None:
        await runner.session_service.create_session(
            app_name=APP_NAME, user_id=user_id, session_id=sid
        )

    conteudo = types.Content(
        role="user",
        parts=[types.Part.from_text(text=mensagem)],
    )

    tools_called: list[dict[str, Any]] = []
    tool_outputs: list[dict[str, Any]] = []
    transfers: list[str] = []
    resposta_final = ""

    async for event in runner.run_async(
        user_id=user_id,
        session_id=sid,
        new_message=conteudo,
    ):
        for fn_call in event.get_function_calls():
            nome = fn_call.name or ""
            args = dict(fn_call.args or {})
            if nome == "transfer_to_agent":
                destino = str(args.get("agent_name", ""))
                if destino:
                    transfers.append(destino)
            else:
                tools_called.append({"name": nome, "args": args})

        for fn_resp in event.get_function_responses():
            nome = fn_resp.name or ""
            if nome != "transfer_to_agent":
                tool_outputs.append(
                    {"name": nome, "response": fn_resp.response}
                )

        if event.is_final_response():
            texto = _extrair_texto_evento(event.content)
            if texto:
                resposta_final = texto

    sessao_atualizada = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=sid
    )
    estado = dict(sessao_atualizada.state) if sessao_atualizada else {}

    return {
        "session_id": sid,
        "resposta": resposta_final,
        "tools_called": tools_called,
        "tool_outputs": tool_outputs,
        "transfers": transfers,
        "state": estado,
    }


__all__ = ["root_agent", "pipeline_consulta", "MODEL", "executar_workflow"]
