"""Agente de atendimento da Quantum Commerce (versão mínima para os laboratórios).

Roteador (LLM) → recuperação (RAG por palavras sobre politicas/) → especialista (LLM).

É um substituto simples do multiagente LangGraph/CrewAI construído nas outras
disciplinas do MBA: o que importa aqui é a ESTEIRA que testa o agente, não o
agente em si. Para plugar o agente do seu grupo, mantenha a função atender()
devolvendo o mesmo dicionário.
"""

import json
import os
import re
import unicodedata
from functools import cache
from pathlib import Path

import config
import llm

PASTA = Path(__file__).parent
CATEGORIAS = [
    "entrega",
    "divergente_defeito",
    "fraude_vendedor",
    "falsificado",
    "artigo_proibido",
    "devolucao_ressarcimento",
]
# Versão do prompt de cada sub-agente — vem do agents.yaml do ambiente (GitOps)
PROMPT_VERSAO = os.environ.get("PROMPT_VERSAO") or ",".join(
    f"{nome}@{config.versao_prompt(nome)}" for nome in config.SUBAGENTES
)
ENCAMINHAMENTO = (
    "Recebemos o seu chamado sobre {assunto}. Um atendente humano da Quantum Commerce vai "
    "analisar o caso e responder em breve."
)
_STOPWORDS = set(
    "a o e de da do das dos em no na nos nas um uma para por com que se eu me meu minha ja ou".split()
)


def normalizar(texto: str) -> set[str]:
    texto = "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
    return {p for p in re.findall(r"[a-z0-9]+", texto) if len(p) > 2 and p not in _STOPWORDS}


@cache
def politicas() -> dict[str, str]:
    return {a.name: a.read_text(encoding="utf-8") for a in sorted((PASTA / "politicas").glob("*.md"))}


def recuperar(chamado: str, categoria: str) -> dict:
    """RAG mínimo: o documento de política com mais palavras em comum com o chamado.

    O documento da categoria escolhida pelo roteador ganha bônus — é o
    sub-agente especialista consultando primeiro a sua própria política.
    Troque por embeddings + base vetorial quando a base crescer.
    """
    if not config.flag("rag_ativado", True) and f"{categoria}.md" in politicas():
        return {"documento": f"{categoria}.md", "texto": politicas()[f"{categoria}.md"]}
    palavras = normalizar(chamado)

    def pontos(documento: str) -> float:
        bonus = 3 if documento == f"{categoria}.md" else 0
        return len(palavras & normalizar(politicas()[documento])) + bonus

    melhor = max(politicas(), key=pontos)
    return {"documento": melhor, "texto": politicas()[melhor]}


@cache
def prompt(nome: str) -> str:
    """Lê o template na versão ativa (agents.yaml). Com PROMPT_FONTE=mlflow, vem do Prompt Registry."""
    if os.environ.get("PROMPT_FONTE") == "mlflow":
        import mlflow

        alias = os.environ.get("PROMPT_ALIAS", "producao")
        return mlflow.genai.load_prompt(f"prompts:/quantum-{nome}@{alias}").template
    return (PASTA / "prompts" / nome / f"{config.versao_prompt(nome)}.txt").read_text(encoding="utf-8")


def _llm(subagente: str, texto: str) -> str:
    d = config.decodificacao(subagente)
    return llm.completar(
        texto,
        temperatura=d.get("temperature", 0.0),
        max_tokens=d.get("max_tokens", 200),
        top_p=d.get("top_p", 1.0),
    )


def preencher(template: str, **variaveis: str) -> str:
    for chave, valor in variaveis.items():
        template = template.replace("{{" + chave + "}}", valor)
    return template


def classificar(chamado: str) -> str:
    saida = _llm("roteador", preencher(prompt("roteador"), chamado=chamado))
    achado = re.search(r'"categoria"\s*:\s*"([a-z_]+)"', saida)
    categoria = achado.group(1) if achado else ""
    return categoria if categoria in CATEGORIAS else "indefinida"


def atender(chamado: str) -> dict:
    categoria = classificar(chamado)
    trecho = recuperar(chamado, categoria)
    desligada = categoria in (config.flag("categorias_com_humano") or [])
    if config.flag("multiagente_ativado", True) and not desligada and categoria != "indefinida":
        texto = preencher(
            prompt("especialista"),
            categoria=categoria,
            documento=trecho["documento"],
            contexto=trecho["texto"],
            chamado=chamado,
        )
        resposta, atendido_por = _llm("especialista", texto).strip(), f"especialista:{categoria}"
    else:  # kill switch, sub-agente desligado por flag ou categoria não reconhecida
        assunto = categoria.replace("_", " ") if categoria != "indefinida" else "o seu pedido"
        resposta, atendido_por = ENCAMINHAMENTO.format(assunto=assunto), "humano"
    return {
        "categoria": categoria,
        "documento": trecho["documento"],
        "resposta": resposta,
        "atendido_por": atendido_por,
        "prompt_versao": PROMPT_VERSAO,
        "modelo": f"{llm.PROVEDOR}:{llm.MODELO}",
        "ambiente": config.ambiente(),
    }


if __name__ == "__main__":
    import sys

    chamado = " ".join(sys.argv[1:]) or "Meu pedido está atrasado"
    print(json.dumps(atender(chamado), ensure_ascii=False, indent=2))
