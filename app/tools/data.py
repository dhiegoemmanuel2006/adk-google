"""Ferramenta de data e hora atual no fuso horario de Sao Paulo."""

from datetime import datetime
from zoneinfo import ZoneInfo

FUSO = "America/Sao_Paulo"

_DIAS_SEMANA = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)


def data_atual() -> dict:
    """Retorna a data e a hora atuais no fuso horario de Sao Paulo.

    Returns:
        dict: campos "ok", "data" (YYYY-MM-DD), "hora" (HH:MM),
        "dia_semana", "ano" e "fuso".
    """
    agora = datetime.now(ZoneInfo(FUSO))
    return {
        "ok": True,
        "data": agora.strftime("%Y-%m-%d"),
        "hora": agora.strftime("%H:%M"),
        "dia_semana": _DIAS_SEMANA[agora.weekday()],
        "ano": agora.year,
        "fuso": FUSO,
    }
