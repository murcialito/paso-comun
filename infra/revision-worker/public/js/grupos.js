// Grupos de tramos contenidos del backoffice (historia #1026, hija C de #1018, ADR 0170). Módulo
// puro: sin DOM, sin red y sin globales del navegador. La fuente es `grupos_tramos_backoffice@1`
// (`<ine>/grupos.json`). Aquí no se mide nada: la regla `tramo_contenido@1` ya se aplicó al
// empaquetar. Toda validación devuelve `{ ok: false }` sin motivo: los mensajes son fijos. Un
// `grupos.json` que no vale se ignora entero (la cola es la de siempre).

import { TRAMO_RE } from "./paquete-indicio.js";

export const ESQUEMA_GRUPOS = "grupos_tramos_backoffice@1";
export const METODO_GRUPOS = "tramo_contenido@1";
export const NOMBRE_FICHERO_GRUPOS = "grupos.json";
export const MAX_BYTES_GRUPOS = 200000;

// Listas blancas exactas en todos los niveles: una clave nueva hace que el documento no valga.
export const CLAVES_GRUPOS = Object.freeze({
  documento: Object.freeze(["esquema", "municipio", "metodo", "umbrales", "tramos_ambiguos", "grupos"]),
  umbrales: Object.freeze(["fraccion_minima", "tolerancia_m", "longitud_minima_m", "proporcion_minima"]),
  grupo: Object.freeze(["largo", "corto", "fraccion", "longitud_largo_m", "longitud_corto_m"]),
});

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const esNumero = (x) => typeof x === "number" && Number.isFinite(x);
const enteroNoNegativo = (x) => Number.isInteger(x) && x >= 0;
const mismasClaves = (obj, claves) => {
  const propias = Object.keys(obj);
  return propias.length === claves.length && claves.every((c) => Object.hasOwn(obj, c));
};
const dosDecimales = (x) => Math.abs(x * 100 - Math.round(x * 100)) < 1e-9;

export const rutaGrupos = (base, municipio) => `${base}${municipio}/${NOMBRE_FICHERO_GRUPOS}`;

// Clave de un par sin orden, para casar con `conflictos_grupo` de `mis-decisiones`.
export const claveGrupo = (a, b) => [a, b].sort().join("|");

function grupoValido(g) {
  return (
    esObjeto(g) &&
    mismasClaves(g, CLAVES_GRUPOS.grupo) &&
    typeof g.largo === "string" &&
    TRAMO_RE.test(g.largo) &&
    typeof g.corto === "string" &&
    TRAMO_RE.test(g.corto) &&
    g.largo !== g.corto &&
    esNumero(g.fraccion) &&
    g.fraccion >= 0 &&
    g.fraccion <= 1 &&
    dosDecimales(g.fraccion) &&
    enteroNoNegativo(g.longitud_largo_m) &&
    enteroNoNegativo(g.longitud_corto_m)
  );
}

// `indice`: el índice ya validado de los indicios (`indice.indicios[].tramo_id`). Devuelve
// `{ ok: true, doc, grupos }` con `grupos` = Map tramo_id → { otro, rol: "largo" | "corto" }, o
// `{ ok: false }` si el documento no cumple la lista blanca, es de otro municipio, pasa de
// `MAX_BYTES_GRUPOS`, nombra un tramo que no está en el índice o pone un tramo en dos grupos.
export function validarGrupos(json, municipio, indice) {
  try {
    if (!esObjeto(json) || !mismasClaves(json, CLAVES_GRUPOS.documento)) return { ok: false };
    if (json.esquema !== ESQUEMA_GRUPOS || json.municipio !== municipio || json.metodo !== METODO_GRUPOS) return { ok: false };
    if (new TextEncoder().encode(JSON.stringify(json)).length > MAX_BYTES_GRUPOS) return { ok: false };
    const u = json.umbrales;
    if (!esObjeto(u) || !mismasClaves(u, CLAVES_GRUPOS.umbrales) || !CLAVES_GRUPOS.umbrales.every((k) => esNumero(u[k]))) return { ok: false };
    if (!enteroNoNegativo(json.tramos_ambiguos)) return { ok: false };
    if (!Array.isArray(json.grupos) || json.grupos.length === 0 || !json.grupos.every(grupoValido)) return { ok: false };
    const enIndice = new Set((indice?.indicios ?? []).map((c) => c.tramo_id));
    const grupos = new Map();
    for (const g of json.grupos) {
      if (!enIndice.has(g.largo) || !enIndice.has(g.corto)) return { ok: false };
      if (grupos.has(g.largo) || grupos.has(g.corto)) return { ok: false };
      grupos.set(g.largo, { otro: g.corto, rol: "largo" });
      grupos.set(g.corto, { otro: g.largo, rol: "corto" });
    }
    return { ok: true, doc: json, grupos };
  } catch {
    return { ok: false };
  }
}

// Pide `grupos.json` y lo valida contra el índice. `indice` es el índice validado o una promesa de
// él (así la petición sale en paralelo con la del índice). `ausente` (404 o sin respuesta): sin
// grupos y sin error. `invalido`: el fichero llegó pero no vale, o la petición falló de otro modo.
export async function cargarGrupos(pedir, base, municipio, indice) {
  let respuesta;
  try {
    respuesta = await pedir(rutaGrupos(base, municipio));
  } catch {
    return { estado: "invalido", grupos: null };
  }
  if (!respuesta || respuesta.status === 404) return { estado: "ausente", grupos: null };
  if (!respuesta.ok) return { estado: "invalido", grupos: null };
  let json;
  try {
    json = await respuesta.json();
  } catch {
    return { estado: "invalido", grupos: null };
  }
  const v = validarGrupos(json, municipio, await indice);
  return v.ok ? { estado: "ok", grupos: v.grupos } : { estado: "invalido", grupos: null };
}

// Estado de un grupo `[largo, corto]` para quien mira (`mis` es lo que devuelve
// `validarMisDecisionesIndicios`, que ya incluye las copias trasladadas): conflicto si las
// decisiones vigentes de los dos tramos difieren o, solo a quien desempata, si
// `conflictos_grupo` trae el par; la decisión vigente (con `incompleto` si solo está en un
// tramo); y si no, caducada > en disputa > completo (los dos) > pendiente.
export function estadoDeGrupo([largo, corto], mis) {
  const a = mis.propias.get(largo);
  const b = mis.propias.get(corto);
  const va = a?.vigente === true ? a : undefined;
  const vb = b?.vigente === true ? b : undefined;
  if (va !== undefined && vb !== undefined && va.decision !== vb.decision) return { estado: "conflicto", incompleto: false };
  if (mis.conflictosGrupo?.has(claveGrupo(largo, corto))) return { estado: "conflicto", incompleto: false };
  if (va !== undefined && vb !== undefined) return { estado: va.decision, incompleto: false };
  if (va !== undefined || vb !== undefined) return { estado: (va ?? vb).decision, incompleto: true };
  if (a !== undefined || b !== undefined) return { estado: "caducada", incompleto: false };
  if (mis.disputas?.has(largo) || mis.disputas?.has(corto)) return { estado: "en_disputa", incompleto: false };
  if (mis.cerrados.has(largo) && mis.cerrados.has(corto)) return { estado: "completo", incompleto: false };
  return { estado: "pendiente", incompleto: false };
}
