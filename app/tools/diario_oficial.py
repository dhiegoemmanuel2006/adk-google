"""Ferramenta de busca ativa no Diario Oficial de Cidade Ocidental (GO)."""

from datetime import date
from html.parser import HTMLParser
import os
import re
from typing import Any

import httpx

from ..config import DOM_API_BASE_URL
from .rag import normalizar_texto


class _HTMLTextExtractor(HTMLParser):
    """Extrai texto limpo de fragmentos HTML retornados pela API do DOM."""

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = " ".join(self._parts)
        return re.sub(r"\s+", " ", raw).strip()


def _limpar_html(conteudo_html: str) -> str:
    if not conteudo_html:
        return ""
    extractor = _HTMLTextExtractor()
    extractor.feed(conteudo_html)
    extractor.close()
    return extractor.get_text()


def _extrair_trecho_relevante(texto: str, nome_candidato: str, termo_busca: str) -> tuple[str, bool]:
    """Verifica mencao ao candidato e recorta um trecho contextual do texto completo."""
    if not texto:
        return "", False

    mencionado = False
    if nome_candidato.strip():
        nome_norm = normalizar_texto(nome_candidato)
        texto_norm = normalizar_texto(texto)
        tokens_nome = [t for t in nome_norm.split() if len(t) >= 2]
        if nome_norm in texto_norm or (
            len(tokens_nome) >= 2 and all(t in texto_norm for t in tokens_nome)
        ):
            mencionado = True

    alvo = nome_candidato.strip() or termo_busca.strip()
    if alvo:
        padrao = re.compile(re.escape(alvo.split()[0]), re.IGNORECASE)
        match = padrao.search(texto)
        if match:
            inicio = max(0, match.start() - 180)
            fim = min(len(texto), match.end() + 420)
            trecho = texto[inicio:fim].strip()
            if inicio > 0:
                trecho = "..." + trecho
            if fim < len(texto):
                trecho = trecho + "..."
            return trecho, mencionado

    return texto[:600].strip() + ("..." if len(texto) > 600 else ""), mencionado


def _extrair_link_pdf(item: dict[str, Any]) -> str:
    diario = item.get("diario") or {}
    midias = diario.get("midias") or item.get("midias") or []
    if isinstance(midias, list) and midias:
        primeira = midias[0]
        if isinstance(primeira, dict) and primeira.get("url"):
            return str(primeira["url"])
    return str(item.get("media_legacy") or item.get("mediaLegacy") or "")


def _processar_item_publicacao(
    client: httpx.Client,
    base_url: str,
    item: dict[str, Any],
    *,
    nome_candidato: str = "",
    termo_busca: str = "",
    buscar_detalhe: bool = True,
) -> dict[str, Any]:
    materia_id = item.get("id")
    tabela = str(item.get("tabela") or "materia")
    diario = item.get("diario") or {}
    tipo_obj = item.get("tipo") or {}
    orgao_obj = item.get("orgao") or {}

    data_pub = str(
        diario.get("data")
        or item.get("data_legacy")
        or item.get("dataLegacy")
        or ""
    )
    numero_edicao = str(diario.get("numero") or "").strip()
    edicao_dom = f"Edição nº {numero_edicao}" if numero_edicao else ""

    resumo = str(item.get("texto_resumo") or item.get("textoResumo") or "").strip()
    titulo = str(item.get("titulo") or "Publicação sem título").strip()
    tipo_nome = str(
        tipo_obj.get("descricao")
        or item.get("tipo_legacy")
        or item.get("tipoLegacy")
        or ""
    ).strip()
    orgao_nome = str(orgao_obj.get("descricao") or "").strip()
    link_pdf = _extrair_link_pdf(item)
    link_oficial = (
        f"{base_url}/materias/{materia_id}"
        if materia_id and tabela != "diarios_legacy"
        else (link_pdf or f"{base_url}/")
    )

    texto_completo = ""
    if buscar_detalhe and materia_id and tabela != "diarios_legacy":
        try:
            det_resp = client.get(f"{base_url}/api/materias/{materia_id}")
            if det_resp.status_code == 200:
                det_json = det_resp.json()
                inner = (
                    det_json.get("data", det_json)
                    if isinstance(det_json, dict)
                    else {}
                )
                if isinstance(inner, dict):
                    texto_completo = _limpar_html(str(inner.get("texto") or ""))
                    if not orgao_nome and isinstance(inner.get("orgao"), dict):
                        orgao_nome = str(inner["orgao"].get("descricao") or "")
                    if not tipo_nome and isinstance(inner.get("tipo"), dict):
                        tipo_nome = str(inner["tipo"].get("descricao") or "")
                    if not link_pdf:
                        link_pdf = _extrair_link_pdf(inner)
        except httpx.HTTPError:
            pass

    texto_base = texto_completo or resumo
    trecho, mencionado = _extrair_trecho_relevante(
        texto_base, nome_candidato, termo_busca
    )

    return {
        "id": materia_id,
        "titulo": titulo,
        "tipo": tipo_nome,
        "orgao": orgao_nome,
        "data_publicacao": data_pub,
        "edicao_dom": edicao_dom,
        "resumo": resumo,
        "texto_completo": texto_completo,
        "trecho_relevante": trecho,
        "candidato_mencionado": mencionado,
        "link_oficial": link_oficial,
        "link_pdf_diario": link_pdf,
    }


