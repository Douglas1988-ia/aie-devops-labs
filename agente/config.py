"""Configuração do agente por ambiente — o lado "GitOps" do capstone.

O que está ativo em cada ambiente (versão do prompt de cada sub-agente, modelo, parâmetros de
decodificação e feature flags) fica versionado em gitops/<ambiente>/agents.yaml. A esteira copia o
arquivo do ambiente para dentro do pacote publicado (agente/agents.yaml), então mudar produção é
fazer merge de um PR nesse arquivo.

Ordem de busca:
1. AGENTES_CONFIG=<caminho>               (o agent gate aponta para a config candidata de staging)
2. agents.yaml ao lado deste arquivo      (o pacote publicado no Azure)
3. gitops/staging/agents.yaml do repo     (desenvolvimento local e testes)

Segredos (a chave do LLM) NUNCA ficam aqui: vêm de variáveis de ambiente (LLM_API_KEY).
"""

import os
from functools import cache
from pathlib import Path

import yaml

PASTA = Path(__file__).parent
SUBAGENTES = ["roteador", "especialista"]


def caminho() -> Path:
    if explicito := os.environ.get("AGENTES_CONFIG"):
        return Path(explicito)
    if (PASTA / "agents.yaml").exists():
        return PASTA / "agents.yaml"
    return PASTA.parent / "gitops" / "staging" / "agents.yaml"


@cache
def carregar() -> dict:
    return yaml.safe_load(caminho().read_text(encoding="utf-8"))


def ambiente() -> str:
    return carregar().get("ambiente", "local")


def modelo() -> dict:
    return carregar().get("modelo", {})


def subagente(nome: str) -> dict:
    return carregar()["subagentes"][nome]


def versao_prompt(nome: str) -> str:
    return subagente(nome)["prompt_versao"]


def decodificacao(nome: str) -> dict:
    return subagente(nome).get("decodificacao", {})


def flag(nome: str, padrao=None):
    return carregar().get("feature_flags", {}).get(nome, padrao)
