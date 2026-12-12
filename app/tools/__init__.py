"""Ferramentas do Monitor de Convocacoes — Cidade Ocidental."""

from .alertas import listar_alertas_email, registrar_alerta_email
from .diario_oficial import buscar_diario_oficial, buscar_publicacoes_por_data
from .email_sender import (
    enviar_email_confirmacao_alerta,
    enviar_email_convocacao,
    enviar_email_gmail,
    renderizar_template_email,
    validar_email,
)
from .monitor_diario import (
    enviar_alertas_pendentes,
    listar_fila_alertas,
    verificar_publicacoes_dia_anterior,
)
from .rag import consultar_convocacoes_rag, indexar_base_rag

__all__ = [
    "consultar_convocacoes_rag",
    "indexar_base_rag",
    "buscar_diario_oficial",
    "buscar_publicacoes_por_data",
    "registrar_alerta_email",
    "listar_alertas_email",
    "validar_email",
    "renderizar_template_email",
    "enviar_email_gmail",
    "enviar_email_confirmacao_alerta",
    "enviar_email_convocacao",
    "verificar_publicacoes_dia_anterior",
    "enviar_alertas_pendentes",
    "listar_fila_alertas",
]
