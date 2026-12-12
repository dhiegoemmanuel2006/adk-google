"""Testes unitarios das ferramentas de RAG, Busca Ativa no DOM e Alertas por E-mail."""

from datetime import datetime
import smtplib
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.tools import (
    buscar_diario_oficial,
    buscar_publicacoes_por_data,
    consultar_convocacoes_rag,
    enviar_alertas_pendentes,
    enviar_email_gmail,
    indexar_base_rag,
    listar_alertas_email,
    listar_fila_alertas,
    registrar_alerta_email,
    renderizar_template_email,
    verificar_publicacoes_dia_anterior,
)


@pytest.fixture(autouse=True)
def _isolar_smtp_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SMTP_USER", "")
    monkeypatch.setenv("SMTP_PASSWORD", "")


def _mock_client_factory(handler):
    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def _factory(*args, **kwargs):
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    return _factory


def test_rag_candidato_convocado(tmp_path):
    db_path = tmp_path / "rag.db"
    idx = indexar_base_rag(db_path=db_path)
    assert idx["ok"] is True
    assert idx["total_editais"] >= 3

    res = consultar_convocacoes_rag(
        nome_candidato="Maria Aparecida Silva",
        edital="001/2026",
        db_path=str(db_path),
    )

    assert res["ok"] is True
    assert res["cobertura_rag"] is True
    assert res["candidato_convocado"] is True
    assert len(res["convocacoes_encontradas"]) == 1
    item = res["convocacoes_encontradas"][0]
    assert item["nome"] == "Maria Aparecida Silva"
    assert item["edital"] == "Edital nº 001/2026"
    assert "Professor" in item["cargo"]
    assert item["data_publicacao"] == "2026-11-18"
    assert item["orientacoes"]


def test_rag_edital_indexado_candidato_ausente(tmp_path):
    db_path = tmp_path / "rag.db"
    indexar_base_rag(db_path=db_path)

    res = consultar_convocacoes_rag(
        nome_candidato="Lucas Pereira Souza",
        edital="001/2026",
        db_path=str(db_path),
    )

    assert res["ok"] is True
    assert res["cobertura_rag"] is True
    assert res["candidato_convocado"] is False
    assert res["convocacoes_encontradas"] == []
    assert any("001/2026" in e["edital"] for e in res["editais_indexados_correspondentes"])


def test_rag_edital_nao_indexado(tmp_path):
    db_path = tmp_path / "rag.db"
    indexar_base_rag(db_path=db_path)

    res_edital = consultar_convocacoes_rag(
        nome_candidato="Marcos Rocha",
        edital="099/2026",
        db_path=str(db_path),
    )
    assert res_edital["ok"] is True
    assert res_edital["cobertura_rag"] is False
    assert res_edital["candidato_convocado"] is False

    res_concurso = consultar_convocacoes_rag(
        concurso="Guarda Municipal",
        db_path=str(db_path),
    )
    assert res_concurso["ok"] is True
    assert res_concurso["cobertura_rag"] is False
    assert res_concurso["candidato_convocado"] is False


def test_rag_normalizacao_acentos_e_caixa(tmp_path):
    db_path = tmp_path / "rag.db"
    indexar_base_rag(db_path=db_path)

    res = consultar_convocacoes_rag(
        nome_candidato="joao pedro santos oliveira",
        edital="edital 1/2026",
        db_path=str(db_path),
    )

    assert res["ok"] is True
    assert res["cobertura_rag"] is True
    assert res["candidato_convocado"] is True
    assert res["convocacoes_encontradas"][0]["nome"] == "João Pedro Santos Oliveira"


