// Cabeceras comunes y respuestas del backoffice (historia #417, ADR 0078).
//
// Toda respuesta lleva CABECERAS. Los errores van sin cuerpo: nunca repiten el correo, el JWT
// ni el motivo del rechazo.

export const CSP =
  "default-src 'none'; script-src 'self'; style-src 'self'; " +
  "img-src 'self' https://www.ign.es https://idem.comunidad.madrid https://ovc.catastro.meh.es; " +
  "connect-src 'self'; font-src 'self'; manifest-src 'self'; base-uri 'none'; " +
  "form-action 'self'; frame-ancestors 'none'";

export const CABECERAS = Object.freeze({
  "Cache-Control": "private, no-store",
  "X-Robots-Tag": "noindex",
  "Content-Security-Policy": CSP,
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
});

export function vacia(estado, extra = {}) {
  return new Response(null, { status: estado, headers: { ...CABECERAS, ...extra } });
}

// Las cabeceras de una respuesta de ASSETS son inmutables: se copia y se PONEN (set, no
// append) las comunes. Una `Set-Cookie` que viniera se borra.
export function conCabeceras(respuesta) {
  const copia = new Response(respuesta.body, respuesta);
  for (const [nombre, valor] of Object.entries(CABECERAS)) copia.headers.set(nombre, valor);
  copia.headers.delete("Set-Cookie");
  return copia;
}
