#!/usr/bin/env bash
# Comprobación de cierre del backoffice tras un despliegue (historia #653, ADR 0122).
#
# Uso: comprobar-cierre.sh <codigo> <redireccion>
#   <codigo>       código HTTP de `curl -w '%{http_code}'` sobre la URL del backoffice, sin sesión.
#   <redireccion>  `%{redirect_url}` de esa misma petición (puede ir vacío).
#
# Sale con 0 solo si la URL sigue cerrada:
#   - 302 o 303 hacia `https://<subdominio>.cloudflareaccess.com/...` (el login de Access); o
#   - 401 o 403.
# Con cualquier otra cosa (200, 404, 500, 000, una redirección a otro host, `http://`, un host que
# solo contiene el dominio) sale con 1. No imprime la redirección: puede llevar parámetros.
set -u

codigo="${1:-}"
redireccion="${2:-}"

case "$codigo" in
  401 | 403) exit 0 ;;
  302 | 303) ;;
  *) exit 1 ;;
esac

# Solo https; el host es lo que va entre `https://` y el primer `/`, `?` o `#`.
case "$redireccion" in
  https://*) ;;
  *) exit 1 ;;
esac
resto="${redireccion#https://}"
host="${resto%%[/?#]*}"

# Sin credenciales en la URL (parte `usuario` antes de la arroba) ni puerto: un host de Access
# delante de la arroba no hace de Access al destino real.
case "$host" in
  *@* | *:* | "") exit 1 ;;
esac

host="$(printf '%s' "$host" | tr '[:upper:]' '[:lower:]')"
if printf '%s' "$host" | grep -Eq '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*\.cloudflareaccess\.com$'; then
  exit 0
fi
exit 1
