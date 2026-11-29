// Respuestas del Worker (historia #368, CA6): errores de una lista cerrada, JSON
// `{"error": "<código>"}`, sin caché y con las cabeceras CORS del origen permitido.
// Ninguna respuesta repite un valor recibido.

export const ERRORES = Object.freeze({
  no_encontrado: 404,
  metodo_no_permitido: 405,
  origen_no_permitido: 403,
  tipo_no_permitido: 415,
  falta_longitud: 411,
  envio_demasiado_grande: 413,
  fuera_de_contrato: 400,
  foto_no_valida: 400,
  verificacion_fallida: 403,
  limite_diario: 429,
  no_disponible: 503,
});

function cabeceras(env) {
  const h = new Headers();
  h.set("Content-Type", "application/json; charset=utf-8");
  h.set("Cache-Control", "no-store");
  h.set("Vary", "Origin");
  if (env && typeof env.ORIGEN_PERMITIDO === "string") {
    h.set("Access-Control-Allow-Origin", env.ORIGEN_PERMITIDO);
  }
  return h;
}

export function error(codigo, env) {
  const estado = Object.hasOwn(ERRORES, codigo) ? ERRORES[codigo] : 503;
  const nombre = Object.hasOwn(ERRORES, codigo) ? codigo : "no_disponible";
  return new Response(JSON.stringify({ error: nombre }), { status: estado, headers: cabeceras(env) });
}

export function creado(codigo, env) {
  return new Response(JSON.stringify({ codigo }), { status: 201, headers: cabeceras(env) });
}

export function preflight(env) {
  const h = cabeceras(env);
  h.delete("Content-Type");
  h.set("Access-Control-Allow-Methods", "POST");
  h.set("Access-Control-Allow-Headers", "Content-Type");
  h.set("Access-Control-Max-Age", "600");
  return new Response(null, { status: 204, headers: h });
}
