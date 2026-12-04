"""Smoke test da API que vai para o Azure Web Apps."""

from fastapi.testclient import TestClient

import app
import llm


def test_saude():
    saude = TestClient(app.app).get("/").json()
    assert saude["status"] == "ok"
    assert {"ambiente", "prompt_versao", "modelo", "commit"} <= set(saude)


def test_front():
    resposta = TestClient(app.app).get("/app")
    assert resposta.status_code == 200
    assert 'fetch("/chamado"' in resposta.text


def test_texto_vazio_e_recusado():
    assert TestClient(app.app).post("/chamado", json={"texto": ""}).status_code == 422


def test_metricas_contam_chamados_e_latencia(monkeypatch):
    monkeypatch.setattr(llm, "PROVEDOR", "simulado")
    cliente = TestClient(app.app)
    antes = cliente.get("/metricas").json()["chamados"]
    cliente.post("/chamado", json={"texto": "meu pedido está atrasado"})
    depois = cliente.get("/metricas").json()
    assert depois["chamados"] == antes + 1
    assert depois["latencia_p95_ms"] >= 0 and "entrega" in depois["por_categoria"]


def test_falha_do_llm_vira_502_e_conta_erro(monkeypatch):
    def quebra(*a, **k):
        raise TimeoutError

    monkeypatch.setattr(llm, "completar", quebra)
    cliente = TestClient(app.app)
    assert cliente.post("/chamado", json={"texto": "atrasou"}).status_code == 502
    assert cliente.get("/metricas").json()["taxa_erro"] > 0


def test_chamado(monkeypatch):
    monkeypatch.setattr(llm, "PROVEDOR", "simulado")
    resposta = TestClient(app.app).post("/chamado", json={"texto": "meu pedido está atrasado"})
    assert resposta.status_code == 200
    assert resposta.json()["categoria"] == "entrega"
