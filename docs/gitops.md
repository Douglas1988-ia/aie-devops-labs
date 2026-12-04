# Entregável 3 — repositório GitOps do multiagente

O Git é a única fonte da verdade sobre **o que está ativo em cada ambiente**. Ninguém troca prompt, modelo ou
flag no portal: muda o arquivo por PR, a policy confere, o gate testa e a esteira aplica.

```text
gitops/
├── staging/
│   └── agents.yaml          ← config CANDIDATA: é esta que o agent gate avalia em todo PR
├── prod/
│   └── agents.yaml          ← o que os clientes usam + bloco canary do rollout
├── politicas/
│   ├── verificar_agents.py  ← policy-as-code dos agents.yaml (roda em todo PR de gitops/)
│   └── verificar.py         ← policy dos overlays Kubernetes (Aula 3)
├── base/ e overlays/        ← a mesma ideia em Kustomize + Argo CD (Aula 3), alternativa em Kubernetes
└── apps/                    ← Applications do Argo CD (Aula 3)

agente/prompts/
├── roteador/v1.txt          ← cada versão de prompt é um arquivo imutável;
└── especialista/v1.txt         versão nova = arquivo novo (v2.txt), nunca editar o v1
```

## O que cada `agents.yaml` declara

| Bloco | Campos | Exemplo (produção) |
|---|---|---|
| `modelo` | provedor, base_url, **nome com versão explícita** | `gemini-3.5-flash-lite` |
| `subagentes.<nome>.prompt_versao` | versão do prompt ativa em **cada sub-agente** | `roteador: v1`, `especialista: v1` |
| `subagentes.<nome>.decodificacao` | `temperature`, `top_p`, `max_tokens` por sub-agente | roteador `0.0 / 1.0 / 30`; especialista `0.2 / 0.9 / 200` |
| `feature_flags` | `multiagente_ativado` (kill switch), `rag_ativado`, `categorias_com_humano` (desliga sub-agentes) | `true`, `true`, `[]` |
| `canary` (só prod) | `ativo`, `peso`, `categorias_fora`, versões candidatas | `ativo: false` |

Segredos **não** entram no Git: a chave do LLM fica nas configurações do Web App (`LLM_API_KEY`) e as
credenciais de deploy nos secrets de cada environment do GitHub.

## Como a config chega ao ambiente

O job de deploy copia `gitops/<ambiente>/agents.yaml` para dentro do pacote publicado. O agente lê o arquivo
ao subir (`agente/config.py`), e `GET /` mostra o ambiente, as versões de prompt e o commit no ar. Assim,
**o que está no Git é o que está rodando**, e dá para conferir pela URL.

## Regras (policy-as-code, `verificar_agents.py`)

1. O modelo tem versão explícita (nunca `latest`).
2. Toda `prompt_versao` existe em `agente/prompts/<sub-agente>/`.
3. `temperature` fica entre 0 e 0,7, e o roteador de produção usa **0**.
4. As flags obrigatórias existem com o tipo certo, e só desligam categorias que existem.
5. Nenhum campo com cara de segredo (`*_key`, `*_token`, valores `AIza…`, `sk-…`).
6. **Produção nunca à frente de staging**: uma versão só chega a prod (ou ao canary) depois de passar por
   staging. O rollback para uma versão anterior é permitido.
7. Canary com peso entre 0 e 50% (acima disso é promoção, não canary).

## Fluxo de promoção

```mermaid
sequenceDiagram
    participant Dev as Time
    participant Git as gitops/ (PR)
    participant CI as Policy + Agent gate
    participant STG as Web App staging
    participant PRD as Web App produção
    Dev->>Git: PR: especialista v2 em staging/agents.yaml
    Git->>CI: policy + eval do golden dataset (config de staging)
    CI-->>Git: aprovado (senão, merge bloqueado)
    Git->>STG: merge → deploy com staging/agents.yaml + smoke
    Dev->>Git: PR: canary em prod/agents.yaml (v2, peso 5%)
    Git->>PRD: merge → aprovação manual → deploy
    PRD-->>Dev: análise do canary → promover (PR) ou rollback (PR automático)
```
