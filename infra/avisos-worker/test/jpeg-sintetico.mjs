// JPEG estructurales y deterministas construidos en memoria (historia #368, CA2 y CA8).
//
// No son imágenes decodificables y no hace falta: el Worker no decodifica, solo recorre los
// segmentos. No se versiona ningún binario.

export function segmento(marcador, cuerpo) {
  const datos = cuerpo instanceof Uint8Array ? cuerpo : new Uint8Array(cuerpo);
  const longitud = datos.length + 2;
  return Uint8Array.from([0xff, marcador, longitud >> 8, longitud & 0xff, ...datos]);
}

function ascii(texto) {
  return [...texto].map((c) => c.charCodeAt(0));
}

export const APP0_JFIF = segmento(0xe0, [...ascii("JFIF\0"), 1, 1, 0, 0, 1, 0, 1, 0, 0]);
export const APP0_JFIF_MINIATURA = segmento(0xe0, [
  ...ascii("JFIF\0"), 1, 1, 0, 0, 1, 0, 1, 1, 1, 0x10, 0x20, 0x30,
]);
export const APP0_JFXX = segmento(0xe0, [...ascii("JFXX\0"), 0x10, 0xff, 0xd8, 0xff, 0xd9]);
export const APP1_EXIF = segmento(0xe1, [...ascii("Exif\0\0"), 0x4d, 0x4d, 0, 0x2a]);
export const APP1_XMP = segmento(0xe1, ascii("http://ns.adobe.com/xap/1.0/\0<x:xmpmeta/>"));
export const APP2_ICC = segmento(0xe2, [...ascii("ICC_PROFILE\0"), 1, 1, 0, 0, 0, 0]);
export const APP13_IPTC = segmento(0xed, ascii("Photoshop 3.0\x008BIM"));
export const APP14_ADOBE = segmento(0xee, [...ascii("Adobe"), 0, 100, 0, 0, 0, 0, 1]);
export const COM = segmento(0xfe, ascii("comentario"));

const DQT = segmento(0xdb, [0, ...new Array(64).fill(1)]);
const DHT = segmento(0xc4, [0, ...new Array(16).fill(0).map((_, k) => (k === 0 ? 1 : 0)), 0]);
const DRI = segmento(0xdd, [0, 4]);

export function sof(marcador, ancho, alto) {
  return segmento(marcador, [8, alto >> 8, alto & 0xff, ancho >> 8, ancho & 0xff, 1, 1, 0x11, 0]);
}

const SOS = segmento(0xda, [1, 1, 0, 0, 0x3f, 0]);

// Datos de entropía con `FF 00` y, si `rst`, marcadores RST entre medias.
export function entropia(longitud, { rst = false, denso = false } = {}) {
  const datos = new Uint8Array(longitud);
  let n = 0;
  let k = 0;
  while (n < longitud) {
    if (denso && n + 1 < longitud) {
      datos[n] = 0xff;
      datos[n + 1] = 0x00;
      n += 2;
      continue;
    }
    if (rst && k % 97 === 50 && n + 1 < longitud) {
      datos[n] = 0xff;
      datos[n + 1] = 0xd0 + (k % 8);
      n += 2;
    } else if (k % 13 === 7 && n + 1 < longitud) {
      datos[n] = 0xff;
      datos[n + 1] = 0x00;
      n += 2;
    } else {
      datos[n] = (k * 37 + 11) & 0x7f;
      n += 1;
    }
    k += 1;
  }
  return datos;
}

function unir(trozos) {
  const total = trozos.reduce((suma, t) => suma + t.length, 0);
  const salida = new Uint8Array(total);
  let desde = 0;
  for (const t of trozos) {
    salida.set(t, desde);
    desde += t.length;
  }
  return salida;
}

// Opciones: app0 (segmento o null), extras (segmentos tras APP0), sofMarcador, ancho, alto,
// barridos (número de SOS), entreBarridos (segmento entre el 1.º y el 2.º SOS), rst, relleno
// (FF FF antes de un marcador), bytesEntropia, total (tamaño exacto del fichero; ajusta la
// entropía del primer barrido), denso, sinEoi, trasEoi (bytes tras el EOI), dosSoi.
export function construirJpeg(opciones = {}) {
  const {
    app0 = APP0_JFIF,
    extras = [],
    sofMarcador = 0xc0,
    ancho = 1200,
    alto = 900,
    barridos = 1,
    entreBarridos = null,
    rst = false,
    relleno = false,
    bytesEntropia = 256,
    total = null,
    denso = false,
    sinEoi = false,
    trasEoi = null,
    dosSoi = false,
  } = opciones;
  const cabecera = [Uint8Array.from([0xff, 0xd8])];
  if (dosSoi) cabecera.push(Uint8Array.from([0xff, 0xd8]));
  if (app0) cabecera.push(app0);
  cabecera.push(...extras, DQT);
  if (relleno) cabecera.push(Uint8Array.from([0xff, 0xff]));
  if (rst) cabecera.push(DRI);
  cabecera.push(sof(sofMarcador, ancho, alto), DHT);
  const cola = [];
  for (let b = 1; b < barridos; b += 1) {
    if (b === 1 && entreBarridos) cola.push(entreBarridos);
    cola.push(DHT, SOS, entropia(64, { rst }));
  }
  const fin = [];
  if (!sinEoi) fin.push(Uint8Array.from([0xff, 0xd9]));
  if (trasEoi) fin.push(Uint8Array.from(trasEoi));
  let longitud = bytesEntropia;
  if (total !== null) {
    const fijo = [...cabecera, SOS, ...cola, ...fin].reduce((s, t) => s + t.length, 0);
    longitud = total - fijo;
  }
  return unir([...cabecera, SOS, entropia(longitud, { rst, denso }), ...cola, ...fin]);
}

export const PNG = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0]);
