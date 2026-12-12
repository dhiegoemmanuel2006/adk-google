"""Testes estruturais e de integracao dos agentes ADK, configs YAML e FastAPI app."""

import re

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app import agent as app_agent
from app.config import PROMPTS_DIR, get_eval_judge_model, get_model_name, load_models_config, load_prompt
from app.sub_agents import agente_alertas, agente_busca_ativa, agente_rag, agente_sintese
import main


def _extrair_placeholders(texto: str) -> list[str]:
    return re.findall(r"\{([^{}]+)\}", texto)


def test_estrutura_agentes_e_placeholders():
    assert app_agent.root_agent.name == "triagem"
    assert [a.name for a in app_agent.root_agent.sub_agents] == [
        "pipeline_consulta",
        "agente_alertas",
    ]
    assert [a.name for a in app_agent.pipeline_consulta.sub_agents] == [
        "agente_rag",
        "agente_busca_ativa",
        "agente_sintese",
    ]

    for ag in (
        app_agent.root_agent,
        agente_rag,
        agente_busca_ativa,
        agente_sintese,
        agente_alertas,
    ):
        placeholders = _extrair_placeholders(str(ag.instruction))
        for ph in placeholders:
            assert ph.endswith("?"), f"Placeholder '{ph}' em {ag.name} deve terminar com '?'"


def test_prompts_carregados_de_yaml_e_sem_hardcode():
    mapa = {
        "triagem": app_agent.root_agent,
        "agente_rag": agente_rag,
        "agente_busca_ativa": agente_busca_ativa,
        "agente_sintese": agente_sintese,
        "agente_alertas": agente_alertas,
    }
    for nome_yaml, ag in mapa.items():
        caminho = PROMPTS_DIR / f"{nome_yaml}.yaml"
        assert caminho.exists(), f"Prompt YAML ausente: {caminho}"
        prompt_yaml = load_prompt(nome_yaml)
        assert ag.instruction == prompt_yaml["instruction"]
        assert ag.description == prompt_yaml["description"]


def test_modelos_configurados_apenas_familia_gemini(monkeypatch):
    cfg = load_models_config()
    for profile, entry in cfg["profiles"].items():
        assert str(entry["model"]).startswith("gemini-"), (
            f"Perfil '{profile}' deve usar familia Gemini"
        )
    assert get_eval_judge_model().startswith("gemini-")

    monkeypatch.setenv("ADK_MODEL", "gpt-4o")
    with pytest.raises(ValueError):
        get_model_name()


def test_fastapi_app_carregado_e_endpoints():
    assert isinstance(main.app, FastAPI)
    paths = {r.path for r in main.app.routes}
    assert "/run_sse" in paths
    assert "/apps/{app_name}/users/{user_id}/sessions" in paths

    with TestClient(main.app) as client:
        resp_apps = client.get("/list-apps")
        assert resp_apps.status_code == 200
        assert "app" in resp_apps.json()

        resp_sess = client.post("/apps/app/users/teste_integracao/sessions", json={})
        assert resp_sess.status_code == 200
        sess_data = resp_sess.json()
        assert "id" in sess_data and sess_data["id"]
