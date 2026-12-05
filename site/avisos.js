// Avisos con foto desde el visor (historia #369, ADR 0058 y ADR 0077; ADR de #369).
//
// Módulo PURO: sin DOM, sin red, sin almacenamiento y sin imports. Lo que necesita del navegador
// (decodificar y codificar la foto) se le inyecta. Contiene el contrato `aviso@1` que usa el
// visor (un test lo compara con `infra/avisos-worker/src/contrato.js`), la validación del
// formulario, la construcción del JSON del aviso, las medidas de la foto, el filtro de segmentos
// JPEG (la misma lista blanca que el Worker), la distancia de un punto al tramo y la lectura de
// la respuesta del receptor.
//
// Nunca lee bytes del fichero original de la foto: solo los que devuelve el codificador.

export const CONTRATO_VISOR = Object.freeze({
  version: "aviso@1",
  obligatorias: Object.freeze([
    "contrato",
    "municipio",
    "capa",
    "trail_public_id",
    "sentido",
    "mes_visita",
    "mayor_14",
    "turnstile",
  ]),
  opcionales: Object.freeze(["correo", "punto"]),
  capas: Object.freeze(["discrepancias", "candidatos"]),
  sentidos: Object.freeze(["confirma", "desmiente", "no_concluyente"]),
  municipio_re: "^[0-9]{5}$",
  trail_public_id_re: "^[0-9a-f]{16}(-[1-9][0-9]*)?$",
  mes_re: "^[0-9]{4}-(0[1-9]|1[0-2])$",
  mes_minimo: "2000-01",
  turnstile_max: 2048,
  correo_max: 254,
  correo_re: "^[^\\s@]{1,64}@[^\\s@]+\\.[^\\s@]+$",
  punto: Object.freeze({ lon_min: -19, lon_max: 5, lat_min: 27, lat_max: 44.5, decimales: 6 }),
  partes: Object.freeze({ aviso: 1, foto_min: 1, foto_max: 2 }),
  tope_aviso_bytes: 4096,
  tope_foto_bytes: 1_000_000,
  lado_max_px: 1600,
  codigo_re: "^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$",
});

// Historia #499: contrato `aviso_uso@1` del aviso «aquí se pasaba» (#498, ADR 0098). Copia de
// `CONTRATO_USO` de `infra/avisos-worker/src/contrato_uso.js` (un test las compara); el visor solo
// consume el contrato, no lo decide.
export const CONTRATO_USO_VISOR = Object.freeze({
  version: "aviso_uso@1",
  obligatorias: Object.freeze([
    "contrato",
    "municipio",
    "capa",
    "trail_public_id",
    "decada_desde",
    "decada_hasta",
    "modo",
    "estado_actual",
    "fotos",
    "mayor_14",
    "consentimiento_cita",
    "turnstile",
  ]),
  opcionales: Object.freeze(["correo"]),
  capas: CONTRATO_VISOR.capas,
  municipio_re: CONTRATO_VISOR.municipio_re,
  trail_public_id_re: CONTRATO_VISOR.trail_public_id_re,
  decada_minima: 1900,
  margen_decada_horas: 14,
  modos: Object.freeze(["a_pie", "bici", "caballo", "ganado", "vehiculo"]),
  modo_max: 5,
  estados: Object.freeze(["valla", "cancela", "cartel", "cultivo", "nada", "no_se"]),
  estados_solos: Object.freeze(["nada", "no_se"]),
  estado_max: 4,
  roles_foto: Object.freeze(["antes", "ahora"]),
  turnstile_max: CONTRATO_VISOR.turnstile_max,
  correo_max: CONTRATO_VISOR.correo_max,
  correo_re: CONTRATO_VISOR.correo_re,
  partes: Object.freeze({ aviso: 1, foto_min: 0, foto_max: 2 }),
  tope_aviso_bytes: CONTRATO_VISOR.tope_aviso_bytes,
  tope_foto_bytes: CONTRATO_VISOR.tope_foto_bytes,
  lado_max_px: CONTRATO_VISOR.lado_max_px,
  limite_tramo_dia: 1,
});

export const CODIGO_RE = new RegExp(CONTRATO_VISOR.codigo_re);

// Calidades JPEG que se prueban, en orden, hasta que la foto limpia cabe en el tope.
export const CALIDADES = Object.freeze([0.85, 0.75, 0.6]);

