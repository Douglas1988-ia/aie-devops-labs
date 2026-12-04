"""Policy-as-code do GitOps do multiagente (capstone): roda em todo PR que mexe em gitops/.

    python gitops/politicas/verificar_agents.py

Confere gitops/staging/agents.yaml e gitops/prod/agents.yaml. Sai com código 1 se:
- o modelo não tem versão explícita (vazio ou "latest");
- um sub-agente aponta para uma versão de prompt que não existe em agente/prompts/<sub-agente>/;
- a decodificação sai da faixa segura (temperatura > 0.7, roteador de produção com temperatura ≠ 0);
- uma flag obrigatória falta, ou desliga uma categoria que não existe;
- há algo com cara de segredo em texto claro (chave de API não entra no Git);
- o canary tem peso fora de (0, 0.5], prompt inexistente ou categoria inválida;
- PRODUÇÃO (ou o canary) ESTÁ À FRENTE DE STAGING: uma versão de prompt só chega a produção depois de passar
  por staging (rollback para uma versão anterior é permitido).
"""

import re
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).parent.parent.parent
AMBIENTES = {"staging": "staging", "prod": "producao"}  # pasta → nome do ambiente
SUBAGENTES = ["roteador", "especialista"]
CATEGORIAS = {
    "entrega",
    "divergente_defeito",
    "fraude_vendedor",
    "falsificado",
    "artigo_proibido",
    "devolucao_ressarcimento",
}
FLAGS = {"multiagente_ativado": bool, "rag_ativado": bool, "categorias_com_humano": list}
CHAVE_SECRETA = re.compile(r"(^|_)(key|token|secret|senha|password)$", re.I)
VALOR_SECRETO = re.compile(r"^(AIza|AQ\.|sk-|ghp_)")


def _numero(versao: str) -> int:
    return int(re.sub(r"\D", "", versao) or 0)


def _segredos(no, caminho="") -> list[str]:
    achados = []
    if isinstance(no, dict):
        for chave, valor in no.items():
            if CHAVE_SECRETA.search(str(chave)):
                achados.append(f"'{caminho}{chave}' parece segredo: use o secret do GitHub/Azure")
            achados += _segredos(valor, f"{caminho}{chave}.")
    elif isinstance(no, list):
        for item in no:
            achados += _segredos(item, caminho)
    elif isinstance(no, str) and VALOR_SECRETO.match(no):
        achados.append(f"'{caminho.rstrip('.')}' tem um valor com cara de chave de API")
    return achados


def verificar(pasta: str, cfg: dict) -> list[str]:
    ambiente = AMBIENTES[pasta]
    erros = []
    if cfg.get("ambiente") != ambiente:
        erros.append(f"campo ambiente deveria ser '{ambiente}' (está '{cfg.get('ambiente')}')")
    nome = (cfg.get("modelo") or {}).get("nome", "")
    if not nome or "latest" in nome.lower():
        erros.append(f"modelo precisa de versão explícita (está '{nome}')")
    for sub in SUBAGENTES:
        dados = (cfg.get("subagentes") or {}).get(sub)
        if not dados:
            erros.append(f"sub-agente '{sub}' não declarado")
            continue
        versao = dados.get("prompt_versao", "")
        if not (RAIZ / "agente" / "prompts" / sub / f"{versao}.txt").exists():
            erros.append(f"{sub}: prompt '{versao}' não existe em agente/prompts/{sub}/")
        dec = dados.get("decodificacao") or {}
        temperatura, top_p = dec.get("temperature", 0), dec.get("top_p", 1)
        if not 0 <= temperatura <= 0.7:
            erros.append(f"{sub}: temperature {temperatura} fora da faixa 0–0.7")
        if not 0 < top_p <= 1:
            erros.append(f"{sub}: top_p {top_p} fora da faixa (0, 1]")
        if sub == "roteador" and ambiente == "producao" and temperatura != 0:
            erros.append("roteador de produção precisa de temperature 0 (classificação determinística)")
    flags = cfg.get("feature_flags") or {}
    for flag, tipo in FLAGS.items():
        if not isinstance(flags.get(flag), tipo):
            erros.append(f"feature flag '{flag}' ausente ou com tipo errado (esperado {tipo.__name__})")
    for categoria in set(flags.get("categorias_com_humano") or []) - CATEGORIAS:
        erros.append(f"categorias_com_humano: '{categoria}' não é uma categoria")
    erros += _verificar_canary(cfg.get("canary"))
    erros += _segredos(cfg)
    return [f"[{ambiente}] {e}" for e in erros]


def _verificar_canary(bloco: dict | None) -> list[str]:
    if not bloco:
        return []
    erros = []
    if not 0 < bloco.get("peso", 0) <= 0.5:
        erros.append("canary.peso precisa estar em (0, 0.5]: acima disso é promoção, não canary")
    for categoria in set(bloco.get("categorias_fora") or []) - CATEGORIAS:
        erros.append(f"canary.categorias_fora: '{categoria}' não é uma categoria")
    for sub, dados in (bloco.get("subagentes") or {}).items():
        versao = (dados or {}).get("prompt_versao", "")
        if sub not in SUBAGENTES or not (RAIZ / "agente" / "prompts" / sub / f"{versao}.txt").exists():
            erros.append(f"canary: prompt '{sub}/{versao}' não existe")
    return erros


def producao_a_frente(staging: dict, prod: dict) -> list[str]:
    erros = []
    for sub in SUBAGENTES:
        v_stg = staging["subagentes"][sub]["prompt_versao"]
        v_prd = prod["subagentes"][sub]["prompt_versao"]
        canario = ((prod.get("canary") or {}).get("subagentes") or {}).get(sub) or {}
        for rotulo, versao in [("", v_prd), ("canary ", canario.get("prompt_versao"))]:
            if versao and _numero(versao) > _numero(v_stg):
                erros.append(
                    f"[producao] {rotulo}{sub}: {versao} ainda não passou por staging (lá está {v_stg})"
                )
    return erros


def main() -> None:
    configs = {
        pasta: yaml.safe_load((RAIZ / "gitops" / pasta / "agents.yaml").read_text(encoding="utf-8"))
        for pasta in AMBIENTES
    }
    erros = [e for pasta, cfg in configs.items() for e in verificar(pasta, cfg)]
    if not erros:
        erros = producao_a_frente(configs["staging"], configs["prod"])
    if erros:
        print("❌ Políticas do GitOps do multiagente violadas:")
        print("\n".join(f"   - {e}" for e in erros))
        sys.exit(1)
    for pasta, cfg in configs.items():
        versoes = ", ".join(f"{s}@{cfg['subagentes'][s]['prompt_versao']}" for s in SUBAGENTES)
        print(f"✅ {AMBIENTES[pasta]}: {cfg['modelo']['nome']} · {versoes}")


if __name__ == "__main__":
    main()
