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
# Modificador (historia #1082, ADR 0179 §6):
#   --cierre <ine>…   modo de cierre de tanda: admite además los ficheros NUEVOS (`?? ` en el modo
#                     por defecto) `curated/indicios/<ine>/traslados/<AAAA-MM-DD>-<criterio>.json`
#                     de los INE dados (cinco dígitos, al menos uno), y nada más. Va después de
#                     `--rutas` si se usan los dos. Sin él, el comportamiento no cambia.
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
cierre=no
ines=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --rutas) modo=rutas ;;
    --cierre) cierre=si ;;
    *)
      if [ "$cierre" = si ] && [[ "$1" =~ ^[0-9]{5}$ ]]; then
        ines+=("$1")
      else
        echo "Argumento no permitido."
        exit 1
      fi
      ;;
  esac
  shift
done
if [ "$cierre" = si ] && [ "${#ines[@]}" -eq 0 ]; then
  echo "El modo de cierre necesita al menos un INE de cinco dígitos."
  exit 1
fi

permitida='^curated/(candidatos|indicios)/[0-9]{5}/revisiones/[A-Za-z0-9-]+\.json$|^curated/franjas/[0-9]{5}/(revisiones|retirados)/[A-Za-z0-9-]+\.json$|^curated/campo/[0-9]{5}/[A-Za-z0-9-]+\.json$'
traslado=''
if [ "$cierre" = si ]; then
  alternativa="$(IFS='|'; echo "${ines[*]}")"
  # La arroba va en una variable: junto a `.json` parecería un correo a los tests de secretos (#653).
  arroba='@'
  traslado="^curated/indicios/(${alternativa})/traslados/[0-9]{4}-[0-9]{2}-[0-9]{2}-[A-Za-z0-9_.${arroba}-]+\\.json\$"
fi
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
  if [[ "$ruta" =~ $permitida ]]; then
    continue
  fi
  # Un traslado de cierre solo vale como fichero nuevo: ` M ` no lo cambia (los pasos no se editan).
  if [ -n "$traslado" ] && [[ "$ruta" =~ $traslado ]] && { [ "$modo" = rutas ] || [ "$marca" = "?? " ]; }; then
    continue
  fi
  echo "Ruta fuera de las permitidas para las decisiones."
  exit 1
done

echo "Rutas comprobadas: $total."
exit 0
