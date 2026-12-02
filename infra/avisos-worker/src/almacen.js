// Escritura de un aviso en el bucket privado de pendientes (historia #368, CA1, CA5 y CA6).
//
// Objetos de un aviso:
//   pendientes/<código>/foto-1.jpg, foto-2.jpg   (sha256 de R2, contentType image/jpeg)
//   contacto/<código>.json                       (solo si hay correo; aparte del aviso, R7)
//   pendientes/<código>/aviso.json               (el último, cuando lo demás está guardado)
// `aviso.json` nunca lleva IP, huella de IP, agente de usuario, token, nombre de fichero
// original ni correo. Si falla una escritura, se borra lo ya escrito de ese código.

import { generarCodigo } from "./contrato.js";

export const INTENTOS_CODIGO = 3;

export function claveAviso(codigo) {
  return `pendientes/${codigo}/aviso.json`;
}

export function claveFoto(codigo, n) {
  return `pendientes/${codigo}/foto-${n}.jpg`;
}

export function claveContacto(codigo) {
  return `contacto/${codigo}.json`;
}

const HEX = Array.from({ length: 256 }, (_, n) => n.toString(16).padStart(2, "0"));

export async function sha256Hex(bytes) {
  const huella = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  let hex = "";
  for (let k = 0; k < huella.length; k += 1) hex += HEX[huella[k]];
  return hex;
}

// Un código que no esté ya en uso, o `null` tras `INTENTOS_CODIGO` intentos.
export async function codigoLibre(bucket, aleatorio) {
  for (let intento = 0; intento < INTENTOS_CODIGO; intento += 1) {
    const codigo = generarCodigo(aleatorio);
    if ((await bucket.head(claveAviso(codigo))) === null) return codigo;
  }
  return null;
}

export function recibidoUtc(ahora) {
  return `${ahora.toISOString().slice(0, 19)}Z`;
}

// `fotos`: [{bytes, ancho, alto, sha256}] ya comprobadas. `despues`: escrituras que van tras
// el aviso (los contadores) y que, si fallan, también deshacen el aviso.
export async function guardarAviso(bucket, { codigo, aviso, fotos, correo, recibido }, despues) {
  const escritas = [];
  const poner = async (clave, valor, opciones) => {
    escritas.push(clave);
    await bucket.put(clave, valor, opciones);
  };
  try {
    const descritas = [];
    for (const [k, foto] of fotos.entries()) {
      const nombre = `foto-${k + 1}.jpg`;
      await poner(claveFoto(codigo, k + 1), foto.bytes, {
        sha256: foto.sha256,
        httpMetadata: { contentType: "image/jpeg" },
      });
      descritas.push({
        nombre,
        sha256: foto.sha256,
        bytes: foto.bytes.length,
        ancho: foto.ancho,
        alto: foto.alto,
      });
    }
    const json = { httpMetadata: { contentType: "application/json" } };
    if (correo !== null) {
      await poner(claveContacto(codigo), JSON.stringify({ codigo, correo, recibido }), json);
    }
    const documento = {
      contrato: aviso.contrato,
      codigo,
      recibido,
      municipio: aviso.municipio,
      capa: aviso.capa,
      trail_public_id: aviso.trail_public_id,
      sentido: aviso.sentido,
      mes_visita: aviso.mes_visita,
      mayor_14: true,
      punto: aviso.punto,
      fotos: descritas,
      tiene_contacto: correo !== null,
    };
    await poner(claveAviso(codigo), JSON.stringify(documento), json);
    if (despues) await despues();
  } catch (fallo) {
    for (const clave of escritas.reverse()) {
      try {
        await bucket.delete(clave);
      } catch {
        // Lo que no se pueda borrar caduca por el ciclo de vida.
      }
    }
    throw fallo;
  }
}
