# Entregável 5 — book de métricas

## A. Pipeline de CI/CD

| SLI | Como medir | SLO | Alerta |
|---|---|---|---|
| **Disponibilidade da esteira**: % de execuções do gate que terminam (aprovando ou reprovando) sem erro de infraestrutura (Ollama, runner, timeout) | GitHub Actions: conclusão `success`/`failure` do job do gate × `cancelled`/erro de infra | ≥ 95% em 30 dias | < 90% em 7 dias |
| **Latência da esteira (PR)**: tempo do push até o veredito do gate | duração do workflow *Agent gate* | p90 ≤ 20 min | p90 > 30 min |
| **Lead time de deploy**: merge até a produção no ar (sem contar a espera pela aprovação) | duração dos jobs `staging` + `producao` | p90 ≤ 30 min | > 45 min |
| **Taxa de falha de mudança**: deploys que precisaram de rollback | PRs de rollback ÷ deploys em produção | ≤ 15% | > 25% no mês |
| **MTTR**: do alerta de regressão ao rollback no ar | abertura do PR de rollback até o smoke verde | ≤ 1 h | > 2 h |
| **Disponibilidade do agente**: % de `POST /chamado` sem 5xx | `/metricas` → `taxa_erro` (Application Insights em produção) | ≥ 99% | erro > 2% em 15 min |
| **Latência do agente** | `/metricas` → `latencia_p95_ms` | p95 ≤ 8 s | p95 > 15 s (o mesmo limite do smoke) |

## B. Regressão de qualidade do agente

| Métrica | Fonte | Limite (bloqueia ou alerta) |
|---|---|---|
| **Taxa de acerto de roteamento por categoria** | agent gate, a cada PR | piso de 50% nas comuns e 66% nas críticas; **bloqueia** se uma categoria cair ≥ 3 de 6 casos em relação à baseline, mesmo com a média melhor |
| **Taxa de acerto de recuperação por categoria** (política certa) | agent gate | mesmos pisos e mesma regra de regressão |
| **Taxa de resposta fiel por categoria** (cita o fato da política) | agent gate | 50% em todas (a camada oscila ±1 caso entre execuções; regressão de ≥ 3 casos bloqueia) |
| **Taxa de "não sei" / encaminhado a humano quando deveria saber** | `/metricas` → `taxa_encaminhado_humano`; no golden dataset, todo chamado tem resposta na política, então encaminhar é erro | alerta > 15%; no canary, rollback se for maior que a estável + 10 p.p. |
| **Fidelidade (sem contradição)** | juiz LLM-as-judge (opcional) | informativo; com juiz forte, piso de 66% |
| **Roteamento em staging com o LLM de produção** | `smoke.py` | ≥ 5/6, senão produção não é liberada |

## Por que por categoria

A média esconde regressões: se `fraude_vendedor` cair de 83% para 33% e `entrega` subir de 50% para 100%,
a média sobe, mas os clientes vítimas de golpe passam a receber a orientação errada. Por isso **todo** limite
de qualidade é avaliado por categoria. A média aparece no relatório só como informação.
