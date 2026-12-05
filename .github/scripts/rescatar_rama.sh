#!/usr/bin/env bash
# Rescata el trabajo ya commiteado de la historia <n> si no llegó a origin (p. ej. porque el token de la App
# de claude-code-action caducó a la hora). Sube cada rama local claude/historia-<n>-* con commits pendientes y,
# si no hay PR, abre una en borrador. Nunca falla: no enmascara el resultado del agente (sale siempre con 0).
# Uso: rescatar_rama.sh <historia>
# Entradas por entorno: GH_TOKEN (contents: write, pull-requests: write, issues: write), REPO, RUN_URL (opcional).
# REMOTE_URL (opcional, solo tests): sustituye a la URL autenticada de GitHub.
set -uo pipefail

historia="${1:-}"
if ! [[ "$historia" =~ ^[0-9]+$ ]]; then
  echo "Uso: rescatar_rama.sh <historia>" >&2
  exit 0
fi

REPO="${REPO:-}"
RUN_URL="${RUN_URL:-}"
GH_TOKEN="${GH_TOKEN:-}"
remoto="${REMOTE_URL:-https://x-access-token:${GH_TOKEN}@github.com/${REPO}.git}"

# Quita el token de cualquier mensaje antes de mostrarlo.
limpiar() {
  local texto
  texto=$(cat)
  [ -n "$texto" ] || return 0
  if [ -n "$GH_TOKEN" ]; then texto="${texto//$GH_TOKEN/***}"; fi
  printf '%s\n' "$texto"
}

ramas=$(git for-each-ref --format='%(refname:short)' "refs/heads/claude/historia-${historia}-*")
if [ -z "$ramas" ]; then
  echo "Sin rama claude/historia-${historia}-*: nada que rescatar."
  exit 0
fi

# El remoto se consulta por URL (sin guardarla en la config del repo); el resultado va a refs/rescate/.
git fetch --quiet "$remoto" '+refs/heads/claude/*:refs/rescate/claude/*' 2>&1 | limpiar >&2 || true

avisar() {  # $1 = rama, $2 = motivo
  echo "No se pudo rescatar $1: $2" >&2
  if [ -n "$REPO" ]; then
    gh issue comment "$historia" -R "$REPO" --body "Hay trabajo local sin subir en la rama \`$1\` y el rescate automático no pudo subirlo: $2. Run: $RUN_URL" 2>&1 | limpiar >&2 || true
  fi
}

for rama in $ramas; do
  if git rev-parse --verify --quiet "refs/rescate/$rama" >/dev/null; then
    pendientes=$(git rev-list --count "refs/rescate/$rama..refs/heads/$rama" 2>/dev/null || echo 0)
  else
    # Rama que no existe en origin: cuenta lo que no está en main.
    if git rev-parse --verify --quiet refs/remotes/origin/main >/dev/null; then
      pendientes=$(git rev-list --count "refs/remotes/origin/main..refs/heads/$rama" 2>/dev/null || echo 0)
    else
      pendientes=$(git rev-list --count "refs/heads/$rama" 2>/dev/null || echo 0)
    fi
  fi
  if [ "$pendientes" -eq 0 ]; then
    echo "$rama: sin commits nuevos; no se hace nada."
    continue
  fi

  if ! salida=$(git push "$remoto" "refs/heads/$rama:refs/heads/$rama" 2>&1); then
    motivo=$(printf '%s' "$salida" | limpiar | tail -n 3 | tr '\n' ' ')
    avisar "$rama" "$motivo"
    continue
  fi
  echo "Rescatada: $rama ($pendientes commits subidos)."

  [ -n "$REPO" ] || continue
  existente=$(gh pr list -R "$REPO" --head "$rama" --state open --json number --jq '.[0].number // empty' 2>/dev/null || true)
  if [ -n "$existente" ]; then
    echo "$rama: la PR #$existente ya existe; no se toca."
    continue
  fi
  cuerpo="Rescate automático tras caducar el token o fallar el push: el agente dejó commits en el runner sin subir. Historia #${historia}. Run: ${RUN_URL}"
  if ! gh pr create -R "$REPO" --draft --head "$rama" --base main \
        --title "Historia #${historia}: avance rescatado (borrador)" --body "$cuerpo" 2>&1 | limpiar >&2; then
    echo "$rama: la rama se subió pero no se pudo abrir la PR en borrador." >&2
  fi
done
exit 0
