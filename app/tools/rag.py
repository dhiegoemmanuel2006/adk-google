"""Ferramenta de consulta e indexacao local (RAG) de editais e convocacoes."""

import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any
import unicodedata

from ..config import RAG_DB_PATH, RAG_SEED_PATH

_STOPWORDS_DOMINIO = frozenset(
    {
        "a",
        "ao",
        "aos",
        "as",
        "chamamento",
        "cidade",
        "com",
        "concurso",
        "convocacao",
        "convocacoes",
        "convocado",
        "convocada",
        "da",
        "das",
        "de",
        "do",
        "dos",
        "e",
        "edital",
        "em",
        "foi",
        "go",
        "ja",
        "lista",
        "municipal",
        "municipio",
        "na",
        "nas",
        "no",
        "nome",
        "nos",
        "o",
        "ocidental",
        "os",
        "ou",
        "para",
        "por",
        "prefeitura",
        "processo",
        "publico",
        "publica",
        "resultado",
        "saiu",
        "se",
        "seletivo",
        "sobre",
        "tem",
        "um",
        "uma",
    }
)


def normalizar_texto(texto: str) -> str:
    """Remove acentos, pontuacao excedente e converte texto para minusculas."""
    decomposed = unicodedata.normalize("NFKD", texto or "")
    sem_acentos = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    limpo = re.sub(r"[^a-zA-Z0-9/\s-]+", " ", sem_acentos.lower())
    return re.sub(r"\s+", " ", limpo).strip()


def extrair_codigos_edital(texto: str) -> set[str]:
    """Extrai numeros de edital no formato N/AAAA normalizando zeros a esquerda."""
    encontrados = re.findall(r"(\d{1,5})\s*/\s*(\d{4})", texto or "")
    return {f"{int(num)}/{ano}" for num, ano in encontrados}


def tokens_significativos(texto: str) -> set[str]:
    """Extrai tokens relevantes ignorando stopwords genericas do dominio."""
    norm = normalizar_texto(texto)
    tokens = set(re.findall(r"[a-z0-9]{2,}", norm))
    return {t for t in tokens if t not in _STOPWORDS_DOMINIO}


_extrair_codigos_edital = extrair_codigos_edital
_tokens_significativos = tokens_significativos


