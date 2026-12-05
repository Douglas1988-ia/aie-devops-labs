# Entregável 1 — a esteira de CI/CD do multiagente

Nenhuma mudança no agente chega ao cliente da Quantum sem provar, automaticamente, que não piorou o
atendimento. Isso vale para prompt novo, versão nova de sub-agente, política, modelo ou flag.

```mermaid
flowchart TB
    PR["Pull request<br/>prompt · política · código · agents.yaml"] --> LINT["Lint + testes unitários<br/><i>ruff · pytest</i>"]
    PR --> GITOPS["Policy-as-code do GitOps<br/><i>verificar_agents.py</i>"]
    LINT --> EVAL["Testes de comportamento<br/><i>promptfoo + Ollama qwen2.5:3b</i><br/>36 chamados anotados"]
    EVAL --> GATE{"Agent gate<br/><i>agent_gate.py + limites.yaml</i><br/>piso e regressão POR CATEGORIA"}
    GATE -- reprova --> BLOQ["Merge bloqueado<br/><i>branch protection</i>"]
    GATE -- aprova --> MERGE["Merge na main"]
    MERGE --> G2["Gate de novo<br/>(workflow_call)"]
    G2 --> STG["Deploy STAGING<br/><i>azure/webapps-deploy</i><br/>config gitops/staging"]
    STG --> SMK1["Smoke + comportamento<br/><i>smoke.py</i> · Gemini real"]
    SMK1 --> APR{"Aprovação manual<br/><i>environment producao</i>"}
    APR --> PRD["Deploy PRODUÇÃO<br/>config gitops/prod"]
    PRD --> SMK2["Smoke em produção"]
    SMK2 --> CAN["Rollout canary<br/><i>analisar_canary.py</i>"]
    CAN -- piora --> RB["PR de rollback automático"]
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
