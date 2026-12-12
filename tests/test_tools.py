"""Testes unitarios das ferramentas de dados abertos e calculo de verba."""

from unittest.mock import patch

import httpx
import pytest

from app.tools import (
    calcular_distribuicao_verba,
    consultar_cep,
    consultar_clima_e_ar,
    consultar_feriados,
    consultar_perfil_municipio,
    data_atual,
)


def _mock_client_factory(handler):
    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def _factory(*args, **kwargs):
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    return _factory


def test_data_atual():
    res = data_atual()
    assert res["ok"] is True
    assert len(res["data"]) == 10
    assert len(res["hora"]) == 5
    assert res["fuso"] == "America/Sao_Paulo"
    assert isinstance(res["ano"], int)


def test_consultar_cep_invalido():
    res = consultar_cep("123")
    assert res["ok"] is False


def test_consultar_cep_sucesso():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/cep/v2/13010000"
        return httpx.Response(
            200,
            json={
                "cep": "13010000",
                "state": "SP",
                "city": "Campinas",
                "neighborhood": "Centro",
                "street": "Avenida Doutor Moraes Salles",
                "ibge": {"city": "3509502", "state": "35"},
                "location": {
                    "coordinates": {"latitude": "-22.90556", "longitude": "-47.06083"}
                },
            },
        )

    with patch("app.tools.brasilapi.httpx.Client", side_effect=_mock_client_factory(handler)):
        res = consultar_cep("13010-000")

    assert res["ok"] is True
    assert res["cidade"] == "Campinas"
    assert res["uf"] == "SP"
    assert res["codigo_ibge"] == "3509502"
    assert res["latitude"] == pytest.approx(-22.90556)
    assert res["longitude"] == pytest.approx(-47.06083)


def test_consultar_feriados_virada_ano():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/2026"):
            return httpx.Response(
                200,
                json=[
                    {"date": "2026-12-25", "name": "Natal", "type": "national"},
                    {"date": "2026-11-20", "name": "Consciencia Negra", "type": "national"},
                ],
            )
        if request.url.path.endswith("/2027"):
            return httpx.Response(
                200,
                json=[{"date": "2027-01-01", "name": "Confraternizacao Universal", "type": "national"}],
            )
        return httpx.Response(404)

    with patch("app.tools.brasilapi.httpx.Client", side_effect=_mock_client_factory(handler)):
        res = consultar_feriados(data_inicio="2026-12-20", dias_horizonte=20)

    assert res["ok"] is True
    assert res["total_no_periodo"] == 2
    nomes = [f["nome"] for f in res["feriados_proximos"]]
    assert nomes == ["Natal", "Confraternizacao Universal"]
    assert res["feriados_proximos"][0]["dias_ate_feriado"] == 5
    assert res["feriados_proximos"][0]["emenda_provavel"] is True  # 2026-12-25 eh sexta


def test_consultar_perfil_municipio_normalizacao_e_fallback():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v1/localidades/estados/SP/municipios":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 3550308,
                        "nome": "São Paulo",
                        "microrregiao": {
                            "nome": "São Paulo",
                            "mesorregiao": {
                                "nome": "Metropolitana de São Paulo",
                                "UF": {"sigla": "SP", "regiao": {"nome": "Sudeste"}},
                            },
                        },
                    }
                ],
            )
        if "/agregados/4714/" in path:
            return httpx.Response(
                200,
                json=[
                    {"id": "93", "resultados": [{"series": [{"serie": {"2022": "11451999"}}]}]},
                    {"id": "6318", "resultados": [{"series": [{"serie": {"2022": "1521.2"}}]}]},
                    {"id": "614", "resultados": [{"series": [{"serie": {"2022": "7528.26"}}]}]},
                ],
            )
        if "/agregados/9756/" in path:
            return httpx.Response(500, json={"message": "Internal error"})
        if "/agregados/5938/" in path:
            return httpx.Response(
                200,
                json=[{"id": "37", "resultados": [{"series": [{"serie": {"2023": "880000000"}}]}]}],
            )
        return httpx.Response(404)

    with patch("app.tools.ibge.httpx.Client", side_effect=_mock_client_factory(handler)):
        res = consultar_perfil_municipio("sao paulo", "sp")

    assert res["ok"] is True
    assert res["codigo_ibge"] == "3550308"
    assert res["populacao_censo_2022"] == 11451999
    assert res["pib_ano"] == "2023"
    assert res["pib_per_capita_estimado_brl"] > 0
    assert "avisos" in res
    assert len(res["observacoes_marketing"]) >= 1


