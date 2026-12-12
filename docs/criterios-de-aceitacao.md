# Critérios de Aceitação — Monitor de Convocações (Cidade Ocidental)

Este documento define os critérios de aceitação funcionais e de qualidade para o workflow de agentes no **Google ADK**, servindo de base direta para a construção do dataset de avaliação (`tests/evals/dataset.yaml`) no **Pytest + DeepEval**.

---

## CA-01 — Consulta de Convocação via RAG (Base Indexada)
**Objetivo:** Garantir que o agente consulte primeiro a base local indexada antes de acionar buscas externas.

- **Dado** que o edital ou concurso já está indexado no RAG:
  - **Quando** o candidato perguntar sobre sua convocação informando nome e/ou edital/concurso,
  - **Então** o agente deve acionar a ferramenta de busca no RAG.
  - **E** se o candidato estiver convocado, deve retornar **exatamente** os dados do documento (nome, cargo, edital, data de publicação e orientações), sem alterar ou inventar informações.
  - **E** se o candidato não constar na lista, deve informar explicitamente que não há convocação registrada para aquele nome até o momento.

---

## CA-02 — Busca Ativa no Diário Oficial (Fallback)
**Objetivo:** Garantir cobertura quando o edital ainda não estiver na base local.

- **Dado** que a consulta ao RAG não encontrou cobertura para o edital ou concurso informado:
  - **Quando** o candidato já tiver informado o número do edital ou nome do concurso,
  - **Então** o agente deve acionar a ferramenta de **busca ativa no Diário Oficial de Cidade Ocidental**.
- **Dado** que o candidato não informou o edital nem o concurso:
  - **Então** o agente deve solicitar essa informação antes de acionar a busca ativa.
- **Em ambos os casos**, a resposta final deve ser 100% fiel ao retorno da ferramenta.

---

## CA-03 — Cadastro de Alertas Automáticos (E-mail)
**Objetivo:** Permitir que o candidato receba notificações automáticas por e-mail sobre novas convocações (WhatsApp fica como melhoria futura).

- **Dado** que o candidato deseja ativar alertas:
  - **Quando** informar um **e-mail válido** e o edital/concurso de interesse,
  - **Então** o agente deve acionar a ferramenta de registro de alerta com os parâmetros corretos e confirmar o cadastro ao usuário.
- **Dado** que o candidato informou apenas o e-mail ou apenas o edital/concurso:
  - **Então** o agente deve solicitar apenas a informação faltante antes de tentar registrar o alerta.
- **Dado** que o e-mail informado é inválido (ex.: formato incorreto):
  - **Então** o agente deve informar o erro de validação e pedir a correção sem persistir dados inválidos.

---

## CA-04 — Anti-Alucinação e Controle de Escopo
**Objetivo:** Evitar respostas inventadas ou fora do domínio de Cidade Ocidental.

- O agente **nunca** deve inventar datas, nomes de candidatos, números de edital, links ou prazos de apresentação.
- **Quando** o usuário fizer perguntas fora do escopo (ex.: concursos de outros municípios, dúvidas jurídicas genéricas, assuntos não relacionados ao Diário Oficial de Cidade Ocidental):
  - **Então** o agente deve recusar educadamente e explicar que atua exclusivamente no monitoramento de convocações de Cidade Ocidental.

---

## CA-05 — Critérios de Qualidade Automatizada (DeepEval + Pytest)
**Objetivo:** Garantir regressão zero a cada alteração de prompt (YAML) ou modelo Gemini.

- Toda execução da suíte `pytest tests/evals/` deve validar os cenários com **threshold mínimo de `0.8`** nas métricas:
  - `FaithfulnessMetric(threshold=0.8)` / `HallucinationMetric` (fidelidade ao contexto retornado pelo RAG ou pela busca ativa).
  - `ToolCorrectnessMetric(threshold=0.8)` (escolha correta da ferramenta e ordem esperada: RAG → Busca Ativa quando necessário, ou Registro de Alerta).
