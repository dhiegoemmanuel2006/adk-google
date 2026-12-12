# AGENTS.md — Diretrizes de Engenharia de IA (Google ADK)

Este documento define a arquitetura, estrutura de pastas, convenções de código e critérios de qualidade para o projeto **Monitor de Convocações — Cidade Ocidental** usando **Google ADK**.

---

## 1. Objetivo do Sistema

Construir um workflow de agentes capaz de:
1. **Consultar convocações e editais** do Diário Oficial de Cidade Ocidental via **RAG** (quando já indexado).
2. **Buscar ativamente** no Diário Oficial via ferramentas (*tools*) quando o edital ou concurso informado ainda não estiver indexado.
3. **Registrar alertas automáticos** por **e-mail** (MVP) para notificar candidatos sobre novas convocações (WhatsApp previsto como melhoria futura).

---

## 2. Arquitetura Base (Google ADK)

O sistema utiliza **Workflow Agents** do Google ADK (`SequentialAgent` / `ParallelAgent`) para garantir previsibilidade, rastreabilidade e avaliação isolada por etapa:

1. **Agente de Triagem / Roteamento**: identifica a intenção do candidato (consulta de convocação, busca de novo edital ou cadastro de alerta) e extrai entidades (nome, edital, concurso, contato).
2. **Pipeline de Consulta (`SequentialAgent`)**:
   - **Etapa RAG**: busca na base vetorial/documental local já indexada.
   - **Etapa Busca Ativa (Fallback)**: caso não haja cobertura no RAG, aciona ferramentas de busca no Diário Oficial de Cidade Ocidental.
   - **Etapa Síntese**: formata a resposta clara e fiel aos documentos encontrados, sem inventar datas, nomes ou links.
3. **Agente de Alertas**: valida e persiste o contato (e-mail/telefone) vinculado ao edital/concurso de interesse.

---

## 3. Estrutura de Pastas Obrigatória

```text
.
├── AGENTS.md                   # Este arquivo (regras do projeto)
├── main.py                     # Ponto de entrada da aplicação / servidor ADK
├── requirements.txt            # Dependências Python
├── pytest.ini                  # Configuração do Pytest
├── configs/
│   ├── models.yaml             # Configurações dos modelos Gemini testados
│   └── prompts/                # Prompts versionados em YAML (nunca hardcoded)
│       └── *.yaml
├── app/
│   ├── __init__.py
│   ├── config.py               # Leitura de .env e configs YAML
│   ├── agent.py                # Root / Workflow Agent principal (ADK)
│   ├── sub_agents/             # Subagentes especializados
│   │   └── *.py
│   └── tools/                  # Ferramentas (RAG, busca Diário Oficial, alertas)
│       └── *.py
├── data/                       # Bases locais, índices e SQLite
└── tests/
    ├── test_tools.py           # Testes unitários das ferramentas
    ├── test_agent_app.py       # Testes de integração do workflow ADK
    └── evals/                  # Datasets e testes automatizados (Pytest + DeepEval)
        ├── dataset.yaml
        └── test_evals.py
```

---

## 4. Convenções de Código

- **Prompts fora do código**: todo *system prompt* e instrução de agente deve residir em `configs/prompts/*.yaml`. O código Python apenas carrega e injeta o YAML.
- **Modelos configuráveis**: usar apenas modelos da família **Gemini** (ex.: `gemini-2.5-flash`, `gemini-2.5-pro`) definidos em `configs/models.yaml`, permitindo troca rápida em experimentos.
- **Tipagem e Docstrings**: todas as *tools* e funções públicas devem ter *type hints* completos e docstrings claras (o ADK usa a docstring e os tipos para gerar o schema da ferramenta).
- **Modularidade**:
  - Cada *tool* tem responsabilidade única em `app/tools/`.
  - Cada subagente fica em `app/sub_agents/` e não acessa diretamente outros subagentes fora do fluxo definido no `WorkflowAgent`.
- **Sem alucinação de dados**: se uma informação não constar no RAG nem no retorno da ferramenta do Diário Oficial, o agente deve informar explicitamente que não encontrou o registro.
- **Observabilidade futura**: manter chamadas de agente e ferramentas desacopladas de provedores externos de tracing para facilitar a plugagem do **LangSmith** na próxima fase.

---

## 5. Qualidade e Avaliação Automatizada (Pytest + DeepEval)

Toda alteração em prompts, modelos ou ferramentas deve passar pela suíte de avaliação em `tests/evals/`:

- **Framework**: `pytest` + `deepeval`.
- **Dataset em YAML**: cenários de entrada, contexto esperado e ferramentas esperadas ficam em `tests/evals/dataset.yaml`.
- **Métricas prioritárias e *threshold* inicial (`0.8`)**:
  - `FaithfulnessMetric(threshold=0.8)` / `HallucinationMetric`: garante que a resposta é fiel ao que foi retornado pelo RAG ou pela busca no Diário Oficial.
  - `ToolCorrectnessMetric(threshold=0.8)`: garante que o agente chamou a ferramenta correta (ex.: consultar RAG primeiro, acionar busca ativa apenas quando necessário, ou registrar alerta com os parâmetros corretos).
- **Regra de aprovação**: nenhuma mudança de prompt ou troca de modelo é considerada pronta se alguma métrica ficar abaixo de **0.8**.
