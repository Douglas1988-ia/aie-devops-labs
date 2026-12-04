# Plano de testes do multiagente — gerado com IA

O enunciado pede: *"Teste — devem ser realizados testes unitários e de eval. Utilize a IA para gerar esse
plano. Apresente os prompts utilizados."*

**IA usada:** Claude (modelo Claude Opus 5.5, Anthropic), no Claude Code, dentro do VS Code, com acesso
de leitura ao repositório. Os prompts abaixo foram enviados nesta ordem. As respostas da IA viraram o plano
da seção 2, e cada item do plano aponta para o teste que o implementa.

---

## 1. Prompts utilizados

### Prompt 1 — contexto e riscos

> Você é um engenheiro de qualidade de sistemas com LLM. Leia `agente/atendimento.py`, `agente/llm.py`,
> `agente/config.py` e `gitops/staging/agents.yaml`. O sistema é o multiagente de atendimento da Quantum
> Commerce: um roteador (LLM) classifica o chamado em 6 categorias (entrega, divergente_defeito,
> fraude_vendedor, falsificado, artigo_proibido, devolucao_ressarcimento), um RAG escolhe a política e um
> especialista (LLM) responde. Liste os **riscos de falha** que podem chegar ao cliente, do mais grave para o
> menos grave, e diga em qual **camada** cada um aparece (roteamento, recuperação, resposta, infraestrutura,
> configuração).

### Prompt 2 — testes unitários (determinísticos)

> Para cada risco que **não depende da qualidade do LLM**, proponha testes unitários em pytest que rodem
> **sem rede e sem custo** em todo PR. Use o provedor `simulado` ou `monkeypatch` de `llm.completar`.
> Cubra: o contrato de `atender()`, o parsing da saída do roteador (JSON com texto em volta, categoria
> inválida, saída vazia), a escolha do prompt pela versão declarada no GitOps, as feature flags (kill switch,
> sub-agente desligado, RAG desligado), os parâmetros de decodificação chegando ao LLM, a API (saúde, front,
> validação de entrada, erro do LLM virando 502) e a regra do agent gate. Para cada teste, diga **o que ele
> prova** em uma frase.

### Prompt 3 — testes de comportamento (eval) e critério de aprovação

> Agora proponha os **testes de comportamento do agente** (eval) sobre o golden dataset
> `agente/golden/chamados.csv` (36 chamados anotados com categoria, documento e trecho literal da resposta).
> Requisitos: (1) determinístico o bastante para rodar em todo PR no GitHub Actions com um LLM gratuito
> (Ollama `qwen2.5:3b`); (2) medir separadamente roteamento, recuperação e resposta; (3) decidir **por
> categoria**, e não só pela média, porque uma regressão em `fraude_vendedor` não pode ser escondida por uma
> melhora em `entrega`; (4) tolerar o ruído do LLM pequeno sem deixar passar uma regressão real.
> Sugira pisos por categoria, justificando por que categorias de risco ao cliente devem ter piso mais alto,
> e como demonstrar o gate reprovando.

### Prompt 4 — testes pós-deploy e de rollout

> Proponha os testes que rodam **depois do deploy**, contra o ambiente publicado (staging e produção no
> Azure Web Apps, com o LLM de produção Gemini): o que checar antes de liberar a aprovação para produção, e
> como validar um canary (estável × candidata) com métricas, com critérios numéricos de rollback.

### Prompt 5 — revisão crítica

> Revise o plano como um avaliador exigente: o que ele **não** pega? Indique os limites conhecidos e o
> que seria o próximo passo.

---

## 2. O plano gerado

### 2.1 Riscos priorizados (resposta ao prompt 1)

| # | Risco que chega ao cliente | Camada | Gravidade |
|---|---|---|---|
| R1 | Golpe do vendedor roteado como "entrega" → cliente não recebe a orientação antifraude | roteamento | crítica |
| R2 | Resposta que contradiz a política (promete reembolso que não existe) | resposta | crítica |
| R3 | Produto falsificado ou proibido tratado como defeito comum | roteamento | crítica |
| R4 | Política errada recuperada → fato errado na resposta | recuperação | alta |
| R5 | Prompt ou modelo trocado sem passar por teste (config manual) | configuração | alta |
| R6 | LLM fora do ar ou lento → cliente sem resposta | infraestrutura | alta |
| R7 | Saída do roteador fora do formato → categoria inválida | roteamento | média |
| R8 | Chave de API vazada no Git | configuração | alta |

### 2.2 Testes unitários (resposta ao prompt 2) — rodam em todo PR, sem rede

