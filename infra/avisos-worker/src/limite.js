// Límites diarios por IP y en total (historia #368, CA4; ADR 0073).
//
// La IP nunca se guarda en claro: solo su HMAC-SHA256 con un secreto y la fecha, recortado a
// 32 caracteres hexadecimales, como parte de una clave bajo `limite/<día>/` que el ciclo de
// vida borra al día. Es el único módulo que lee la cabecera con la IP. Los contadores se leen
// antes y se incrementan después de guardar el aviso; no son atómicos (consta en el ADR).

const CABECERA_IP = "CF-Connecting-IP";

export function ipDe(request) {
  const ip = request.headers.get(CABECERA_IP);
  return ip && ip.length > 0 ? ip : null;
}

export function diaUtc(ahora) {
  return ahora.toISOString().slice(0, 10);
}

export async function huellaIp(secreto, dia, ip) {
  const codificador = new TextEncoder();
  const clave = await crypto.subtle.importKey(
    "raw",
    codificador.encode(secreto),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const firma = new Uint8Array(
    await crypto.subtle.sign("HMAC", clave, codificador.encode(`${dia}|${ip}`)),
  );
  let hex = "";
  for (const byte of firma) hex += byte.toString(16).padStart(2, "0");
  return hex.slice(0, 32);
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
