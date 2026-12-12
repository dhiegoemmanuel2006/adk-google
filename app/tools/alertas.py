"""Ferramentas de cadastro e consulta de alertas automaticos por e-mail."""

from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
from typing import Any

from ..config import ALERTS_DB_PATH
from .email_sender import enviar_email_confirmacao_alerta, validar_email
from .rag import normalizar_texto


def _conectar_alertas(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alertas_email (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            email_normalizado TEXT NOT NULL,
            edital_ou_concurso TEXT NOT NULL,
            edital_normalizado TEXT NOT NULL,
            nome_candidato TEXT NOT NULL DEFAULT '',
            canal TEXT NOT NULL DEFAULT 'email',
            ativo INTEGER NOT NULL DEFAULT 1,
            criado_em TEXT NOT NULL,
            UNIQUE(email_normalizado, edital_normalizado)
        )
        """
    )
    return conn


def registrar_alerta_email(
    email: str,
    edital_ou_concurso: str,
    nome_candidato: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Valida e persiste um alerta automatico por e-mail no banco SQLite local.

    Nao persiste dados quando o e-mail e invalido ou quando o edital/concurso esta ausente.

    Args:
        email: Endereco de e-mail valido do candidato para receber notificacoes.
        edital_ou_concurso: Numero do edital ou nome do concurso/processo seletivo.
        nome_candidato: Nome opcional do candidato a monitorar.
        db_path: Caminho opcional do SQLite de alertas (padrao ALERTS_DB_PATH).

    Returns:
        Dicionario com `ok`, `persistido`, `alerta_id`, `email`, `edital_ou_concurso` e `mensagem`.
    """
    email_limpo = (email or "").strip()
    edital_limpo = (edital_ou_concurso or "").strip()
    nome_limpo = (nome_candidato or "").strip()

    if not validar_email(email_limpo):
        return {
            "ok": False,
            "persistido": False,
            "erro": f"E-mail invalido: '{email_limpo}'. Informe um e-mail no formato usuario@dominio.com.",
        }

    edital_norm = normalizar_texto(edital_limpo)
    if len(edital_norm) < 2:
        return {
            "ok": False,
            "persistido": False,
            "erro": "Informe o numero do edital ou nome do concurso/processo seletivo de interesse.",
        }

    email_norm = email_limpo.lower()
    destino = Path(db_path) if db_path else Path(os.getenv("ALERTS_DB_PATH", str(ALERTS_DB_PATH)))
    agora = datetime.now(timezone.utc).isoformat()

    conn = _conectar_alertas(destino)
    try:
        existente = conn.execute(
            """
            SELECT id, email, edital_ou_concurso, nome_candidato, canal, criado_em
            FROM alertas_email
            WHERE email_normalizado = ? AND edital_normalizado = ? AND ativo = 1
            """,
            (email_norm, edital_norm),
        ).fetchone()

        if existente is not None:
            return {
                "ok": True,
                "persistido": True,
                "duplicado": True,
                "alerta_id": int(existente["id"]),
                "email": existente["email"],
                "edital_ou_concurso": existente["edital_ou_concurso"],
                "nome_candidato": existente["nome_candidato"],
                "canal": existente["canal"],
                "email_confirmacao_enviado": False,
                "mensagem": (
                    f"Alerta ja cadastrado (ID {existente['id']}) para {existente['email']} "
                    f"em '{existente['edital_ou_concurso']}'."
                ),
            }

        cursor = conn.execute(
            """
            INSERT INTO alertas_email (
                email, email_normalizado,
                edital_ou_concurso, edital_normalizado,
                nome_candidato, canal, ativo, criado_em
            ) VALUES (?, ?, ?, ?, ?, 'email', 1, ?)
            """,
            (email_limpo, email_norm, edital_limpo, edital_norm, nome_limpo, agora),
        )
        conn.commit()
        alerta_id = int(cursor.lastrowid)

        email_confirmacao_enviado = False
        email_confirmacao_erro = ""
        smtp_configurado = bool(
            os.getenv("SMTP_USER", "").strip()
            and os.getenv("SMTP_PASSWORD", "").strip()
        )
        enviar_auto = os.getenv("SMTP_SEND_ON_REGISTER", "true").strip().lower() == "true"

        if smtp_configurado and enviar_auto:
            envio = enviar_email_confirmacao_alerta(
                destinatario=email_limpo,
                edital_ou_concurso=edital_limpo,
                alerta_id=alerta_id,
                nome_candidato=nome_limpo,
            )
            email_confirmacao_enviado = bool(envio.get("enviado"))
            if not email_confirmacao_enviado:
                email_confirmacao_erro = str(envio.get("erro") or "")

        resultado: dict[str, Any] = {
            "ok": True,
            "persistido": True,
            "duplicado": False,
            "alerta_id": alerta_id,
            "email": email_limpo,
            "edital_ou_concurso": edital_limpo,
            "nome_candidato": nome_limpo,
            "canal": "email",
            "email_confirmacao_enviado": email_confirmacao_enviado,
            "mensagem": (
                f"Alerta registrado com sucesso (ID {alerta_id}) por e-mail ({email_limpo}) "
                f"para '{edital_limpo}'."
            ),
        }
        if email_confirmacao_erro:
            resultado["email_confirmacao_erro"] = email_confirmacao_erro
        return resultado
    finally:
        conn.close()


def listar_alertas_email(
    email: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Lista alertas automaticos por e-mail cadastrados no banco SQLite local.

    Args:
        email: Filtro opcional por endereco de e-mail.
        db_path: Caminho opcional do SQLite de alertas.

    Returns:
        Dicionario com `ok`, `total` e lista `alertas`.
    """
    destino = Path(db_path) if db_path else Path(os.getenv("ALERTS_DB_PATH", str(ALERTS_DB_PATH)))
    if not destino.exists():
        return {"ok": True, "total": 0, "alertas": []}

    conn = _conectar_alertas(destino)
    try:
        email_limpo = (email or "").strip().lower()
        if email_limpo:
            rows = conn.execute(
                """
                SELECT id, email, edital_ou_concurso, nome_candidato, canal, criado_em
                FROM alertas_email
                WHERE ativo = 1 AND email_normalizado = ?
                ORDER BY id DESC
                """,
                (email_limpo,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, email, edital_ou_concurso, nome_candidato, canal, criado_em
                FROM alertas_email
                WHERE ativo = 1
                ORDER BY id DESC
                """
            ).fetchall()

        alertas = [dict(row) for row in rows]
        return {"ok": True, "total": len(alertas), "alertas": alertas}
    finally:
        conn.close()