// Distancia máxima del punto marcado al tramo (valor inicial NO validado, diseño de #369).
export const TOLERANCIA_PUNTO_M = 50;

const MUNICIPIO_RE = new RegExp(CONTRATO_VISOR.municipio_re);
const TRAIL_RE = new RegExp(CONTRATO_VISOR.trail_public_id_re);
const MES_RE = new RegExp(CONTRATO_VISOR.mes_re);
const CORREO_RE = new RegExp(CONTRATO_VISOR.correo_re);
const ASCII_IMPRIMIBLE_RE = /^[\x21-\x7e]+$/;

// --- ¿Se puede avisar sobre esto? -------------------------------------------------------
export function avisable(capaId, id, municipio) {
  return (
    CONTRATO_VISOR.capas.includes(capaId) &&
    typeof id === "string" &&
    TRAIL_RE.test(id) &&
    typeof municipio === "string" &&
    MUNICIPIO_RE.test(municipio)
  );
}

// --- Mes de la visita -------------------------------------------------------------------
// Los `meses` meses hasta el de `ahora` (reloj local inyectado), del más reciente al más
// antiguo, sin bajar de `mes_minimo`. `nombresMes` son los doce nombres de `domain/notice.py`.
export function mesesDeVisita(ahora, nombresMes, meses = 24) {
  const lista = [];
  let anio = ahora.getFullYear();
  let mes = ahora.getMonth() + 1;
  for (let k = 0; k < meses; k += 1) {
    const valor = `${anio}-${String(mes).padStart(2, "0")}`;
    if (valor < CONTRATO_VISOR.mes_minimo) break;
    lista.push({ valor, rotulo: rotuloMes(valor, nombresMes) });
    mes -= 1;
    if (mes === 0) {
      mes = 12;
      anio -= 1;
    }
  }
  return lista;
}

// `2026-11` → `noviembre de 2026` (como `format_visit_month` del dominio).
export function rotuloMes(valor, nombresMes) {
  if (typeof valor !== "string" || !MES_RE.test(valor)) return "";
  const [anio, mes] = valor.split("-");
  return `${nombresMes[Number(mes) - 1]} de ${anio}`;
}

// La plantilla pública del sentido con `{mes_anyo}` sustituido, o "" si falta algo.
export function textoPlantilla(sentido, mes, plantillas, nombresMes) {
  if (!CONTRATO_VISOR.sentidos.includes(sentido)) return "";
  const plantilla = plantillas?.[sentido];
  if (typeof plantilla !== "string") return "";
  const rotulo = rotuloMes(mes, nombresMes);
  if (rotulo === "") return "";
  return plantilla.replaceAll("{mes_anyo}", rotulo);
}

// --- Validación del formulario ----------------------------------------------------------
export function correoValido(correo) {
  return (
    typeof correo === "string" &&
    correo.length <= CONTRATO_VISOR.correo_max &&
    ASCII_IMPRIMIBLE_RE.test(correo) &&
    CORREO_RE.test(correo)
  );
}

// Mes de la visita con la forma de `aviso@1` y no anterior a `mes_minimo` (historia #541: lo usa
// también el borrador guardado en el dispositivo).
export function mesDeVisitaValido(mes) {
  return typeof mes === "string" && MES_RE.test(mes) && mes >= CONTRATO_VISOR.mes_minimo;
}

export function puntoEnRango(punto) {
  if (!Array.isArray(punto) || punto.length !== 2) return false;
  const [lon, lat] = punto;
  if (typeof lon !== "number" || typeof lat !== "number") return false;
  if (!Number.isFinite(lon) || !Number.isFinite(lat)) return false;
  const p = CONTRATO_VISOR.punto;
  return lon >= p.lon_min && lon <= p.lon_max && lat >= p.lat_min && lat <= p.lat_max;
}