def test_buscar_diario_oficial_sucesso_com_detalhes():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/materias_legacy":
            assert request.url.params["search"] == "099/2026"
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "data": [
                        {
                            "id": 99001,
                            "titulo": "EDITAL DE CONVOCACAO Nº 099/2026",
                            "texto_resumo": "Convoca candidatos aprovados...",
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
                        "para o cargo de Guarda Municipal.</p></div>"
                    ),
                    "orgao": {"descricao": "Secretaria Municipal de Seguranca"},
                    "tipo": {"descricao": "Editais"},
                },
            )
        return httpx.Response(404)

    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_client_factory(handler),
    ):
        res = buscar_diario_oficial(
            termo_busca="099/2026",
            nome_candidato="Marcos Rocha",
        )

    assert res["ok"] is True
    assert res["total_encontrado"] == 1
    pub = res["publicacoes"][0]
    assert pub["titulo"] == "EDITAL DE CONVOCACAO Nº 099/2026"
    assert pub["edicao_dom"] == "Edição nº 1.997"
    assert pub["orgao"] == "Secretaria Municipal de Seguranca"
    assert pub["candidato_mencionado"] is True
    assert "MARCOS ROCHA" in pub["trecho_relevante"]
    assert pub["link_oficial"].endswith("/materias/99001")
    assert pub["link_pdf_diario"].endswith("diario-1997.pdf")


def test_buscar_diario_oficial_sem_resultados():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"total": 0, "data": []})

    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_client_factory(handler),
    ):
        res = buscar_diario_oficial(termo_busca="999/2099")

    assert res["ok"] is True
    assert res["total_encontrado"] == 0
    assert res["publicacoes"] == []


def test_buscar_diario_oficial_termo_vazio():
    res = buscar_diario_oficial(termo_busca="   ")
    assert res["ok"] is False
    assert res["publicacoes"] == []


def test_buscar_diario_oficial_erro_http():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_client_factory(handler),
    ):
        res = buscar_diario_oficial(termo_busca="001/2026")

    assert res["ok"] is False
    assert res["publicacoes"] == []
    assert "Falha" in res["erro"]


def test_registrar_alerta_email_sucesso_e_persistencia(tmp_path):
    db_path = str(tmp_path / "alertas.db")
    res = registrar_alerta_email(
        email="Candidato@Exemplo.com",
        edital_ou_concurso="Edital 003/2026",
        nome_candidato="Ana Carolina",
        db_path=db_path,
    )

    assert res["ok"] is True
    assert res["persistido"] is True
    assert res["canal"] == "email"
    assert res["alerta_id"] == 1

    lista = listar_alertas_email(email="candidato@exemplo.com", db_path=db_path)
    assert lista["ok"] is True
    assert lista["total"] == 1
    assert lista["alertas"][0]["edital_ou_concurso"] == "Edital 003/2026"


def test_registrar_alerta_email_invalido_nao_persiste(tmp_path):
    db_path = str(tmp_path / "alertas.db")
    for invalido in ["email-invalido", "sem@dominio", "com espaco@a.com", ""]:
        res = registrar_alerta_email(
            email=invalido,
            edital_ou_concurso="Edital 001/2026",
            db_path=db_path,
        )
        assert res["ok"] is False
        assert res["persistido"] is False

    lista = listar_alertas_email(db_path=db_path)
    assert lista["total"] == 0


def test_registrar_alerta_sem_edital_nao_persiste(tmp_path):
    db_path = str(tmp_path / "alertas.db")
    res = registrar_alerta_email(
        email="candidato@exemplo.com",
        edital_ou_concurso="",
        db_path=db_path,
    )
    assert res["ok"] is False
    assert res["persistido"] is False
    assert listar_alertas_email(db_path=db_path)["total"] == 0


def test_registrar_alerta_idempotente(tmp_path):
    db_path = str(tmp_path / "alertas.db")
    r1 = registrar_alerta_email(
        email="maria@exemplo.com",
        edital_ou_concurso="Edital 001/2026",
        db_path=db_path,
    )
    r2 = registrar_alerta_email(
        email="MARIA@exemplo.com",
        edital_ou_concurso="Edital 001/2026",
        db_path=db_path,
    )

    assert r1["ok"] is True and r1["duplicado"] is False
    assert r2["ok"] is True and r2["duplicado"] is True
    assert r1["alerta_id"] == r2["alerta_id"]
    assert listar_alertas_email(db_path=db_path)["total"] == 1


