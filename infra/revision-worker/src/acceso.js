// Verificación del JWT de Cloudflare Access (historia #417, ADR 0078 §2).
//
// Puro: recibe `subtle`, el almacén de claves y la hora; no toca la red ni el reloj. El
// `motivo` de un rechazo es un código cerrado que solo miran los tests: NUNCA sale en la
// respuesta. No hay ningún camino que devuelva `ok` sin pasar por `subtle.verify`.

export const MAX_JWT = 8192; // caracteres de la cabecera; más largo → no válido
export const HOLGURA_S = 60; // solo para nbf; exp es estricto

const SERVICIO_RE = /^[A-Za-z0-9._-]{1,128}$/;
const PARTE_RE = /^[A-Za-z0-9_-]+$/;
const decodificador = new TextDecoder("utf-8", { fatal: true });
const codificador = new TextEncoder();

function rechazo(motivo) {
  return { ok: false, motivo };
}

export function bytesDeBase64url(parte) {
  const base64 = parte.replace(/-/g, "+").replace(/_/g, "/");
  const relleno = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
  const binario = atob(relleno);
  const bytes = new Uint8Array(binario.length);
  for (let i = 0; i < binario.length; i++) bytes[i] = binario.charCodeAt(i);
  return bytes;
}

function objetoJson(parte) {
  try {
    const valor = JSON.parse(decodificador.decode(bytesDeBase64url(parte)));
    if (valor === null || typeof valor !== "object" || Array.isArray(valor)) return null;
    return valor;
  } catch {
    return null;
  }
}

function audCasa(valor, aud) {
  if (typeof valor === "string") return valor === aud;
  if (Array.isArray(valor)) return valor.some((v) => typeof v === "string" && v === aud);
  return false;
}

export async function verificarJwt(jwt, { equipo, aud, claves, subtle, ahoraS }) {
  // 1. Forma.
  if (typeof jwt !== "string" || jwt.length === 0) return rechazo("sin_cabecera");
  if (jwt.length > MAX_JWT) return rechazo("mal_formado");
  const partes = jwt.split(".");
  if (partes.length !== 3 || !partes.every((p) => PARTE_RE.test(p))) {
    return rechazo("mal_formado");
  }
  const [cabeceraB64, cargaB64, firmaB64] = partes;

  // 2. Cabecera: `alg` exacto y `kid`. Cualquier otra clave (`jwk`, `x5u`, `jku`…) se ignora:
  // la clave sale siempre del endpoint del equipo configurado.
  const cabecera = objetoJson(cabeceraB64);
  if (cabecera === null) return rechazo("mal_formado");
  if (cabecera.alg !== "RS256") return rechazo("alg");
  if (typeof cabecera.kid !== "string" || cabecera.kid.length === 0) return rechazo("kid");

  // 3. Carga útil.
  const carga = objetoJson(cargaB64);
  if (carga === null) return rechazo("mal_formado");
  if (carga.iss !== "https://" + equipo + ".cloudflareaccess.com") return rechazo("iss");
  if (!audCasa(carga.aud, aud)) return rechazo("aud");
  if (!Number.isInteger(carga.exp) || carga.exp <= ahoraS) return rechazo("exp");
  if (carga.nbf !== undefined) {
    if (typeof carga.nbf !== "number" || !(carga.nbf <= ahoraS + HOLGURA_S)) {
      return rechazo("nbf");
    }
  }
  // Identidad (#710, ADR 0127): persona con `email`, o service token (sin `email`, `type`
  // "app", `sub` vacío y `common_name` = Client ID). Con `email` y `common_name` a la vez es de
  // persona: `common_name` se ignora.
  let identidad;
  if (carga.email !== undefined) {
    if (typeof carga.email !== "string" || carga.email.length === 0) return rechazo("sin_identidad");
    identidad = { ok: true, correo: carga.email };
  } else if (
    carga.type === "app" &&
    carga.sub === "" &&
    typeof carga.common_name === "string" &&
    SERVICIO_RE.test(carga.common_name)
  ) {
    identidad = { ok: true, servicio: carga.common_name };
  } else {
    return rechazo("sin_identidad");
  }

  // 4. Clave por `kid`.
  let clave;
  try {
    clave = await claves.porKid(cabecera.kid);
  } catch {
    return rechazo("claves_no_disponibles");
  }
  if (clave === null || clave === undefined) return rechazo("kid");

  // 5. Firma.
  let firma;
  try {
    firma = bytesDeBase64url(firmaB64);
  } catch {
    return rechazo("mal_formado");
  }
  const datos = codificador.encode(cabeceraB64 + "." + cargaB64);
  let valida = false;
  try {
    valida = await subtle.verify({ name: "RSASSA-PKCS1-v1_5" }, clave, firma, datos);
  } catch {
    valida = false;
  }
  if (valida !== true) return rechazo("firma");
  return identidad;
}