// `valores`: {sentido, mes_visita, fotos (número de fotos preparadas), mayor_14, correo, punto}.
// `textos`: los de `CONFIG.avisos.textos` (`errorSentido`, `errorMes`, ...). Los errores van en
// el orden de los campos del formulario.
export function validarFormulario(valores, textos) {
  const errores = [];
  const v = valores ?? {};
  if (!CONTRATO_VISOR.sentidos.includes(v.sentido)) {
    errores.push({ campo: "sentido", texto: textos.errorSentido });
  }
  if (
    typeof v.mes_visita !== "string" ||
    !MES_RE.test(v.mes_visita) ||
    v.mes_visita < CONTRATO_VISOR.mes_minimo
  ) {
    errores.push({ campo: "mes_visita", texto: textos.errorMes });
  }
  const fotos = Number.isInteger(v.fotos) ? v.fotos : 0;
  if (fotos < CONTRATO_VISOR.partes.foto_min || fotos > CONTRATO_VISOR.partes.foto_max) {
    errores.push({ campo: "fotos", texto: textos.errorFotos });
  }
  if (v.punto !== null && v.punto !== undefined && !puntoEnRango(v.punto)) {
    errores.push({ campo: "punto", texto: textos.puntoFuera });
  }
  const correo = typeof v.correo === "string" ? v.correo.trim() : "";
  if (correo !== "" && !correoValido(correo)) {
    errores.push({ campo: "correo", texto: textos.errorCorreo });
  }
  if (v.mayor_14 !== true) {
    errores.push({ campo: "mayor_14", texto: textos.errorEdad });
  }
  return errores.length === 0 ? { ok: true } : { ok: false, errores };
}

// --- El aviso ---------------------------------------------------------------------------
function redondear(valor) {
  const factor = 10 ** CONTRATO_VISOR.punto.decimales;
  return Math.round(valor * factor) / factor;
}

export function redondearPunto(punto) {
  return [redondear(punto[0]), redondear(punto[1])];
}

// Bytes de una cadena en UTF-8, sin `TextEncoder` (el módulo no usa globales del entorno).
export function bytesUtf8(texto) {
  let n = 0;
  for (const caracter of texto) {
    const c = caracter.codePointAt(0);
    n += c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
  }
  return n;
}

// JSON de la parte `aviso` con SOLO las claves de `aviso@1`. `correo` y `punto` se omiten si no
// se dan (nunca `null`). Lanza si un valor no cumple el contrato o si pasa del tope.
export function construirAviso({
  municipio,
  capa,
  trailId,
  sentido,
  mes,
  mayor14,
  correo = null,
  punto = null,
  turnstile,
}) {
  if (!avisable(capa, trailId, municipio)) throw new Error("aviso: tramo no avisable");
  if (!CONTRATO_VISOR.sentidos.includes(sentido)) throw new Error("aviso: sentido");
  if (typeof mes !== "string" || !MES_RE.test(mes) || mes < CONTRATO_VISOR.mes_minimo) {
    throw new Error("aviso: mes");
  }
  if (mayor14 !== true) throw new Error("aviso: edad");
  if (
    typeof turnstile !== "string" ||
    turnstile.length < 1 ||
    turnstile.length > CONTRATO_VISOR.turnstile_max
  ) {
    throw new Error("aviso: verificación");
  }
  const aviso = {
    contrato: CONTRATO_VISOR.version,
    municipio,
    capa,
    trail_public_id: trailId,
    sentido,
    mes_visita: mes,
    mayor_14: true,
  };
  const limpio = typeof correo === "string" ? correo.trim() : "";
  if (limpio !== "") {
    if (!correoValido(limpio)) throw new Error("aviso: correo");
    aviso.correo = limpio;
  }
  if (punto !== null && punto !== undefined) {
    if (!puntoEnRango(punto)) throw new Error("aviso: punto");
    aviso.punto = redondearPunto(punto);
  }
  aviso.turnstile = turnstile;
  const json = JSON.stringify(aviso);
  if (bytesUtf8(json) > CONTRATO_VISOR.tope_aviso_bytes) throw new Error("aviso: tope");
  return json;
}

// --- Medidas de la foto -----------------------------------------------------------------
// Lado largo como mucho 1600 px, sin ampliar nunca; redondeo con `Math.round` y mínimo 1 px.
export function medidasDestino(ancho, alto) {
  const escala = Math.min(1, CONTRATO_VISOR.lado_max_px / Math.max(ancho, alto));
  return {
    ancho: Math.max(1, Math.round(ancho * escala)),
    alto: Math.max(1, Math.round(alto * escala)),
  };
}

