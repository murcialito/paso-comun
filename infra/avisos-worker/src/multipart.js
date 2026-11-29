// Lector estricto de `multipart/form-data` (historia #368, CA2, CA3 y CA7).
//
// No se usa `Request.formData()`: en la medida de CPU del ADR 0076, el analizador de Node daba
// picos de unos 18 ms (p99) con dos fotos de 1 MB, su coste depende del entorno (Node no es
// workerd) y acepta formas que el contrato no necesita (preámbulos, cabeceras de más, partes
// sin nombre de fichero tratadas como texto). Este lector solo admite lo que emite un navegador con `FormData`:
// partes con `Content-Disposition: form-data; name="…"` (y `filename="…"` en los ficheros),
// como mucho un `Content-Type`, sin preámbulo ni epílogo. Las partes son vistas
// (`subarray`) del cuerpo, sin copiar. Cualquier desviación devuelve `null`, sin motivo.

const CR = 0x0d;
const LF = 0x0a;
const GUION = 0x2d;
const TOPE_CABECERAS = 1024;
const NOMBRES = new Set(["aviso", "foto"]);
const DISPOSICION_RE = /^content-disposition:[ \t]*form-data;[ \t]*name="([a-z]+)"(;[ \t]*filename="[^"\r\n]*")?[ \t]*$/i;
const TIPO_RE = /^content-type:[ \t]*[!-~]+(;[ \t]*[!-~]+)*[ \t]*$/i;
const FRONTERA_RE = /^multipart\/form-data;[ \t]*boundary=(?:"([0-9A-Za-z'()+_,\-./:=? ]{1,70})"|([0-9A-Za-z'()+_,\-./:=?]{1,70}))[ \t]*$/i;

export function frontera(tipo) {
  const m = FRONTERA_RE.exec(tipo ?? "");
  if (!m) return null;
  return m[1] ?? m[2];
}

function ascii(texto) {
  const bytes = new Uint8Array(texto.length);
  for (let i = 0; i < texto.length; i += 1) bytes[i] = texto.charCodeAt(i);
  return bytes;
}

function casaEn(bytes, i, patron) {
  if (i + patron.length > bytes.length) return false;
  for (let k = 0; k < patron.length; k += 1) {
    if (bytes[i + k] !== patron[k]) return false;
  }
  return true;
}

function latin1(bytes) {
  let texto = "";
  for (const byte of bytes) texto += String.fromCharCode(byte);
  return texto;
}

// Índice de la siguiente aparición de `patron` (que empieza por CR) desde `desde`, o -1.
function buscar(bytes, patron, desde) {
  let i = desde;
  for (;;) {
    i = bytes.indexOf(CR, i);
    if (i < 0) return -1;
    if (casaEn(bytes, i, patron)) return i;
    i += 1;
  }
}

function cabeceras(texto) {
  const lineas = texto.split("\r\n");
  let nombre = null;
  let fichero = false;
  let tipos = 0;
  for (const linea of lineas) {
    const d = DISPOSICION_RE.exec(linea);
    if (d) {
      if (nombre !== null) return null;
      nombre = d[1];
      fichero = d[2] !== undefined;
    } else if (TIPO_RE.test(linea)) {
      tipos += 1;
      if (tipos > 1) return null;
    } else {
      return null;
    }
  }
  if (nombre === null || !NOMBRES.has(nombre)) return null;
  return { nombre, fichero };
}

// Devuelve `[{nombre, fichero, datos}]` o `null`.
export function leerMultipart(bytes, tipo) {
  const b = frontera(tipo);
  if (b === null) return null;
  const inicio = ascii(`--${b}`);
  const separador = ascii(`\r\n--${b}`);
  if (!casaEn(bytes, 0, inicio)) return null;
  let i = inicio.length;
  const partes = [];
  for (;;) {
    // Tras cada frontera: `--` (cierre, con un CRLF final opcional) o CRLF (otra parte).
    if (bytes[i] === GUION && bytes[i + 1] === GUION) {
      const resto = bytes.length - (i + 2);
      if (resto === 0 || (resto === 2 && bytes[i + 2] === CR && bytes[i + 3] === LF)) {
        return partes;
      }
      return null;
    }
    if (bytes[i] !== CR || bytes[i + 1] !== LF) return null;
    i += 2;
    const finCabeceras = buscar(bytes, ascii("\r\n\r\n"), i);
    if (finCabeceras < 0 || finCabeceras - i > TOPE_CABECERAS) return null;
    const cabecera = cabeceras(latin1(bytes.subarray(i, finCabeceras)));
    if (cabecera === null) return null;
    const desde = finCabeceras + 4;
    const hasta = buscar(bytes, separador, desde);
    if (hasta < 0) return null;
    partes.push({ ...cabecera, datos: bytes.subarray(desde, hasta) });
    i = hasta + separador.length;
  }
}