def _conectar_sqlite(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _criar_esquema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS editais (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            edital TEXT NOT NULL UNIQUE,
            edital_normalizado TEXT NOT NULL,
            codigos_edital TEXT NOT NULL,
            concurso TEXT NOT NULL,
            concurso_normalizado TEXT NOT NULL,
            orgao TEXT NOT NULL,
            data_publicacao TEXT NOT NULL,
            edicao_dom TEXT NOT NULL,
            orientacoes TEXT NOT NULL,
            link_oficial TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS convocados (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            edital_id INTEGER NOT NULL REFERENCES editais(id) ON DELETE CASCADE,
            nome TEXT NOT NULL,
            nome_normalizado TEXT NOT NULL,
            cargo TEXT NOT NULL,
            cargo_normalizado TEXT NOT NULL,
            classificacao TEXT NOT NULL,
            prazo_apresentacao TEXT NOT NULL
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS convocacoes_fts USING fts5(
            edital_id UNINDEXED,
            edital,
            concurso,
            orgao,
            nome,
            cargo
        );
        """
    )


def indexar_base_rag(
    seed_path: str | Path | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Indexa os editais e convocacoes do JSON local para o banco SQLite + FTS5.

    Args:
        seed_path: Caminho opcional do arquivo JSON de origem.
        db_path: Caminho opcional do arquivo SQLite de destino.

    Returns:
        Dicionario com o status da indexacao e quantidade de registros carregados.
    """
    origem = Path(seed_path) if seed_path else Path(os.getenv("RAG_SEED_PATH", str(RAG_SEED_PATH)))
    destino = Path(db_path) if db_path else Path(os.getenv("RAG_DB_PATH", str(RAG_DB_PATH)))

    if not origem.exists():
        return {
            "ok": False,
            "erro": f"Arquivo base do RAG nao encontrado: {origem}",
            "total_editais": 0,
            "total_convocados": 0,
        }

    with origem.open("r", encoding="utf-8") as fp:
        registros = json.load(fp)

    conn = _conectar_sqlite(destino)
    try:
        _criar_esquema(conn)
        conn.execute("DELETE FROM convocacoes_fts")
        conn.execute("DELETE FROM convocados")
        conn.execute("DELETE FROM editais")

        total_editais = 0
        total_convocados = 0

        for item in registros:
            edital = str(item["edital"]).strip()
            concurso = str(item["concurso"]).strip()
            orgao = str(item.get("orgao", "")).strip()
            data_pub = str(item.get("data_publicacao", "")).strip()
            edicao_dom = str(item.get("edicao_dom", "")).strip()
            orientacoes = str(item.get("orientacoes", "")).strip()
            link_oficial = str(item.get("link_oficial", "")).strip()

            codigos = sorted(_extrair_codigos_edital(edital))
            cursor = conn.execute(
                """
                INSERT INTO editais (
                    edital, edital_normalizado, codigos_edital,
                    concurso, concurso_normalizado, orgao,
                    data_publicacao, edicao_dom, orientacoes, link_oficial
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    edital,
                    normalizar_texto(edital),
                    ",".join(codigos),
                    concurso,
                    normalizar_texto(concurso),
                    orgao,
                    data_pub,
                    edicao_dom,
                    orientacoes,
                    link_oficial,
                ),
            )
            edital_id = int(cursor.lastrowid)
            total_editais += 1

            convocados = item.get("convocados", [])
            if not convocados:
                conn.execute(
                    """
                    INSERT INTO convocacoes_fts (edital_id, edital, concurso, orgao, nome, cargo)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        edital_id,
                        normalizar_texto(edital),
                        normalizar_texto(concurso),
                        normalizar_texto(orgao),
                        "",
                        "",
                    ),
                )

            for conv in convocados:
                nome = str(conv["nome"]).strip()
                cargo = str(conv.get("cargo", "")).strip()
                classificacao = str(conv.get("classificacao", "")).strip()
                prazo = str(conv.get("prazo_apresentacao", "")).strip()
                conn.execute(
                    """
                    INSERT INTO convocados (
                        edital_id, nome, nome_normalizado,
                        cargo, cargo_normalizado, classificacao, prazo_apresentacao
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        edital_id,
                        nome,
                        normalizar_texto(nome),
                        cargo,
                        normalizar_texto(cargo),
                        classificacao,
                        prazo,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO convocacoes_fts (edital_id, edital, concurso, orgao, nome, cargo)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        edital_id,
                        normalizar_texto(edital),
                        normalizar_texto(concurso),
                        normalizar_texto(orgao),
                        normalizar_texto(nome),
                        normalizar_texto(cargo),
                    ),
                )
                total_convocados += 1

        conn.commit()
        return {
            "ok": True,
            "db_path": str(destino),
            "total_editais": total_editais,
            "total_convocados": total_convocados,
        }
    finally:
        conn.close()


def _garantir_indice_pronto(destino: Path) -> None:
    if not destino.exists():
        indexar_base_rag(db_path=destino)
        return
    conn = _conectar_sqlite(destino)
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='editais'"
        ).fetchone()
        if row is None:
            conn.close()
            indexar_base_rag(db_path=destino)
            return
        total = conn.execute("SELECT COUNT(*) FROM editais").fetchone()[0]
        if total == 0:
            conn.close()
            indexar_base_rag(db_path=destino)
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _nome_corresponde(nome_buscado: str, nome_indexado: str) -> bool:
    alvo = normalizar_texto(nome_buscado)
    if not alvo:
        return False
    registro = normalizar_texto(nome_indexado)
    if alvo == registro:
        return True
    tokens_alvo = [t for t in alvo.split() if len(t) >= 2]
    tokens_registro = set(registro.split())
    if not tokens_alvo:
        return False
    if len(tokens_alvo) >= 2:
        return all(t in tokens_registro for t in tokens_alvo)
    return len(tokens_alvo[0]) >= 4 and tokens_alvo[0] in tokens_registro


def _edital_corresponde(
    row: sqlite3.Row,
    codigos_buscados: set[str],
    tokens_busca: set[str],
    cargos_edital: list[str],
) -> tuple[bool, float]:
    """Avalia se o edital indexado corresponde ao edital ou concurso consultado."""
    codigos_row = {c for c in str(row["codigos_edital"]).split(",") if c}
    if codigos_buscados:
        if codigos_buscados & codigos_row:
            return True, 1.0
        return False, 0.0

    if not tokens_busca:
        return False, 0.0

    texto_edital = " ".join(
        [
            str(row["concurso"]),
            str(row["orgao"]),
            str(row["edital"]),
            " ".join(cargos_edital),
        ]
    )
    tokens_edital = _tokens_significativos(texto_edital)
    intersecao = tokens_busca & tokens_edital
    if not intersecao:
        return False, 0.0

    # Exige ao menos 1 token de dominio especifico ou cobertura relevante.
    score = len(intersecao) / max(len(tokens_busca), 1)
    if len(tokens_busca) == 1:
        return len(intersecao) == 1, score
    return len(intersecao) >= 2 or score >= 0.5, score


def consultar_convocacoes_rag(
    nome_candidato: str = "",
    edital: str = "",
    concurso: str = "",
    consulta_livre: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Consulta a base local indexada (RAG) de editais e convocacoes de Cidade Ocidental.

    Use esta ferramenta SEMPRE em primeiro lugar antes de buscar externamente no Diario Oficial.
    Ela diferencia quando o edital ja esta indexado mas o candidato nao consta na lista
    (`cobertura_rag=True`, `candidato_convocado=False`) de quando o edital/concurso ainda
    nao esta indexado (`cobertura_rag=False`).

    Args:
        nome_candidato: Nome completo ou parcial do candidato consultado.
        edital: Numero/ano do edital informado (ex.: "001/2026").
        concurso: Nome do concurso, processo seletivo ou orgao (ex.: "SMEC Professor").
        consulta_livre: Pergunta completa ou termos adicionais informados pelo usuario.
        db_path: Caminho opcional do banco SQLite (padrao configurado em RAG_DB_PATH).

    Returns:
        Dicionario estruturado com `cobertura_rag`, `candidato_convocado`,
        `editais_indexados_correspondentes`, `convocacoes_encontradas` e `mensagem`.
    """
    destino = Path(db_path) if db_path else Path(os.getenv("RAG_DB_PATH", str(RAG_DB_PATH)))
    _garantir_indice_pronto(destino)

    codigos_buscados = _extrair_codigos_edital(" ".join([edital, concurso, consulta_livre]))
    tokens_edital_ou_concurso = _tokens_significativos(" ".join([edital, concurso]))
    if not tokens_edital_ou_concurso and not nome_candidato.strip():
        tokens_edital_ou_concurso = _tokens_significativos(consulta_livre)

    nome_consulta = nome_candidato.strip()
    if not nome_consulta and not codigos_buscados and not tokens_edital_ou_concurso:
        return {
            "ok": True,
            "fonte": "rag_local",
            "cobertura_rag": False,
            "candidato_convocado": False,
            "editais_indexados_correspondentes": [],
            "convocacoes_encontradas": [],
            "mensagem": "Nenhum termo de busca (nome, edital ou concurso) foi informado para consulta no RAG.",
        }

    conn = _conectar_sqlite(destino)
    try:
        editais_rows = conn.execute("SELECT * FROM editais ORDER BY id").fetchall()
        convocados_por_edital: dict[int, list[sqlite3.Row]] = {}
        for row in conn.execute("SELECT * FROM convocados ORDER BY id").fetchall():
            convocados_por_edital.setdefault(int(row["edital_id"]), []).append(row)

        editais_correspondentes: list[dict[str, Any]] = []
        editais_correspondentes_ids: set[int] = set()
        for ed_row in editais_rows:
            ed_id = int(ed_row["id"])
            cargos = [str(c["cargo"]) for c in convocados_por_edital.get(ed_id, [])]
            corresponde, _score = _edital_corresponde(
                ed_row,
                codigos_buscados,
                tokens_edital_ou_concurso,
                cargos,
            )
            if corresponde:
                editais_correspondentes_ids.add(ed_id)
                editais_correspondentes.append(
                    {
                        "edital": ed_row["edital"],
                        "concurso": ed_row["concurso"],
                        "orgao": ed_row["orgao"],
                        "data_publicacao": ed_row["data_publicacao"],
                        "edicao_dom": ed_row["edicao_dom"],
                        "link_oficial": ed_row["link_oficial"],
                    }
                )

        convocacoes_encontradas: list[dict[str, Any]] = []
        edital_filtrado = bool(codigos_buscados or tokens_edital_ou_concurso)
        edital_por_id = {int(r["id"]): r for r in editais_rows}

        # Busca por nome do candidato dentro dos editais correspondentes (ou em todos se edital nao filtrado).
        candidato_ids_alvo = (
            editais_correspondentes_ids
            if edital_filtrado
            else set(edital_por_id.keys())
        )

        if nome_consulta:
            for ed_id in candidato_ids_alvo:
                ed_row = edital_por_id[ed_id]
                for conv in convocados_por_edital.get(ed_id, []):
                    if _nome_corresponde(nome_consulta, str(conv["nome"])):
                        if ed_id not in editais_correspondentes_ids:
                            editais_correspondentes_ids.add(ed_id)
                            editais_correspondentes.append(
                                {
                                    "edital": ed_row["edital"],
                                    "concurso": ed_row["concurso"],
                                    "orgao": ed_row["orgao"],
                                    "data_publicacao": ed_row["data_publicacao"],
                                    "edicao_dom": ed_row["edicao_dom"],
                                    "link_oficial": ed_row["link_oficial"],
                                }
                            )
                        convocacoes_encontradas.append(
                            {
                                "nome": conv["nome"],
                                "cargo": conv["cargo"],
                                "classificacao": conv["classificacao"],
                                "prazo_apresentacao": conv["prazo_apresentacao"],
                                "edital": ed_row["edital"],
                                "concurso": ed_row["concurso"],
                                "orgao": ed_row["orgao"],
                                "data_publicacao": ed_row["data_publicacao"],
                                "edicao_dom": ed_row["edicao_dom"],
                                "orientacoes": ed_row["orientacoes"],
                                "link_oficial": ed_row["link_oficial"],
                            }
                        )
        elif editais_correspondentes_ids:
            # Usuario consultou um edital/concurso indexado sem especificar nome do candidato.
            for ed_id in editais_correspondentes_ids:
                ed_row = edital_por_id[ed_id]
                for conv in convocados_por_edital.get(ed_id, []):
                    convocacoes_encontradas.append(
                        {
                            "nome": conv["nome"],
                            "cargo": conv["cargo"],
                            "classificacao": conv["classificacao"],
                            "prazo_apresentacao": conv["prazo_apresentacao"],
                            "edital": ed_row["edital"],
                            "concurso": ed_row["concurso"],
                            "orgao": ed_row["orgao"],
                            "data_publicacao": ed_row["data_publicacao"],
                            "edicao_dom": ed_row["edicao_dom"],
                            "orientacoes": ed_row["orientacoes"],
                            "link_oficial": ed_row["link_oficial"],
                        }
                    )

        cobertura_rag = bool(editais_correspondentes)
        candidato_convocado = bool(convocacoes_encontradas)

        if cobertura_rag and candidato_convocado:
            mensagem = (
                f"Encontrado(s) {len(convocacoes_encontradas)} registro(s) na base indexada (RAG)."
            )
        elif cobertura_rag and not candidato_convocado:
            mensagem = (
                f"O edital/concurso esta indexado na base local, mas nao ha convocacao "
                f"registrada para '{nome_consulta}' ate o momento."
            )
        else:
            mensagem = (
                "Nao ha cobertura na base local (RAG) para o edital/concurso ou candidato consultado."
            )

        return {
            "ok": True,
            "fonte": "rag_local",
            "cobertura_rag": cobertura_rag,
            "candidato_convocado": candidato_convocado,
            "editais_indexados_correspondentes": editais_correspondentes,
            "convocacoes_encontradas": convocacoes_encontradas,
            "mensagem": mensagem,
        }
    finally:
        conn.close()
