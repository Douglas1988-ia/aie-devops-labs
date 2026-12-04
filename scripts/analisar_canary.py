"""Análise do canary: compara a variante canary com a estável em produção e decide.

    python scripts/analisar_canary.py https://<app>.azurewebsites.net [--trafego 60]

--trafego N manda N chamados do golden dataset (com variações de texto, para espalhar o hash)
antes de analisar — é o "tráfego sintético" da demonstração. Depois lê /metricas e aplica as regras:

    ROLLBACK  se o canary tiver, em relação à estável,
              - taxa de erro           > estável + 2 p.p.
              - encaminhado a humano   > estável + 10 p.p.  (o "não sei" quando deveria saber)
              - latência p95           > 1,5 × estável
    AGUARDAR  se o canary tiver menos de MIN_AMOSTRAS chamados (pouca evidência)
    PROMOVER  caso contrário

Código de saída: 0 promover, 1 rollback, 2 aguardar. O workflow usa o código para abrir o PR de rollback.
"""

import argparse
import csv
import json
import os
import sys
import urllib.request
from pathlib import Path

GOLDEN = Path(__file__).parent.parent / "agente" / "golden" / "chamados.csv"
MIN_AMOSTRAS = 5
LIMITES = {"taxa_erro": 0.02, "taxa_encaminhado_humano": 0.10, "latencia_p95": 1.5}


def pedir(url: str, corpo: dict | None = None) -> dict:
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(url, data=dados, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resposta:
        return json.loads(resposta.read())


def gerar_trafego(base: str, n: int) -> None:
    chamados = [linha["chamado"] for linha in csv.DictReader(GOLDEN.open(encoding="utf-8"))]
    for i in range(n):
        texto = f"{chamados[i % len(chamados)]} (pedido {1000 + i})"
        try:
            r = pedir(base + "/chamado", {"texto": texto})
            print(f"{i + 1:>3} {r['variante']:<8} {r['categoria']}")
        except Exception as erro:  # o erro já foi contado em /metricas pelo servidor
            print(f"{i + 1:>3} ERRO {type(erro).__name__}")


def decidir(estavel: dict, canary: dict) -> tuple[str, list[str]]:
    if canary["chamados"] < MIN_AMOSTRAS:
        return "AGUARDAR", [f"canary com {canary['chamados']} chamados (mínimo {MIN_AMOSTRAS})"]
    motivos = []
    if canary["taxa_erro"] > estavel["taxa_erro"] + LIMITES["taxa_erro"]:
        motivos.append(f"taxa de erro {canary['taxa_erro']:.0%} x {estavel['taxa_erro']:.0%} na estável")
    if (
        canary["taxa_encaminhado_humano"]
        > estavel["taxa_encaminhado_humano"] + LIMITES["taxa_encaminhado_humano"]
    ):
        motivos.append(
            f"encaminhado a humano {canary['taxa_encaminhado_humano']:.0%} "
            f"x {estavel['taxa_encaminhado_humano']:.0%} na estável"
        )
    if (
        estavel["latencia_p95_ms"]
        and canary["latencia_p95_ms"] > LIMITES["latencia_p95"] * estavel["latencia_p95_ms"]
    ):
        motivos.append(
            f"latência p95 {canary['latencia_p95_ms']} ms x {estavel['latencia_p95_ms']} ms na estável"
        )
    return ("ROLLBACK", motivos) if motivos else ("PROMOVER", [])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--trafego", type=int, default=0)
    args = parser.parse_args()
    base = args.url.rstrip("/")

    if args.trafego:
        gerar_trafego(base, args.trafego)
    m = pedir(base + "/metricas")["canary"]
    if not m["config"]:
        sys.exit("Nenhum canary ativo em produção (canary.ativo: false no gitops/prod/agents.yaml).")
    decisao, motivos = decidir(m["estavel"], m["canary"])

    linhas = [
        f"## Análise do canary (peso {m['config']['peso']:.0%})",
        "",
        "| Variante | Chamados | Erro | Encaminhado a humano | p50 | p95 |",
        "|---|---|---|---|---|---|",
    ]
    for nome in ["estavel", "canary"]:
        s = m[nome]
        linhas.append(
            f"| {nome} | {s['chamados']} | {s['taxa_erro']:.0%} | {s['taxa_encaminhado_humano']:.0%} "
            f"| {s['latencia_p50_ms']} ms | {s['latencia_p95_ms']} ms |"
        )
    linhas += ["", f"**Decisão: {decisao}**"] + [f"- {mo}" for mo in motivos]
    texto = "\n".join(linhas) + "\n"
    print(texto)
    if destino := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(destino, "a", encoding="utf-8") as f:
            f.write(texto)
    sys.exit({"PROMOVER": 0, "ROLLBACK": 1, "AGUARDAR": 2}[decisao])


if __name__ == "__main__":
    main()
