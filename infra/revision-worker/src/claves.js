// Almacén de las claves de firma de Cloudflare Access (historia #417, ADR 0078 §2).
//
// La red (`pedir`), `subtle` y el reloj llegan inyectados desde `worker.js`. Solo se lee `keys`
// y se casa por `kid`; `public_cert` y `public_certs` se ignoran (la página de Cloudflare avisa
// de que pueden venir de una caché caducada). La caché vive en memoria, por isolate.

export const TTL_MS = 3_600_000; // 1 h; la rotación deja 7 días de margen
export const REINTENTO_KID_MS = 60_000; // un kid desconocido refresca como mucho 1 vez por minuto
export const PLAZO_MS = 3_000; // tiempo máximo de la petición de claves

export function urlCerts(equipo) {
  return "https://" + equipo + ".cloudflareaccess.com/cdn-cgi/access/certs";
}

function jwkValido(jwk) {
  return (
    jwk !== null &&
    typeof jwk === "object" &&
    !Array.isArray(jwk) &&
    jwk.kty === "RSA" &&
    typeof jwk.kid === "string" &&
    jwk.kid.length > 0 &&
    typeof jwk.n === "string" &&
    typeof jwk.e === "string" &&
    (jwk.alg === undefined || jwk.alg === "RS256")
  );
}

export function crearAlmacenClaves({ pedir, subtle, ahoraMs, equipo }) {
  let cache = null; // { claves: Map<kid, CryptoKey>, obtenidoMs }
  let ultimaPeticionMs = null;
  let enCurso = null;

  async function descargar() {
    const respuesta = await pedir(urlCerts(equipo), { signal: AbortSignal.timeout(PLAZO_MS) });
    if (!respuesta || respuesta.status !== 200) throw new Error("certs");
    const cuerpo = JSON.parse(await respuesta.text());
    if (cuerpo === null || typeof cuerpo !== "object" || !Array.isArray(cuerpo.keys)) {
      throw new Error("certs");
    }
    const claves = new Map();
    for (const jwk of cuerpo.keys) {
      if (!jwkValido(jwk) || claves.has(jwk.kid)) continue;
      try {
        const clave = await subtle.importKey(
          "jwk",
          { kty: "RSA", n: jwk.n, e: jwk.e },
          { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
          false,
          ["verify"],
        );
        claves.set(jwk.kid, clave);
      } catch {
        // entrada no válida: se descarta
      }
    }
    if (claves.size === 0) throw new Error("certs");
    return claves;
  }

  // Una sola petición a la vez por almacén: las que llegan mientras tanto esperan a la misma.
  function refrescar() {
    if (enCurso === null) {
      ultimaPeticionMs = ahoraMs();
      enCurso = descargar()
        .then((claves) => {
          cache = { claves, obtenidoMs: ahoraMs() };
        })
        .finally(() => {
          enCurso = null;
        });
    }
    return enCurso;
  }

  async function porKid(kid) {
    const ahora = ahoraMs();
    const vigente = cache !== null && ahora - cache.obtenidoMs < TTL_MS;
    if (!vigente) {
      // Caché vacía o caducada: si la petición falla, NO se usa la caducada (lanza → 403).
      cache = null;
      await refrescar();
      return cache.claves.get(kid) ?? null;
    }
    if (cache.claves.has(kid)) return cache.claves.get(kid);
    if (ultimaPeticionMs !== null && ahora - ultimaPeticionMs < REINTENTO_KID_MS) return null;
    try {
      await refrescar();
    } catch {
      // la caché vigente queda como estaba
    }
    return cache !== null ? (cache.claves.get(kid) ?? null) : null;
  }

  return Object.freeze({ porKid });
}