| Teste | O que prova | Risco |
|---|---|---|
| `test_atender_devolve_o_contrato_esperado` | a API e o promptfoo recebem sempre os mesmos campos | R7 |
| `test_categoria_invalida_vira_indefinida` / `test_categoria_com_texto_em_volta` | saída malformada do LLM não quebra nem inventa categoria | R7 |
| `test_categoria_indefinida_vai_para_humano` | o que o roteador não reconhece vai para um humano, sem resposta inventada | R1, R7 |
| `test_prompt_vem_da_versao_declarada_no_gitops` | o prompt em uso é o declarado no Git | R5 |
| `test_kill_switch_encaminha_para_humano` / `test_categoria_desligada_vai_para_humano` | as flags desligam o multiagente ou um sub-agente sem deploy de código | R2, R6 |
| `test_decodificacao_do_gitops_chega_ao_llm` | temperature e top_p do GitOps chegam de fato ao LLM | R5 |
| `test_falha_do_llm_vira_502_e_conta_erro` | a queda do LLM vira erro explícito e entra na métrica | R6 |
| `test_texto_vazio_e_recusado` | entrada inválida é barrada na borda | — |
| `test_categoria_piora_mesmo_com_media_melhor` | **a regra do enunciado**: categoria regride → reprova, mesmo com a média igual ou maior | R1 |
| `test_categoria_critica_tem_piso_mais_alto` | 3/6 passa em entrega, mas reprova em fraude_vendedor | R1, R3 |
| `test_categoria_que_some_do_resultado_reprova` | um eval incompleto não vira aprovação silenciosa | — |
| `test_erro_de_execucao_conta_como_reprovado` | timeout do LLM no eval conta como erro | R6 |
| `test_gitops.py` (7 testes) | a policy recusa prompt inexistente, modelo "latest", segredo em texto claro, roteador de produção com temperatura ≠ 0 e **produção à frente de staging** | R5, R8 |
| `test_canary.py` (11 testes) | sorteio do canary respeita o peso e é estável por cliente, categorias críticas ficam fora, a análise decide promover, aguardar ou rollback | R1–R3 |

### 2.3 Testes de comportamento — eval + agent gate (resposta ao prompt 3)

- **Ferramenta:** promptfoo (`agente/promptfooconfig.yaml`) sobre os 36 chamados (6 por categoria), com
  Ollama `qwen2.5:3b` no runner do GitHub. Gratuito e repetível.
- **Três asserts determinísticos por caso, sem LLM-as-judge:**
  - **roteamento**: categoria == anotada;
  - **recuperação**: documento == anotado;
  - **resposta**: ≥ 50% dos radicais do trecho literal da política aparecem na resposta.
- **Decisão (`agente/agent_gate.py` + `agente/limites.yaml`), POR CATEGORIA.** Reprova se:
  1. uma categoria fica abaixo do seu piso. O piso padrão é 50%, e as categorias críticas
     (`fraude_vendedor`, `falsificado`, `artigo_proibido`) têm piso de 66% em roteamento e recuperação (camadas determinísticas; na resposta, 50%, por causa do ruído medido de ±1 caso), porque o erro nelas expõe o
     cliente a golpe ou a item ilegal;
  2. uma categoria cai mais de 34 p.p. (≥ 3 de 6 casos) em relação à baseline de produção, **mesmo que a
     média geral melhore**. A média aparece no relatório, mas não aprova nada.
- **Ruído:** com 6 casos por categoria, cada caso vale cerca de 17 p.p. Por isso a tolerância é de 2 casos.
  Uma regressão real (ex.: perder a definição de uma categoria no prompt) derruba 3 ou mais casos e é pega.
- **Demonstração da reprovação:** `scripts/demonstrar_regressao.sh` cria o prompt `roteador/v2` sem a
  definição de `fraude_vendedor` e abre o PR. O gate reprova e a branch protection bloqueia o merge.
- **Extra opcional:** juiz de fidelidade (LLM-as-judge, `promptfooconfig-juiz.yaml`) para o risco R2, que os
  asserts determinísticos não veem.

### 2.4 Testes pós-deploy e de rollout (resposta ao prompt 4)

| Quando | Teste | Critério |
|---|---|---|
| Após o deploy em **staging** | `agente/deploy/smoke.py`: espera o commit novo no ar e manda 1 chamado por categoria ao Gemini | roteamento ≥ 5/6, nenhum erro, cada chamado < 15 s. Senão, a esteira **não** pede a aprovação de produção |
| Após o deploy em **produção** | o mesmo smoke contra produção | idem |
| **Canary** em produção | `scripts/analisar_canary.py` (workflow *Rollout canary*) | rollback se o canary tiver erro > estável + 2 p.p., encaminhamento a humano > estável + 10 p.p. ou p95 > 1,5 × estável; aguardar se tiver menos de 5 chamados |

### 2.5 Limites conhecidos (resposta ao prompt 5)

1. O assert de resposta mede se o fato foi **citado**, não se a resposta o **contradiz**. Mitigação: o juiz
   de fidelidade e, no canary, a taxa de encaminhamento a humano.
2. O gate usa o `qwen2.5:3b`, e a produção usa o Gemini. O gate mede a **regressão do prompt**, e não a
   qualidade absoluta do modelo de produção. O smoke em staging cobre o modelo de produção, mas só com
   6 casos.
3. Seis casos por categoria dão pouca resolução (17 p.p. por caso). O próximo passo é ampliar para os 200
   chamados anotados das outras disciplinas e apertar os pisos.
4. As métricas do canary ficam em memória (por instância). Em produção real, viriam do Application
   Insights.
