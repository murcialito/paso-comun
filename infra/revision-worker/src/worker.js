// Composition root del backoffice de revisión (historia #417, ADR 0078).
//
// Único sitio con la red real, `crypto.subtle`, el reloj y `env`. Con `run_worker_first = true`
// (wrangler.toml) toda petición, también la de un activo estático, pasa por aquí, y el orden de
// comprobaciones es el mismo sea cual sea la ruta o el método. Cualquier excepción, 403: falla
// cerrado. Sin registros ni cuerpos de error.

import { verificarJwt } from "./acceso.js";
import { crearApi } from "./api.js";
import { crearAlmacenClaves } from "./claves.js";
import { buscarRevisora, leerRevisoras } from "./revisoras.js";
import { conCabeceras, vacia } from "./respuestas.js";
import { esApi, esReservada } from "./rutas.js";

// Alias que no casa con GITHUB_USER_RE a propósito: no puede escribir (#710).
const IDENTIDAD_SERVICIO = Object.freeze({
  alias: "servicio-exportar",
  roles: Object.freeze(["exportar"]),
});
const RUTAS_SERVICIO = Object.freeze([
  "/api/exportar",
  "/api/indicios/exportar",
  "/api/campo/exportar",
  "/api/franjas/exportar",
]);

const EQUIPO_RE = /^[a-z0-9-]{1,63}$/;

export function crearManejador({
  pedir,
  subtle,
  ahoraMs,
  aleatorio = (n) => globalThis.crypto.getRandomValues(new Uint8Array(n)),
  exigirMotivoRechazo,
}) {
  const api = crearApi({ ahoraMs, aleatorio, exigirMotivoRechazo });
  // Caché de claves por isolate, indexada por equipo. No se persiste.
  const almacenes = new Map();

  function almacenPara(equipo) {
    let almacen = almacenes.get(equipo);
    if (almacen === undefined) {
      almacen = crearAlmacenClaves({ pedir, subtle, ahoraMs, equipo });
      almacenes.set(equipo, almacen);
    }
    return almacen;
  }

  async function atenderServicio(request, env, servicio) {
    const esperado = env.SERVICIO_EXPORTAR;
    if (typeof esperado !== "string" || esperado.length === 0 || esperado !== servicio) {
      return vacia(403);
    }
    if (request.method !== "GET") return vacia(403);
    const ruta = new URL(request.url).pathname;
    if (!RUTAS_SERVICIO.includes(ruta)) return vacia(403);
    return await api(request, env, IDENTIDAD_SERVICIO);
  }

  async function atender(request, env) {
    // 1. Configuración, antes de pedir nada a la red.
    const equipo = env?.ACCESS_EQUIPO;
    const aud = env?.ACCESS_AUD;
    if (typeof equipo !== "string" || !EQUIPO_RE.test(equipo)) return vacia(403);
    if (typeof aud !== "string" || aud.length === 0) return vacia(403);
    // REVISION_DOBLE (#463, CA11): solo "0" (transición) o "1" (doble revisión); otro valor no
    // rebaja en silencio la doble revisión, cierra el acceso.
    if (env.REVISION_DOBLE !== "0" && env.REVISION_DOBLE !== "1") return vacia(403);

    // 2. JWT de Access.
    const acceso = await verificarJwt(request.headers.get("Cf-Access-Jwt-Assertion"), {
      equipo,
      aud,
      claves: almacenPara(equipo),
      subtle,
      ahoraS: Math.floor(ahoraMs() / 1000),
    });
    if (!acceso.ok) return vacia(403);

    // 2b. Service token (#710, ADR 0127): solo puede exportar.
    if (acceso.servicio !== undefined) return await atenderServicio(request, env, acceso.servicio);

    // 3. Lista de revisoras. Desde aquí solo viaja la revisora (alias y roles), no el correo.
    const revisora = await buscarRevisora(leerRevisoras(env.REVISORAS), acceso.correo, subtle);
    if (revisora === null) return vacia(403);

    const ruta = new URL(request.url).pathname;
    // 4. Rutas reservadas para las fases 2 y 3.
    if (esReservada(ruta)) return vacia(404);
    // 5. API de decisiones (#463): siempre después del paso 3; sus rutas y métodos, en api.js.
    if (esApi(ruta)) return await api(request, env, revisora);
    // 6. Activos: solo lectura.
    if (request.method !== "GET" && request.method !== "HEAD") {
      return vacia(405, { Allow: "GET, HEAD" });
    }
    // 7. Activos estáticos de public/.
    const respuesta = await env.ASSETS.fetch(request);
    if (respuesta.status >= 400) return vacia(404);
    return conCabeceras(respuesta);
  }

  return async function manejar(request, env, _ctx) {
    try {
      return await atender(request, env);
    } catch {
      return vacia(403);
    }
  };
}

// Se crea en la primera petición (una vez por isolate), para que importar este módulo en los
// tests no dependa del `crypto` global.
let real = null;

export default {
  fetch(request, env, ctx) {
    if (real === null) {
      real = crearManejador({
        pedir: (url, opciones) => fetch(url, opciones),
        subtle: crypto.subtle,
        ahoraMs: () => Date.now(),
      });
    }
    return real(request, env, ctx);
  },
};
