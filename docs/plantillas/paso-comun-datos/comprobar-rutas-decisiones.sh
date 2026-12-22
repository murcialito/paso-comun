#!/usr/bin/env bash
# Barrera de rutas de la PR de decisiones (historia #711, ADR 0127 §6).
#
# NO es un script de este repo: el fundador lo copia al repo privado como
# `.github/scripts/comprobar-rutas-decisiones.sh`, junto con `exportar-decisiones.yml`.
#
# Lee de la entrada estándar entradas separadas por NUL y sale con 0 solo si TODAS valen. Dos modos:
#   (sin argumentos)  la salida de `git status --porcelain=v1 -z --untracked-files=all`: cada
#                     entrada debe ser ` M` o `??` seguida de una ruta permitida. Cualquier borrado,
#                     renombrado, copia, añadido al índice u otra cosa falla.
#   --rutas           rutas sueltas (relativas, sin `./`), separadas por NUL.
#
# Rutas permitidas (nada más):
#   curated/candidatos/<ine>/revisiones/<alias>.json
#   curated/indicios/<ine>/revisiones/<alias>.json
#   curated/campo/<ine>/<alias>.json
#   curated/franjas/<ine>/revisiones/<alias>.json
#   curated/franjas/<ine>/retirados/<alias>.json
# con <ine> de cinco dígitos y <alias> de letras, dígitos y guiones. No imprime la ruta rechazada
# (basta con el código de salida y un texto fijo).
set -u

modo=estado
if [ "${1:-}" = "--rutas" ]; then
  modo=rutas
fi

permitida='^curated/(candidatos|indicios)/[0-9]{5}/revisiones/[A-Za-z0-9-]+\.json$|^curated/franjas/[0-9]{5}/(revisiones|retirados)/[A-Za-z0-9-]+\.json$|^curated/campo/[0-9]{5}/[A-Za-z0-9-]+\.json$'
total=0
while IFS= read -r -d '' entrada; do
  total=$((total + 1))
  if [ "$modo" = estado ]; then
    marca="${entrada:0:3}"
    ruta="${entrada:3}"
    if [ "$marca" != " M " ] && [ "$marca" != "?? " ]; then
      echo "Entrada de git no permitida (solo ficheros nuevos o modificados)."
      exit 1
    fi
  else
    ruta="$entrada"
  fi
  if ! [[ "$ruta" =~ $permitida ]]; then
    echo "Ruta fuera de las permitidas para las decisiones."
    exit 1
  fi
done

echo "Rutas comprobadas: $total."
exit 0