// --- Filtro de segmentos JPEG -----------------------------------------------------------
// Conserva solo la lista blanca del Worker (`infra/avisos-worker/src/jpeg.js`): SOI, APP0 JFIF
// de 16 bytes sin miniatura, DQT, DHT, DRI, SOF0–SOF2, SOS con su entropía (RST y `FF 00`
// incluidos) y EOI. Quita cualquier APPn (EXIF, XMP, ICC, IPTC...) y COM, y lo que haya tras el
// EOI. Devuelve un `Uint8Array` nuevo o `null` si no es un JPEG admisible (otro SOF, un marcador
// desconocido, una longitud imposible, más de 1600 px...).
const SOI = 0xd8;
const EOI = 0xd9;
const SOS = 0xda;
const APP0 = 0xe0;
const DQT = 0xdb;
const DHT = 0xc4;
const DRI = 0xdd;
const COM = 0xfe;
const SOF_ADMITIDOS = new Set([0xc0, 0xc1, 0xc2]);
const JFIF = [0x4a, 0x46, 0x49, 0x46, 0x00];

const esRst = (marcador) => marcador >= 0xd0 && marcador <= 0xd7;
const esAppn = (marcador) => marcador >= 0xe0 && marcador <= 0xef;

function app0Admitido(bytes, inicio, longitud) {
  if (longitud !== 16) return false;
  for (let k = 0; k < JFIF.length; k += 1) {
    if (bytes[inicio + 2 + k] !== JFIF[k]) return false;
  }
  return bytes[inicio + 14] === 0 && bytes[inicio + 15] === 0;
}

// Índice del 0xFF que abre el siguiente marcador tras la entropía, o -1. Bucle simple y no
// `indexOf` (lección de #368: con datos densos en `FF 00`, `indexOf` es varias veces más lento).
function finDeEntropia(bytes, desde) {
  const ultimo = bytes.length - 1;
  for (let i = desde; i < ultimo; i += 1) {
    if (bytes[i] !== 0xff) continue;
    const siguiente = bytes[i + 1];
    if (siguiente === 0x00 || esRst(siguiente)) {
      i += 1;
      continue;
    }
    return i;
  }
  return -1;
}

function unir(trozos, total) {
  const salida = new Uint8Array(total);
  let desde = 0;
  for (const t of trozos) {
    salida.set(t, desde);
    desde += t.length;
  }
  return salida;
}

export function limpiarJpeg(bytes) {
  if (!(bytes instanceof Uint8Array)) return null;
  const n = bytes.length;
  if (n < 4 || bytes[0] !== 0xff || bytes[1] !== SOI) return null;
  const trozos = [bytes.subarray(0, 2)];
  let total = 2;
  const conservar = (desde, hasta) => {
    trozos.push(bytes.subarray(desde, hasta));
    total += hasta - desde;
  };
  let i = 2;
  let conSof = false;
  let conSos = false;
  let conApp0 = false;
  for (;;) {
    if (i >= n || bytes[i] !== 0xff) return null;
    while (i < n && bytes[i] === 0xff) i += 1; // relleno `FF FF`: no se copia
    if (i >= n) return null;
    const marcador = bytes[i];
    i += 1;
    if (marcador === EOI) {
      if (!conSof || !conSos) return null;
      trozos.push(Uint8Array.of(0xff, EOI));
      return unir(trozos, total + 2); // lo que siga al EOI no se copia
    }
    if (marcador === 0x00 || marcador === SOI || esRst(marcador)) return null;
    if (i + 2 > n) return null;
    const longitud = (bytes[i] << 8) | bytes[i + 1];
    if (longitud < 2 || i + longitud > n) return null;
    const inicio = i - 2; // el FF y el marcador
    const fin = i + longitud;
    if (marcador === APP0 && !conApp0 && !conSof && app0Admitido(bytes, i, longitud)) {
      conApp0 = true;
      conservar(inicio, fin);
    } else if (esAppn(marcador) || marcador === COM) {
      // Metadatos (EXIF, XMP, ICC, IPTC, comentarios, otros APPn): se quitan.
    } else if (SOF_ADMITIDOS.has(marcador)) {
      if (conSof || longitud < 8) return null;
      const alto = (bytes[i + 3] << 8) | bytes[i + 4];
      const ancho = (bytes[i + 5] << 8) | bytes[i + 6];
      if (ancho === 0 || alto === 0) return null;
      if (Math.max(ancho, alto) > CONTRATO_VISOR.lado_max_px) return null;
      conSof = true;
      conservar(inicio, fin);
    } else if (marcador === SOS) {
      if (!conSof) return null;
      const finEntropia = finDeEntropia(bytes, fin);
      if (finEntropia < 0) return null;
      conSos = true;
      conservar(inicio, finEntropia);
      i = finEntropia;
      continue;
    } else if (marcador === DRI) {
      if (longitud !== 4) return null;
      conservar(inicio, fin);
    } else if (marcador === DQT || marcador === DHT) {
      conservar(inicio, fin);
    } else {
      return null; // SOF3, SOF5–SOF15, DAC, DNL, JPG... no admitidos
    }
    i = fin;
  }
}

