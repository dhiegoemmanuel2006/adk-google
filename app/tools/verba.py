"""Calculadora deterministica de distribuicao de verba para Google Ads."""

_NOMES_DIAS = (
    "Segunda-feira",
    "Terça-feira",
    "Quarta-feira",
    "Quinta-feira",
    "Sexta-feira",
    "Sábado",
    "Domingo",
)


def _distribuir_centavos(total_centavos: int, pesos: list[float]) -> list[int]:
    soma_pesos = sum(pesos)
    quotas = [(total_centavos * p) / soma_pesos for p in pesos]
    pisos = [int(q) for q in quotas]
    restante = total_centavos - sum(pisos)
    if restante > 0:
        indices = sorted(
            range(len(pesos)),
            key=lambda i: (quotas[i] - pisos[i], pesos[i]),
            reverse=True,
        )
        for idx in indices[:restante]:
            pisos[idx] += 1
    return pisos


def calcular_distribuicao_verba(
    verba_semanal: float,
    peso_seg: float,
    peso_ter: float,
    peso_qua: float,
    peso_qui: float,
    peso_sex: float,
    peso_sab: float,
    peso_dom: float,
    campanhas_nomes: list[str],
    campanhas_pesos: list[float],
) -> dict:
    """Calcula distribuicao exata em reais por dia da semana e por campanha no Google Ads.

    Args:
        verba_semanal: Orcamento total da semana em reais (deve ser > 0).
        peso_seg: Peso relativo para segunda-feira (>= 0).
        peso_ter: Peso relativo para terca-feira (>= 0).
        peso_qua: Peso relativo para quarta-feira (>= 0).
        peso_qui: Peso relativo para quinta-feira (>= 0).
        peso_sex: Peso relativo para sexta-feira (>= 0).
        peso_sab: Peso relativo para sabado (>= 0).
        peso_dom: Peso relativo para domingo (>= 0).
        campanhas_nomes: Lista com os nomes das campanhas de Google Ads.
        campanhas_pesos: Lista com os pesos relativos de cada campanha (mesmo tamanho).

    Returns:
        dict: distribuicao diaria e por campanha somando exatamente verba_semanal em reais.
    """
    if verba_semanal <= 0:
        return {"ok": False, "erro": "verba_semanal deve ser maior que zero."}

    pesos_dias = [peso_seg, peso_ter, peso_qua, peso_qui, peso_sex, peso_sab, peso_dom]
    if any(p < 0 for p in pesos_dias) or sum(pesos_dias) <= 0:
        return {
            "ok": False,
            "erro": "Os pesos diarios devem ser >= 0 e a soma deve ser maior que zero.",
        }

    if not campanhas_nomes or len(campanhas_nomes) != len(campanhas_pesos):
        return {
            "ok": False,
            "erro": "campanhas_nomes e campanhas_pesos devem ter o mesmo tamanho e ao menos 1 item.",
        }
    if any(p < 0 for p in campanhas_pesos) or sum(campanhas_pesos) <= 0:
        return {
            "ok": False,
            "erro": "Os pesos de campanhas devem ser >= 0 e a soma deve ser maior que zero.",
        }

    total_centavos = int(round(verba_semanal * 100))
    if total_centavos <= 0:
        return {"ok": False, "erro": "verba_semanal muito baixa para distribuicao."}

    soma_dias = sum(pesos_dias)
    centavos_dias = _distribuir_centavos(total_centavos, pesos_dias)
    distribuicao_diaria = [
        {
            "dia": _NOMES_DIAS[i],
            "percentual": round((pesos_dias[i] / soma_dias) * 100.0, 2),
            "valor_brl": round(centavos_dias[i] / 100.0, 2),
        }
        for i in range(7)
    ]

    soma_campanhas = sum(campanhas_pesos)
    centavos_campanhas = _distribuir_centavos(total_centavos, campanhas_pesos)
    distribuicao_campanhas = [
        {
            "campanha": campanhas_nomes[i].strip(),
            "percentual": round((campanhas_pesos[i] / soma_campanhas) * 100.0, 2),
            "valor_semanal_brl": round(centavos_campanhas[i] / 100.0, 2),
            "media_diaria_brl": round((centavos_campanhas[i] / 100.0) / 7.0, 2),
        }
        for i in range(len(campanhas_nomes))
    ]

    return {
        "ok": True,
        "verba_semanal_brl": round(total_centavos / 100.0, 2),
        "distribuicao_diaria": distribuicao_diaria,
        "distribuicao_campanhas": distribuicao_campanhas,
    }
