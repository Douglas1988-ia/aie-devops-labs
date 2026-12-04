"""Smoke test + teste de comportamento contra um ambiente PUBLICADO (staging ou produção).

    python agente/deploy/smoke.py https://<app>.azurewebsites.net --commit <sha>

1. Espera o Web App responder com o commit que acabou de ser publicado (o deploy terminou de verdade).
2. Manda 1 chamado do golden dataset por categoria (6 no total) e confere, com o LLM de produção:
   - o roteamento (categoria certa) em pelo menos MIN_ROTEAMENTO dos casos;
   - a latência de cada chamado abaixo do SLO (LATENCIA_MAX_S).
3. Escreve a tabela no resumo do GitHub Actions. Sai com código 1 se algo falhar — e a esteira
   não segue para produção.

Só biblioteca padrão: roda no runner sem instalar nada.
"""

import argparse
import csv
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

GOLDEN = Path(__file__).parent.parent / "golden" / "chamados.csv"
MIN_ROTEAMENTO = 5  # de 6: o LLM de produção é maior que o do gate, então exige mais
LATENCIA_MAX_S = 15.0  # SLO de latência por chamado (ver docs/metricas.md)


def pedir(url: str, corpo: dict | None = None, timeout: int = 60) -> dict:
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(url, data=dados, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resposta:
        return json.loads(resposta.read())


def esperar_versao(base: str, commit: str, tentativas: int = 40) -> dict:
    for i in range(tentativas):
        try:
            saude = pedir(base + "/")
            if saude.get("status") == "ok" and (not commit or saude.get("commit") == commit):
                return saude
            print(f"… no ar, mas ainda com o commit {saude.get('commit')} (esperando {commit})")
        except Exception as erro:  # o Web App reinicia durante o deploy
            print(f"… ainda subindo ({type(erro).__name__})")
        time.sleep(15)
    sys.exit(f"❌ {base} não ficou no ar com o commit {commit}")


def um_por_categoria() -> list[dict]:
    vistos, casos = set(), []
    for linha in csv.DictReader(GOLDEN.open(encoding="utf-8")):
        if linha["categoria"] not in vistos:
            vistos.add(linha["categoria"])
            casos.append(linha)
    return casos


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--commit", default="")
    args = parser.parse_args()
    base = args.url.rstrip("/")

    saude = esperar_versao(base, args.commit)
    linhas = [
        f"### Smoke test em `{saude['ambiente']}` — {base}",
        "",
        f"Commit `{saude['commit']}` · modelo `{saude['modelo']}` · prompts `{saude['prompt_versao']}`",
        "",
        "| Categoria esperada | Obtida | Atendido por | Latência |",
        "|---|---|---|---|",
    ]
    acertos, lentos, falhas = 0, 0, 0
    for caso in um_por_categoria():
        inicio = time.perf_counter()
        try:
            r = pedir(base + "/chamado", {"texto": caso["chamado"]})
        except Exception as erro:
            falhas += 1
            linhas.append(f"| {caso['categoria']} | ERRO {type(erro).__name__} | — | — |")
            continue
        segundos = time.perf_counter() - inicio
        acertos += r["categoria"] == caso["categoria"]
        lentos += segundos > LATENCIA_MAX_S
        marca = "✅" if r["categoria"] == caso["categoria"] else "❌"
        obtida = f"{marca} {r['categoria']}"
        linhas.append(f"| {caso['categoria']} | {obtida} | {r['atendido_por']} | {segundos:.1f}s |")

    ok = acertos >= MIN_ROTEAMENTO and lentos == 0 and falhas == 0
    linhas += [
        "",
        f"Roteamento: **{acertos}/6** (mínimo {MIN_ROTEAMENTO}) · acima do SLO de {LATENCIA_MAX_S:.0f}s: "
        f"**{lentos}** · erros: **{falhas}** → {'✅ aprovado' if ok else '❌ reprovado'}",
        "",
    ]
    texto = "\n".join(linhas)
    print(texto)
    if destino := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(destino, "a", encoding="utf-8") as f:
            f.write(texto)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
