# Entregável 1 — a esteira de CI/CD do multiagente

Nenhuma mudança no agente chega ao cliente da Quantum sem provar, automaticamente, que não piorou o
atendimento. Isso vale para prompt novo, versão nova de sub-agente, política, modelo ou flag.

**CI — em todo pull request (os freios automáticos)**

```mermaid
flowchart LR
    PR["Pull request<br/>prompt · política<br/>código · agents.yaml"] --> LINT["Lint + testes<br/><i>ruff · pytest</i>"]
    LINT --> EVAL["Testes de<br/>comportamento<br/><i>promptfoo + Ollama</i>"]
    EVAL --> GATE{"Agent gate<br/>por categoria"}
    PR --> POL["Policy GitOps<br/><i>verificar_agents.py</i>"]
    GATE -- reprova --> BLOQ["Merge<br/>bloqueado"]
    GATE -- aprova --> OK["Merge<br/>liberado"]
```

**CD — depois do merge na main**

```mermaid
flowchart TB
    subgraph PRE["Pré-produção"]
        direction LR
        M["Merge na main"] --> G["Gate de novo"] --> S["Deploy STAGING<br/><i>gitops/staging</i>"] --> K1["Smoke + comportamento<br/><i>Gemini real</i>"]
    end
    subgraph PROD["Produção"]
        direction LR
        A{"Aprovação<br/>manual"} --> P["Deploy PRODUÇÃO<br/><i>gitops/prod</i>"] --> K2["Smoke"] --> C["Canary"] -- piora --> RB["PR de rollback"]
    end
    PRE --> PROD
```

| Etapa | Ferramenta | Arquivo | Bloqueia? |
|---|---|---|---|
| Gatilho | todo pull request para a `main` (gate e lint) e PRs em `gitops/**` (policy) | `.github/workflows/agent-gate.yml` | — |
| Build | Git + GitHub Actions; o pacote do agente é montado no job de deploy | `deploy-agente-azure.yml` | — |
| Lint | ruff (check + format) | `pyproject.toml` | sim |
| Testes unitários | pytest (79 testes, sem rede) | `agente/tests/` | sim |
| Policy do GitOps | Python + Kustomize | `gitops/politicas/verificar_agents.py`, `gitops-pr.yml` | sim |
| Testes de comportamento | promptfoo 0.123.1 + Ollama `qwen2.5:3b` no runner | `agente/promptfooconfig.yaml` | — |
| **Agent gate** | Python | `agente/agent_gate.py`, `agente/limites.yaml`, `agente/baseline.json` | **sim (check obrigatório da main)** |
| Override auditado | rótulo `override-agent-gate` no PR | `agent-gate.yml` | — |
| Deploy staging | `azure/webapps-deploy@v3` → Azure Web App | `deploy-agente-azure.yml` | — |
| Smoke + comportamento | Python (stdlib) contra a URL publicada, com o Gemini | `agente/deploy/smoke.py` | sim |
| Aprovação | GitHub Environments (revisor obrigatório) | environment `producao` | sim |
| Deploy produção | `azure/webapps-deploy@v3` | `deploy-agente-azure.yml` | — |
| Rollout | canary por peso, análise e PR de rollback | `rollout-canary.yml`, `scripts/analisar_canary.py` | sim |

## Ambiente de deploy

- **Provedor:** Azure Web Apps (Linux, Python 3.12), assinatura **Azure for Students**.
- **Região:** `brazilsouth`. Regiões permitidas para a conta: brazilsouth, northcentralus, centralus,
  canadacentral e southcentralus.
- **Plano:** `plano-aie`, **B1**, compartilhado pelos dois apps (sem custo extra pelo segundo app).
- **Staging:** https://quantum-agente-stg-5956.azurewebsites.net/app
- **Produção:** https://quantum-agente-prd-5956.azurewebsites.net/app
- **LLM de produção:** Google Gemini `gemini-3.5-flash-lite`, pela API compatível com OpenAI. A chave fica
  só nas configurações do Web App (`LLM_API_KEY`).
- **LLM do gate:** Ollama `qwen2.5:3b`, no próprio runner, gratuito.

## Front

`GET /app` no próprio Web App: um formulário que chama `POST /chamado` e mostra a resposta, a categoria, a
política consultada, as versões dos prompts, a variante (estável ou canary) e a latência.
