// Paquete de evidencia de un trozo retirado por #416 → modelo de la ficha (historia #784, ADR 0138
// §5). Módulo puro: sin DOM, sin la librería de mapas, sin red y sin globales del navegador.
//
// La fuente es `paquete_trozo_retirado@1` (#783), leído de ficheros internos. Aquí no se mide ni se
// reproyecta nada: la pieza y el trozo ya vienen en EPSG:4326. Toda validación devuelve
// `{ ok: false }` sin motivo: los mensajes de error de la página son fijos y nunca repiten un valor.

import { TEXTOS, TEXTOS_FRANJAS } from "./config.js";
import { enlacesExternos } from "./enlaces-externos.js";
import {
  analizarIdFranja,
  ESQUEMA_PAQUETE_RETIRADO,
  geometriaValida,
  imagenesModelo,
  imagenesRevisionValidas,
  ORIGEN_RETIRADO,
  porcentajeTexto,
  procedenciaModelo,
  procedenciaValida,
  SENALES_FRANJA,
} from "./paquete-franja.js";
import { limites, numeroTexto } from "./paquete.js";

// Claves de primer nivel de `paquete_trozo_retirado@1` (lista blanca `WITHDRAWN_STRIP_PACKAGE_KEYS`
// de `domain/strip_package.py`): un test las cruza con el dominio.
export const CLAVES_PAQUETE_RETIRADO = Object.freeze([
  "esquema",
  "municipio",
  "franja_id",
  "pieza",
  "trozo",
  "nombre",
  "tipo",
  "motivo",
  "motivo_texto",
  "longitud_m",
  "km",
  "senales",
  "estado_revision",
  "franja_sha256",
  "procedencia",
  "geometria",
  "geometria_trozo",
  "imagenes_revision",
]);

// Claves de cada señal de `senales` (lista blanca del dominio).
export const CLAVES_SENAL_RETIRADO = Object.freeze([
  "senal",
  "metodo",
  "confianza",
  "confianza_texto",
  "fraccion",
  "fraccion_afectada",
  "evidencia",
]);

const SHA256_RE = /^[0-9a-f]{64}$/;
const BANDAS = Object.freeze(["alta", "media", "baja"]);

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const esTexto = (x) => typeof x === "string";
const esTextoNoVacio = (x) => typeof x === "string" && x.trim() !== "";
const esNumero = (x) => typeof x === "number" && Number.isFinite(x);
const esFraccion = (x) => esNumero(x) && x >= 0 && x <= 1;
const listaDe = (x, f) => Array.isArray(x) && x.every(f);

function senalValida(s) {
  return (
    esObjeto(s) &&
    Object.keys(s).every((k) => CLAVES_SENAL_RETIRADO.includes(k)) &&
    SENALES_FRANJA.includes(s.senal) &&
    esTexto(s.metodo) &&
    BANDAS.includes(s.confianza) &&
    esTexto(s.confianza_texto) &&
    esFraccion(s.fraccion) &&
    esFraccion(s.fraccion_afectada) &&
    esTextoNoVacio(s.evidencia)
  );
}

const retiradaValida = (r) => esObjeto(r) && esTexto(r.metodo) && esTexto(r.huella_publicacion);

