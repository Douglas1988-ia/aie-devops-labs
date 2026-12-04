"""Testes do rollout canary: sorteio por peso, categorias críticas fora, análise e policy."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

import atendimento
import config
import llm

RAIZ = Path(__file__).parent.parent.parent


def _modulo(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, RAIZ / caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


analise = _modulo("analisar_canary", "scripts/analisar_canary.py")
politica = _modulo("verificar_agents_c", "gitops/politicas/verificar_agents.py")


@pytest.fixture
def com_canary(monkeypatch):
    monkeypatch.setattr(llm, "PROVEDOR", "simulado")
    cfg = json.loads(json.dumps(config.carregar()))
    cfg["canary"] = {
        "ativo": True,
        "peso": 0.25,
        "categorias_fora": ["fraude_vendedor"],
        "subagentes": {"especialista": {"prompt_versao": "v1", "decodificacao": {"temperature": 0.0}}},
    }
    monkeypatch.setattr(config, "carregar", lambda: cfg)
    return cfg


def test_sem_canary_tudo_e_estavel():
    assert {config.variante(f"chamado {i}") for i in range(50)} == {"estavel"}


def test_peso_do_canary_e_respeitado(com_canary):
    variantes = [config.variante(f"chamado {i}") for i in range(4000)]
    assert 0.22 < variantes.count("canary") / len(variantes) < 0.28


def test_mesmo_chamado_cai_sempre_na_mesma_variante(com_canary):
    assert len({config.variante("meu pedido atrasou") for _ in range(20)}) == 1


def test_canary_sobrescreve_so_o_que_declara(com_canary):
    assert config.decodificacao("especialista", "canary")["temperature"] == 0.0
    assert config.decodificacao("especialista", "estavel")["temperature"] == 0.2
    assert config.versao_prompt("roteador", "canary") == config.versao_prompt("roteador")


def test_categoria_critica_fica_fora_do_canary(com_canary, monkeypatch):
    monkeypatch.setattr(config, "variante", lambda _: "canary")
    assert atendimento.atender("O vendedor pediu Pix fora do site, golpe")["variante"] == "estavel"
    assert atendimento.atender("Meu pedido está atrasado")["variante"] == "canary"


ESTAVEL = {"chamados": 50, "taxa_erro": 0.0, "taxa_encaminhado_humano": 0.05, "latencia_p95_ms": 2000}


def test_analise_promove_canary_saudavel():
    assert analise.decidir(ESTAVEL, dict(ESTAVEL, chamados=10))[0] == "PROMOVER"


def test_analise_aguarda_com_pouca_amostra():
    assert analise.decidir(ESTAVEL, dict(ESTAVEL, chamados=2))[0] == "AGUARDAR"


@pytest.mark.parametrize(
    "piora",
    [{"taxa_erro": 0.1}, {"taxa_encaminhado_humano": 0.3}, {"latencia_p95_ms": 4000}],
)
def test_analise_faz_rollback_quando_o_canary_piora(piora):
    decisao, motivos = analise.decidir(ESTAVEL, dict(ESTAVEL, chamados=10, **piora))
    assert decisao == "ROLLBACK" and motivos


def test_policy_do_canary():
    cfg = copy.deepcopy(config.carregar())
    cfg.update(ambiente="producao")
    cfg["canary"] = {
        "ativo": True,
        "peso": 0.8,
        "categorias_fora": ["x"],
        "subagentes": {"roteador": {"prompt_versao": "v9"}},
    }
    erros = politica.verificar("prod", cfg)
    assert any("peso" in e for e in erros)
    assert any("'x'" in e for e in erros)
    assert any("roteador/v9" in e for e in erros)
    staging = config.carregar()
    assert politica.producao_a_frente(staging, cfg)  # canary v9 à frente de staging
