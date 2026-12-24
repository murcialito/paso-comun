// Rutas del backoffice (historia #417, ADR 0078 §10). `/avisos` y `/dossier` quedan
// reservadas para las fases 2 y 3 (404); `/api` llega con #396 (hasta entonces, 404).
// `/traslados` (#942, ADR 0164) lleva las decisiones trasladadas con alias: solo la lee el Worker
// con `env.ASSETS.fetch`, nunca el navegador.

export const RESERVADAS = Object.freeze(["/avisos", "/dossier", "/traslados"]);

export function esReservada(ruta) {
  return RESERVADAS.some((p) => ruta === p || ruta.startsWith(p + "/"));
}

export function esApi(ruta) {
  return ruta === "/api" || ruta.startsWith("/api/");
}
