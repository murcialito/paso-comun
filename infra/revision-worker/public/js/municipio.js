// Estado de la página de un municipio en la URL (historia #760, ADR 0134 §4). Puro: sin DOM, sin
// red. `?ine=<5 dígitos>&pestana=indicios|candidatos&vista=lista|mapa&zona=<lat>,<lon>,<zoom>&sel=<id>`.
// Cada parámetro se valida con su expresión y, si no vale, toma su valor por defecto: nunca se
// repite en la página un valor que no haya pasado la validación.

export const PESTANAS = Object.freeze(["indicios", "candidatos"]);
export const VISTAS = Object.freeze(["lista", "mapa"]);

const INE_RE = /^[0-9]{5}$/;
const ID_RE = /^[0-9a-f]{16}(-[1-9][0-9]*)?$/;
const ZONA_RE = /^(-?[0-9]{1,2}(?:\.[0-9]{1,6})?),(-?[0-9]{1,3}(?:\.[0-9]{1,6})?),([0-9]{1,2})$/;

const uno = (parametros, nombre) => {
  const valores = parametros.getAll(nombre);
  return valores.length === 1 ? valores[0] : null;
};

// `{ lat, lon, zoom }` o `null`.
export function validarZona(texto) {
  const m = typeof texto === "string" ? ZONA_RE.exec(texto) : null;
  if (m === null) return null;
  const [lat, lon, zoom] = [Number(m[1]), Number(m[2]), Number(m[3])];
  if (Math.abs(lat) > 90 || Math.abs(lon) > 180 || zoom < 1 || zoom > 19) return null;
  return { lat, lon, zoom };
}

export const zonaTexto = ({ lat, lon, zoom }) => `${lat.toFixed(5)},${lon.toFixed(5)},${Math.round(zoom)}`;

// `{ ok: false }` si falta el municipio o no vale; si no, el estado completo con sus defectos.
export function validarEstadoMunicipio(busqueda) {
  let parametros;
  try {
    parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  } catch {
    return { ok: false };
  }
  const ine = uno(parametros, "ine");
  if (ine === null || !INE_RE.test(ine)) return { ok: false };
  const pestana = uno(parametros, "pestana");
  const vista = uno(parametros, "vista");
  const sel = uno(parametros, "sel");
  return {
    ok: true,
    ine,
    pestana: PESTANAS.includes(pestana) ? pestana : "indicios",
    vista: VISTAS.includes(vista) ? vista : "lista",
    zona: validarZona(uno(parametros, "zona")),
    sel: sel !== null && ID_RE.test(sel) ? sel : null,
  };
}

export function urlMunicipio({ ine, pestana = "indicios", vista = "lista", zona = null, sel = null }) {
  const p = new URLSearchParams({ ine, pestana, vista });
  if (zona) p.set("zona", zonaTexto(zona));
  if (sel) p.set("sel", sel);
  return `/municipio?${p.toString()}`;
}

// Parámetros de vuelta que lleva el enlace a una ficha desde la página del municipio (CA1).
export function parametrosDeVuelta({ pestana, vista, zona }) {
  const p = new URLSearchParams({ desde: pestana, vista });
  if (zona) p.set("zona", zonaTexto(zona));
  return p.toString();
}

// «Volver» de una ficha: a la página del municipio, en la pestaña, la vista y la zona de las que
// se vino, con el caso seleccionado. Sin parámetros de vuelta válidos, a la pestaña de su colección.
export function enlaceVolver(busqueda, { municipio, pestana, id }) {
  let parametros;
  try {
    parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  } catch {
    parametros = new URLSearchParams();
  }
  const desde = uno(parametros, "desde");
  const vista = uno(parametros, "vista");
  return urlMunicipio({
    ine: municipio,
    pestana: PESTANAS.includes(desde) ? desde : pestana,
    vista: VISTAS.includes(vista) ? vista : "lista",
    zona: validarZona(uno(parametros, "zona")),
    sel: id,
  });
}

// Centro de una entrada del índice (CA7): `[lon, lat]` finitos y en rango, o `null` (índice antiguo).
export function centroDe(entrada) {
  const c = entrada?.centro;
  if (!Array.isArray(c) || c.length !== 2) return null;
  const [lon, lat] = c;
  if (typeof lon !== "number" || typeof lat !== "number" || !Number.isFinite(lon) || !Number.isFinite(lat)) return null;
  if (Math.abs(lon) > 180 || Math.abs(lat) > 90) return null;
  return { lon, lat };
}