// --- Preparar una foto ------------------------------------------------------------------
// `entorno` (lo pone app.js; los tests, uno falso):
//   decodificar(original) -> Promise<{ancho, alto, dibujable, liberar()}>  (ya con la orientación)
//   codificar(dibujable, ancho, alto, calidad) -> Promise<Uint8Array>    (JPEG del lienzo)
// Devuelve {ok: true, bytes, ancho, alto} o {ok: false, motivo}. Siempre llama a `liberar()`.
export async function prepararFoto(original, entorno) {
  let imagen;
  try {
    imagen = await entorno.decodificar(original);
  } catch {
    return { ok: false, motivo: "no_decodificable" };
  }
  try {
    const { ancho: a, alto: b } = imagen ?? {};
    if (!Number.isInteger(a) || !Number.isInteger(b) || a < 1 || b < 1) {
      return { ok: false, motivo: "no_decodificable" };
    }
    const { ancho, alto } = medidasDestino(a, b);
    for (const calidad of CALIDADES) {
      let codificada;
      try {
        codificada = await entorno.codificar(imagen.dibujable, ancho, alto, calidad);
      } catch {
        return { ok: false, motivo: "no_codificable" };
      }
      const limpia = limpiarJpeg(codificada);
      if (limpia === null) return { ok: false, motivo: "no_admisible" };
      if (limpia.length <= CONTRATO_VISOR.tope_foto_bytes) {
        return { ok: true, bytes: limpia, ancho, alto };
      }
    }
    return { ok: false, motivo: "demasiado_grande" };
  } finally {
    imagen?.liberar?.();
  }
}

// --- Distancia del punto al tramo -------------------------------------------------------
// Aproximación equirectangular alrededor del punto (lon/lat EPSG:4326). Es una ayuda de
// interfaz, no una operación métrica del proyecto.
const RADIO_M = 6_371_008.8;

function proyector([lon0, lat0]) {
  const k = (Math.PI / 180) * RADIO_M;
  const coseno = Math.cos((lat0 * Math.PI) / 180);
  return ([lon, lat]) => [(lon - lon0) * coseno * k, (lat - lat0) * k];
}

function distanciaASegmento([ax, ay], [bx, by]) {
  const dx = bx - ax;
  const dy = by - ay;
  const largo2 = dx * dx + dy * dy;
  const t = largo2 === 0 ? 0 : Math.max(0, Math.min(1, -(ax * dx + ay * dy) / largo2));
  const x = ax + t * dx;
  const y = ay + t * dy;
  return Math.hypot(x, y);
}

const coordenada = (c) =>
  Array.isArray(c) && c.length >= 2 && Number.isFinite(c[0]) && Number.isFinite(c[1]);

function distanciaALinea(linea, proyectar) {
  if (!Array.isArray(linea) || !linea.every(coordenada) || linea.length === 0) return Infinity;
  const puntos = linea.map(proyectar);
  if (puntos.length === 1) return Math.hypot(puntos[0][0], puntos[0][1]);
  let minimo = Infinity;
  for (let k = 1; k < puntos.length; k += 1) {
    minimo = Math.min(minimo, distanciaASegmento(puntos[k - 1], puntos[k]));
  }
  return minimo;
}

// El origen (el punto) dentro del anillo, por paridad de cruces.
function dentroDeAnillo(anillo) {
  let dentro = false;
  for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i, i += 1) {
    const [xi, yi] = anillo[i];
    const [xj, yj] = anillo[j];
    if (yi > 0 !== yj > 0 && 0 < ((xj - xi) * (0 - yi)) / (yj - yi) + xi) dentro = !dentro;
  }
  return dentro;
}

function distanciaAPoligono(poligono, proyectar) {
  if (!Array.isArray(poligono) || poligono.length === 0) return Infinity;
  if (!poligono.every((anillo) => Array.isArray(anillo) && anillo.every(coordenada))) {
    return Infinity;
  }
  const anillos = poligono.map((anillo) => anillo.map(proyectar));
  const [exterior, ...huecos] = anillos;
  if (dentroDeAnillo(exterior) && !huecos.some(dentroDeAnillo)) return 0;
  return Math.min(...poligono.map((anillo) => distanciaALinea(anillo, proyectar)));
}

