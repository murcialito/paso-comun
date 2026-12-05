// Borrador del aviso con foto en el dispositivo (historia #541, ADR 0109 y ADR 0111).
//
// Módulo PURO: sin DOM, sin red y sin reloj propio. El almacén (la base del navegador, que pone
// app.js; en los tests, un doble en memoria) y el reloj (`ahora`) se inyectan. No recibe ninguna
// función de petición: no puede enviar nada por su cuenta. Solo lo envía app.js cuando la persona
// pulsa «Enviar» sobre un borrador (política 3 del ADR 0109).
//
// Qué se guarda (política 2): las fotos ya recodificadas y filtradas (las mismas que se enviarían),
// municipio, capa, id público del tramo, sentido, mes de la visita, la casilla de 14 años, el punto
// si lo hay y la fecha de guardado. Nunca el correo, ningún token de verificación, ni el código de
// aviso, ni nada del fichero original.

import {
  avisable,
  construirAviso,
  limpiarJpeg,
  mesDeVisitaValido,
  puntoEnRango,
  redondearPunto,
  rotuloMes,
  CONTRATO_VISOR,
} from "./avisos.js";

// Claves EXACTAS del valor guardado (y `punto` solo si lo hay, nunca null).
export const ESQUEMA_BORRADOR = Object.freeze([
  "municipio",
  "capa",
  "trail_public_id",
  "sentido",
  "mes_visita",
  "mayor_14",
  "fotos",
  "guardado_en",
]);
export const CLAVE_OPCIONAL_BORRADOR = "punto";

const HORA_MS = 3_600_000;
export const CADUCIDAD_BORRADOR_MS = 7 * 24 * HORA_MS; // valor inicial NO validado
export const MARGEN_FUTURO_MS = 24 * HORA_MS; // un reloj adelantado no alarga la vida
export const TOPE_BORRADORES = 5; // valor inicial NO validado

const INSTANTE_RE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$/;

function iguales(a, b) {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i += 1) if (a[i] !== b[i]) return false;
  return true;
}

// Una foto es admisible si es un `Uint8Array` que el filtro del visor deja tal cual (ya pasó por
// él) y cabe en el tope de `aviso@1`.
function fotoAdmisible(foto) {
  if (!(foto instanceof Uint8Array)) return false;
  if (foto.length < 1 || foto.length > CONTRATO_VISOR.tope_foto_bytes) return false;
  const limpia = limpiarJpeg(foto);
  return limpia !== null && iguales(limpia, foto);
}

function fotosAdmisibles(fotos) {
  return (
    Array.isArray(fotos) &&
    fotos.length >= CONTRATO_VISOR.partes.foto_min &&
    fotos.length <= CONTRATO_VISOR.partes.foto_max &&
    fotos.every(fotoAdmisible)
  );
}

function puntoGuardable(punto) {
  if (!puntoEnRango(punto)) return false;
  const [lon, lat] = redondearPunto(punto);
  return lon === punto[0] && lat === punto[1];
}

function instanteMs(ahora) {
  const ms = ahora?.getTime?.();
  if (typeof ms !== "number" || !Number.isFinite(ms)) throw new Error("borrador: reloj");
  return ms;
}

// El registro que se guarda. Lanza si algo no cumple `aviso@1` o la política. Las fotos se copian
// (el almacén no comparte memoria con el formulario).
export function construirBorrador({ municipio, capa, trailId, sentido, mes, mayor14, punto, fotos }, ahora) {
  if (!avisable(capa, trailId, municipio)) throw new Error("borrador: tramo no avisable");
  if (!CONTRATO_VISOR.sentidos.includes(sentido)) throw new Error("borrador: sentido");
  if (!mesDeVisitaValido(mes)) throw new Error("borrador: mes");
  if (mayor14 !== true) throw new Error("borrador: edad");
  if (!fotosAdmisibles(fotos)) throw new Error("borrador: fotos");
  instanteMs(ahora);
  const registro = {
    municipio,
    capa,
    trail_public_id: trailId,
    sentido,
    mes_visita: mes,
    mayor_14: true,
    fotos: fotos.map((foto) => new Uint8Array(foto)),
    guardado_en: ahora.toISOString(),
  };
  if (punto !== null && punto !== undefined) {
    if (!puntoEnRango(punto)) throw new Error("borrador: punto");
    registro.punto = redondearPunto(punto);
  }
  return registro;
}

function formaValida(registro) {
  if (registro === null || typeof registro !== "object" || Array.isArray(registro)) return false;
  const claves = Object.keys(registro);
  const conPunto = claves.includes(CLAVE_OPCIONAL_BORRADOR);
  const esperadas = conPunto ? [...ESQUEMA_BORRADOR, CLAVE_OPCIONAL_BORRADOR] : ESQUEMA_BORRADOR;
  if (claves.length !== esperadas.length || !esperadas.every((c) => claves.includes(c))) return false;
  return (
    avisable(registro.capa, registro.trail_public_id, registro.municipio) &&
    CONTRATO_VISOR.sentidos.includes(registro.sentido) &&
    mesDeVisitaValido(registro.mes_visita) &&
    registro.mayor_14 === true &&
    (!conPunto || puntoGuardable(registro.punto)) &&
    typeof registro.guardado_en === "string" &&
    INSTANTE_RE.test(registro.guardado_en) &&
    Number.isFinite(Date.parse(registro.guardado_en)) &&
    fotosAdmisibles(registro.fotos)
  );
}

