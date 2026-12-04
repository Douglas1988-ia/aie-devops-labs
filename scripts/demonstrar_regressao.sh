#!/usr/bin/env bash
# Demonstra o agent gate REPROVANDO uma regressão de categoria (entregável 2 do capstone).
#
#   scripts/demonstrar_regressao.sh          # cria a branch, o prompt v2 com defeito e abre o PR
#
# O cenário é o de uma mudança real de prompt: alguém "enxuga" o prompt do roteador (v2) e, sem
# perceber, apaga a descrição da categoria fraude_vendedor. O PR aponta o staging para a v2. As outras
# categorias continuam bem — a média geral até pode ficar igual ou melhor — mas os chamados de golpe
# passam a cair em outras categorias. O gate (Actions → "Aula 6 · Agent gate") reprova pela categoria:
#   - fraude_vendedor fica abaixo do SEU piso (o crítico, de 66%), e
#   - regride em relação à baseline de produção além da tolerância de ruído.
# Como o gate é check obrigatório da main, o botão de merge fica bloqueado. NÃO faça merge deste PR.
#
# Pré-requisitos: gh auth login, e estar na main atualizada.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

BRANCH="demo/regressao-fraude-vendedor"
git switch -c "$BRANCH"

# Prompt v2: igual ao v1, sem as linhas que descrevem fraude_vendedor
sed '/^- fraude_vendedor/,/^  anúncio que some/d' agente/prompts/roteador/v1.txt > agente/prompts/roteador/v2.txt
if grep -q fraude_vendedor agente/prompts/roteador/v2.txt; then
  echo "❌ o sed não removeu a categoria; confira o formato do v1"; exit 1
fi
diff agente/prompts/roteador/v1.txt agente/prompts/roteador/v2.txt || true

# Staging passa a usar a v2 (produção continua na v1 até um PR de promoção)
sed -i '/^  roteador:/,/prompt_versao/ s/v1/v2/g' gitops/staging/agents.yaml
grep -n "prompt_versao" gitops/staging/agents.yaml

git add agente/prompts/roteador/v2.txt gitops/staging/agents.yaml
git commit -m "Roteador v2: prompt mais enxuto (DEMONSTRAÇÃO de regressão — não mergear)"
git push -u origin "$BRANCH"
gh pr create --base main --head "$BRANCH" \
  --title "Roteador v2: prompt mais enxuto [demonstração de regressão — não mergear]" \
  --body "Demonstração do entregável 2: o prompt v2 do roteador perdeu a descrição de \`fraude_vendedor\`.
O **agent gate** deve reprovar este PR pela regressão dessa categoria, mesmo com as demais estáveis,
e o merge fica bloqueado pela branch protection. Gerado por \`scripts/demonstrar_regressao.sh\`."
echo "✅ PR aberto. Acompanhe em: Actions → 'Aula 6 · Agent gate' (leva ~10–15 min)."
git switch main
