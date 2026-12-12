"""Ferramenta de previsao do tempo e qualidade do ar via Open-Meteo."""

from datetime import date
import unicodedata

import httpx

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
TIMEOUT_SECONDS = 12.0

UF_NOMES = {
    "AC": "Acre",
    "AL": "Alagoas",
    "AP": "Amapá",
    "AM": "Amazonas",
    "BA": "Bahia",
    "CE": "Ceará",
    "DF": "Distrito Federal",
    "ES": "Espírito Santo",
    "GO": "Goiás",
    "MA": "Maranhão",
    "MT": "Mato Grosso",
    "MS": "Mato Grosso do Sul",
    "MG": "Minas Gerais",
    "PA": "Pará",
    "PB": "Paraíba",
    "PR": "Paraná",
    "PE": "Pernambuco",
    "PI": "Piauí",
    "RJ": "Rio de Janeiro",
    "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul",
    "RO": "Rondônia",
    "RR": "Roraima",
    "SC": "Santa Catarina",
    "SP": "São Paulo",
    "SE": "Sergipe",
    "TO": "Tocantins",
}

_WMO_DESCRICOES = {
    0: "Ceu limpo",
    1: "Predominantemente limpo",
    2: "Parcialmente nublado",
    3: "Nublado",
    45: "Nevoeiro",
    48: "Nevoeiro com geada",
    51: "Garoa leve",
    53: "Garoa moderada",
    55: "Garoa forte",
    61: "Chuva leve",
    63: "Chuva moderada",
    65: "Chuva forte",
    80: "Pancadas de chuva leves",
    81: "Pancadas de chuva moderadas",
    82: "Pancadas de chuva fortes",
    95: "Tempestade",
    96: "Tempestade com granizo leve",
    99: "Tempestade com granizo forte",
}

_DIAS_SEMANA = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)


