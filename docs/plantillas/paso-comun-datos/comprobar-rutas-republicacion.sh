#!/usr/bin/env bash
# Barrera de rutas de la PR de republicación (historia #832, ADR 0146 / ADR 0127 §6).
#
# NO es un script de este repo: la sesión local lo copia al repo privado como
# `.github/scripts/comprobar-rutas-republicacion.sh`, junto con `republicar-decisiones.yml`, cuando
# el fundador lo pide.
#
# Lee de la entrada estándar entradas separadas por NUL y sale con 0 solo si TODAS valen. Tres modos:
#   (sin argumentos)  la salida de `git status --porcelain=v1 -z --untracked-files=all`: cada
#                     entrada debe ser ` M` o `??` seguida de una ruta permitida, o ` D` seguida de
#                     una ruta de `site/datos/candidatos/`. Renombrados, copias, añadidos al índice y
#                     cualquier otra cosa fallan.
#   --rutas           rutas sueltas (relativas, sin `./`), separadas por NUL: ficheros que se
#                     escriben o se crean.
#   --borrados        rutas sueltas que se borran: solo las de `site/datos/candidatos/`.
#
# Rutas permitidas para escribir o crear (nada más):
#   site/datos/candidatos/<ine>.geojson[.procedencia.json]
#   site/datos/discrepancias/<ine>.geojson[.procedencia.json]
#   site/datos/indice.json[.procedencia.json]
# Rutas permitidas para borrar: solo las de `site/datos/candidatos/` (la capa se retira cuando no
# quedan aprobados). <ine> son cinco dígitos. No imprime la ruta rechazada (basta con el código de
# salida y un texto fijo).
set -u

modo=estado
case "${1:-}" in
  --rutas) modo=rutas ;;
  --borrados) modo=borrados ;;
esac

escribir='^site/datos/(candidatos|discrepancias)/[0-9]{5}\.geojson(\.procedencia\.json)?$|^site/datos/indice\.json(\.procedencia\.json)?$'
borrar='^site/datos/candidatos/[0-9]{5}\.geojson(\.procedencia\.json)?$'
total=0
while IFS= read -r -d '' entrada; do
  total=$((total + 1))
  accion=escribir
  if [ "$modo" = estado ]; then
    marca="${entrada:0:3}"
    ruta="${entrada:3}"
    if [ "$marca" = " D " ]; then
      accion=borrar
    elif [ "$marca" != " M " ] && [ "$marca" != "?? " ]; then
      echo "Entrada de git no permitida (solo ficheros nuevos, modificados o borrados de candidatos)."
      exit 1
    fi
  else
    ruta="$entrada"
    if [ "$modo" = borrados ]; then
      accion=borrar
    fi
  fi
  if [ "$accion" = borrar ]; then
    patron="$borrar"
  else
    patron="$escribir"
  fi
  if ! [[ "$ruta" =~ $patron ]]; then
    echo "Ruta fuera de las permitidas para la republicación."
    exit 1
  fi
done

echo "Rutas comprobadas: $total."
exit 0
