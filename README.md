# Monitor de Convocações — Cidade Ocidental (Google ADK)

Sistema de agentes inteligentes construído com **Google ADK (Agent Development Kit)** para monitorar o Diário Oficial de Cidade Ocidental (GO), responder dúvidas de candidatos sobre convocações e registrar alertas automáticos.

---

## O Problema

Em processos seletivos e concursos públicos de **Cidade Ocidental (GO)**, os editais costumam atribuir ao candidato a responsabilidade exclusiva pelo acompanhamento diário das publicações no Diário Oficial. Na prática, isso gera:

- **Perda de prazos curtos** para apresentação de documentos e posse;
- **Falta de comunicação ativa** (muitas vezes o chamamento ocorre apenas via imprensa oficial, sem notificação por e-mail ou WhatsApp);
- **Reconvocações sucessivas** por desistências ou não comparecimento de candidatos que não tomaram conhecimento do chamamento.

### Fontes Oficiais de Referência
- [Diário Oficial do Município de Cidade Ocidental (DOM)](https://dom.cidadeocidental.go.gov.br/) — canal oficial de decretos, editais de chamamento e reconvocações.
- [Portal da Prefeitura de Cidade Ocidental](https://cidadeocidental.go.gov.br/) — publicação de notícias e links de acompanhamento de secretarias (como SMEC e Assistência Social).
- [Portal de Acesso à Informação](https://acessoainformacao.cidadeocidental.go.gov.br/) — centralização de editais e termos de homologação.

---

## A Solução

Um chatbot baseado em **Workflow Agents** do Google ADK (`SequentialAgent` / `ParallelAgent`) com três frentes principais:

1. **Consulta via RAG (Base Indexada):** verifica primeiro na base local se o edital/concurso já foi indexado e responde fielmente ao documento.
2. **Busca Ativa no Diário Oficial (Fallback):** caso o edital ainda não esteja indexado, o agente solicita o número do edital ou nome do concurso e aciona ferramentas de busca no Diário Oficial.
3. **Alertas Automáticos (E-mail):** permite que o próprio candidato cadastre seu **e-mail** vinculado a um edital/concurso para ser notificado sobre novas convocações.

> **Decisão de Escopo (MVP):** Para viabilizar um protótipo funcional rapidamente, os alertas iniciais serão enviados exclusivamente por **e-mail**.

---

## Melhorias Futuras

- **Notificações via WhatsApp:** integração com API oficial (ou provedor compatível) para envio de alertas diretamente no WhatsApp dos candidatos.

---

## Documentação e Diretrizes

- [`docs/como-rodar.md`](./docs/como-rodar.md) — Guia passo a passo de instalação, configuração do `.env`, execução do ADK, monitor diário e testes.
- [`AGENTS.md`](./AGENTS.md) — Arquitetura, estrutura de pastas obrigatória, convenções de código e regras de avaliação.
- [`docs/criterios-de-aceitacao.md`](./docs/criterios-de-aceitacao.md) — Critérios de aceitação funcionais (CA-01 a CA-05) que orientam o dataset de avaliação.

---

## Avaliação e Qualidade

- **Testes automatizados:** `pytest` + `deepeval` com cenários definidos em YAML (`tests/evals/dataset.yaml`).
- **Métricas prioritárias (threshold mínimo `0.8`):** `FaithfulnessMetric` / `HallucinationMetric` e `ToolCorrectnessMetric`.
- **Observabilidade:** arquitetura desacoplada pronta para integração com **LangSmith** na próxima fase.
