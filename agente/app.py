"""API do agente — é o que vai para o Azure Web Apps (Aula 6).

uvicorn app:app --reload            (de dentro de agente/)
GET  /            saúde: ambiente, versão de cada prompt, modelo e commit publicado
GET  /app         front: formulário para o cliente abrir um chamado
POST /chamado     {"texto": "..."} → resposta do multiagente
GET  /metricas    SLIs do processo desde que subiu (latência, erros, encaminhamentos a humano)
"""

import time
from collections import Counter, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import atendimento
import config
import llm

PASTA = Path(__file__).parent
app = FastAPI(title="Atendimento Quantum Commerce")

# Métricas em memória: bastam para o smoke test e para a demonstração. Em produção, viriam do
# Application Insights do Web App (mesmos SLIs, ver docs/metricas.md).
_latencias = deque(maxlen=1000)
_contagem = Counter()
_por_categoria = Counter()


class Chamado(BaseModel):
    texto: str = Field(min_length=3, max_length=2000)


def _commit() -> str:
    arquivo = PASTA / "VERSAO"
    return arquivo.read_text().strip() if arquivo.exists() else "local"


@app.get("/")
def saude() -> dict:
    return {
        "status": "ok",
        "ambiente": config.ambiente(),
        "prompt_versao": atendimento.PROMPT_VERSAO,
        "modelo": f"{llm.PROVEDOR}:{llm.MODELO}",
        "commit": _commit(),
    }


@app.get("/app", include_in_schema=False)
def front() -> FileResponse:
    return FileResponse(PASTA / "front" / "index.html")


@app.post("/chamado")
def chamado(dados: Chamado) -> dict:
    inicio = time.perf_counter()
    try:
        resultado = atendimento.atender(dados.texto)
    except Exception as erro:
        _contagem["erros"] += 1
        raise HTTPException(status_code=502, detail=f"falha no LLM: {type(erro).__name__}") from erro
    finally:
        _latencias.append(time.perf_counter() - inicio)
        _contagem["chamados"] += 1
    _por_categoria[resultado["categoria"]] += 1
    if resultado["atendido_por"] == "humano":
        _contagem["encaminhados_humano"] += 1
    resultado["latencia_ms"] = round(_latencias[-1] * 1000)
    return resultado


def _percentil(valores: list[float], p: float) -> float:
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(p * len(ordenados)))]


@app.get("/metricas")
def metricas() -> dict:
    total = _contagem["chamados"]
    latencias = list(_latencias)
    return {
        "ambiente": config.ambiente(),
        "chamados": total,
        "taxa_erro": round(_contagem["erros"] / total, 3) if total else 0.0,
        "taxa_encaminhado_humano": round(_contagem["encaminhados_humano"] / total, 3) if total else 0.0,
        "latencia_p50_ms": round(_percentil(latencias, 0.50) * 1000),
        "latencia_p95_ms": round(_percentil(latencias, 0.95) * 1000),
        "por_categoria": dict(_por_categoria),
    }
