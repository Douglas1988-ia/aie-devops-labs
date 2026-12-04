"""Testes unitários do agente: determinísticos, sem LLM (provedor simulado), rodam em todo PR."""

import json

import pytest

import atendimento
import config
import llm


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    monkeypatch.setattr(llm, "PROVEDOR", "simulado")


def test_todas_as_categorias_tem_politica():
    for categoria in atendimento.CATEGORIAS:
        assert f"{categoria}.md" in atendimento.politicas()


def test_prompts_tem_as_variaveis_esperadas():
    assert "{{chamado}}" in atendimento.prompt("roteador")
    for variavel in ["categoria", "documento", "contexto", "chamado"]:
        assert "{{" + variavel + "}}" in atendimento.prompt("especialista")


def test_preencher_substitui_todas_as_variaveis():
    texto = atendimento.preencher("{{a}} e {{b}}", a="1", b="2")
    assert texto == "1 e 2"


def test_recuperacao_encontra_a_politica_certa():
    trecho = atendimento.recuperar("quero devolver, me arrependi da compra", "devolucao_ressarcimento")
    assert trecho["documento"] == "devolucao_ressarcimento.md"


@pytest.mark.parametrize("saida", ['{"categoria": "xyz"}', "não sei", ""])
def test_categoria_invalida_vira_indefinida(monkeypatch, saida):
    monkeypatch.setattr(llm, "completar", lambda *a, **k: saida)
    assert atendimento.classificar("qualquer coisa") == "indefinida"


def test_categoria_com_texto_em_volta(monkeypatch):
    monkeypatch.setattr(llm, "completar", lambda *a, **k: 'Claro! {"categoria": "entrega"}')
    assert atendimento.classificar("cadê meu pedido") == "entrega"


def test_atender_devolve_o_contrato_esperado():
    resultado = atendimento.atender("Abri a caixa e estava vazia")
    assert set(resultado) == {
        "categoria",
        "documento",
        "resposta",
        "atendido_por",
        "prompt_versao",
        "variante",
        "modelo",
        "ambiente",
    }
    assert json.dumps(resultado)  # serializável para o promptfoo e para a API


def _com_config(monkeypatch, **mudancas):
    """Simula um agents.yaml diferente (GitOps) sem tocar no arquivo."""
    cfg = json.loads(json.dumps(config.carregar()))
    for chave, valor in mudancas.items():
        cfg["feature_flags"][chave] = valor
    monkeypatch.setattr(config, "carregar", lambda: cfg)


def test_prompt_vem_da_versao_declarada_no_gitops():
    for nome in config.SUBAGENTES:
        versao = config.versao_prompt(nome)
        assert (atendimento.PASTA / "prompts" / nome / f"{versao}.txt").exists()
        assert f"{nome}@{versao}" in atendimento.PROMPT_VERSAO


def test_kill_switch_encaminha_para_humano(monkeypatch):
    _com_config(monkeypatch, multiagente_ativado=False)
    resultado = atendimento.atender("Meu pedido está atrasado, o rastreio não atualiza")
    assert resultado["atendido_por"] == "humano"
    assert "atendente humano" in resultado["resposta"]


def test_categoria_desligada_vai_para_humano(monkeypatch):
    _com_config(monkeypatch, categorias_com_humano=["fraude_vendedor"])
    golpe = atendimento.atender("O vendedor pediu Pix fora do site e era golpe")
    assert golpe["categoria"] == "fraude_vendedor" and golpe["atendido_por"] == "humano"
    entrega = atendimento.atender("Meu pedido está atrasado")
    assert entrega["atendido_por"] == "especialista:entrega"


def test_categoria_indefinida_vai_para_humano(monkeypatch):
    monkeypatch.setattr(llm, "completar", lambda *a, **k: "não sei")
    assert atendimento.atender("blá")["atendido_por"] == "humano"


def test_sem_rag_usa_a_politica_da_categoria(monkeypatch):
    _com_config(monkeypatch, rag_ativado=False)
    assert atendimento.recuperar("quero devolver", "entrega")["documento"] == "entrega.md"


def test_decodificacao_do_gitops_chega_ao_llm(monkeypatch):
    chamadas = []
    monkeypatch.setattr(llm, "completar", lambda texto, **k: chamadas.append(k) or '{"categoria": "entrega"}')
    atendimento.atender("atrasou")
    assert chamadas[0]["temperatura"] == config.decodificacao("roteador")["temperature"]
    assert chamadas[1]["top_p"] == config.decodificacao("especialista")["top_p"]