export function distanciaATramoM(punto, geometria) {
  if (!coordenada(punto) || geometria === null || typeof geometria !== "object") return Infinity;
  const proyectar = proyector(punto);
  const c = geometria.coordinates;
  if (!Array.isArray(c)) return Infinity;
  switch (geometria.type) {
    case "LineString":
      return distanciaALinea(c, proyectar);
    case "MultiLineString":
      return c.length === 0 ? Infinity : Math.min(...c.map((l) => distanciaALinea(l, proyectar)));
    case "Polygon":
      return distanciaAPoligono(c, proyectar);
    case "MultiPolygon":
      return c.length === 0 ? Infinity : Math.min(...c.map((p) => distanciaAPoligono(p, proyectar)));
    default:
      return Infinity;
  }
}

export function puntoAdmitido(punto, geometria, toleranciaM = TOLERANCIA_PUNTO_M) {
  return distanciaATramoM(punto, geometria) <= toleranciaM;
}

// --- Respuesta del receptor -------------------------------------------------------------
// Solo un `201` con un `codigo` válido es un envío correcto; todo lo demás, «no disponible».
// El código de error del Worker no se lee.
export function interpretarRespuesta(estado, cuerpo) {
  if (estado !== 201 || cuerpo === null || typeof cuerpo !== "object") return { ok: false };
  const codigo = cuerpo.codigo;
  if (typeof codigo !== "string" || !CODIGO_RE.test(codigo)) return { ok: false };
  return { ok: true, codigo };
}

// --- Clasificación del fallo de un envío (historia #541, ADR 0109 y ADR 0111) -------------
// `red`: no hubo respuesta (rechazo de `fetch`, tiempo agotado, la verificación que no carga o
// falla); no pasa por aquí, lo marca app.js. `reintentable`: el receptor respondió, pero volver a
// intentarlo más tarde puede salir bien (429, 5xx, un 201 sin código válido u otro estado que no
// es 4xx). `definitivo`: el resto de 4xx, o un aviso que no se puede construir; reenviar no lo
// arreglaría. El código de error del Worker no se lee: solo el estado HTTP.
export const FALLOS_ENVIO = Object.freeze(["red", "reintentable", "definitivo"]);

// `estado`: número HTTP; `cuerpo`: el JSON leído o null. Nunca lanza.
export function interpretarEnvio(estado, cuerpo) {
  const exito = interpretarRespuesta(estado, cuerpo);
  if (exito.ok) return exito;
  if (Number.isInteger(estado) && estado >= 400 && estado < 500 && estado !== 429) {
    return { ok: false, fallo: "definitivo" };
  }
  return { ok: false, fallo: "reintentable" };
}

// Se ofrece «Guardar en este dispositivo» solo si reenviar más tarde puede servir.
export const ofreceGuardar = (fallo) => fallo === "red" || fallo === "reintentable";

// Comprobación previa al abrir el formulario o la lista de avisos guardados: un GET sin cuerpo,
// sin cabeceras propias, sin credenciales ni *referrer* y sin caché. El receptor responde
// `metodo_no_permitido` antes de leer nada, así que no lleva ningún dato del aviso.
export const COMPROBACION_RECEPTOR = Object.freeze({
  espera_ms: 10_000, // valor inicial NO validado
  opciones: Object.freeze({
    method: "GET",
    mode: "no-cors",
    credentials: "omit",
    referrerPolicy: "no-referrer",
    cache: "no-store",
  }),
});

