# Entregável 4 — estratégia de rollout: canary com categorias críticas por último

## A escolha: canary

Uma nova versão de prompt do multiagente vai para produção por **canary**: no começo, só uma fração pequena e
estável dos chamados é atendida pela versão nova, que é comparada com a versão estável em métricas reais.

| Estratégia | Por que não foi a escolhida para a Quantum |
|---|---|
| **Blue/green** | a virada é de 0% para 100%: um prompt ruim atinge **todos** os clientes dos 12 países até alguém perceber e voltar. A volta é rápida, mas o estrago já aconteceu |
| **Shadow** | a versão nova responde em paralelo e o cliente nunca vê a resposta. É a mais segura, mas não mede o que importa num agente que **executa**: o cliente segue a orientação? volta a reclamar? é encaminhado a um humano? Ela ainda dobra o custo de LLM em 100% do tráfego. Usamos o espírito do shadow **antes** do canary: o gate e o smoke em staging são uma "sombra" com o golden dataset |
| **Canary** ✅ | limita o risco a uma fração conhecida (5% → 25%), mede o efeito real com clientes reais e permite rollback automático por métrica. É a escolha certa quando **um erro de atendimento pode chegar a um cliente real**: a pergunta deixa de ser *"vai dar erro?"* e passa a ser *"quantos clientes, no máximo, serão afetados?"* |

### Ajustes ao risco do cenário

1. **Categorias críticas ficam fora do canary** (`categorias_fora`). Chamados de `fraude_vendedor`,
   `falsificado` e `artigo_proibido` continuam na versão estável até a última fase, porque nelas um erro
   expõe o cliente a golpe ou a item ilegal.
2. **Sorteio estável por chamado** (hash do texto): o mesmo cliente não alterna entre duas versões de prompt.
3. **Rollback pelo Git**: o rollback é um PR que desliga o canary em `gitops/prod/agents.yaml`. Fica
   registrado, é revisado e a esteira republica.
4. **Kill switch** (`multiagente_ativado: false`) e **sub-agente desligado** (`categorias_com_humano`) para
   emergências: mandam o cliente direto para um humano.

## Fluxo de tráfego

```mermaid
flowchart LR
    C["Chamado do cliente"] --> R{"hash(chamado) < peso?<br/>e categoria fora da lista crítica?"}
    R -- "não (95%)" --> E["Versão ESTÁVEL<br/>prompts de gitops/prod · subagentes"]
    R -- "sim (5%)" --> N["Versão CANARY<br/>prompts de gitops/prod · canary"]
    E --> M["/metricas por variante<br/>erro · encaminhado a humano · p95"]
    N --> M
    M --> A{"analisar_canary.py"}
    A -- "PROMOVER" --> P["próxima fase<br/>5% → 25% → 100%"]
    A -- "ROLLBACK" --> RB["PR automático<br/>canary.ativo: false"]
    A -- "AGUARDAR" --> M
```

## Fases

| Fase | O que muda (sempre por PR no `gitops/prod/agents.yaml`) | Para avançar |
|---|---|---|
| 0. Pré-produção | a versão nova passa pelo **agent gate** e pelo **smoke em staging** | gate e smoke aprovados |
| 1. Canary 5% | `canary.ativo: true`, `peso: 0.05`, críticas fora | análise PROMOVER com ≥ 5 chamados no canary |
| 2. Canary 25% | `peso: 0.25` | análise PROMOVER |
| 3. Críticas | `categorias_fora: []` | análise PROMOVER |
| 4. Promoção | versões do canary copiadas para `subagentes`, `canary.ativo: false` | — |

**Critério de rollback** (automático, `scripts/analisar_canary.py`): o canary tem, em relação à versão
estável, taxa de erro maior que a estável + 2 p.p., encaminhamento a humano maior que a estável + 10 p.p. ou
latência p95 maior que 1,5 × a estável.

## O que é implementado (bônus) e o que é proposta

- **Implementado e testado:** o sorteio por peso, as categorias fora, as métricas por variante, a análise com
  decisão, o workflow que abre o PR de rollback e a policy que impede um canary com peso acima de 50% ou com
  versão que não passou por staging (`agente/tests/test_canary.py`).
- **Proposta:** em produção real, as métricas viriam do Application Insights (agregadas entre instâncias), e
  o avanço de fase seria agendado (ex.: a cada 24 h), em vez de manual.