def test_renderizar_templates_email_e_escape_html():
    confirmacao = renderizar_template_email(
        "alerta_confirmacao",
        {
            "alerta_id": 42,
            "edital_ou_concurso": "Edital <script>alert(1)</script> 001/2026",
            "nome_candidato": "Maria Silva",
            "email": "maria@exemplo.com",
        },
    )
    assert "Alerta cadastrado" in confirmacao["assunto"]
    assert "<script>" not in confirmacao["html"]
    assert "&lt;script&gt;" in confirmacao["html"]
    assert "#42" in confirmacao["texto"]

    convocacao = renderizar_template_email(
        "alerta_convocacao",
        {
            "nome_candidato": "João Pedro",
            "cargo": "Professor de Matemática",
            "classificacao": "5º lugar",
            "edital_ou_concurso": "Edital nº 001/2026",
            "data_publicacao": "2026-12-11",
            "edicao_dom": "Edição nº 1.998",
            "prazo_apresentacao": "10 dias úteis",
            "orientacoes": "Comparecer à SMEC",
            "link_oficial": "https://dom.cidadeocidental.go.gov.br/",
        },
    )
    assert "Nova convocação" in convocacao["assunto"]
    assert "João Pedro" in convocacao["html"]
    assert "Professor de Matemática" in convocacao["texto"]


def test_enviar_email_gmail_sucesso_starttls(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SMTP_USER", "monitor@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")

    smtp_instance = MagicMock()
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_instance

    with patch("app.tools.email_sender.smtplib.SMTP", return_value=smtp_cm) as mock_smtp:
        res = enviar_email_gmail(
            destinatario="destino@gmail.com",
            assunto="Teste SMTP",
            corpo_texto="Corpo em texto",
            corpo_html="<p>Corpo em HTML</p>",
        )

    assert res["ok"] is True
    assert res["enviado"] is True
    mock_smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=15)
    smtp_instance.starttls.assert_called_once()
    smtp_instance.login.assert_called_once_with("monitor@gmail.com", "abcd efgh ijkl mnop")
    smtp_instance.send_message.assert_called_once()
    msg = smtp_instance.send_message.call_args[0][0]
    assert msg["To"] == "destino@gmail.com"
    assert msg.is_multipart() is True