// `pedir`: la función de petición (fetch); `crearAbortador`: () => AbortController;
// `temporizador`: {poner(f, ms), quitar(id)}. Cualquier respuesta (también opaca) cuenta como
// alcanzable (true); un rechazo, un abort o el tope vencido, false. Nunca lanza y siempre quita
// el temporizador.
export async function comprobarReceptor({ receptor, pedir, crearAbortador, temporizador }) {
  if (typeof receptor !== "string" || receptor === "") return false;
  let reloj = null;
  try {
    const abortador = crearAbortador();
    const vencido = new Promise((resolver) => {
      reloj = temporizador.poner(() => {
        try {
          abortador.abort();
        } catch {
          // Sin abortador utilizable: el tope basta.
        }
        resolver(false);
      }, COMPROBACION_RECEPTOR.espera_ms);
    });
    const peticion = Promise.resolve()
      .then(() => pedir(receptor, { ...COMPROBACION_RECEPTOR.opciones, signal: abortador.signal }))
      .then(
        () => true,
        () => false,
      );
    return await Promise.race([peticion, vencido]);
  } catch {
    return false;
  } finally {
    if (reloj !== null) {
      try {
        temporizador.quitar(reloj);
      } catch {
        // Nada que quitar.
      }
    }
  }
}

// --- Aviso de uso «aquí se pasaba» (historia #499) --------------------------------------
// Década actual con el mismo margen que el receptor (UTC + 14 h, como el mes de `aviso@1`).
export function decadaActualUso(ahora) {
  const limite = new Date(ahora.getTime() + CONTRATO_USO_VISOR.margen_decada_horas * 3_600_000);
  return Math.floor(limite.getUTCFullYear() / 10) * 10;
}

// Décadas que se pueden elegir: de la actual a la mínima, de la más reciente a la más antigua.
export function decadasDeUso(ahora) {
  const lista = [];
  for (let d = decadaActualUso(ahora); d >= CONTRATO_USO_VISOR.decada_minima; d -= 10) lista.push(d);
  return lista;
}

// `1970` → `Década de 1970` con la plantilla de `CONFIG.avisos.uso.textos.decadaRotulo`.
export function rotuloDecada(decada, plantilla) {
  return String(plantilla).replaceAll("{decada}", String(decada));
}

function decadaDeUsoValida(valor, ahora) {
  return (
    Number.isInteger(valor) &&
    valor % 10 === 0 &&
    valor >= CONTRATO_USO_VISOR.decada_minima &&
    valor <= decadaActualUso(ahora)
  );
}

// Lista de 1 a `maximo` valores distintos de `cerrados`, en el orden de `cerrados`; o null.
function listaDeUsoCerrada(valor, cerrados, maximo) {
  if (!Array.isArray(valor) || valor.length < 1 || valor.length > maximo) return null;
  if (valor.some((v) => typeof v !== "string" || !cerrados.includes(v))) return null;
  if (new Set(valor).size !== valor.length) return null;
  return cerrados.filter((v) => valor.includes(v));
}

const estadosIncoherentes = (estados) =>
  estados.length > 1 && estados.some((e) => CONTRATO_USO_VISOR.estados_solos.includes(e));

// `valores`: {decada_desde, decada_hasta (enteros), modo, estado_actual (listas), fotos (roles de
// las fotos ya preparadas), mayor_14, consentimiento_cita, correo}. Los errores salen en el orden
// de los campos y nunca repiten un valor. El consentimiento no se valida: es opcional.
export function validarFormularioUso(valores, textos, ahora) {
  const errores = [];
  const v = valores ?? {};
  const desde = v.decada_desde;
  const hasta = v.decada_hasta;
  if (!decadaDeUsoValida(desde, ahora) || !decadaDeUsoValida(hasta, ahora) || desde > hasta) {
    errores.push({ campo: "decada_desde", texto: textos.errorDecada });
  }
  if (listaDeUsoCerrada(v.modo, CONTRATO_USO_VISOR.modos, CONTRATO_USO_VISOR.modo_max) === null) {
    errores.push({ campo: "modo", texto: textos.errorModo });
  }
  const estado = listaDeUsoCerrada(
    v.estado_actual,
    CONTRATO_USO_VISOR.estados,
    CONTRATO_USO_VISOR.estado_max,
  );
  if (estado === null || estadosIncoherentes(estado)) {
    errores.push({ campo: "estado_actual", texto: textos.errorEstado });
  }
  const fotos = v.fotos;
  if (
    !Array.isArray(fotos) ||
    fotos.length > CONTRATO_USO_VISOR.partes.foto_max ||
    fotos.some((rol) => !CONTRATO_USO_VISOR.roles_foto.includes(rol)) ||
    new Set(fotos).size !== fotos.length
  ) {
    errores.push({ campo: "fotos", texto: textos.errorFotos });
  }
  const correo = typeof v.correo === "string" ? v.correo.trim() : "";
  if (correo !== "" && !correoValido(correo)) {
    errores.push({ campo: "correo", texto: textos.errorCorreo });
  }
  if (v.mayor_14 !== true) {
    errores.push({ campo: "mayor_14", texto: textos.errorEdad });
  }
  return errores.length === 0 ? { ok: true } : { ok: false, errores };
}

