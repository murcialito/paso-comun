#!/usr/bin/env bash
# Atiende el final de una ejecución de Desarrollar cuando el problema no es del agente, sino del
# servicio de Claude: sin cuota o con un error transitorio. Lo clasifica causa_fallo_agente.py
# leyendo la transcripción.
#
# - cuota: la historia vuelve a estado:lista sin contar como fallo, sin subir de talla y sin
#   comentario de «Fallo del agente». Se DESACTIVA Desarrollar para que el cron horario no queme más
#   intentos, y se avisa una vez al fundador de cómo reactivarlo cuando vuelva la cuota.
# - transitorio: la historia vuelve a estado:lista sin contar como fallo. Desarrollar sigue activo.
# - agente: no hace nada y sale con 1; el workflow sigue con su tratamiento de siempre.
#
# Entradas por entorno: GH_TOKEN, REPO, HISTORIA, RUN_URL, OWNER y TRANSCRIPCION (ruta del
# claude-execution-output.json). Sale con 0 si lo ha atendido y con 1 si es un fallo del agente.
set -euo pipefail

causa=$(python3 -I "$(dirname "$0")/causa_fallo_agente.py" "${TRANSCRIPCION:-}" 2>/dev/null || echo agente)
echo "Causa del final de la ejecución: $causa" >&2

devolver_a_la_cola() {
  gh issue edit "$HISTORIA" -R "$REPO" --remove-label "estado:en-desarrollo" --add-label "estado:lista" >/dev/null
}

case "$causa" in
  cuota)
    # Primero se desactiva Desarrollar: es lo que evita gastar más intentos. Lo demás no debe abortar
    # el script (set -e), o el workflow lo contaría como fallo del agente (revisión de #543).
    gh workflow disable desarrollar.yml -R "$REPO" || echo "No se pudo desactivar Desarrollar." >&2
    devolver_a_la_cola || echo "No se pudo devolver #$HISTORIA a la cola." >&2
    gh issue comment "$HISTORIA" -R "$REPO" --body "Sin cuota de Claude: el agente no pudo trabajar ($RUN_URL). La historia vuelve a la cola sin contar como fallo y sin cambiar de talla. He desactivado el workflow Desarrollar para que el cron no gaste más intentos. @$OWNER, cuando vuelva la cuota, reactívalo con \`gh workflow enable desarrollar.yml -R $REPO\` (o desde Actions → Desarrollar → Enable workflow)." >/dev/null \
      || echo "No se pudo comentar en #$HISTORIA." >&2
    exit 0
    ;;
  transitorio)
    devolver_a_la_cola
    gh issue comment "$HISTORIA" -R "$REPO" --body "Error transitorio del servicio de Claude ($RUN_URL). La historia vuelve a la cola sin contar como fallo; el siguiente intento la retomará." >/dev/null
    exit 0
    ;;
  *)
    exit 1
    ;;
esac
