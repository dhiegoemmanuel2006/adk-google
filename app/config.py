"""Configuracao compartilhada do projeto (YAML de modelos, prompts e caminhos)."""

from functools import lru_cache
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import yaml

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIGS_DIR = ROOT_DIR / "configs"
PROMPTS_DIR = CONFIGS_DIR / "prompts"
TEMPLATES_DIR = CONFIGS_DIR / "templates"
MODELS_CONFIG_PATH = CONFIGS_DIR / "models.yaml"
SCHEDULE_CONFIG_PATH = CONFIGS_DIR / "schedule.yaml"
DATA_DIR = ROOT_DIR / "data"

APP_NAME = "app"
DOM_API_BASE_URL = os.getenv(
    "DOM_API_BASE_URL", "https://dom.cidadeocidental.go.gov.br"
).rstrip("/")
RAG_SEED_PATH = Path(
    os.getenv("RAG_SEED_PATH", str(DATA_DIR / "base_convocacoes.json"))
)
RAG_DB_PATH = Path(
    os.getenv("RAG_DB_PATH", str(DATA_DIR / "rag_convocacoes.db"))
)
ALERTS_DB_PATH = Path(
    os.getenv("ALERTS_DB_PATH", str(DATA_DIR / "alertas.db"))
)
MAX_TOOL_STEPS = int(os.getenv("ADK_MAX_TOOL_STEPS", "5"))


@lru_cache(maxsize=1)
def load_models_config() -> dict[str, Any]:
    """Carrega configuracao de modelos Gemini a partir de configs/models.yaml."""
    if not MODELS_CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"Arquivo de configuracao de modelos nao encontrado: {MODELS_CONFIG_PATH}"
        )
    with MODELS_CONFIG_PATH.open("r", encoding="utf-8") as fp:
        data = yaml.safe_load(fp) or {}
    if not isinstance(data, dict) or "profiles" not in data:
        raise ValueError("configs/models.yaml deve conter a chave 'profiles'.")
    return data


def _validar_modelo_gemini(model_name: str) -> str:
    if not model_name.startswith("gemini-"):
        raise ValueError(
            f"Modelo '{model_name}' invalido: use apenas modelos da familia Gemini (gemini-*)."
        )
    return model_name


def get_model_name(profile: str | None = None) -> str:
    """Resolve o modelo Gemini via ADK_MODEL ou perfil em configs/models.yaml."""
    override = os.getenv("ADK_MODEL", "").strip()
    if override and profile is None:
        return _validar_modelo_gemini(override)

    cfg = load_models_config()
    selected_profile = (
        profile
        or os.getenv("ADK_MODEL_PROFILE", "").strip()
        or cfg.get("default_profile", "flash")
    )
    profiles = cfg.get("profiles", {})
    if selected_profile not in profiles:
        disponiveis = ", ".join(sorted(profiles.keys()))
        raise KeyError(
            f"Perfil de modelo '{selected_profile}' nao encontrado. Disponiveis: {disponiveis}"
        )
    model_name = str(profiles[selected_profile]["model"]).strip()
    return _validar_modelo_gemini(model_name)


def get_eval_judge_model() -> str:
    """Retorna o modelo Gemini juiz configurado para avaliacoes DeepEval."""
    override = os.getenv("DEEPEVAL_GEMINI_MODEL", "").strip()
    if override:
        return _validar_modelo_gemini(override)
    cfg = load_models_config()
    judge_cfg = cfg.get("eval_judge", {})
    model_name = str(judge_cfg.get("model", get_model_name("flash"))).strip()
    return _validar_modelo_gemini(model_name)


@lru_cache(maxsize=16)
def load_prompt(name: str) -> dict[str, str]:
    """Carrega description e instruction de configs/prompts/{name}.yaml."""
    prompt_path = PROMPTS_DIR / f"{name}.yaml"
    if not prompt_path.exists():
        raise FileNotFoundError(f"Arquivo de prompt nao encontrado: {prompt_path}")
    with prompt_path.open("r", encoding="utf-8") as fp:
        data = yaml.safe_load(fp) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Prompt YAML invalido em {prompt_path}")
    description = str(data.get("description", "")).strip()
    instruction = str(data.get("instruction", "")).strip()
    if not instruction:
        raise ValueError(f"Prompt '{name}' sem campo 'instruction' preenchido.")
    return {
        "name": str(data.get("name", name)).strip(),
        "description": description,
        "instruction": instruction,
    }


def load_schedule_config() -> dict[str, Any]:
    """Carrega configuracoes de agendamento de configs/schedule.yaml com overrides de ambiente."""
    data: dict[str, Any] = {}
    if SCHEDULE_CONFIG_PATH.exists():
        with SCHEDULE_CONFIG_PATH.open("r", encoding="utf-8") as fp:
            data = yaml.safe_load(fp) or {}

    madrugada = dict(data.get("verificacao_madrugada") or {})
    manha = dict(data.get("envio_manha") or {})

    tz = os.getenv("ALERT_TIMEZONE", "").strip() or str(
        data.get("timezone", "America/Sao_Paulo")
    )
    check_hour = int(
        os.getenv("ALERT_CHECK_HOUR", "").strip() or madrugada.get("hora", 3)
    )
    check_minute = int(madrugada.get("minuto", 0))
    send_hour = int(
        os.getenv("ALERT_SEND_HOUR", "").strip() or manha.get("hora_minima", 8)
    )
    send_minute = int(manha.get("minuto", 0))
    max_tentativas = int(manha.get("max_tentativas", 3))

    return {
        "timezone": tz,
        "verificacao_madrugada": {
            "hora": check_hour,
            "minuto": check_minute,
            "cron": str(madrugada.get("cron", f"{check_minute} {check_hour} * * *")),
        },
        "envio_manha": {
            "hora_minima": send_hour,
            "minuto": send_minute,
            "cron": str(manha.get("cron", f"{send_minute} {send_hour} * * *")),
            "max_tentativas": max_tentativas,
        },
    }


MODEL = get_model_name()