def _normalizar(texto: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (texto or "").strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _classificar_aqi(aqi: float | None) -> str:
    if aqi is None:
        return "indisponivel"
    if aqi <= 20:
        return "boa"
    if aqi <= 40:
        return "razoavel"
    if aqi <= 60:
        return "moderada"
    if aqi <= 80:
        return "ruim"
    return "muito ruim"


def _geocodificar(client: httpx.Client, cidade: str, uf: str) -> tuple[float, float, str] | None:
    resp = client.get(
        GEOCODING_URL,
        params={
            "name": cidade,
            "count": 10,
            "language": "pt",
            "format": "json",
            "countryCode": "BR",
        },
    )
    resp.raise_for_status()
    payload = resp.json()
    results = payload.get("results") or []
    if not results:
        return None

    estado_alvo = _normalizar(UF_NOMES.get(uf.upper(), ""))
    escolhido = None
    if estado_alvo:
        escolhido = next(
            (r for r in results if _normalizar(str(r.get("admin1", ""))) == estado_alvo),
            None,
        )
    if escolhido is None:
        escolhido = results[0]

    return (
        float(escolhido["latitude"]),
        float(escolhido["longitude"]),
        str(escolhido.get("name") or cidade),
    )


def _agrupar_horario_por_dia(times: list[str], values: list[object]) -> dict[str, list[float]]:
    agrupado: dict[str, list[float]] = {}
    for ts, val in zip(times, values):
        if val is None:
            continue
        dia = str(ts)[:10]
        try:
            agrupado.setdefault(dia, []).append(float(val))
        except (TypeError, ValueError):
            continue
    return agrupado


def consultar_clima_e_ar(
    cidade: str,
    uf: str,
    latitude: float = 0.0,
    longitude: float = 0.0,
    dias: int = 7,
) -> dict:
    """Consulta previsao do tempo e qualidade do ar via Open-Meteo e gera sinais para farmacia.

    Args:
        cidade: Nome da cidade (ex.: "Campinas").
        uf: Sigla da UF com 2 letras (ex.: "SP").
        latitude: Latitude opcional para evitar geocoding. Use 0.0 se desconhecida.
        longitude: Longitude opcional para evitar geocoding. Use 0.0 se desconhecida.
        dias: Numero de dias da previsao (1 a 14).

    Returns:
        dict: previsao diaria detalhada e sinais de demanda para farmacia.
    """
    dias_clamped = max(1, min(int(dias), 14))
    uf_limpa = (uf or "").strip().upper()

    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            lat = float(latitude)
            lon = float(longitude)
            nome_local = cidade
            if lat == 0.0 and lon == 0.0:
                geo = _geocodificar(client, cidade, uf_limpa)
                if geo is None:
                    return {
                        "ok": False,
                        "erro": f"Nao foi possivel geocodificar '{cidade}/{uf_limpa}' no Open-Meteo.",
                    }
                lat, lon, nome_local = geo

            forecast_resp = client.get(
                FORECAST_URL,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "daily": ",".join(
                        [
                            "weather_code",
                            "temperature_2m_max",
                            "temperature_2m_min",
                            "precipitation_sum",
                            "precipitation_probability_max",
                            "uv_index_max",
                        ]
                    ),
                    "hourly": "relative_humidity_2m",
                    "forecast_days": dias_clamped,
                    "timezone": "America/Sao_Paulo",
                },
            )
            forecast_resp.raise_for_status()
            forecast = forecast_resp.json()

            air_quality: dict = {}
            avisos: list[str] = []
            try:
                aq_resp = client.get(
                    AIR_QUALITY_URL,
                    params={
                        "latitude": lat,
                        "longitude": lon,
                        "hourly": "pm10,pm2_5,european_aqi",
                        "forecast_days": min(dias_clamped, 5),
                        "timezone": "America/Sao_Paulo",
                    },
                )
                aq_resp.raise_for_status()
                air_quality = aq_resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                avisos.append(f"Qualidade do ar indisponivel: {exc}")

    except (httpx.HTTPError, ValueError) as exc:
        return {
            "ok": False,
            "erro": f"Falha ao consultar Open-Meteo: {exc}",
            "cidade": cidade,
            "uf": uf_limpa,
        }

    hourly_fc = forecast.get("hourly") or {}
    umidade_por_dia = _agrupar_horario_por_dia(
        hourly_fc.get("time") or [],
        hourly_fc.get("relative_humidity_2m") or [],
    )

    hourly_aq = air_quality.get("hourly") or {}
    aqi_por_dia = _agrupar_horario_por_dia(
        hourly_aq.get("time") or [],
        hourly_aq.get("european_aqi") or [],
    )
    pm25_por_dia = _agrupar_horario_por_dia(
        hourly_aq.get("time") or [],
        hourly_aq.get("pm2_5") or [],
    )

    daily = forecast.get("daily") or {}
    datas = daily.get("time") or []
    codes = daily.get("weather_code") or []
    t_maxs = daily.get("temperature_2m_max") or []
    t_mins = daily.get("temperature_2m_min") or []
    chuvas = daily.get("precipitation_sum") or []
    probs = daily.get("precipitation_probability_max") or []
    uvs = daily.get("uv_index_max") or []

    previsao_diaria: list[dict] = []
    queda_brusca_temp_dias: list[str] = []
    baixa_umidade_dias: list[str] = []
    uv_alto_dias: list[str] = []
    chuva_forte_dias: list[str] = []
    calor_extremo_dias: list[str] = []
    ar_ruim_dias: list[str] = []

    max_anterior: float | None = None
    min_anterior: float | None = None

    for idx, d_str in enumerate(datas):
        code = int(codes[idx]) if idx < len(codes) and codes[idx] is not None else -1
        tmax = float(t_maxs[idx]) if idx < len(t_maxs) and t_maxs[idx] is not None else None
        tmin = float(t_mins[idx]) if idx < len(t_mins) and t_mins[idx] is not None else None
        chuva_mm = float(chuvas[idx]) if idx < len(chuvas) and chuvas[idx] is not None else 0.0
        prob_chuva = int(probs[idx]) if idx < len(probs) and probs[idx] is not None else 0
        uv_max = float(uvs[idx]) if idx < len(uvs) and uvs[idx] is not None else None

        umidades = umidade_por_dia.get(d_str, [])
        umidade_min = round(min(umidades), 1) if umidades else None
        umidade_media = round(sum(umidades) / len(umidades), 1) if umidades else None

        aqis = aqi_por_dia.get(d_str, [])
        pm25s = pm25_por_dia.get(d_str, [])
        aqi_max = round(max(aqis), 1) if aqis else None
        pm25_max = round(max(pm25s), 1) if pm25s else None

        amplitude = round(tmax - tmin, 1) if (tmax is not None and tmin is not None) else None
        try:
            dia_sem = _DIAS_SEMANA[date.fromisoformat(d_str).weekday()]
        except ValueError:
            dia_sem = ""

        if max_anterior is not None and tmax is not None and (max_anterior - tmax) >= 5.0:
            queda_brusca_temp_dias.append(d_str)
        elif min_anterior is not None and tmin is not None and (min_anterior - tmin) >= 5.0:
            queda_brusca_temp_dias.append(d_str)

        max_anterior = tmax if tmax is not None else max_anterior
        min_anterior = tmin if tmin is not None else min_anterior

        if umidade_min is not None and umidade_min <= 35.0:
            baixa_umidade_dias.append(d_str)
        if uv_max is not None and uv_max >= 8.0:
            uv_alto_dias.append(d_str)
        if prob_chuva >= 60 or chuva_mm >= 10.0:
            chuva_forte_dias.append(d_str)
        if tmax is not None and tmax >= 32.0:
            calor_extremo_dias.append(d_str)
        if (aqi_max is not None and aqi_max >= 60.0) or (pm25_max is not None and pm25_max >= 25.0):
            ar_ruim_dias.append(d_str)

        previsao_diaria.append(
            {
                "data": d_str,
                "dia_semana": dia_sem,
                "condicao": _WMO_DESCRICOES.get(code, f"Codigo WMO {code}"),
                "temp_min_c": tmin,
                "temp_max_c": tmax,
                "amplitude_termica_c": amplitude,
                "chuva_mm": round(chuva_mm, 1),
                "prob_chuva_pct": prob_chuva,
                "uv_max": round(uv_max, 1) if uv_max is not None else None,
                "umidade_min_pct": umidade_min,
                "umidade_media_pct": umidade_media,
                "aqi_max": aqi_max,
                "pm2_5_max": pm25_max,
                "qualidade_ar_nivel": _classificar_aqi(aqi_max),
            }
        )

    resultado: dict = {
        "ok": True,
        "cidade": nome_local,
        "uf": uf_limpa,
        "latitude": round(lat, 5),
        "longitude": round(lon, 5),
        "dias": len(previsao_diaria),
        "previsao_diaria": previsao_diaria,
        "sinais_farmacia": {
            "queda_brusca_temp_dias": queda_brusca_temp_dias,
            "baixa_umidade_dias": baixa_umidade_dias,
            "uv_alto_dias": uv_alto_dias,
            "chuva_forte_dias": chuva_forte_dias,
            "calor_extremo_dias": calor_extremo_dias,
            "ar_ruim_dias": ar_ruim_dias,
        },
        "fonte": "Open-Meteo Forecast + Air Quality",
    }
    if avisos:
        resultado["avisos"] = avisos
    return resultado
