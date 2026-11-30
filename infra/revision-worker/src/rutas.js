// Rutas del backoffice (historia #417, ADR 0078 §10). `/avisos` y `/dossier` quedan
// reservadas para las fases 2 y 3 (404); `/api` llega con #396 (hasta entonces, 404).

export const RESERVADAS = Object.freeze(["/avisos", "/dossier"]);

export function esReservada(ruta) {
  return RESERVADAS.some((p) => ruta === p || ruta.startsWith(p + "/"));
}

export function esApi(ruta) {
  return ruta === "/api" || ruta.startsWith("/api/");
}
