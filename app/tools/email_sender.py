"""Renderizacao de templates e envio de e-mails via SMTP do Gmail."""

from email.message import EmailMessage
from email.utils import formataddr
import html
import os
import re
import smtplib
import ssl
from string import Template
from typing import Any

from ..config import DOM_API_BASE_URL, TEMPLATES_DIR

_EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_TEMPLATES_VALIDOS = frozenset({"alerta_confirmacao", "alerta_convocacao"})


def validar_email(email: str) -> bool:
    """Valida se o endereco de e-mail possui formato valido."""
    if not isinstance(email, str):
        return False
    candidato = email.strip()
    if not candidato or " " in candidato or ".." in candidato:
        return False
    return bool(_EMAIL_REGEX.match(candidato))


def _preparar_contexto(tipo: str, contexto: dict[str, Any]) -> dict[str, str]:
    base_dom = os.getenv("DOM_API_BASE_URL", DOM_API_BASE_URL).rstrip("/") + "/"
    valores = {k: ("" if v is None else str(v).strip()) for k, v in contexto.items()}

    if tipo == "alerta_confirmacao":
        return {
            "alerta_id": valores.get("alerta_id") or "-",
            "edital_ou_concurso": valores.get("edital_ou_concurso") or "Não informado",
            "nome_candidato": valores.get("nome_candidato") or "Não especificado",
            "email": valores.get("email") or "-",
            "link_dom": valores.get("link_dom") or base_dom,
        }

    return {
        "titulo_publicacao": valores.get("titulo_publicacao") or "Nova publicação no Diário Oficial",
        "orgao": valores.get("orgao") or "Prefeitura Municipal de Cidade Ocidental",
        "nome_candidato": valores.get("nome_candidato") or "Candidato(a) / Interessado(a)",
        "cargo": valores.get("cargo") or "Conforme edital",
        "classificacao": valores.get("classificacao") or "Não informada",
        "edital_ou_concurso": valores.get("edital_ou_concurso") or "Edital não informado",
        "data_publicacao": valores.get("data_publicacao") or "Não informada",
        "edicao_dom": valores.get("edicao_dom") or "Diário Oficial de Cidade Ocidental",
        "prazo_apresentacao": valores.get("prazo_apresentacao") or "Conforme edital",
        "orientacoes": valores.get("orientacoes")
        or "Consulte a íntegra da publicação no Diário Oficial de Cidade Ocidental.",
        "link_oficial": valores.get("link_oficial") or base_dom,
        "link_pdf_diario": valores.get("link_pdf_diario") or valores.get("link_oficial") or base_dom,
    }


def renderizar_template_email(tipo: str, contexto: dict[str, Any]) -> dict[str, str]:
    """Renderiza os templates HTML e texto de um e-mail com escape seguro para HTML."""
    if tipo not in _TEMPLATES_VALIDOS:
        disponiveis = ", ".join(sorted(_TEMPLATES_VALIDOS))
        raise ValueError(f"Template '{tipo}' invalido. Disponiveis: {disponiveis}")

    html_path = TEMPLATES_DIR / f"{tipo}.html"
    txt_path = TEMPLATES_DIR / f"{tipo}.txt"
    if not html_path.exists() or not txt_path.exists():
        raise FileNotFoundError(f"Arquivos de template ausentes para '{tipo}' em {TEMPLATES_DIR}")

    dados_texto = _preparar_contexto(tipo, contexto)
    dados_html = {k: html.escape(v, quote=True) for k, v in dados_texto.items()}

    html_renderizado = Template(html_path.read_text(encoding="utf-8")).safe_substitute(
        dados_html
    )
    texto_renderizado = Template(txt_path.read_text(encoding="utf-8")).safe_substitute(
        dados_texto
    )

    edital = dados_texto["edital_ou_concurso"]
    if tipo == "alerta_confirmacao":
        assunto = f"[Cidade Ocidental] Alerta cadastrado: {edital}"
    else:
        assunto = f"[Cidade Ocidental] Nova convocação — {edital}"

    return {
        "assunto": assunto,
        "html": html_renderizado,
        "texto": texto_renderizado,
    }