// "vigente" | "caducado" (más de 7 días desde que se guardó) | "no_valido" (forma rota, fotos que
// no pasan el filtro o el tope, fecha no válida o más de 1 día en el futuro). Nunca lanza.
export function estadoBorrador(registro, ahora) {
  let ms;
  try {
    ms = instanteMs(ahora);
  } catch {
    return "no_valido";
  }
  if (!formaValida(registro)) return "no_valido";
  const guardado = Date.parse(registro.guardado_en);
  if (guardado - ms > MARGEN_FUTURO_MS) return "no_valido";
  if (ms - guardado > CADUCIDAD_BORRADOR_MS) return "caducado";
  return "vigente";
}

// JSON de la parte `aviso` para enviar un borrador, con el correo (si lo hay) y el token de ESTE
// envío. Lanza como `construirAviso`.
export function avisoDesdeBorrador(registro, { correo = null, turnstile } = {}) {
  return construirAviso({
    municipio: registro.municipio,
    capa: registro.capa,
    trailId: registro.trail_public_id,
    sentido: registro.sentido,
    mes: registro.mes_visita,
    mayor14: registro.mayor_14,
    correo,
    punto: registro.punto ?? null,
    turnstile,
  });
}

// `2026-12-05T10:00:00.000Z` → `05/12/2026` (día UTC), si app.js no da otro formato.
function fechaPorDefecto(instante) {
  const [anio, mes, dia] = String(instante).split("T")[0].split("-");
  return `${dia}/${mes}/${anio}`;
}

// Resumen para la lista, sin HTML: {municipio, sentido, mes, fecha} ya rotulados. `fecha` es una
// función opcional del instante guardado a su texto (app.js la da con la fecha local).
export function resumenBorrador(registro, { nombresMes, rotulosSentido, nombreMunicipio, fecha }) {
  const municipio = nombreMunicipio?.(registro.municipio);
  return {
    municipio: typeof municipio === "string" && municipio !== "" ? municipio : registro.municipio,
    sentido: rotulosSentido?.[registro.sentido] ?? registro.sentido,
    mes: rotuloMes(registro.mes_visita, nombresMes),
    fecha: typeof fecha === "function" ? fecha(registro.guardado_en) : fechaPorDefecto(registro.guardado_en),
  };
}

// La plantilla `borradorResumen` con `{municipio}`, `{sentido}`, `{mes}` y `{fecha}` sustituidos.
export function rotularResumen(resumen, plantilla) {
  return String(plantilla)
    .replaceAll("{municipio}", resumen.municipio)
    .replaceAll("{sentido}", resumen.sentido)
    .replaceAll("{mes}", resumen.mes)
    .replaceAll("{fecha}", resumen.fecha);
}

// Gestor con el almacén y el reloj INYECTADOS (lección de #480).
// almacen: listar() -> Promise<[{clave, valor}]>; anadirSiCabe(valor, tope) -> Promise<"guardado" |
//   "lleno"> (cuenta y añade en UNA transacción); borrar(clave) -> Promise<void>.
// ahora: () => Date.
export function crearBorradores({ almacen, ahora }) {
  async function listar() {
    const lista = await almacen.listar();
    if (!Array.isArray(lista)) throw new Error("borradores: almacén no válido");
    return lista;
  }

  // Borra caducados y no válidos ANTES de devolver nada. Los no válidos no cuentan como
  // caducados. Un almacén que falla: {vigentes: [], caducados: 0, disponible: false}.
  async function barrer() {
    let lista;
    try {
      lista = await listar();
    } catch {
      return { vigentes: [], caducados: 0, disponible: false };
    }
    const instante = ahora();
    const vigentes = [];
    let caducados = 0;
    for (const entrada of lista) {
      const estado = estadoBorrador(entrada?.valor, instante);
      if (estado === "vigente") {
        vigentes.push({ clave: entrada.clave, registro: entrada.valor });
        continue;
      }
      try {
        await almacen.borrar(entrada?.clave);
        if (estado === "caducado") caducados += 1;
      } catch {
        // No se ha podido borrar: tampoco se muestra ni se envía; el siguiente barrido lo reintenta.
      }
    }
    const fecha = (v) => v.registro.guardado_en;
    vigentes.sort((a, b) => (fecha(a) < fecha(b) ? -1 : fecha(a) > fecha(b) ? 1 : 0));
    return { vigentes, caducados, disponible: true };
  }

  async function guardar(datos) {
    let registro;
    try {
      registro = construirBorrador(datos ?? {}, ahora());
    } catch {
      return { ok: false, motivo: "no_valido" };
    }
    try {
      const resultado = await almacen.anadirSiCabe(registro, TOPE_BORRADORES);
      if (resultado === "guardado") return { ok: true };
      if (resultado === "lleno") return { ok: false, motivo: "limite" };
      return { ok: false, motivo: "no_disponible" };
    } catch {
      return { ok: false, motivo: "no_disponible" };
    }
  }

  async function borrar(clave) {
    try {
      await almacen.borrar(clave);
      return { ok: true };
    } catch {
      return { ok: false };
    }
  }

  // El borrador vigente con esa clave, o null. Si ya no es vigente, se borra.
  async function obtener(clave) {
    let lista;
    try {
      lista = await listar();
    } catch {
      return null;
    }
    const entrada = lista.find((e) => e?.clave === clave);
    if (!entrada) return null;
    if (estadoBorrador(entrada.valor, ahora()) === "vigente") return entrada.valor;
    await borrar(clave);
    return null;
  }

  // Si ya hay `TOPE_BORRADORES` registros (para desactivar «Guardar» con `limiteBorradores`).
  async function lleno() {
    try {
      return (await listar()).length >= TOPE_BORRADORES;
    } catch {
      return false;
    }
  }

  return { barrer, guardar, borrar, obtener, lleno };
}
