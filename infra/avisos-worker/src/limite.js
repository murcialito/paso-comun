// Límites diarios por IP y en total (historia #368, CA4; ADR 0077).
//
// La IP nunca se guarda en claro: solo su HMAC-SHA256 con un secreto y la fecha, recortado a
// 32 caracteres hexadecimales, como parte de una clave bajo `limite/<día>/` que el ciclo de
// vida borra al día. Es el único módulo que lee la cabecera con la IP. Los contadores se leen
// antes y se incrementan después de guardar el aviso; no son atómicos (consta en el ADR).

import { LIMITE_USO_TRAMO_DIA } from "./contrato_uso.js";

const CABECERA_IP = "CF-Connecting-IP";

export function ipDe(request) {
  const ip = request.headers.get(CABECERA_IP);
  return ip && ip.length > 0 ? ip : null;
}

export function diaUtc(ahora) {
  return ahora.toISOString().slice(0, 10);
}

// La `CryptoKey` se importa una sola vez por aislado y se reutiliza mientras el secreto no cambie
// (historia #383): importarla en cada petición era CPU gastada sin ganar nada. Se guarda la
// promesa para que dos peticiones simultáneas no la importen dos veces; si falla, se descarta.
let claveEnCache = null;
const HEX = Array.from({ length: 256 }, (_, n) => n.toString(16).padStart(2, "0"));

function claveHmac(secreto) {
  if (claveEnCache !== null && claveEnCache.secreto === secreto) return claveEnCache.promesa;
  const promesa = crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secreto),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const entrada = { secreto, promesa };
  claveEnCache = entrada;
  promesa.catch(() => {
    if (claveEnCache === entrada) claveEnCache = null;
  });
  return promesa;
}

async function firmar16(secreto, texto) {
  const clave = await claveHmac(secreto);
  const firma = new Uint8Array(
    await crypto.subtle.sign("HMAC", clave, new TextEncoder().encode(texto)),
  );
  let hex = "";
  for (let k = 0; k < 16; k += 1) hex += HEX[firma[k]];
  return hex;
}

export async function huellaIp(secreto, dia, ip) {
  return firmar16(secreto, `${dia}|${ip}`);
}

// Huella del par (tramo, IP) del día para el límite de avisos de uso (historia #498, ADR 0098):
// ni la IP ni el tramo quedan en claro en la clave del contador.
export async function huellaIpTramo(secreto, dia, ip, { municipio, capa, trail_public_id }) {
  return firmar16(secreto, `${dia}|uso|${municipio}|${capa}|${trail_public_id}|${ip}`);
}

function entero(texto) {
  if (!/^[1-9][0-9]{0,8}$/.test(texto)) throw new Error("límite mal configurado");
  return Number(texto);
}

async function leerContador(bucket, clave) {
  const objeto = await bucket.get(clave);
  if (objeto === null) return 0;
  const texto = await objeto.text();
  return /^[0-9]{1,9}$/.test(texto) ? Number(texto) : 0;
}

// Lee los dos contadores del día. Devuelve `{permitido, claves, cuentas}`; no escribe nada.
export async function comprobarLimites(bucket, env, huella, dia) {
  const limiteIp = entero(env.LIMITE_DIARIO_IP);
  const limiteTotal = entero(env.LIMITE_DIARIO_TOTAL);
  const claves = { ip: `limite/${dia}/${huella}`, total: `limite/${dia}/total` };
  const cuentas = {
    ip: await leerContador(bucket, claves.ip),
    total: await leerContador(bucket, claves.total),
  };
  const permitido = cuentas.ip < limiteIp && cuentas.total < limiteTotal;
  return { permitido, claves, cuentas };
}

export async function incrementar(bucket, { claves, cuentas }) {
  await bucket.put(claves.ip, String(cuentas.ip + 1));
  await bucket.put(claves.total, String(cuentas.total + 1));
}

// Límites de un aviso de uso (historia #498, ADR 0098): los dos contadores de #368, que comparte
// con `aviso@1`, y el de su tramo y origen del día bajo `limite/<día>/uso/`. Solo lee.
export async function comprobarLimitesUso(bucket, env, huella, huellaTramo, dia) {
  const base = await comprobarLimites(bucket, env, huella, dia);
  const claves = { ...base.claves, tramo: `limite/${dia}/uso/${huellaTramo}` };
  const cuentas = { ...base.cuentas, tramo: await leerContador(bucket, claves.tramo) };
  const permitido = base.permitido && cuentas.tramo < LIMITE_USO_TRAMO_DIA;
  return { permitido, claves, cuentas };
}

export async function incrementarUso(bucket, { claves, cuentas }) {
  await incrementar(bucket, { claves, cuentas });
  await bucket.put(claves.tramo, String(cuentas.tramo + 1));
}