def enviar_email_gmail(
    destinatario: str,
    assunto: str,
    corpo_texto: str,
    corpo_html: str = "",
) -> dict[str, Any]:
    """Envia um e-mail via servidor SMTP do Gmail (STARTTLS na porta 587 ou SSL na 465)."""
    destino = (destinatario or "").strip()
    if not validar_email(destino):
        return {
            "ok": False,
            "enviado": False,
            "destinatario": destino,
            "erro": f"E-mail de destino invalido: '{destino}'.",
        }

    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    if not smtp_user or not smtp_password:
        return {
            "ok": False,
            "enviado": False,
            "destinatario": destino,
            "erro": (
                "Credenciais SMTP do Gmail nao configuradas. Defina SMTP_USER e "
                "SMTP_PASSWORD (Senha de App do Google) no arquivo .env."
            ),
        }

    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    from_name = (
        os.getenv("SMTP_FROM_NAME", "Monitor de Convocacoes — Cidade Ocidental").strip()
        or "Monitor de Convocacoes — Cidade Ocidental"
    )

    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = formataddr((from_name, smtp_user))
    msg["To"] = destino
    msg.set_content(corpo_texto)
    if corpo_html:
        msg.add_alternative(corpo_html, subtype="html")

    ssl_context = ssl.create_default_context()
    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15, context=ssl_context) as smtp:
                smtp.login(smtp_user, smtp_password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ssl_context)
                smtp.ehlo()
                smtp.login(smtp_user, smtp_password)
                smtp.send_message(msg)

        return {
            "ok": True,
            "enviado": True,
            "destinatario": destino,
            "assunto": assunto,
            "servidor": f"{smtp_host}:{smtp_port}",
            "mensagem": f"E-mail enviado com sucesso para {destino}.",
        }
    except smtplib.SMTPAuthenticationError as exc:
        return {
            "ok": False,
            "enviado": False,
            "destinatario": destino,
            "erro": (
                "Falha de autenticacao no SMTP do Gmail. Verifique SMTP_USER e use uma "
                f"Senha de App (App Password) do Google em SMTP_PASSWORD: {exc}"
            ),
        }
    except (smtplib.SMTPException, OSError) as exc:
        return {
            "ok": False,
            "enviado": False,
            "destinatario": destino,
            "erro": f"Falha ao enviar e-mail via Gmail SMTP: {exc}",
        }


def enviar_email_confirmacao_alerta(
    destinatario: str,
    edital_ou_concurso: str,
    alerta_id: int | str,
    nome_candidato: str = "",
) -> dict[str, Any]:
    """Renderiza e envia o e-mail de confirmacao de cadastro de alerta."""
    renderizado = renderizar_template_email(
        "alerta_confirmacao",
        {
            "alerta_id": alerta_id,
            "edital_ou_concurso": edital_ou_concurso,
            "nome_candidato": nome_candidato,
            "email": destinatario,
        },
    )
    return enviar_email_gmail(
        destinatario=destinatario,
        assunto=renderizado["assunto"],
        corpo_texto=renderizado["texto"],
        corpo_html=renderizado["html"],
    )


def enviar_email_convocacao(
    destinatario: str,
    edital_ou_concurso: str,
    nome_candidato: str,
    cargo: str,
    data_publicacao: str,
    orientacoes: str = "",
    classificacao: str = "",
    edicao_dom: str = "",
    prazo_apresentacao: str = "",
    link_oficial: str = "",
    titulo_publicacao: str = "",
    orgao: str = "",
    link_pdf_diario: str = "",
) -> dict[str, Any]:
    """Renderiza e envia o e-mail de notificacao de nova convocacao encontrada."""
    renderizado = renderizar_template_email(
        "alerta_convocacao",
        {
            "titulo_publicacao": titulo_publicacao,
            "orgao": orgao,
            "edital_ou_concurso": edital_ou_concurso,
            "nome_candidato": nome_candidato,
            "cargo": cargo,
            "data_publicacao": data_publicacao,
            "orientacoes": orientacoes,
            "classificacao": classificacao,
            "edicao_dom": edicao_dom,
            "prazo_apresentacao": prazo_apresentacao,
            "link_oficial": link_oficial,
            "link_pdf_diario": link_pdf_diario,
        },
    )
    return enviar_email_gmail(
        destinatario=destinatario,
        assunto=renderizado["assunto"],
        corpo_texto=renderizado["texto"],
        corpo_html=renderizado["html"],
    )
