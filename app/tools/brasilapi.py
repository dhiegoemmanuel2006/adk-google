"""Ferramentas de consulta a BrasilAPI (CEP e feriados nacionais)."""

from datetime import date, datetime, timedelta
import re
from zoneinfo import ZoneInfo

import httpx

BRASILAPI_BASE = "https://brasilapi.com.br/api"
TIMEOUT_SECONDS = 10.0
FUSO = "America/Sao_Paulo"


def _to_float_or_none(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).strip())
    except (ValueError, TypeError):
        return None


def consultar_cep(cep: str) -> dict:
    """Consulta endereco, cidade, UF, codigo IBGE e coordenadas via BrasilAPI.

    Args:
        cep: CEP brasileiro com ou sem hifen (ex.: "13010-000" ou "13010000").

    Returns:
        dict: dados do endereco com "ok", "cep", "cidade", "uf", "bairro",
        "logradouro", "codigo_ibge", "latitude" e "longitude".
    """
    digitos = re.sub(r"\D", "", cep or "")
    if len(digitos) != 8:
        return {
            "ok": False,
            "erro": "CEP invalido: informe exatamente 8 digitos.",
            "cep": cep,
        }

    url = f"{BRASILAPI_BASE}/cep/v2/{digitos}"
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            resp = client.get(url)
            if resp.status_code == 404:
                return {"ok": False, "erro": f"CEP {digitos} nao encontrado.", "cep": digitos}
            resp.raise_for_status()
            payload = resp.json()
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "erro": f"Falha ao consultar BrasilAPI CEP: {exc}",
            "cep": digitos,
        }
    except ValueError as exc:
        return {
            "ok": False,
            "erro": f"Resposta JSON invalida da BrasilAPI CEP: {exc}",
            "cep": digitos,
        }

    ibge_info = payload.get("ibge") if isinstance(payload.get("ibge"), dict) else {}
    location = payload.get("location") if isinstance(payload.get("location"), dict) else {}
    coords = location.get("coordinates") if isinstance(location.get("coordinates"), dict) else {}

    return {
        "ok": True,
        "cep": payload.get("cep", digitos),
        "cidade": payload.get("city", ""),
        "uf": payload.get("state", ""),
        "bairro": payload.get("neighborhood", ""),
        "logradouro": payload.get("street", ""),
        "codigo_ibge": str(ibge_info.get("city") or ""),
        "latitude": _to_float_or_none(coords.get("latitude")),
        "longitude": _to_float_or_none(coords.get("longitude")),
        "fonte": "BrasilAPI CEP v2",
    }


def _buscar_feriados_ano(client: httpx.Client, ano: int) -> list[dict]:
    resp = client.get(f"{BRASILAPI_BASE}/feriados/v1/{ano}")
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else []


def consultar_feriados(data_inicio: str = "", dias_horizonte: int = 21) -> dict:
    """Consulta feriados nacionais proximos via BrasilAPI.

    Args:
        data_inicio: Data inicial no formato YYYY-MM-DD. Vazio usa a data de hoje.
        dias_horizonte: Quantidade de dias a frente para buscar (1 a 90).

    Returns:
        dict: lista de feriados no periodo com dias restantes e flag de emenda provavel.
    """
    if data_inicio and data_inicio.strip():
        try:
            inicio = date.fromisoformat(data_inicio.strip())
        except ValueError:
            return {
                "ok": False,
                "erro": "data_inicio invalida; use o formato YYYY-MM-DD.",
            }
    else:
        inicio = datetime.now(ZoneInfo(FUSO)).date()

    horizonte = max(1, min(int(dias_horizonte), 90))
    fim = inicio + timedelta(days=horizonte)
    anos = sorted({inicio.year, fim.year})

    feriados_brutos: list[dict] = []
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            for ano in anos:
                feriados_brutos.extend(_buscar_feriados_ano(client, ano))
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "erro": f"Falha ao consultar BrasilAPI Feriados: {exc}",
            "data_inicio": inicio.isoformat(),
            "dias_horizonte": horizonte,
        }
    except ValueError as exc:
        return {
            "ok": False,
            "erro": f"Resposta JSON invalida da BrasilAPI Feriados: {exc}",
            "data_inicio": inicio.isoformat(),
            "dias_horizonte": horizonte,
        }

    dias_semana = (
        "segunda-feira",
        "terça-feira",
        "quarta-feira",
        "quinta-feira",
        "sexta-feira",
        "sábado",
        "domingo",
    )
    proximos: list[dict] = []
    for item in feriados_brutos:
        raw_date = str(item.get("date") or "")
        try:
            dt_feriado = date.fromisoformat(raw_date)
        except ValueError:
            continue
        if inicio <= dt_feriado <= fim:
            wd = dt_feriado.weekday()
            proximos.append(
                {
                    "data": dt_feriado.isoformat(),
                    "nome": item.get("name", ""),
                    "tipo": item.get("type", "national"),
                    "dia_semana": item.get("weekday") or dias_semana[wd],
                    "dias_ate_feriado": (dt_feriado - inicio).days,
                    "emenda_provavel": wd in (0, 1, 3, 4),
                }
            )

    proximos.sort(key=lambda x: x["data"])
    return {
        "ok": True,
        "data_inicio": inicio.isoformat(),
        "data_fim": fim.isoformat(),
        "dias_horizonte": horizonte,
        "total_no_periodo": len(proximos),
        "feriados_proximos": proximos,
        "fonte": "BrasilAPI Feriados v1",
    }