def test_enviar_email_gmail_sem_credenciais_e_erro_autenticacao(
    monkeypatch: pytest.MonkeyPatch,
):
    sem_cred = enviar_email_gmail(
        destinatario="destino@gmail.com",
        assunto="Teste",
        corpo_texto="Texto",
    )
    assert sem_cred["ok"] is False
    assert sem_cred["enviado"] is False
    assert "Credenciais SMTP" in sem_cred["erro"]

    monkeypatch.setenv("SMTP_USER", "monitor@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "senha-comum")
    smtp_instance = MagicMock()
    smtp_instance.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Bad credentials")
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_instance

    with patch("app.tools.email_sender.smtplib.SMTP", return_value=smtp_cm):
        erro_auth = enviar_email_gmail(
            destinatario="destino@gmail.com",
            assunto="Teste",
            corpo_texto="Texto",
        )

    assert erro_auth["ok"] is False
    assert erro_auth["enviado"] is False
    assert "Senha de App" in erro_auth["erro"]


def test_registrar_alerta_dispara_confirmacao_quando_smtp_configurado(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    db_path = str(tmp_path / "alertas.db")
    monkeypatch.setenv("SMTP_USER", "monitor@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")
    monkeypatch.setenv("SMTP_SEND_ON_REGISTER", "true")

    smtp_instance = MagicMock()
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_instance

    with patch("app.tools.email_sender.smtplib.SMTP", return_value=smtp_cm):
        res = registrar_alerta_email(
            email="candidato@gmail.com",
            edital_ou_concurso="Edital 005/2026",
            nome_candidato="Marcos Vinicius",
            db_path=db_path,
        )

    assert res["ok"] is True
    assert res["persistido"] is True
    assert res["email_confirmacao_enviado"] is True
    smtp_instance.send_message.assert_called_once()
    msg = smtp_instance.send_message.call_args[0][0]
    assert msg["To"] == "candidato@gmail.com"
    assert "Edital 005/2026" in msg["Subject"]


def test_buscar_publicacoes_por_data_paginado():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/materias_legacy":
            assert request.url.params["data_inicial"] == "2026-12-10"
            assert request.url.params["data_final"] == "2026-12-10"
            page = request.url.params.get("page", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json={
                        "total": 2,
                        "last_page": 2,
                        "data": [
                            {
                                "id": 101,
                                "titulo": "PORTARIA Nº 101/2026",
                                "texto_resumo": "Resumo 1",
                                "tabela": "materia",
                                "data_legacy": "2026-12-10",
                                "diario": {"numero": "1.997", "data": "2026-12-10"},
                            }
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "total": 2,
                    "last_page": 2,
                    "data": [
                        {
                            "id": 102,
                            "titulo": "EDITAL Nº 005/2026",
                            "texto_resumo": "Resumo 2",
                            "tabela": "materia",
                            "data_legacy": "2026-12-10",
                            "diario": {"numero": "1.997", "data": "2026-12-10"},
                        }
                    ],
                },
            )
        if request.url.path == "/api/materias/101":
            return httpx.Response(200, json={"id": 101, "texto": "<p>Texto 101</p>"})
        if request.url.path == "/api/materias/102":
            return httpx.Response(200, json={"id": 102, "texto": "<p>Texto 102</p>"})
        return httpx.Response(404)

    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_client_factory(handler),
    ):
        res = buscar_publicacoes_por_data("2026-12-10", incluir_texto_completo=True)

    assert res["ok"] is True
    assert res["data_referencia"] == "2026-12-10"
    assert len(res["publicacoes"]) == 2
    assert res["publicacoes"][0]["texto_completo"] == "Texto 101"
    assert res["publicacoes"][1]["texto_completo"] == "Texto 102"


def test_verificar_publicacoes_dia_anterior_enfileira_para_08h_idempotente(tmp_path):
    db_path = str(tmp_path / "alertas.db")
    registrar_alerta_email(
        email="candidato@gmail.com",
        edital_ou_concurso="Edital 007/2026",
        nome_candidato="Ana Maria",
        db_path=db_path,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/materias_legacy":
            assert request.url.params["data_inicial"] == "2026-12-10"
            return httpx.Response(
                200,
                json={
                    "total": 2,
                    "last_page": 1,
                    "data": [
                        {
                            "id": 97054,
                            "titulo": "PORTARIA Nº 543/2026/SMEC",
                            "texto_resumo": "Convocacao referente ao Edital nº 007/2026.",
                            "tabela": "materia",
                            "data_legacy": "2026-12-10",
                            "diario": {
                                "numero": "1.997",
                                "data": "2026-12-10",
                                "midias": [{"url": "https://dom.cidadeocidental.go.gov.br/1997.pdf"}],
                            },
                            "orgao": {"descricao": "SMEC"},
                            "tipo": {"descricao": "Portarias"},
                        },
                        {
                            "id": 97055,
                            "titulo": "DECRETO Nº 999/2026",
                            "texto_resumo": "Assunto orcamentario sem relacao.",
                            "tabela": "materia",
                            "data_legacy": "2026-12-10",
                            "diario": {"numero": "1.997", "data": "2026-12-10"},
                        },
                    ],
                },
            )
        if request.url.path == "/api/materias/97054":
            return httpx.Response(
                200,
                json={
                    "id": 97054,
                    "texto": "<p>Convoca ANA MARIA referente ao Edital nº 007/2026 com apresentacao em 5 dias.</p>",
                },
            )
        if request.url.path == "/api/materias/97055":
            return httpx.Response(200, json={"id": 97055, "texto": "<p>Decreto orcamentario.</p>"})
        return httpx.Response(404)

    agora_madrugada = datetime(2026, 12, 11, 3, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))

    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_client_factory(handler),
    ):
        r1 = verificar_publicacoes_dia_anterior(agora=agora_madrugada, db_path=db_path)
        r2 = verificar_publicacoes_dia_anterior(agora=agora_madrugada, db_path=db_path)

    assert r1["ok"] is True
    assert r1["data_referencia"] == "2026-12-10"
    assert r1["enfileirados"] == 1
    assert r2["enfileirados"] == 0
    assert r2["ja_enfileirados"] == 1

    fila = listar_fila_alertas(db_path=db_path)
    assert fila["total"] == 1
    item = fila["itens"][0]
    assert item["status"] == "pendente"
    assert item["agendado_para"].startswith("2026-12-11T08:00:00")
    assert "ANA MARIA" in item["payload_json"]
    assert "PORTARIA Nº 543/2026/SMEC" in item["payload_json"]


def test_enviar_alertas_pendentes_respeita_janela_08h(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    db_path = str(tmp_path / "alertas.db")
    registrar_alerta_email(
        email="candidato@gmail.com",
        edital_ou_concurso="Edital 007/2026",
        db_path=db_path,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/materias_legacy":
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "last_page": 1,
                    "data": [
                        {
                            "id": 97054,
                            "titulo": "PORTARIA Nº 543/2026/SMEC",
                            "texto_resumo": "Edital nº 007/2026",
                            "tabela": "materia",
                            "data_legacy": "2026-12-10",
                            "diario": {"numero": "1.997", "data": "2026-12-10"},
                        }
                    ],
                },
            )
        return httpx.Response(200, json={"id": 97054, "texto": "<p>Edital nº 007/2026</p>"})

    tz = ZoneInfo("America/Sao_Paulo")
    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_client_factory(handler),
    ):
        verificar_publicacoes_dia_anterior(
            agora=datetime(2026, 12, 11, 3, 0, tzinfo=tz),
            db_path=db_path,
        )

    monkeypatch.setenv("SMTP_USER", "monitor@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")
    smtp_instance = MagicMock()
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_instance

    with patch("app.tools.email_sender.smtplib.SMTP", return_value=smtp_cm):
        antes_08h = enviar_alertas_pendentes(
            agora=datetime(2026, 12, 11, 7, 59, tzinfo=tz),
            db_path=db_path,
        )
        assert antes_08h["aguardando_horario"] is True
        assert antes_08h["enviados"] == 0
        assert antes_08h["pendentes_restantes"] == 1
        smtp_instance.send_message.assert_not_called()

        as_08h = enviar_alertas_pendentes(
            agora=datetime(2026, 12, 11, 8, 0, tzinfo=tz),
            db_path=db_path,
        )
        assert as_08h["aguardando_horario"] is False
        assert as_08h["enviados"] == 1
        assert as_08h["pendentes_restantes"] == 0
        smtp_instance.send_message.assert_called_once()
        msg = smtp_instance.send_message.call_args[0][0]
        assert msg["To"] == "candidato@gmail.com"
        corpo_texto = msg.get_body(preferencelist=("plain",)).get_content()
        corpo_html = msg.get_body(preferencelist=("html",)).get_content()
        assert "PORTARIA Nº 543/2026/SMEC" in corpo_texto
        assert "PORTARIA Nº 543/2026/SMEC" in corpo_html

    assert listar_fila_alertas(status="enviado", db_path=db_path)["total"] == 1


