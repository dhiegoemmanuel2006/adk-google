"""Configuracao compartilhada do workflow."""

import os

from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("ADK_MODEL", "gemini-2.5-flash-lite")
APP_NAME = "app"

# Limite de passos das ferramentas por turno. Evita loop queimando token.
MAX_TOOL_STEPS = int(os.getenv("ADK_MAX_TOOL_STEPS", "5"))
