"""Testes estruturais dos agentes ADK e do FastAPI app."""

import re

from fastapi import FastAPI

from app import agent as app_agent
from app.sub_agents import analista, pesquisador, redator
import main


def _extrair_placeholders(texto: str) -> list[str]:
    return re.findall(r"\{([^{}]+)\}", texto)


def test_estrutura_agentes_e_placeholders():
    assert app_agent.root_agent.name == "coordenador"
    assert app_agent.planejamento_semanal.name == "planejamento_semanal"
    assert [a.name for a in app_agent.planejamento_semanal.sub_agents] == [
        "pesquisador",
        "analista",
        "redator",
    ]

    for ag in (app_agent.root_agent, pesquisador, analista, redator):
        placeholders = _extrair_placeholders(str(ag.instruction))
        for ph in placeholders:
            assert ph.endswith("?"), f"Placeholder '{ph}' em {ag.name} deve terminar com '?'"
            assert ph != "data_atual", "Placeholder {data_atual} invalido encontrado"


def test_fastapi_app_carregado():
    assert isinstance(main.app, FastAPI)
    paths = {r.path for r in main.app.routes}
    assert "/run_sse" in paths
    assert "/apps/{app_name}/users/{user_id}/sessions" in paths
