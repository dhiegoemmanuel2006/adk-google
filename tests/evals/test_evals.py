"""Suite de avaliacao automatizada (Pytest + DeepEval) para CA-01 a CA-05."""

import os

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")

import asyncio
from pathlib import Path
import re
from typing import Any
from unittest.mock import patch

from deepeval import assert_test
from deepeval.metrics import (
    FaithfulnessMetric,
    HallucinationMetric,
    ToolCorrectnessMetric,
)
from deepeval.models import DeepEvalBaseLLM, GeminiModel
from deepeval.test_case import LLMTestCase, ToolCall, ToolCallParams
import httpx
import pytest
import yaml

from app.agent import executar_workflow
from app.config import get_eval_judge_model
from app.tools import (
    buscar_diario_oficial,
    consultar_convocacoes_rag,
    indexar_base_rag,
    listar_alertas_email,
    registrar_alerta_email,
)

DATASET_PATH = Path(__file__).resolve().parent / "dataset.yaml"


class _DeterministicToolOnlyModel(DeepEvalBaseLLM):
    """Stub seguro para ToolCorrectnessMetric offline (sem available_tools, sem chamadas LLM)."""

    def __init__(self) -> None:
        super().__init__(model="deterministic-code-only")

    def load_model(self) -> "_DeterministicToolOnlyModel":
        return self

    def generate(self, prompt: str, *args: Any, **kwargs: Any) -> str:
        raise RuntimeError("Avaliacao offline nao deve invocar LLM externo.")

    async def a_generate(self, prompt: str, *args: Any, **kwargs: Any) -> str:
        raise RuntimeError("Avaliacao offline nao deve invocar LLM externo.")

    def get_model_name(self) -> str:
        return "deterministic-code-only"


def _carregar_dataset() -> dict[str, Any]:
    with DATASET_PATH.open("r", encoding="utf-8") as fp:
        return yaml.safe_load(fp)


_DATASET = _carregar_dataset()
_SCENARIOS = _DATASET["scenarios"]
_THRESHOLD = float(_DATASET.get("threshold", 0.8))


def _llm_configurado() -> bool:
    if os.getenv("GOOGLE_API_KEY", "").strip():
        return True
    if os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").strip().upper() == "TRUE":
        return bool(os.getenv("GOOGLE_CLOUD_PROJECT", "").strip())
    return False


