"""Testes da policy-as-code do GitOps do multiagente (gitops/politicas/verificar_agents.py)."""

import copy
import importlib.util
from pathlib import Path

import yaml

RAIZ = Path(__file__).parent.parent.parent
_spec = importlib.util.spec_from_file_location(
    "verificar_agents", RAIZ / "gitops/politicas/verificar_agents.py"
)
politica = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(politica)


def _cfg(pasta):
    return yaml.safe_load((RAIZ / "gitops" / pasta / "agents.yaml").read_text(encoding="utf-8"))


def test_configs_do_repositorio_passam():
    assert politica.verificar("staging", _cfg("staging")) == []
    assert politica.verificar("prod", _cfg("prod")) == []
    assert politica.producao_a_frente(_cfg("staging"), _cfg("prod")) == []


def test_prompt_inexistente_reprova():
    cfg = _cfg("staging")
    cfg["subagentes"]["roteador"]["prompt_versao"] = "v99"
    assert any("não existe" in e for e in politica.verificar("staging", cfg))


def test_modelo_latest_reprova():
    cfg = _cfg("prod")
    cfg["modelo"]["nome"] = "gemini-latest"
    assert any("versão explícita" in e for e in politica.verificar("prod", cfg))


def test_segredo_em_texto_claro_reprova():
    cfg = _cfg("prod")
    cfg["modelo"]["api_key"] = "qualquer"
    cfg["modelo"]["base_url"] = "AIzaFAKE"
    erros = politica.verificar("prod", cfg)
    assert any("api_key" in e for e in erros) and any("cara de chave" in e for e in erros)


def test_roteador_de_producao_precisa_de_temperatura_zero():
    cfg = _cfg("prod")
    cfg["subagentes"]["roteador"]["decodificacao"]["temperature"] = 0.3
    assert any("temperature 0" in e for e in politica.verificar("prod", cfg))


def test_producao_nao_pode_pular_staging():
    staging, prod = _cfg("staging"), copy.deepcopy(_cfg("staging"))
    prod["subagentes"]["especialista"]["prompt_versao"] = "v2"
    assert politica.producao_a_frente(staging, prod)
    # rollback (produção atrás de staging) é permitido
    staging["subagentes"]["especialista"]["prompt_versao"] = "v3"
    assert politica.producao_a_frente(staging, prod) == []


def test_flag_obrigatoria_e_categoria_invalida():
    cfg = _cfg("staging")
    del cfg["feature_flags"]["rag_ativado"]
    cfg["feature_flags"]["categorias_com_humano"] = ["pagamento"]
    erros = politica.verificar("staging", cfg)
    assert any("rag_ativado" in e for e in erros) and any("pagamento" in e for e in erros)
