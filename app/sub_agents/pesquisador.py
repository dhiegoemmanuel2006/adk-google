"""Etapa 1: coleta de dados abertos e sinais do relatorio."""

from google.adk.agents import LlmAgent

from ..config import MODEL
from ..tools import (
    consultar_cep,
    consultar_clima_e_ar,
    consultar_feriados,
    consultar_perfil_municipio,
    data_atual,
)

pesquisador = LlmAgent(
    name="pesquisador",
    model=MODEL,
    description=(
        "Levanta dados atuais, CEP/feriados (BrasilAPI), perfil municipal (IBGE), "
        "clima/ar (Open-Meteo) e consolida os sinais do relatorio do cliente."
    ),
    instruction=(
        "Voce e o pesquisador de marketing farmaceutico.\n"
        "Contexto cadastrado da farmacia (se houver):\n{farmacia_contexto?}\n\n"
        "Sua tarefa e coletar dados reais antes da analise:\n"
        "1. Chame `data_atual` para ancorar o calendario.\n"
        "2. Se houver CEP informado, chame `consultar_cep` para obter cidade, UF, codigo IBGE e coordenadas.\n"
        "3. Chame `consultar_perfil_municipio` com cidade, UF (e codigo_ibge se obtido).\n"
        "4. Chame `consultar_feriados` (dias_horizonte=21) a partir da data atual.\n"
        "5. Chame `consultar_clima_e_ar` (dias=7) usando as coordenadas ou cidade/UF.\n"
        "6. Extraia do relatorio/mensagem do usuario: verba semanal, produtos mais buscados no MetricsFarma, "
        "objeccoes e motivos de perda no Chatplus, e desempenho/desperdicios do Farma Ads.\n\n"
        "Regras:\n"
        "- Nunca invente numeros, temperaturas, feriados ou metricas. Se faltar algo no relatorio, marque 'nao informado'.\n"
        "- Entregue um resumo factual organizado em 3 blocos curtos: (a) Perfil da Farmacia e Verba, "
        "(b) Sinais do Relatorio (MetricsFarma / Farma Ads / Chatplus), (c) Dados Abertos Coletados (Clima/Ar, Feriados, IBGE)."
    ),
    tools=[
        data_atual,
        consultar_cep,
        consultar_feriados,
        consultar_perfil_municipio,
        consultar_clima_e_ar,
    ],
    disallow_transfer_to_parent=True,
    disallow_transfer_to_peers=True,
    output_key="notas_pesquisa",
)
