// Comprobación de una foto JPEG sin decodificarla (historia #368, CA2; ADR 0058 R1).
//
// Recorre los segmentos con una lista blanca de marcadores. No mira la extensión, el nombre
// ni el `Content-Type` de la parte: solo los bytes. Tras cada SOS recorre los datos de
// entropía hasta el siguiente marcador que no sea `FF 00` ni RST, y ese marcador vuelve a
// pasar por la lista blanca (así se ve un APPn escondido entre barridos de un progresivo).

import { CONTRATO } from "./contrato.js";

const NO = Object.freeze({ ok: false });

const SOI = 0xd8;
const EOI = 0xd9;
const SOS = 0xda;
const APP0 = 0xe0;
const DQT = 0xdb;
const DHT = 0xc4;
const DRI = 0xdd;
const SOF_ADMITIDOS = new Set([0xc0, 0xc1, 0xc2]);
const JFIF = [0x4a, 0x46, 0x49, 0x46, 0x00];

function esRst(marcador) {
  return marcador >= 0xd0 && marcador <= 0xd7;
}

function app0Admitido(bytes, inicio, longitud) {
  // Longitud 16: 'JFIF\0', versión (2), unidades (1), densidades (4), miniatura (1 + 1).
  if (longitud !== 16) return false;
  for (let k = 0; k < JFIF.length; k += 1) {
    if (bytes[inicio + 2 + k] !== JFIF[k]) return false;
  }
  return bytes[inicio + 14] === 0 && bytes[inicio + 15] === 0;
}

// Devuelve el índice del byte 0xFF que abre el siguiente marcador tras los datos de entropía,
// o -1 si los datos se acaban sin marcador. Bucle simple y no `indexOf`: con datos densos en
// `FF 00` (el peor caso de CA7) una llamada por cada FF cuesta unas cinco veces más CPU.
function finDeEntropia(bytes, desde) {
  const ultimo = bytes.length - 1;
  for (let i = desde; i < ultimo; i += 1) {
    if (bytes[i] !== 0xff) continue;
    const siguiente = bytes[i + 1];
    if (siguiente === 0x00 || (siguiente >= 0xd0 && siguiente <= 0xd7)) {
      i += 1;
      continue;
    }
    return i;
  }
  return -1;
}

export function inspeccionarJpeg(bytes) {
  if (!(bytes instanceof Uint8Array)) return NO;
  const n = bytes.length;
  if (n > CONTRATO.tope_foto_bytes || n < 4) return NO;
  if (bytes[0] !== 0xff || bytes[1] !== SOI) return NO;
  let i = 2;
  let ancho = 0;
  let alto = 0;
  let conSof = false;
  let conSos = false;
  let conApp0 = false;
  for (;;) {
    if (i >= n || bytes[i] !== 0xff) return NO;
    // Relleno `FF FF` antes de un marcador.
    while (i < n && bytes[i] === 0xff) i += 1;
    if (i >= n) return NO;
    const marcador = bytes[i];
    i += 1;
    if (marcador === EOI) {
      if (i !== n || !conSof || !conSos) return NO;
      return { ok: true, ancho, alto };
    }
    if (marcador === 0x00 || marcador === SOI || esRst(marcador)) return NO;
    if (i + 2 > n) return NO;
    const longitud = (bytes[i] << 8) | bytes[i + 1];
    if (longitud < 2 || i + longitud > n) return NO;
    if (marcador === APP0) {
      if (conApp0 || conSof || !app0Admitido(bytes, i, longitud)) return NO;
      conApp0 = true;
    } else if (SOF_ADMITIDOS.has(marcador)) {
      if (conSof || longitud < 8) return NO;
      alto = (bytes[i + 3] << 8) | bytes[i + 4];
      ancho = (bytes[i + 5] << 8) | bytes[i + 6];
      if (ancho === 0 || alto === 0) return NO;
      if (Math.max(ancho, alto) > CONTRATO.lado_max_px) return NO;
      conSof = true;
    } else if (marcador === SOS) {
      if (!conSof) return NO;
      const fin = finDeEntropia(bytes, i + longitud);
      if (fin < 0) return NO;
      conSos = true;
      i = fin;
      continue;
    } else if (marcador === DRI) {
      if (longitud !== 4) return NO;
    } else if (marcador !== DQT && marcador !== DHT) {
      return NO;
    }
    i += longitud;
  }
}