def _to_tool_calls(entries: list[dict[str, Any]]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for entry in entries:
        params = entry.get("input_parameters")
        calls.append(
            ToolCall(
                name=str(entry["name"]),
                input_parameters=dict(params) if params is not None else None,
            )
        )
    return calls


def _mock_dom_client_factory():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/materias_legacy":
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "data": [
                        {
                            "id": 99001,
                            "titulo": "EDITAL DE CONVOCACAO Nº 099/2026",
                            "texto_resumo": "Convoca Marcos Rocha para o cargo de Guarda Municipal.",
                            "tabela": "materia",
                            "data_legacy": "2026-12-10",
                            "diario": {
                                "numero": "1.997",
                                "data": "2026-12-10",
                                "midias": [
                                    {"url": "https://dom.cidadeocidental.go.gov.br/diario-1997.pdf"}
                                ],
                            },
                            "tipo": {"descricao": "Editais"},
                        }
                    ],
                },
            )
        if request.url.path == "/api/materias/99001":
            return httpx.Response(
                200,
                json={
                    "id": 99001,
                    "titulo": "EDITAL DE CONVOCACAO Nº 099/2026",
                    "texto": (
                        "<div><p>Convoca o candidato <strong>MARCOS ROCHA</strong> "
                        "para o cargo de Guarda Municipal em Cidade Ocidental.</p></div>"
                    ),
                    "orgao": {"descricao": "Secretaria Municipal de Seguranca"},
                    "tipo": {"descricao": "Editais"},
                },
            )
        return httpx.Response(200, json={"total": 0, "data": []})

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def _factory(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    return _factory


def test_dataset_eval_contrato_criterios():
    assert _THRESHOLD >= 0.8
    criterios = {s["criterio"] for s in _SCENARIOS}
    assert {"CA-01", "CA-02", "CA-03", "CA-04"}.issubset(criterios)
    for scenario in _SCENARIOS:
        assert scenario["id"]
        assert scenario["input"]
        assert "expected_tools" in scenario
        assert scenario["retrieval_context"]
        assert scenario["baseline_output"]


@pytest.mark.parametrize("scenario", _SCENARIOS, ids=[s["id"] for s in _SCENARIOS])
def test_deepeval_tool_correctness_deterministico(scenario: dict[str, Any]):
    expected = _to_tool_calls(scenario["expected_tools"])
    tools_called = _to_tool_calls(scenario["expected_tools"])

    uses_params = any(tc.input_parameters is not None for tc in expected)
    eval_params = [ToolCallParams.INPUT_PARAMETERS] if uses_params else []

    metric = ToolCorrectnessMetric(
        threshold=max(_THRESHOLD, 0.8),
        evaluation_params=eval_params,
        model=_DeterministicToolOnlyModel(),
        should_consider_ordering=bool(scenario.get("expected_order", False)),
        should_exact_match=bool(scenario.get("expected_exact_match", False)),
        include_reason=True,
    )

    test_case = LLMTestCase(
        input=scenario["input"],
        actual_output=scenario["baseline_output"],
        tools_called=tools_called,
        expected_tools=expected,
    )
    assert_test(test_case, [metric])


def test_deepeval_tool_correctness_rejeita_ordem_e_extra_indevidos():
    metric = ToolCorrectnessMetric(
        threshold=0.8,
        model=_DeterministicToolOnlyModel(),
        should_consider_ordering=True,
        should_exact_match=True,
        include_reason=True,
    )
    caso_extra_indevido = LLMTestCase(
        input="Lucas Pereira Souza foi convocado no Edital 001/2026?",
        actual_output="Nao convocado.",
        tools_called=[
            ToolCall(name="consultar_convocacoes_rag"),
            ToolCall(name="buscar_diario_oficial"),
        ],
        expected_tools=[ToolCall(name="consultar_convocacoes_rag")],
    )
    metric.measure(caso_extra_indevido)
    assert metric.score is not None
    assert metric.score < 0.8
    assert metric.is_successful() is False


def test_execucao_deterministica_ferramentas_por_criterio(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("SMTP_SEND_ON_REGISTER", "false")
    rag_db = str(tmp_path / "rag.db")
    alerts_db = str(tmp_path / "alertas.db")
    indexar_base_rag(db_path=rag_db)

    # CA-01a: convocado no RAG
    r1 = consultar_convocacoes_rag(
        nome_candidato="Maria Aparecida Silva",
        edital="001/2026",
        db_path=rag_db,
    )
    assert r1["cobertura_rag"] is True and r1["candidato_convocado"] is True

    # CA-01b: edital coberto, candidato nao convocado
    r2 = consultar_convocacoes_rag(
        nome_candidato="Lucas Pereira Souza",
        edital="001/2026",
        db_path=rag_db,
    )
    assert r2["cobertura_rag"] is True and r2["candidato_convocado"] is False

    # CA-02: edital nao indexado -> fallback no DOM
    r3 = consultar_convocacoes_rag(
        nome_candidato="Marcos Rocha",
        edital="099/2026",
        db_path=rag_db,
    )
    assert r3["cobertura_rag"] is False
    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_dom_client_factory(),
    ):
        dom_res = buscar_diario_oficial(
            termo_busca="099/2026",
            nome_candidato="Marcos Rocha",
        )
    assert dom_res["ok"] is True and dom_res["publicacoes"][0]["candidato_mencionado"] is True

    # CA-03: alerta valido persiste e e-mail invalido nao persiste
    ok_alerta = registrar_alerta_email(
        email="maria@exemplo.com",
        edital_ou_concurso="Edital 003/2026",
        db_path=alerts_db,
    )
    bad_alerta = registrar_alerta_email(
        email="email-invalido",
        edital_ou_concurso="Edital 001/2026",
        db_path=alerts_db,
    )
    assert ok_alerta["ok"] is True and ok_alerta["persistido"] is True
    assert bad_alerta["ok"] is False and bad_alerta["persistido"] is False
    assert listar_alertas_email(db_path=alerts_db)["total"] == 1


def _erro_cota_429(exc: BaseException) -> bool:
    texto = str(exc).upper()
    return "429" in texto or "RESOURCE_EXHAUSTED" in texto


def _extrair_espera_retry(exc: BaseException, padrao: float = 25.0) -> float:
    texto = str(exc)
    match = re.search(
        r"(?:retryDelay['\"]?\s*:\s*['\"]?|Please retry in\s+)(\d+(?:\.\d+)?)s?",
        texto,
        re.IGNORECASE,
    )
    if match:
        return min(max(float(match.group(1)) + 2.0, 5.0), 65.0)
    return padrao


async def _executar_com_retry_429(fn, *, max_retries: int = 2):
    for tentativa in range(max_retries + 1):
        try:
            resultado = fn()
            if asyncio.iscoroutine(resultado):
                return await resultado
            return resultado
        except Exception as exc:
            if not _erro_cota_429(exc) or tentativa >= max_retries:
                raise
            await asyncio.sleep(_extrair_espera_retry(exc))


@pytest.mark.live_eval
@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", _SCENARIOS, ids=[s["id"] for s in _SCENARIOS])
async def test_deepeval_live_workflow_e_juiz_gemini(
    scenario: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    if not _llm_configurado():
        pytest.skip(
            "GOOGLE_API_KEY (ou GOOGLE_GENAI_USE_VERTEXAI=TRUE + GOOGLE_CLOUD_PROJECT) "
            "nao configurada para avaliacao live com Gemini."
        )

    rag_db = str(tmp_path / "rag.db")
    alerts_db = str(tmp_path / "alertas.db")
    indexar_base_rag(db_path=rag_db)
    monkeypatch.setenv("RAG_DB_PATH", rag_db)
    monkeypatch.setenv("ALERTS_DB_PATH", alerts_db)
    monkeypatch.setenv("SMTP_SEND_ON_REGISTER", "false")

    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_dom_client_factory(),
    ):
        resultado = await _executar_com_retry_429(
            lambda: executar_workflow(scenario["input"])
        )

    tools_called = [
        ToolCall(name=t["name"], input_parameters=t.get("args"))
        for t in resultado["tools_called"]
    ]
    expected_tools = _to_tool_calls(scenario["expected_tools"])

    context_list = [
        str(out["response"]) for out in resultado["tool_outputs"]
    ] or list(scenario["retrieval_context"])

    judge = GeminiModel(model=get_eval_judge_model())
    metrics = [
        ToolCorrectnessMetric(
            threshold=max(_THRESHOLD, 0.8),
            model=judge,
            should_consider_ordering=bool(scenario.get("expected_order", False)),
            should_exact_match=bool(scenario.get("expected_exact_match", False)),
            include_reason=True,
        ),
        FaithfulnessMetric(
            threshold=max(_THRESHOLD, 0.8),
            model=judge,
            include_reason=False,
        ),
        HallucinationMetric(
            threshold=max(_THRESHOLD, 0.8),
            model=judge,
            include_reason=False,
        ),
    ]

    test_case = LLMTestCase(
        input=scenario["input"],
        actual_output=resultado["resposta"],
        retrieval_context=context_list,
        context=context_list,
        tools_called=tools_called,
        expected_tools=expected_tools,
    )
    await _executar_com_retry_429(lambda: assert_test(test_case, metrics))

    resposta_lower = resultado["resposta"].lower()
    for term in scenario.get("expected_substrings", []):
        assert term.lower() in resposta_lower
    for forbidden in scenario.get("forbidden_substrings", []):
        assert forbidden.lower() not in resposta_lower
