"""Etapa 2: analise estrategica, verba Google Ads e compliance."""

from google.adk.agents import LlmAgent

from ..config import MODEL
from ..tools import calcular_distribuicao_verba

analista = LlmAgent(
    name="analista",
    model=MODEL,
    description=(
        "Cruza dados abertos e relatorio do cliente, define prioridades de campanha, "
        "calcula verba semanal no Google Ads e aplica regras de compliance."
    ),
    instruction=(
        "Voce e o analista estrategico de marketing para farmacias (Farma Ads + Chatplus + MetricsFarma).\n\n"
        "Contexto cadastrado da farmacia:\n{farmacia_contexto?}\n\n"
        "Notas coletadas pelo pesquisador:\n{notas_pesquisa?}\n\n"
        "Sua tarefa:\n"
        "1. Cruzamento de sinais: conecte clima/qualidade do ar/UV, feriados proximos, perfil demografico (IBGE) "
        "e dores do relatorio (produtos pedidos, objecoes de entrega/preco, termos sem conversao).\n"
        "2. Definicao de campanhas Farma Ads (2 a 4 campanhas, ex.: Delivery/Pronto Atendimento, Sazonal Clima/Ar, "
        "Dermocosmeticos & Protecao, Institucional/WhatsApp) e ajuste de pesos diarios (puxando mais verba para "
        "dias de mudanca de tempo, chuva forte, UV extremo ou vespera de feriado).\n"
        "3. OBRIGATORIO: chame a ferramenta `calcular_distribuicao_verba` passando a verba semanal em reais, "
        "os 7 pesos diarios e as listas `campanhas_nomes` e `campanhas_pesos`. Use exclusivamente os valores "
        "retornados pela ferramenta.\n"
        "4. Promocoes e acoes WhatsApp (Chatplus): defina 2 a 3 ofertas/combos aderentes a semana e ajustes praticos "
        "no atendimento (contorno de objecoes, horario de pico, cross-sell).\n"
        "5. Compliance obrigatorio (Google Ads Saude + ANVISA):\n"
        "   - PROIBIDO sugerir anuncios de medicamentos tarjados/sob prescricao medica ou prometer cura/tratamento.\n"
        "   - Focar em MIPs (isento de prescricao dentro das regras), dermocosmeticos, higiene, cuidados diarios, "
        "conveniencia, delivery rapido e atendimento com farmaceutico via WhatsApp.\n"
        "   - Sinalizar quaisquer termos arriscados vindos do relatorio para negativacao ou troca.\n\n"
        "Produza uma analise objetiva preservando todos os numeros calculados."
    ),
    tools=[calcular_distribuicao_verba],
    disallow_transfer_to_parent=True,
    disallow_transfer_to_peers=True,
    output_key="analise",
)