def buscar_diario_oficial(
    termo_busca: str,
    nome_candidato: str = "",
    limite: int = 5,
    incluir_texto_completo: bool = True,
) -> dict[str, Any]:
    """Busca publicacoes oficiais diretamente na API do Diario Oficial de Cidade Ocidental (GO).

    Use esta ferramenta apenas como fallback quando `consultar_convocacoes_rag` retornar
    `cobertura_rag=False` e o candidato ja tiver informado o numero do edital ou nome do concurso.

    Args:
        termo_busca: Numero do edital, portaria ou nome do concurso/processo seletivo.
        nome_candidato: Nome opcional do candidato para verificar mencao no texto integral.
        limite: Quantidade maxima de publicacoes retornadas (entre 1 e 10).
        incluir_texto_completo: Se verdadeiro, busca o texto completo das 3 primeiras materias.

    Returns:
        Dicionario com `ok`, `total_encontrado`, `publicacoes` e `mensagem`.
    """
    termo = termo_busca.strip()
    if not termo:
        return {
            "ok": False,
            "fonte": "diario_oficial_cidade_ocidental",
            "termo_busca": "",
            "total_encontrado": 0,
            "publicacoes": [],
            "erro": "Informe um termo de busca (numero do edital ou nome do concurso) para consultar o Diario Oficial.",
        }

    per_page = max(1, min(int(limite), 10))
    base_url = os.getenv("DOM_API_BASE_URL", DOM_API_BASE_URL).rstrip("/")

    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(
                f"{base_url}/api/materias_legacy",
                params={
                    "page": 1,
                    "per_page": per_page,
                    "search": termo,
                    "situacao_diario": "2",
                },
            )
            resp.raise_for_status()
            payload = resp.json()

            items = payload.get("data") or []
            total = int(payload.get("total") or len(items))
            publicacoes = [
                _processar_item_publicacao(
                    client,
                    base_url,
                    item,
                    nome_candidato=nome_candidato,
                    termo_busca=termo,
                    buscar_detalhe=bool(incluir_texto_completo and idx < 3),
                )
                for idx, item in enumerate(items)
            ]

        if publicacoes:
            mensagem = (
                f"Foram localizadas {total} publicacao(oes) no Diario Oficial de Cidade Ocidental "
                f"para '{termo}' (exibindo {len(publicacoes)})."
            )
        else:
            mensagem = (
                f"Nenhuma publicacao encontrada no Diario Oficial de Cidade Ocidental para '{termo}'."
            )

        return {
            "ok": True,
            "fonte": "diario_oficial_cidade_ocidental",
            "termo_busca": termo,
            "total_encontrado": total,
            "publicacoes": publicacoes,
            "mensagem": mensagem,
        }
    except (httpx.HTTPError, ValueError) as exc:
        return {
            "ok": False,
            "fonte": "diario_oficial_cidade_ocidental",
            "termo_busca": termo,
            "total_encontrado": 0,
            "publicacoes": [],
            "erro": f"Falha ao consultar o Diario Oficial de Cidade Ocidental: {exc}",
        }


def buscar_publicacoes_por_data(
    data_iso: str,
    incluir_texto_completo: bool = True,
    per_page: int = 50,
    max_paginas: int = 5,
) -> dict[str, Any]:
    """Lista todas as publicacoes oficiais de uma data especifica (YYYY-MM-DD) no DOM."""
    data_limpa = (data_iso or "").strip()
    try:
        date.fromisoformat(data_limpa)
    except ValueError:
        return {
            "ok": False,
            "fonte": "diario_oficial_cidade_ocidental",
            "data_referencia": data_limpa,
            "total_encontrado": 0,
            "publicacoes": [],
            "erro": f"Data invalida '{data_limpa}'. Use o formato YYYY-MM-DD.",
        }

    per_page_clamped = max(1, min(int(per_page), 100))
    max_pag = max(1, int(max_paginas))
    base_url = os.getenv("DOM_API_BASE_URL", DOM_API_BASE_URL).rstrip("/")

    try:
        publicacoes: list[dict[str, Any]] = []
        ids_vistos: set[Any] = set()
        total = 0

        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            pagina = 1
            last_page = 1
            while pagina <= min(last_page, max_pag):
                resp = client.get(
                    f"{base_url}/api/materias_legacy",
                    params={
                        "page": pagina,
                        "per_page": per_page_clamped,
                        "data_inicial": data_limpa,
                        "data_final": data_limpa,
                        "situacao_diario": "2",
                    },
                )
                resp.raise_for_status()
                payload = resp.json()

                items = payload.get("data") or []
                total = int(payload.get("total") or len(items))
                last_page = max(1, int(payload.get("last_page") or 1))

                for item in items:
                    pub = _processar_item_publicacao(
                        client,
                        base_url,
                        item,
                        buscar_detalhe=incluir_texto_completo,
                    )
                    pub_id = pub.get("id")
                    if pub_id is not None and pub_id in ids_vistos:
                        continue
                    if pub_id is not None:
                        ids_vistos.add(pub_id)
                    publicacoes.append(pub)

                if not items or pagina >= last_page:
                    break
                pagina += 1

        return {
            "ok": True,
            "fonte": "diario_oficial_cidade_ocidental",
            "data_referencia": data_limpa,
            "total_encontrado": total,
            "publicacoes": publicacoes,
            "mensagem": (
                f"Coletadas {len(publicacoes)} publicacao(oes) do Diario Oficial de Cidade Ocidental "
                f"referentes a {data_limpa}."
            ),
        }
    except (httpx.HTTPError, ValueError) as exc:
        return {
            "ok": False,
            "fonte": "diario_oficial_cidade_ocidental",
            "data_referencia": data_limpa,
            "total_encontrado": 0,
            "publicacoes": [],
            "erro": f"Falha ao consultar publicacoes de {data_limpa}: {exc}",
        }