// JSON de la parte `aviso` de `aviso_uso@1`, con SOLO sus claves y las listas en el orden canónico
// del contrato. `fotos` son los roles en el orden de las partes `foto`. `correo` se omite si no se
// da. Lanza si un valor no cumple el contrato o si pasa del tope.
export function construirAvisoUso(
  {
    municipio,
    capa,
    trailId,
    decadaDesde,
    decadaHasta,
    modo,
    estadoActual,
    fotos,
    mayor14,
    consentimientoCita,
    correo = null,
    turnstile,
  },
  ahora,
) {
  if (!avisable(capa, trailId, municipio)) throw new Error("aviso de uso: tramo no avisable");
  if (!decadaDeUsoValida(decadaDesde, ahora) || !decadaDeUsoValida(decadaHasta, ahora)) {
    throw new Error("aviso de uso: década");
  }
  if (decadaDesde > decadaHasta) throw new Error("aviso de uso: década");
  const modos = listaDeUsoCerrada(modo, CONTRATO_USO_VISOR.modos, CONTRATO_USO_VISOR.modo_max);
  if (modos === null) throw new Error("aviso de uso: modo");
  const estados = listaDeUsoCerrada(
    estadoActual,
    CONTRATO_USO_VISOR.estados,
    CONTRATO_USO_VISOR.estado_max,
  );
  if (estados === null || estadosIncoherentes(estados)) throw new Error("aviso de uso: estado");
  if (
    !Array.isArray(fotos) ||
    fotos.length > CONTRATO_USO_VISOR.partes.foto_max ||
    fotos.some((rol) => !CONTRATO_USO_VISOR.roles_foto.includes(rol))
  ) {
    throw new Error("aviso de uso: fotos");
  }
  if (mayor14 !== true) throw new Error("aviso de uso: edad");
  if (typeof consentimientoCita !== "boolean") throw new Error("aviso de uso: consentimiento");
  if (
    typeof turnstile !== "string" ||
    turnstile.length < 1 ||
    turnstile.length > CONTRATO_USO_VISOR.turnstile_max
  ) {
    throw new Error("aviso de uso: verificación");
  }
  const aviso = {
    contrato: CONTRATO_USO_VISOR.version,
    municipio,
    capa,
    trail_public_id: trailId,
    decada_desde: decadaDesde,
    decada_hasta: decadaHasta,
    modo: modos,
    estado_actual: estados,
    fotos: [...fotos],
    mayor_14: true,
    consentimiento_cita: consentimientoCita,
  };
  const limpio = typeof correo === "string" ? correo.trim() : "";
  if (limpio !== "") {
    if (!correoValido(limpio)) throw new Error("aviso de uso: correo");
    aviso.correo = limpio;
  }
  aviso.turnstile = turnstile;
  const json = JSON.stringify(aviso);
  if (bytesUtf8(json) > CONTRATO_USO_VISOR.tope_aviso_bytes) throw new Error("aviso de uso: tope");
  return json;
}

// Respuesta del receptor al aviso de uso: `{ok: true, codigo}` con un 201 y un código válido; si
// no, `{ok: false, motivo}` con `motivo` de la lista cerrada `limite` (diario o por tramo y día),
// `verificacion`, `tamano` o `no_disponible`. El motivo sale del código de error del Worker, que
// es de una lista cerrada y nunca repite lo enviado; cualquier otra cosa es `no_disponible`.
export function interpretarRespuestaUso(estado, cuerpo) {
  const exito = interpretarRespuesta(estado, cuerpo);
  if (exito.ok) return exito;
  const codigo = cuerpo !== null && typeof cuerpo === "object" ? cuerpo.error : undefined;
  if (estado === 429 && codigo === "limite_diario") return { ok: false, motivo: "limite" };
  if (estado === 403 && codigo === "verificacion_fallida") {
    return { ok: false, motivo: "verificacion" };
  }
  if (
    (estado === 413 && codigo === "envio_demasiado_grande") ||
    (estado === 400 && codigo === "foto_no_valida")
  ) {
    return { ok: false, motivo: "tamano" };
  }
  return { ok: false, motivo: "no_disponible" };
}
