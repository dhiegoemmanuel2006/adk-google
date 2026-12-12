"""Ferramenta de consulta ao perfil municipal no IBGE."""

import unicodedata

import httpx

IBGE_BASE = "https://servicodados.ibge.gov.br/api"
TIMEOUT_SECONDS = 12.0


def _normalizar(texto: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (texto or "").strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _to_float_or_none(value: object) -> float | None:
    if value is None or value in ("", "-", "...", ".."):
        return None
    try:
        return float(str(value).replace(",", ".").strip())
    except (ValueError, TypeError):
        return None


def _to_int_or_none(value: object) -> int | None:
    num = _to_float_or_none(value)
    return int(round(num)) if num is not None else None


def _extrair_primeira_serie(variavel_obj: dict) -> tuple[str | None, object]:
    resultados = variavel_obj.get("resultados") or []
    if not resultados:
        return None, None
    series = resultados[0].get("series") or []
    if not series:
        return None, None
    serie = series[0].get("serie") or {}
    if not isinstance(serie, dict) or not serie:
        return None, None
    ano = sorted(serie.keys())[-1]
    return str(ano), serie[ano]


def _resolver_municipio(client: httpx.Client, cidade: str, uf: str, codigo_ibge: str) -> dict:
    uf_limpa = (uf or "").strip().upper()
    if codigo_ibge and codigo_ibge.strip().isdigit():
        cod = codigo_ibge.strip()
        resp = client.get(f"{IBGE_BASE}/v1/localidades/municipios/{cod}")
        if resp.status_code == 200:
            item = resp.json()
            if isinstance(item, dict) and item.get("id"):
                return _extrair_metadados_municipio(item, uf_limpa)

    if not uf_limpa:
        return {}

    resp = client.get(f"{IBGE_BASE}/v1/localidades/estados/{uf_limpa}/municipios")
    resp.raise_for_status()
    lista = resp.json()
    if not isinstance(lista, list):
        return {}

    alvo = _normalizar(cidade)
    exato = next((m for m in lista if _normalizar(m.get("nome", "")) == alvo), None)
    if exato is not None:
        return _extrair_metadados_municipio(exato, uf_limpa)

    parcial = next((m for m in lista if alvo and alvo in _normalizar(m.get("nome", ""))), None)
    return _extrair_metadados_municipio(parcial, uf_limpa) if parcial else {}


def _extrair_metadados_municipio(item: dict, uf_fallback: str) -> dict:
    microrregiao = item.get("microrregiao") or {}
    mesorregiao = microrregiao.get("mesorregiao") or {}
    uf_obj = mesorregiao.get("UF") or {}
    regiao_obj = uf_obj.get("regiao") or {}
    return {
        "codigo_ibge": str(item.get("id", "")),
        "municipio": item.get("nome", ""),
        "uf": uf_obj.get("sigla") or uf_fallback,
        "microrregiao": microrregiao.get("nome", ""),
        "mesorregiao": mesorregiao.get("nome", ""),
        "regiao": regiao_obj.get("nome", ""),
    }


def _consultar_censo_basico(client: httpx.Client, codigo_ibge: str) -> dict:
    url = f"{IBGE_BASE}/v3/agregados/4714/periodos/2022/variaveis/93|6318|614?localidades=N6[{codigo_ibge}]"
    resp = client.get(url)
    resp.raise_for_status()
    dados = resp.json()
    out: dict = {}
    if not isinstance(dados, list):
        return out
    for var in dados:
        var_id = str(var.get("id", ""))
        _, valor = _extrair_primeira_serie(var)
        if var_id == "93":
            out["populacao_censo_2022"] = _to_int_or_none(valor)
        elif var_id == "6318":
            out["area_km2"] = _to_float_or_none(valor)
        elif var_id == "614":
            out["densidade_hab_km2"] = _to_float_or_none(valor)
    return out


def _consultar_perfil_etario(client: httpx.Client, codigo_ibge: str) -> dict:
    url = (
        f"{IBGE_BASE}/v3/agregados/9756/periodos/2022/variaveis/9175|10613"
        f"?localidades=N6[{codigo_ibge}]&classificacao=86[95251]"
    )
    resp = client.get(url)
    resp.raise_for_status()
    dados = resp.json()
    out: dict = {}
    if not isinstance(dados, list):
        return out
    for var in dados:
        var_id = str(var.get("id", ""))
        _, valor = _extrair_primeira_serie(var)
        if var_id == "9175":
            out["indice_envelhecimento_60_mais"] = _to_float_or_none(valor)
        elif var_id == "10613":
            out["idade_mediana_anos"] = _to_float_or_none(valor)
    return out


def _consultar_pib(client: httpx.Client, codigo_ibge: str) -> dict:
    url = f"{IBGE_BASE}/v3/agregados/5938/periodos/-1/variaveis/37?localidades=N6[{codigo_ibge}]"
    resp = client.get(url)
    resp.raise_for_status()
    dados = resp.json()
    out: dict = {}
    if not isinstance(dados, list) or not dados:
        return out
    ano, valor = _extrair_primeira_serie(dados[0])
    pib_mil = _to_float_or_none(valor)
    if pib_mil is not None:
        out["pib_ano"] = ano
        out["pib_mil_reais"] = pib_mil
    return out


def _gerar_observacoes_marketing(resultado: dict) -> list[str]:
    obs: list[str] = []
    pop = resultado.get("populacao_censo_2022")
    if isinstance(pop, int):
        if pop >= 500_000:
            obs.append("Cidade de grande porte (>= 500 mil hab.): segmentar campanhas por bairro/raio reduz desperdicio de entrega.")
        elif pop >= 100_000:
            obs.append("Cidade de medio-grande porte (100k-500k hab.): bom equilibrio entre raio amplo e lances locais competitivos.")
        else:
            obs.append("Cidade de porte menor (< 100 mil hab.): termos locais amplos e WhatsApp direto costumam ter CPC menor e alta proximidade.")

    ind_env = resultado.get("indice_envelhecimento_60_mais")
    idade_med = resultado.get("idade_mediana_anos")
    if (isinstance(ind_env, (int, float)) and ind_env >= 80) or (
        isinstance(idade_med, (int, float)) and idade_med >= 35
    ):
        obs.append(
            "Perfil etario mais maduro (forte presenca 60+): priorizar conveniencia, entrega rapida, atendimento humanizado no WhatsApp, cuidados continuos (MIPs/suplementos/higiene) e dermocosmeticos anti-idade."
        )
    elif isinstance(idade_med, (int, float)):
        obs.append(
            "Perfil etario relativamente jovem: boa aderencia a campanhas de skincare, nutricao esportiva, infantil e conveniencia via mobile."
        )
    return obs


def consultar_perfil_municipio(cidade: str, uf: str, codigo_ibge: str = "") -> dict:
    """Consulta codigo IBGE, populacao, perfil etario e PIB municipal no IBGE.

    Args:
        cidade: Nome do municipio (ex.: "Campinas").
        uf: Sigla da unidade federativa com 2 letras (ex.: "SP").
        codigo_ibge: Codigo IBGE de 7 digitos opcional para evitar busca por nome.

    Returns:
        dict: indicadores demograficos/economicos do municipio e observacoes de marketing.
    """
    uf_limpa = (uf or "").strip().upper()
    if not uf_limpa and not (codigo_ibge or "").strip():
        return {"ok": False, "erro": "Informe cidade e UF (ou codigo_ibge)."}

    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            meta = _resolver_municipio(client, cidade, uf_limpa, codigo_ibge)
            if not meta or not meta.get("codigo_ibge"):
                return {
                    "ok": False,
                    "erro": f"Municipio '{cidade}/{uf_limpa}' nao encontrado na API de localidades do IBGE.",
                }

            cod = meta["codigo_ibge"]
            avisos: list[str] = []
            censo: dict = {}
            etario: dict = {}
            pib: dict = {}

            try:
                censo = _consultar_censo_basico(client, cod)
            except (httpx.HTTPError, ValueError) as exc:
                avisos.append(f"Censo basico indisponivel: {exc}")

            try:
                etario = _consultar_perfil_etario(client, cod)
            except (httpx.HTTPError, ValueError) as exc:
                avisos.append(f"Perfil etario indisponivel: {exc}")

            try:
                pib = _consultar_pib(client, cod)
            except (httpx.HTTPError, ValueError) as exc:
                avisos.append(f"PIB municipal indisponivel: {exc}")

    except (httpx.HTTPError, ValueError) as exc:
        return {
            "ok": False,
            "erro": f"Falha ao consultar API do IBGE: {exc}",
            "cidade": cidade,
            "uf": uf_limpa,
        }

    resultado: dict = {
        "ok": True,
        **meta,
        **censo,
        **etario,
        **pib,
        "fonte": "IBGE Localidades + Agregados Censo 2022 / PIB Municipal",
    }

    pop = resultado.get("populacao_censo_2022")
    pib_mil = resultado.get("pib_mil_reais")
    if isinstance(pop, int) and pop > 0 and isinstance(pib_mil, (int, float)):
        resultado["pib_per_capita_estimado_brl"] = round((pib_mil * 1000.0) / pop, 2)

    if avisos:
        resultado["avisos"] = avisos

    resultado["observacoes_marketing"] = _gerar_observacoes_marketing(resultado)
    return resultado