def test_enviar_alertas_pendentes_registra_erro_para_retentativa(tmp_path):
    db_path = str(tmp_path / "alertas.db")
    registrar_alerta_email(
        email="candidato@gmail.com",
        edital_ou_concurso="Edital 007/2026",
        db_path=db_path,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/materias_legacy":
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "last_page": 1,
                    "data": [
                        {
                            "id": 97054,
                            "titulo": "PORTARIA Nº 543/2026/SMEC",
                            "texto_resumo": "Edital nº 007/2026",
                            "tabela": "materia",
                            "data_legacy": "2026-12-10",
                            "diario": {"numero": "1.997", "data": "2026-12-10"},
                        }
                    ],
                },
            )
        return httpx.Response(200, json={"id": 97054, "texto": "<p>Edital nº 007/2026</p>"})

    tz = ZoneInfo("America/Sao_Paulo")
    with patch(
        "app.tools.diario_oficial.httpx.Client",
        side_effect=_mock_client_factory(handler),
    ):
        verificar_publicacoes_dia_anterior(
            agora=datetime(2026, 12, 11, 3, 0, tzinfo=tz),
            db_path=db_path,
        )

    # Sem credenciais SMTP configuradas -> registra status='erro' e tentativas=1
    res = enviar_alertas_pendentes(
        agora=datetime(2026, 12, 11, 8, 5, tzinfo=tz),
        db_path=db_path,
    )
    assert res["ok"] is False
    assert res["erros"] == 1
    assert res["pendentes_restantes"] == 1
    fila_erro = listar_fila_alertas(status="erro", db_path=db_path)
    assert fila_erro["total"] == 1
    assert fila_erro["itens"][0]["tentativas"] == 1
    assert "Credenciais SMTP" in fila_erro["itens"][0]["ultimo_erro"]
