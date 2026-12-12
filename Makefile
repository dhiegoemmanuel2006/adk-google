PYTHON ?= $(shell command -v python3.13 || command -v python3)

.PHONY: setup index-rag test eval dev test-email check-dom send-alerts run-scheduler

setup:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

index-rag:
	.venv/bin/python -c "from app.tools.rag import indexar_base_rag; print(indexar_base_rag())"

test:
	.venv/bin/pytest -v

eval:
	.venv/bin/pytest tests/evals/ -v

dev:
	ADK_WEB=true SESSION_SERVICE_URI=$${SESSION_SERVICE_URI:-sqlite:///./data/adk_sessions.db} PORT=$${ADK_PORT:-8000} .venv/bin/uvicorn main:app --reload --host 0.0.0.0 --port $${ADK_PORT:-8000}

test-email:
	.venv/bin/python -c "import os, sys; from dotenv import load_dotenv; load_dotenv(); from app.tools.email_sender import enviar_email_convocacao; to = os.getenv('TO') or os.getenv('SMTP_USER', ''); res = enviar_email_convocacao(destinatario=to, edital_ou_concurso='Edital nº 001/2026', nome_candidato='Candidato Teste', cargo='Professor de Educação Básica', data_publicacao='2026-12-11', classificacao='1º lugar', edicao_dom='Edição nº 1.998', prazo_apresentacao='5 dias úteis', orientacoes='Comparecer à SMEC com documentação original e cópias.'); print(res); sys.exit(0 if res.get('ok') else 1)"

check-dom:
	.venv/bin/python -m app.tools.monitor_diario verificar $(if $(DATA),--data $(DATA),)

send-alerts:
	.venv/bin/python -m app.tools.monitor_diario enviar $(if $(FORCAR),--forcar,)

run-scheduler:
	.venv/bin/python -m app.tools.monitor_diario daemon
