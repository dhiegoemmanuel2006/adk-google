"""Monitoramento diario (madrugada) e disparo agendado (a partir das 08h) de alertas."""

import argparse
from datetime import datetime, time, timedelta
import json
import os
from pathlib import Path
import sqlite3
import time as time_mod
from typing import Any
from zoneinfo import ZoneInfo

from ..config import ALERTS_DB_PATH, load_schedule_config
from .alertas import _conectar_alertas
from .diario_oficial import buscar_publicacoes_por_data
from .email_sender import enviar_email_convocacao
from .rag import extrair_codigos_edital, normalizar_texto, tokens_significativos


def _agora_local(agora: datetime | None, tz_name: str) -> datetime:
    tz = ZoneInfo(tz_name)
    if agora is None:
        return datetime.now(tz)
    if agora.tzinfo is None:
        return agora.replace(tzinfo=tz)
    return agora.astimezone(tz)


def _conectar_fila(db_path: Path) -> sqlite3.Connection:
    conn = _conectar_alertas(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alertas_fila (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alerta_id INTEGER NOT NULL REFERENCES alertas_email(id) ON DELETE CASCADE,
            materia_id TEXT NOT NULL,
            data_referencia TEXT NOT NULL,
            email_destino TEXT NOT NULL,
            assunto_edital TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            agendado_para TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pendente',
            tentativas INTEGER NOT NULL DEFAULT 0,
            ultimo_erro TEXT NOT NULL DEFAULT '',
            criado_em TEXT NOT NULL,
            enviado_em TEXT NOT NULL DEFAULT '',
            UNIQUE(alerta_id, materia_id)
        )
        """
    )
    return conn


def _candidato_mencionado_no_texto(nome_candidato: str, texto_pub: str) -> bool:
    nome_norm = normalizar_texto(nome_candidato)
    if not nome_norm:
        return False
    texto_norm = normalizar_texto(texto_pub)
    if nome_norm in texto_norm:
        return True
    tokens = [t for t in nome_norm.split() if len(t) >= 2]
    return len(tokens) >= 2 and all(t in texto_norm for t in tokens)


def _publicacao_corresponde_ao_alerta(
    alerta: sqlite3.Row, pub: dict[str, Any]
) -> tuple[bool, bool]:
    edital_alvo = str(alerta["edital_ou_concurso"] or "")
    nome_candidato = str(alerta["nome_candidato"] or "")

    texto_pub = " ".join(
        [
            str(pub.get("titulo") or ""),
            str(pub.get("resumo") or ""),
            str(pub.get("texto_completo") or ""),
            str(pub.get("orgao") or ""),
            str(pub.get("tipo") or ""),
        ]
    )

    mencionado = _candidato_mencionado_no_texto(nome_candidato, texto_pub)
    codigos_alerta = extrair_codigos_edital(edital_alvo)
    codigos_pub = extrair_codigos_edital(texto_pub)

    if codigos_alerta:
        return bool(codigos_alerta & codigos_pub), mencionado

    tokens_alerta = tokens_significativos(edital_alvo)
    tokens_pub = tokens_significativos(texto_pub)
    if tokens_alerta:
        inter = tokens_alerta & tokens_pub
        if len(tokens_alerta) == 1:
            return len(inter) == 1, mencionado
        return len(inter) >= 2 or (len(inter) / len(tokens_alerta)) >= 0.6, mencionado

    return mencionado, mencionado


def _montar_payload_alerta(
    alerta: sqlite3.Row, pub: dict[str, Any], candidato_mencionado: bool
) -> dict[str, str]:
    nome_cadastrado = str(alerta["nome_candidato"] or "").strip()
    if nome_cadastrado and candidato_mencionado:
        nome_exibicao = f"{nome_cadastrado} (mencionado na publicação)"
    elif nome_cadastrado:
        nome_exibicao = f"{nome_cadastrado} (acompanhamento do edital)"
    else:
        nome_exibicao = "Acompanhamento geral do edital"

    conteudo_integral = (
        str(pub.get("texto_completo") or "").strip()
        or str(pub.get("trecho_relevante") or "").strip()
        or str(pub.get("resumo") or "").strip()
        or "Consulte a íntegra da publicação oficial no Diário Oficial."
    )

    return {
        "titulo_publicacao": str(pub.get("titulo") or "Publicação no Diário Oficial"),
        "orgao": str(pub.get("orgao") or "Prefeitura Municipal de Cidade Ocidental"),
        "edital_ou_concurso": str(alerta["edital_ou_concurso"] or ""),
        "nome_candidato": nome_exibicao,
        "cargo": str(pub.get("tipo") or "Conforme publicação oficial"),
        "classificacao": "Ver íntegra da publicação",
        "data_publicacao": str(pub.get("data_publicacao") or ""),
        "edicao_dom": str(pub.get("edicao_dom") or "Diário Oficial de Cidade Ocidental"),
        "prazo_apresentacao": "Conforme publicação oficial",
        "orientacoes": conteudo_integral,
        "link_oficial": str(pub.get("link_oficial") or ""),
        "link_pdf_diario": str(pub.get("link_pdf_diario") or pub.get("link_oficial") or ""),
    }


def verificar_publicacoes_dia_anterior(
    data_referencia: str | None = None,
    agora: datetime | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Verifica publicacoes do dia anterior no DOM e enfileira alertas para envio a partir das 08h."""
    cfg = load_schedule_config()
    now_local = _agora_local(agora, cfg["timezone"])
    data_ref = (
        data_referencia.strip()
        if data_referencia
        else (now_local.date() - timedelta(days=1)).isoformat()
    )

    hora_envio = int(cfg["envio_manha"]["hora_minima"])
    minuto_envio = int(cfg["envio_manha"]["minuto"])
    agendado_dt = datetime.combine(
        now_local.date(),
        time(hora_envio, minuto_envio),
        tzinfo=now_local.tzinfo,
    )
    agendado_para = agendado_dt.isoformat()

    destino = Path(db_path) if db_path else Path(os.getenv("ALERTS_DB_PATH", str(ALERTS_DB_PATH)))
    conn = _conectar_fila(destino)
    try:
        alertas = conn.execute(
            """
            SELECT id, email, edital_ou_concurso, nome_candidato
            FROM alertas_email
            WHERE ativo = 1
            ORDER BY id ASC
            """
        ).fetchall()

        if not alertas:
            return {
                "ok": True,
                "data_referencia": data_ref,
                "agendado_para": agendado_para,
                "total_alertas_ativos": 0,
                "publicacoes_verificadas": 0,
                "enfileirados": 0,
                "ja_enfileirados": 0,
                "mensagem": f"Nenhum alerta ativo para verificar em {data_ref}.",
            }

        dom_res = buscar_publicacoes_por_data(data_ref, incluir_texto_completo=True)
        if not dom_res.get("ok"):
            return {
                "ok": False,
                "data_referencia": data_ref,
                "agendado_para": agendado_para,
                "total_alertas_ativos": len(alertas),
                "publicacoes_verificadas": 0,
                "enfileirados": 0,
                "ja_enfileirados": 0,
                "erro": dom_res.get("erro", "Erro ao consultar Diario Oficial."),
            }

        publicacoes = dom_res.get("publicacoes") or []
        enfileirados = 0
        ja_enfileirados = 0
        criado_em = now_local.isoformat()

        for pub in publicacoes:
            materia_id = str(pub.get("id") or pub.get("titulo") or "").strip()
            if not materia_id:
                continue
            for alerta in alertas:
                corresponde, mencionado = _publicacao_corresponde_ao_alerta(alerta, pub)
                if not corresponde:
                    continue

                payload = _montar_payload_alerta(alerta, pub, mencionado)
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO alertas_fila (
                        alerta_id, materia_id, data_referencia,
                        email_destino, assunto_edital, payload_json,
                        agendado_para, status, tentativas, ultimo_erro, criado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pendente', 0, '', ?)
                    """,
                    (
                        int(alerta["id"]),
                        materia_id,
                        data_ref,
                        str(alerta["email"]),
                        str(alerta["edital_ou_concurso"]),
                        json.dumps(payload, ensure_ascii=False),
                        agendado_para,
                        criado_em,
                    ),
                )
                if cursor.rowcount > 0:
                    enfileirados += 1
                else:
                    ja_enfileirados += 1

        conn.commit()
        return {
            "ok": True,
            "data_referencia": data_ref,
            "agendado_para": agendado_para,
            "total_alertas_ativos": len(alertas),
            "publicacoes_verificadas": len(publicacoes),
            "enfileirados": enfileirados,
            "ja_enfileirados": ja_enfileirados,
            "mensagem": (
                f"Verificacao de {data_ref} concluida: {len(publicacoes)} publicacao(oes) "
                f"analisada(s), {enfileirados} novo(s) alerta(s) enfileirado(s) para {agendado_para}."
            ),
        }
    finally:
        conn.close()


def enviar_alertas_pendentes(
    agora: datetime | None = None,
    forcar_horario: bool = False,
    db_path: str | None = None,
    max_tentativas: int | None = None,
) -> dict[str, Any]:
    """Envia os alertas pendentes da fila apenas a partir das 08h00 (horario local)."""
    cfg = load_schedule_config()
    now_local = _agora_local(agora, cfg["timezone"])
    hora_min = int(cfg["envio_manha"]["hora_minima"])
    minuto_min = int(cfg["envio_manha"]["minuto"])
    limite_tentativas = (
        max_tentativas
        if max_tentativas is not None
        else int(cfg["envio_manha"]["max_tentativas"])
    )

    destino = Path(db_path) if db_path else Path(os.getenv("ALERTS_DB_PATH", str(ALERTS_DB_PATH)))
    if not destino.exists():
        return {
            "ok": True,
            "aguardando_horario": False,
            "enviados": 0,
            "erros": 0,
            "pendentes_restantes": 0,
            "mensagem": "Nenhum banco de alertas encontrado ainda.",
        }

    conn = _conectar_fila(destino)
    try:
        rows = conn.execute(
            """
            SELECT *
            FROM alertas_fila
            WHERE status IN ('pendente', 'erro') AND tentativas < ?
            ORDER BY id ASC
            """,
            (limite_tentativas,),
        ).fetchall()

        janela_aberta = (now_local.hour, now_local.minute) >= (hora_min, minuto_min)
        if not forcar_horario and not janela_aberta:
            return {
                "ok": True,
                "aguardando_horario": True,
                "horario_atual": now_local.isoformat(),
                "horario_minimo": f"{hora_min:02d}:{minuto_min:02d}",
                "enviados": 0,
                "erros": 0,
                "pendentes_restantes": len(rows),
                "mensagem": (
                    f"Envio bloqueado antes das {hora_min:02d}:{minuto_min:02d} "
                    f"({cfg['timezone']}). {len(rows)} alerta(s) aguardando janela matinal."
                ),
            }

        enviados = 0
        erros = 0
        ainda_nao_elegiveis = 0

        for row in rows:
            agendado_dt = datetime.fromisoformat(str(row["agendado_para"]))
            if agendado_dt.tzinfo is None:
                agendado_dt = agendado_dt.replace(tzinfo=now_local.tzinfo)
            else:
                agendado_dt = agendado_dt.astimezone(now_local.tzinfo)

            if not forcar_horario and agendado_dt > now_local:
                ainda_nao_elegiveis += 1
                continue

            payload = json.loads(str(row["payload_json"]))
            envio = enviar_email_convocacao(
                destinatario=str(row["email_destino"]),
                edital_ou_concurso=payload.get("edital_ou_concurso", str(row["assunto_edital"])),
                nome_candidato=payload.get("nome_candidato", ""),
                cargo=payload.get("cargo", ""),
                data_publicacao=payload.get("data_publicacao", ""),
                orientacoes=payload.get("orientacoes", ""),
                classificacao=payload.get("classificacao", ""),
                edicao_dom=payload.get("edicao_dom", ""),
                prazo_apresentacao=payload.get("prazo_apresentacao", ""),
                link_oficial=payload.get("link_oficial", ""),
                titulo_publicacao=payload.get("titulo_publicacao", ""),
                orgao=payload.get("orgao", ""),
                link_pdf_diario=payload.get("link_pdf_diario", ""),
            )

            novas_tentativas = int(row["tentativas"]) + 1
            if envio.get("enviado"):
                conn.execute(
                    """
                    UPDATE alertas_fila
                    SET status = 'enviado',
                        tentativas = ?,
                        ultimo_erro = '',
                        enviado_em = ?
                    WHERE id = ?
                    """,
                    (novas_tentativas, now_local.isoformat(), int(row["id"])),
                )
                enviados += 1
            else:
                conn.execute(
                    """
                    UPDATE alertas_fila
                    SET status = 'erro',
                        tentativas = ?,
                        ultimo_erro = ?
                    WHERE id = ?
                    """,
                    (novas_tentativas, str(envio.get("erro") or "Erro SMTP"), int(row["id"])),
                )
                erros += 1

        conn.commit()
        pendentes_restantes = conn.execute(
            "SELECT COUNT(*) FROM alertas_fila WHERE status IN ('pendente', 'erro') AND tentativas < ?",
            (limite_tentativas,),
        ).fetchone()[0]

        return {
            "ok": erros == 0,
            "aguardando_horario": False,
            "enviados": enviados,
            "erros": erros,
            "ainda_nao_elegiveis": ainda_nao_elegiveis,
            "pendentes_restantes": int(pendentes_restantes),
            "mensagem": (
                f"Processamento de alertas concluido: {enviados} enviado(s), "
                f"{erros} erro(s), {pendentes_restantes} pendente(s)."
            ),
        }
    finally:
        conn.close()


def listar_fila_alertas(status: str = "", db_path: str | None = None) -> dict[str, Any]:
    """Lista os itens da fila diaria de alertas (pendente, enviado ou erro)."""
    destino = Path(db_path) if db_path else Path(os.getenv("ALERTS_DB_PATH", str(ALERTS_DB_PATH)))
    if not destino.exists():
        return {"ok": True, "total": 0, "itens": []}

    conn = _conectar_fila(destino)
    try:
        if status.strip():
            rows = conn.execute(
                "SELECT * FROM alertas_fila WHERE status = ? ORDER BY id DESC",
                (status.strip(),),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM alertas_fila ORDER BY id DESC").fetchall()
        return {"ok": True, "total": len(rows), "itens": [dict(r) for r in rows]}
    finally:
        conn.close()


def executar_daemon(intervalo_segundos: int = 60) -> None:
    """Loop continuo de agendamento: verifica na madrugada e envia a partir das 08h."""
    cfg = load_schedule_config()
    tz_name = cfg["timezone"]
    hora_check = int(cfg["verificacao_madrugada"]["hora"])
    minuto_check = int(cfg["verificacao_madrugada"]["minuto"])
    hora_envio = int(cfg["envio_manha"]["hora_minima"])
    minuto_envio = int(cfg["envio_manha"]["minuto"])

    ultima_data_verificada = ""
    while True:
        agora = _agora_local(None, tz_name)
        hoje_str = agora.date().isoformat()

        if ultima_data_verificada != hoje_str and (agora.hour, agora.minute) >= (
            hora_check,
            minuto_check,
        ):
            res_verif = verificar_publicacoes_dia_anterior(agora=agora)
            print("[madrugada]", json.dumps(res_verif, ensure_ascii=False))
            if res_verif.get("ok"):
                ultima_data_verificada = hoje_str

        if (agora.hour, agora.minute) >= (hora_envio, minuto_envio):
            fila = listar_fila_alertas(status="pendente")
            if fila["total"] > 0:
                res_envio = enviar_alertas_pendentes(agora=agora)
                print("[08h+]", json.dumps(res_envio, ensure_ascii=False))

        time_mod.sleep(max(10, intervalo_segundos))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Monitor diario do DOM de Cidade Ocidental (madrugada -> 08h)."
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    p_ver = sub.add_parser("verificar", help="Verifica publicacoes do dia anterior e enfileira.")
    p_ver.add_argument("--data", default=None, help="Data YYYY-MM-DD (padrao: ontem).")

    p_env = sub.add_parser("enviar", help="Envia alertas pendentes (respeitando 08h).")
    p_env.add_argument(
        "--forcar",
        action="store_true",
        help="Forca envio mesmo antes das 08h00 para testes manuais.",
    )

    p_st = sub.add_parser("status", help="Lista fila diaria de alertas.")
    p_st.add_argument("--status", default="", help="Filtro: pendente | enviado | erro.")

    p_dm = sub.add_parser("daemon", help="Executa loop agendado (03h verifica, 08h+ envia).")
    p_dm.add_argument("--intervalo", type=int, default=60, help="Intervalo em segundos.")

    args = parser.parse_args()
    if args.comando == "verificar":
        print(json.dumps(verificar_publicacoes_dia_anterior(data_referencia=args.data), ensure_ascii=False, indent=2))
    elif args.comando == "enviar":
        print(json.dumps(enviar_alertas_pendentes(forcar_horario=args.forcar), ensure_ascii=False, indent=2))
    elif args.comando == "status":
        print(json.dumps(listar_fila_alertas(status=args.status), ensure_ascii=False, indent=2))
    elif args.comando == "daemon":
        executar_daemon(intervalo_segundos=args.intervalo)


if __name__ == "__main__":
    main()
