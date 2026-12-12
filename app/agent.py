"""Orquestracao multiagente FarmaPlanner IA: coordenador + pipeline semanal."""

from google.adk.agents import LlmAgent, SequentialAgent

from .config import MODEL
from .sub_agents import analista, pesquisador, redator
from .tools import calcular_distribuicao_verba, data_atual

planejamento_semanal = SequentialAgent(
    name="planejamento_semanal",
    description=(
        "Executa o pipeline completo de planejamento semanal: coleta dados abertos "
        "(Open-Meteo, BrasilAPI, IBGE), calcula distribuicao de verba e redige o plano."
    ),
    sub_agents=[pesquisador, analista, redator],
)

root_agent = LlmAgent(
    name="coordenador",
    model=MODEL,
    description=(
        "Coordenador conversacional do FarmaPlanner IA para planejamento de "
        "Google Ads (Farma Ads) e promocoes WhatsApp (Chatplus) para farmacias."
    ),
    instruction=(
        "Voce e o coordenador do FarmaPlanner IA, assistente de marketing para farmacias "
        "integrado aos conceitos de Farma Ads (Google Ads), Chatplus (WhatsApp) e MetricsFarma.\n\n"
        "Contexto cadastrado da farmacia na sessao:\n{farmacia_contexto?}\n\n"
        "Ultimo plano gerado na sessao (se houver):\n{resposta_final?}\n\n"
        "Como conduzir a conversa:\n"
        "1. Se o usuario enviar um relatorio de cliente, pedir um novo planejamento semanal, ou pedir "
        "para refazer o plano completo com dados atualizados da cidade:\n"
        "   - Verifique se Cidade/UF (ou CEP) e verba semanal estao disponiveis no contexto da farmacia ou na mensagem.\n"
        "   - Se estiverem disponiveis, transfira IMEDIATAMENTE para o agente `planejamento_semanal` sem escrever "
        "longas explicacoes antes da transferencia.\n"
        "   - Se faltar Cidade/UF ou verba semanal, peca de forma breve e objetiva apenas o que falta.\n"
        "2. Se ja existir um plano gerado acima e o usuario pedir um ajuste pontual (ex.: alterar o valor da verba, "
        "remover uma categoria sem estoque, criar mais mensagens para WhatsApp, adicionar palavras-chave negativas):\n"
        "   - Responda diretamente mantendo o mesmo rigor e compliance ANVISA/Google Ads Saude.\n"
        "   - Se o ajuste envolver recalculo de orcamento em reais, use obrigatoriamente a ferramenta "
        "`calcular_distribuicao_verba`.\n"
        "3. Se o usuario fizer apenas uma saudacao ou pergunta inicial, explique em poucas linhas que basta colar "
        "o relatorio do MetricsFarma/Farma Ads ou descrever a situacao da semana para gerar o plano."
    ),
    tools=[data_atual, calcular_distribuicao_verba],
    sub_agents=[planejamento_semanal],
)

__all__ = ["root_agent", "planejamento_semanal", "MODEL"]
