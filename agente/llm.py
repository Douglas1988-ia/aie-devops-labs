"""Cliente de LLM com troca de provedor por variável de ambiente.

LLM_PROVEDOR (padrão: o "modelo" de gitops/<ambiente>/agents.yaml; a variável tem prioridade):
- bedrock    1º AWS Academy, se o Bedrock estiver liberado no seu Learner Lab.
             Usa as credenciais AWS do ambiente. LLM_MODELO padrão: amazon.nova-micro-v1:0
- openai     Qualquer API compatível com OpenAI, via LLM_BASE_URL e LLM_API_KEY:
             2º Microsoft Foundry / Azure OpenAI (crédito do Azure for Students):
                LLM_BASE_URL=https://<recurso>.openai.azure.com/openai/v1/
             Google Gemini (produção do capstone, chave em LLM_API_KEY ou GEMINI_API_KEY):
                LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
             3º Ollama — 100% gratuito, roda no runner do Actions e no Codespaces
                (é o padrão: LLM_BASE_URL=http://localhost:11434/v1)
- simulado   Sem rede: regras por palavra-chave. Serve para testes e para ver um
             "modelo ruim" sendo barrado pelo agent gate.

(O GitHub Models foi aposentado em 30/07/2026 e não é mais uma opção.)
"""

import json
import os
import re

import config

# Variável de ambiente > agents.yaml do ambiente (GitOps) > padrão. Assim o agent gate no CI troca o
# LLM pelo Ollama do runner sem mexer na config, e produção usa o modelo declarado no Git.
_modelo_cfg = config.modelo()
PROVEDOR = os.environ.get("LLM_PROVEDOR") or _modelo_cfg.get("provedor") or "openai"
_PADRAO = {
    "bedrock": "amazon.nova-micro-v1:0",
    "openai": "qwen2.5:3b",
    "simulado": "regras-v1",
}
MODELO = os.environ.get("LLM_MODELO") or _modelo_cfg.get("nome") or _PADRAO.get(PROVEDOR, "")
BASE_URL = os.environ.get("LLM_BASE_URL") or _modelo_cfg.get("base_url") or "http://localhost:11434/v1"
_cliente = None


def completar(prompt: str, temperatura: float = 0.0, max_tokens: int = 400, top_p: float = 1.0) -> str:
    if PROVEDOR == "simulado":
        return _simulado(prompt)
    if PROVEDOR == "bedrock":
        return _bedrock(prompt, temperatura, max_tokens, top_p)
    if PROVEDOR == "openai":
        return _openai(prompt, temperatura, max_tokens, top_p)
    raise ValueError(f"LLM_PROVEDOR desconhecido: {PROVEDOR}")


def _openai(prompt: str, temperatura: float, max_tokens: int, top_p: float) -> str:
    global _cliente
    if _cliente is None:
        from openai import OpenAI

        chave = os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY") or "ollama"
        _cliente = OpenAI(base_url=BASE_URL, api_key=chave, timeout=30, max_retries=2)
    extras = {}
    if "googleapis.com" not in BASE_URL:  # a API do Gemini recusa o campo seed
        extras["seed"] = int(os.environ.get("LLM_SEED", "42"))  # reduz o ruído entre execuções do gate
    resposta = _cliente.chat.completions.create(
        model=MODELO,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperatura,
        top_p=top_p,
        max_tokens=max_tokens,
        **extras,
    )
    return resposta.choices[0].message.content or ""


def _bedrock(prompt: str, temperatura: float, max_tokens: int, top_p: float) -> str:
    global _cliente
    if _cliente is None:
        import boto3

        _cliente = boto3.client("bedrock-runtime", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    resposta = _cliente.converse(
        modelId=MODELO,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"temperature": temperatura, "maxTokens": max_tokens, "topP": top_p},
    )
    return resposta["output"]["message"]["content"][0]["text"]


# --- provedor simulado -------------------------------------------------------

_PALAVRAS = {
    "fraude_vendedor": ["golpe", "pix", "transferencia", "caixa vazia", "vazia", "enganado", "fraude"],
    "falsificado": ["falso", "falsificad", "replica", "pirata", "imitacao", "original"],
    "artigo_proibido": ["proibid", "remedio", "anvisa", "munic", "arma", "papagaio", "denunciar um anuncio"],
    "devolucao_ressarcimento": ["arrependi", "devolver", "devolvi", "estorno", "etiqueta", "reembolso"],
    "divergente_defeito": ["defeito", "quebrad", "parou", "errado", "veio", "diferente"],
    "entrega": ["atras", "rastreio", "rastreamento", "prazo", "chega", "despach"],
}


def _sem_acento(texto: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))


def _simulado(prompt: str) -> str:
    if "Responda APENAS com JSON" in prompt:
        chamado = _sem_acento(prompt.rsplit("Chamado:", 1)[-1])
        for categoria, palavras in _PALAVRAS.items():
            if any(p in chamado for p in palavras):
                return json.dumps({"categoria": categoria})
        return json.dumps({"categoria": "entrega"})
    # especialista: devolve a frase da política com mais palavras em comum com o chamado
    politica = re.search(r"\):\n(.+?)\n\nChamado do cliente: (.+)", prompt, re.S)
    if not politica:
        return "Vou encaminhar seu chamado para um atendente humano."
    texto, chamado = politica.groups()
    palavras = set(_sem_acento(chamado).split())
    linhas = [linha for linha in texto.splitlines() if not linha.startswith("#")]
    frases = [f.strip() for linha in linhas for f in linha.split(". ")]
    melhor = max((f for f in frases if f), key=lambda f: len(palavras & set(_sem_acento(f).split())))
    return melhor.rstrip(".") + "."
