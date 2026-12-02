// Diagnóstico local del 403 del backoffice (runbook §5). Aplica al token de una sesión de Access
// la MISMA verificación que el Worker (src/acceso.js, src/claves.js) y dice qué falla.
//
// No imprime el token ni el correo y no envía nada: solo descarga las claves públicas de
// https://<equipo>.cloudflareaccess.com/cdn-cgi/access/certs. No se despliega (armar-backoffice
// solo copia src/ y public/).
//
// Uso, con Node 20 o superior, desde infra/revision-worker/:
//   pbpaste | EQUIPO=<equipo> AUD=<aud> node herramientas/diagnostico-token.mjs
// donde lo pegado es el valor de la cookie CF_Authorization o la cabecera Cookie entera.

import { verificarJwt } from "../src/acceso.js";
import { crearAlmacenClaves } from "../src/claves.js";
import { huellaCorreo } from "../src/revisoras.js";

const EQUIPO_RE = /^[a-z0-9-]{1,63}$/; // el mismo patrón que src/worker.js

const equipo = process.env.EQUIPO ?? "";
const aud = process.env.AUD ?? "";
let texto = "";
for await (const trozo of process.stdin) texto += trozo;
const token = texto.trim().split("CF_Authorization=").at(-1).split(";")[0].trim();

if (token.split(".").length !== 3 || token.length < 200) {
  console.log(
    `No parece el token: ${token.split(".").length} partes y ${token.length} caracteres ` +
      "(debería tener 3 partes y cientos de caracteres).",
  );
  process.exit(1);
}

console.log("equipo:", equipo || "(vacío)", "| formato válido para el Worker:", EQUIPO_RE.test(equipo));
console.log("aud:", aud ? `${aud.slice(0, 8)}… (${aud.length} caracteres)` : "(vacío)");

let carga;
try {
  carga = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString("utf8"));
} catch {
  console.log("El token tiene 3 partes, pero su carga no es un JSON válido: no es un token de Access.");
  process.exit(1);
}
if (carga === null || typeof carga !== "object") {
  console.log("La carga del token no es un objeto: no es un token de Access.");
  process.exit(1);
}
const issEsperado = `https://${equipo}.cloudflareaccess.com`;
console.log("iss del token casa con el equipo:", carga.iss === issEsperado);
const auds = Array.isArray(carga.aud) ? carga.aud : [carga.aud];
console.log("aud del token casa:", auds.includes(aud));
console.log("caduca:", Number.isInteger(carga.exp) ? new Date(carga.exp * 1000).toISOString() : "(sin exp válido)");

const claves = crearAlmacenClaves({ pedir: fetch, subtle: crypto.subtle, ahoraMs: Date.now, equipo });
const resultado = await verificarJwt(token, {
  equipo,
  aud,
  claves,
  subtle: crypto.subtle,
  ahoraS: Math.floor(Date.now() / 1000),
});
console.log("verificación del Worker:", resultado.ok ? "OK" : `FALLA (${resultado.motivo})`);
if (resultado.ok) {
  console.log(
    "huella del correo del token (compárala con la de REVISORAS):",
    await huellaCorreo(resultado.correo, crypto.subtle),
  );
}