// `{ ok: true, paquete }` o `{ ok: false }`, sin motivo (nunca se repite un valor leído).
export function validarPaqueteRetirado(json, { municipio, id }) {
  try {
    if (!esObjeto(json)) return { ok: false };
    if (!Object.keys(json).every((k) => CLAVES_PAQUETE_RETIRADO.includes(k))) return { ok: false };
    const partes = analizarIdFranja(id);
    if (partes === null || partes.tipo !== ORIGEN_RETIRADO) return { ok: false };
    if (json.esquema !== ESQUEMA_PAQUETE_RETIRADO || json.municipio !== municipio || json.franja_id !== id) return { ok: false };
    if (json.pieza !== partes.pieza || json.trozo !== partes.trozo) return { ok: false };
    if (!esTextoNoVacio(json.nombre) || !esTexto(json.tipo) || !esTextoNoVacio(json.motivo) || !esTextoNoVacio(json.motivo_texto)) {
      return { ok: false };
    }
    if (!esTexto(json.franja_sha256) || !SHA256_RE.test(json.franja_sha256)) return { ok: false };
    if (!esNumero(json.longitud_m) || json.longitud_m < 0 || !esTexto(json.estado_revision)) return { ok: false };
    if (!listaDe(json.km, (par) => Array.isArray(par) && par.length === 2 && par.every(esNumero))) return { ok: false };
    if (!Array.isArray(json.senales) || json.senales.length === 0 || !json.senales.every(senalValida)) return { ok: false };
    const p = json.procedencia;
    if (!esObjeto(p) || !listaDe(p.senal, procedenciaValida) || !procedenciaValida(p.capa) || !retiradaValida(p.retirada)) {
      return { ok: false };
    }
    if (!geometriaValida(json.geometria) || !geometriaValida(json.geometria_trozo)) return { ok: false };
    if (json.imagenes_revision !== undefined && !imagenesRevisionValidas(json.imagenes_revision)) return { ok: false };
    return { ok: true, paquete: json };
  } catch {
    return { ok: false };
  }
}

const enteroTexto = (n) => numeroTexto(Math.round(n * 10) / 10);

function mapaModelo(p) {
  const capa = p.procedencia.capa;
  return {
    tramo: {
      // El trozo, resaltado; la pieza va debajo en trazo fino.
      geometria: p.geometria_trozo,
      atribucion: [capa.fuente, capa.licencia].filter(esTextoNoVacio).join(" · ") || null,
      fuente: esTexto(capa.fuente) ? capa.fuente : "—",
    },
    pieza: { geometria: p.geometria },
    capas: [],
    zonas: { sinDatos: TEXTOS.sinDatos, elementos: [] },
    limites: limites(p.geometria),
    enlaces: enlacesExternos(p.geometria_trozo),
    titulo: TEXTOS_FRANJAS.retirado_seccion_mapa,
    leyenda: [TEXTOS_FRANJAS.capa_pieza, TEXTOS_FRANJAS.capa_trozo].map(
      (rotulo) => `${rotulo} (${esTexto(capa.fuente) ? capa.fuente : "—"})`,
    ),
  };
}

// `entrada` es la del índice (ya casada por huella).
export function modeloFichaRetirado(paquete, entrada) {
  const p = paquete;
  const retirada = p.procedencia.retirada;
  return {
    cabecera: {
      municipio: p.municipio,
      id: p.franja_id,
      pieza: p.pieza,
      trozo: p.trozo,
      huella: p.franja_sha256,
      huellaCorta: p.franja_sha256.slice(0, 12),
      metodo: retirada.metodo,
    },
    resumen: {
      nombre: p.nombre,
      tipo: p.tipo,
      // El texto del paquete (el mismo de `WITHDRAWN_STRIP_REASON_TEXTS`), tal cual: la copia de
      // `TEXTOS_FRANJAS` solo da el rótulo si coincide.
      motivo: TEXTOS_FRANJAS[`motivo_${p.motivo}`] ?? p.motivo_texto,
      longitud: TEXTOS_FRANJAS.longitud_metros.replace("{n}", enteroTexto(p.longitud_m)),
      km: p.km.map(([a, b]) => TEXTOS_FRANJAS.km_rango.replace("{a}", enteroTexto(a)).replace("{b}", enteroTexto(b))),
      motivoIndice: entrada?.motivo ?? null,
    },
    senales: p.senales.map((s) => ({
      senal: s.senal,
      senalTexto: TEXTOS_FRANJAS[`senal_${s.senal}`] ?? s.senal,
      metodo: s.metodo,
      confianza: s.confianza_texto,
      fraccion: porcentajeTexto(s.fraccion),
      afectada: porcentajeTexto(s.fraccion_afectada),
      evidencia: s.evidencia,
    })),
    procedencia: [
      ...p.procedencia.senal.map((s) => procedenciaModelo(s, "senal")),
      procedenciaModelo(p.procedencia.capa, "capa"),
    ],
    retirada: { metodo: retirada.metodo, huella: retirada.huella_publicacion.slice(0, 12) },
    imagenes: imagenesModelo(p.imagenes_revision),
    mapa: mapaModelo(p),
  };
}