def test_consultar_clima_e_ar_desambiguacao_e_sinais():
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "geocoding-api.open-meteo.com":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"name": "Santa Cruz", "admin1": "Rio Grande do Norte", "latitude": -6.2, "longitude": -36.0},
                        {"name": "Santa Cruz do Sul", "admin1": "Rio Grande do Sul", "latitude": -29.7, "longitude": -52.4},
                    ]
                },
            )
        if host == "api.open-meteo.com":
            return httpx.Response(
                200,
                json={
                    "daily": {
                        "time": ["2026-12-10", "2026-12-11"],
                        "weather_code": [0, 65],
                        "temperature_2m_max": [33.0, 22.0],
                        "temperature_2m_min": [20.0, 13.0],
                        "precipitation_sum": [0.0, 24.5],
                        "precipitation_probability_max": [5, 85],
                        "uv_index_max": [9.5, 4.0],
                    },
                    "hourly": {
                        "time": ["2026-12-10T12:00", "2026-12-10T15:00", "2026-12-11T12:00"],
                        "relative_humidity_2m": [32, 30, 82],
                    },
                },
            )
        if host == "air-quality-api.open-meteo.com":
            return httpx.Response(
                200,
                json={
                    "hourly": {
                        "time": ["2026-12-10T12:00", "2026-12-11T12:00"],
                        "european_aqi": [68, 25],
                        "pm2_5": [29.0, 8.0],
                        "pm10": [45.0, 12.0],
                    }
                },
            )
        return httpx.Response(404)

    with patch("app.tools.open_meteo.httpx.Client", side_effect=_mock_client_factory(handler)):
        res = consultar_clima_e_ar("Santa Cruz", "RS", dias=2)

    assert res["ok"] is True
    assert res["latitude"] == pytest.approx(-29.7)
    assert res["sinais_farmacia"]["calor_extremo_dias"] == ["2026-12-10"]
    assert res["sinais_farmacia"]["baixa_umidade_dias"] == ["2026-12-10"]
    assert res["sinais_farmacia"]["uv_alto_dias"] == ["2026-12-10"]
    assert res["sinais_farmacia"]["ar_ruim_dias"] == ["2026-12-10"]
    assert res["sinais_farmacia"]["queda_brusca_temp_dias"] == ["2026-12-11"]
    assert res["sinais_farmacia"]["chuva_forte_dias"] == ["2026-12-11"]


def test_calcular_distribuicao_verba_centavos_exatos():
    res = calcular_distribuicao_verba(
        verba_semanal=1000.01,
        peso_seg=1,
        peso_ter=1,
        peso_qua=1,
        peso_qui=1,
        peso_sex=1,
        peso_sab=1,
        peso_dom=1,
        campanhas_nomes=["Delivery Rapido", "Sazonal Clima", "Dermocosmeticos"],
        campanhas_pesos=[50, 30, 20],
    )
    assert res["ok"] is True
    soma_dias = round(sum(d["valor_brl"] for d in res["distribuicao_diaria"]), 2)
    soma_camp = round(sum(c["valor_semanal_brl"] for c in res["distribuicao_campanhas"]), 2)
    assert soma_dias == 1000.01
    assert soma_camp == 1000.01
    assert len(res["distribuicao_diaria"]) == 7
    assert len(res["distribuicao_campanhas"]) == 3


def test_calcular_distribuicao_verba_invalida():
    res = calcular_distribuicao_verba(
        verba_semanal=0,
        peso_seg=1,
        peso_ter=1,
        peso_qua=1,
        peso_qui=1,
        peso_sex=1,
        peso_sab=1,
        peso_dom=1,
        campanhas_nomes=["A"],
        campanhas_pesos=[1],
    )
    assert res["ok"] is False
