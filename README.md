# FarmaPlanner IA — Planejamento Semanal para Farmácias

Sistema multiagente local para planejamento semanal de marketing farmacêutico integrado aos fluxos **Farma Ads** (Google Ads), **Chatplus** (WhatsApp) e **MetricsFarma** (análise de conversas), enriquecido em tempo real com dados abertos (**Open-Meteo**, **BrasilAPI** e **IBGE**).

## Arquitetura

```text
[Frontend Vue 3 + TS] ──HTTP/SSE──▶ [Backend Go + SQLite] ──HTTP/SSE──▶ [Serviço ADK Python]
  - Cadastro de farmácias             - Interfaces domain.Store             - LlmAgent Coordenador
  - Chat com relatório do cliente     - SQLite local (pronto p/ Postgres)   - SequentialAgent (3 etapas):
  - Timeline de progresso em tempo    - Proxy e tradução SSE                  pesquisador → analista → redator
    real + copiar blocos WhatsApp     - Persistência de sessões/mensagens   - Tools: Open-Meteo, BrasilAPI,
                                                                              IBGE, Data, Calculadora de Verba
```

### Estrutura do repositório

- `app/` — pacote do agente ADK (`coordenador` + `planejamento_semanal` com `pesquisador`, `analista` e `redator`)
- `app/tools/` — ferramentas de dados abertos (`open_meteo.py`, `brasilapi.py`, `ibge.py`, `data.py`) e cálculo exato de verba (`verba.py`)
- `main.py` — servidor FastAPI do Google ADK (`/run_sse`, `/apps/.../sessions`)
- `backend/` — BFF/API em Go (`net/http`, `modernc.org/sqlite`, cliente SSE para o ADK, testes unitários e E2E)
- `frontend/` — aplicação Vue 3 + TypeScript + Pinia + Vite com renderização Markdown e progresso SSE ao vivo
- `tests/` — testes Python (`pytest`)

## Configuração Local

1. Copie `.env.example` para `.env` e preencha `GOOGLE_API_KEY` (ou credenciais Vertex AI):

```bash
cp .env.example .env
```

2. Instale as dependências (ou use `make setup`):

```bash
# Python 3.13
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Backend Go
cd backend && go mod tidy && cd ..

# Frontend Vue
cd frontend && npm install && cd ..
```

## Rodar em Desenvolvimento (3 terminais)

Terminal 1 — **Serviço ADK (porta 8000)**:
```bash
make dev-adk
```

Terminal 2 — **Backend Go (porta 8080)**:
```bash
make dev-backend
```

Terminal 3 — **Frontend Vue (porta 5173)**:
```bash
make dev-frontend
```

Acesse `http://localhost:5173`, cadastre uma farmácia (Cidade, UF, CEP opcional e Verba Semanal em R$) e cole o relatório do cliente na conversa.

## Testes

```bash
make test
```

Ou individualmente:
- Python: `.venv/bin/pytest -v`
- Go: `cd backend && go test -v -race ./...`
- Frontend: `cd frontend && npx vue-tsc --noEmit && npm run build`

## Endpoints do Backend Go (`/api`)

- `GET /api/health`
- `GET /api/farmacias`, `POST /api/farmacias`, `GET /api/farmacias/{id}`, `PUT /api/farmacias/{id}`, `DELETE /api/farmacias/{id}`
- `GET /api/farmacias/{id}/conversas`, `POST /api/farmacias/{id}/conversas`, `DELETE /api/conversas/{id}`
- `GET /api/conversas/{id}/mensagens`
- `POST /api/conversas/{id}/mensagens/stream` (SSE: `agent_step`, `tool_start`, `tool_end`, `stage_note`, `delta`, `done`, `error`)

## Migração futura de SQLite para PostgreSQL

Toda a camada de serviço depende apenas de `domain.Store` (`backend/internal/domain/repository.go`). Para migrar para PostgreSQL:
1. Crie `backend/internal/storage/postgres/` implementando `domain.Store`, `FarmaciaRepository`, `ConversaRepository` e `MensagemRepository`.
2. Adicione o case `"postgres"` em `openStore` no arquivo `backend/cmd/api/main.go`.
3. Troque `DB_DRIVER=postgres` e `DB_DSN=postgres://...` sem alterar regras de negócio ou handlers HTTP.
