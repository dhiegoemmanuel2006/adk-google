# Como Rodar o Projeto — Monitor de Convocações (Cidade Ocidental / Google ADK)

Este guia descreve como configurar, executar, testar e operar localmente (ou em Docker) o **Monitor de Convocações — Cidade Ocidental**.

---

## 1. Pré-requisitos

- **Python 3.12+** (testado com Python 3.13)
- **`make`** e **`git`**
- **Chave da Gemini API** (`GOOGLE_API_KEY` do Google AI Studio) ou projeto configurado no **Vertex AI**
- *(Opcional, para disparo real de e-mails)* Conta **Gmail** com verificação em 2 etapas e uma **Senha de App (App Password)** de 16 caracteres

---

## 2. Instalação

Crie o ambiente virtual `.venv` e instale as dependências:

```bash
make setup
```

Ou manualmente:

```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

---

## 3. Configuração do `.env`

Copie o modelo [`.env.example`](../.env.example) para `.env` (nunca commite o `.env`):

```bash
cp .env.example .env
```

Preencha os blocos principais no `.env`:

1. **Autenticação Gemini (obrigatória para executar os agentes e `live_eval`)**:
   - Via Gemini Developer API:
     ```env
     GOOGLE_API_KEY=sua_chave_aqui
     GOOGLE_GENAI_USE_VERTEXAI=FALSE
     ```
   - Ou via Vertex AI:
     ```env
     GOOGLE_GENAI_USE_VERTEXAI=TRUE
     GOOGLE_CLOUD_PROJECT=seu-projeto-gcp
     GOOGLE_CLOUD_LOCATION=us-central1
     ```

2. **Modelos Gemini (`configs/models.yaml`)**:
   - O perfil padrão é `flash_lite` (`gemini-3.5-flash-lite`).
   - Você pode alternar via `ADK_MODEL_PROFILE` (`flash_lite`, `flash`, `flash_36`) ou sobrescrever diretamente com `ADK_MODEL` e `DEEPEVAL_GEMINI_MODEL`.

3. **Envio de e-mails via Gmail SMTP (opcional)**:
   - Gere uma **Senha de App** em *Conta Google → Segurança → Verificação em duas etapas → Senhas de app*.
   - Preencha no `.env`:
     ```env
     SMTP_HOST=smtp.gmail.com
     SMTP_PORT=587
     SMTP_USER=seu-email@gmail.com
     SMTP_PASSWORD=sua-senha-de-app
     SMTP_FROM_NAME=Monitor de Convocacoes — Cidade Ocidental
     SMTP_SEND_ON_REGISTER=true
     ```

4. **Agendamento diário (`configs/schedule.yaml`)**:
   - Padrão configurado: fuso `America/Sao_Paulo`, verificação na madrugada às `03:00` (`ALERT_CHECK_HOUR=3`) e envio matinal a partir das `08:00` (`ALERT_SEND_HOUR=8`).

---

## 4. Indexação da Base Local (RAG)

Antes da primeira consulta (ou sempre que atualizar [`data/base_convocacoes.json`](../data/base_convocacoes.json)), indexe a base SQLite + FTS5 (`data/rag_convocacoes.db`):

```bash
make index-rag
```

*(Ao subir o servidor via `main.py`, se `data/rag_convocacoes.db` ainda não existir, a indexação também é executada automaticamente.)*

---

## 5. Subir o Servidor ADK e Interface Web

Para iniciar a API FastAPI do Google ADK com a interface web habilitada (`ADK_WEB=true`) na porta `8000`:

```bash
make dev
```

Após subir, você pode:
- Acessar a interface web do ADK em `http://localhost:8000`
- Listar os apps carregados:
  ```bash
  curl http://127.0.0.1:8000/list-apps
  ```
- Criar uma sessão para o usuário:
  ```bash
  curl -X POST http://127.0.0.1:8000/apps/app/users/candidato1/sessions \
    -H "Content-Type: application/json" -d '{}'
  ```
- Enviar mensagens em streaming via `/run_sse`.

---

## 6. Monitor Diário de Alertas (Madrugada → 08h00) e Teste de E-mail

Os alertas cadastrados ficam salvos em `data/alertas.db` (tabela `alertas_email`) e a fila diária de notificações na tabela `alertas_fila`.

### Testar o template e envio real pelo Gmail
```bash
make test-email TO=destino@gmail.com
```

### Operação manual do monitor diário
- **Verificar publicações do dia anterior** (ou de uma data específica) e enfileirar para as `08:00`:
  ```bash
  make check-dom
  make check-dom DATA=2026-12-10
  ```
- **Enviar alertas pendentes** (bloqueia antes das `08:00`; use `FORCAR=1` para testar fora do horário):
  ```bash
  make send-alerts
  make send-alerts FORCAR=1
  ```
- **Consultar a fila de alertas**:
  ```bash
  .venv/bin/python -m app.tools.monitor_diario status
  ```

### Execução contínua ou via `cron`
- **Agendador contínuo em Python** (verifica às `03:00` e dispara a partir das `08:00`):
  ```bash
  make run-scheduler
  ```
- **Alternativa via `crontab`** (ex.: verificando às 03h00 e enviando às 08h00):
  ```cron
  0 3 * * * cd /caminho/para/adk-google && .venv/bin/python -m app.tools.monitor_diario verificar
  0 8 * * * cd /caminho/para/adk-google && .venv/bin/python -m app.tools.monitor_diario enviar
  ```

---

## 7. Testes Automatizados e Avaliação (Pytest + DeepEval)

- **Suíte completa** (testes unitários, integração ADK/FastAPI e avaliação determinística):
  ```bash
  make test
  ```
- **Apenas testes unitários e de integração**:
  ```bash
  .venv/bin/pytest tests/test_tools.py tests/test_agent_app.py -v
  ```
- **Avaliações determinísticas (sem consumo de cota LLM)**:
  ```bash
  .venv/bin/pytest tests/evals/ -v -k "not live_workflow"
  ```
- **Avaliações end-to-end com LLM real e juiz Gemini (`threshold >= 0.8`)**:
  ```bash
  .venv/bin/pytest tests/evals/ -v -m live_eval
  ```
- **Comparar outro modelo/perfil do `configs/models.yaml`**:
  ```bash
  ADK_MODEL_PROFILE=flash DEEPEVAL_GEMINI_MODEL=gemini-3.5-flash .venv/bin/pytest tests/evals/ -v -m live_eval
  ```

---

## 8. Execução com Docker

Build e execução em container usando as variáveis do `.env`:

```bash
docker build -t monitor-convocacoes-adk .
docker run --rm -p 8080:8080 --env-file .env monitor-convocacoes-adk
```
