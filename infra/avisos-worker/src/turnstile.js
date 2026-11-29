// Verificación de Turnstile en el servidor (historia #368, CA1; ADR 0076).
//
// No envía la IP de quien avisa (minimización). Da `ok` solo si Cloudflare responde
// `success === true` con el `hostname` y la `action` configurados. Un error de red o una
// respuesta que no es 200 dan `caido`; cualquier otra cosa, `rechazado`.

export const URL_SITEVERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify";

export function crearVerificador(pedir, secreto, { hostname, accion }, uuid) {
  const nuevoUuid = uuid ?? (() => crypto.randomUUID());
  return async function verificarTurnstile(token) {
    const cuerpo = new URLSearchParams();
    cuerpo.set("secret", secreto);
    cuerpo.set("response", token);
    cuerpo.set("idempotency_key", nuevoUuid());
    let respuesta;
    try {
      respuesta = await pedir(URL_SITEVERIFY, { method: "POST", body: cuerpo });
    } catch {
      return "caido";
    }
    if (!respuesta || respuesta.status !== 200) return "caido";
    let datos;
    try {
      datos = await respuesta.json();
    } catch {
      return "caido";
    }
    const vale =
      datos !== null &&
      typeof datos === "object" &&
      datos.success === true &&
      datos.hostname === hostname &&
      datos.action === accion;
    return vale ? "ok" : "rechazado";
  };
}
