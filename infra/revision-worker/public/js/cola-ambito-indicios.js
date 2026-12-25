// Cola única de indicios del ámbito (historia #969, hija A de #968). Une el modelo de cada
// municipio (`modeloColaIndicios`) en una sola lista ordenada por confianza (baja, media, alta),
// con filtros, contadores por tanda, muestra al azar con semilla y recuento propio de decisiones.
// Puro: sin DOM ni red. Solo usa estados propios (nunca decisiones ajenas).

import { CALIFICATIVOS_INFORMATIVOS } from "./config.js";
import { esPendiente } from "./filtro-pendientes.js";

export const BANDAS_CONFIANZA = Object.freeze(["baja", "media", "alta"]);
export const ESTADO_SOLO_PENDIENTES = "solo_pendientes";
export const MUESTRA_MAXIMA = 1000;
const SEMILLA_MAXIMA = 64;

// Una confianza desconocida va después de `alta`.
const banda = (confianza) => {
  const i = BANDAS_CONFIANZA.indexOf(confianza);
  return i === -1 ? BANDAS_CONFIANZA.length : i;
};

// `tandas`: `tandasDe(ambito)`. `resultados`: [{ municipio, modelo | null }] de
// `cargarColaIndiciosMunicipio`. Devuelve las filas ya ordenadas, los municipios sin índice y los
// que no tienen decisiones disponibles.
export function filasDelAmbito(tandas, resultados) {
  const modelos = new Map(resultados.map((r) => [r.municipio, r.modelo]));
  const filas = [];
  const sinIndice = [];
  const sinDecisiones = [];
  for (const t of tandas) {
    for (const m of t.municipios) {
      const modelo = modelos.get(m.ine) ?? null;
      if (modelo === null || modelo.filas.length === 0) {
        sinIndice.push(m.ine);
        continue;
      }
      if (!modelo.decisionesDisponibles) sinDecisiones.push(m.ine);
      for (const f of modelo.filas) {
        const informativo = f.calificativos.some((c) => CALIFICATIVOS_INFORMATIVOS.includes(c));
        filas.push({ ...f, municipio: m.ine, nombreMunicipio: m.nombre, tanda: t.tanda, informativo, orden: filas.length });
      }
    }
  }
  return { filas: ordenarPorConfianza(filas), sinIndice, sinDecisiones };
}

// Orden: los de calificativo informativo vigente al final (#820); antes de ellos los de cruce de
// cauce (#1010); luego banda de confianza; dentro de cada banda, el orden de la tabla del ámbito y
// el publicado (`orden`, que ya los lleva).
export function ordenarPorConfianza(filas) {
  return [...filas].sort((a, b) => {
    if (a.informativo !== b.informativo) return a.informativo ? 1 : -1;
    if ((a.cruceCauce === true) !== (b.cruceCauce === true)) return a.cruceCauce === true ? 1 : -1;
    return banda(a.confianza) - banda(b.confianza) || a.orden - b.orden;
  });
}

// `filtro`: { tanda, municipio, estado }; vacío o ausente = sin filtrar. `estado` admite
// `solo_pendientes` (sin decisión propia vigente) además de los estados de la cola. No reordena.
export function filtrar(filas, { tanda = "", municipio = "", estado = "" } = {}) {
  return filas.filter(
    (f) =>
      (tanda === "" || f.tanda === tanda) &&
      (municipio === "" || f.municipio === municipio) &&
      (estado === "" || (estado === ESTADO_SOLO_PENDIENTES ? esPendiente(f) : f.estado === estado)),
  );
}

// Pendiente = sin decisión propia vigente, incluida la caducada (`esPendiente`).
export function contadorPorTanda(filas, tandas) {
  const porTanda = tandas.map((t) => {
    const suyas = filas.filter((f) => f.tanda === t.tanda);
    return { tanda: t.tanda, pendientes: suyas.filter(esPendiente).length, total: suyas.length };
  });
  return {
    porTanda,
    total: {
      pendientes: porTanda.reduce((s, t) => s + t.pendientes, 0),
      total: porTanda.reduce((s, t) => s + t.total, 0),
    },
  };
}

// Solo decisiones propias vigentes (aprobado o rechazado).
export function precisionPorTanda(filas, tandas) {
  return tandas.map((t) => {
    const suyas = filas.filter((f) => f.tanda === t.tanda);
    return {
      tanda: t.tanda,
      aprobados: suyas.filter((f) => f.estado === "aprobado").length,
      rechazados: suyas.filter((f) => f.estado === "rechazado").length,
    };
  });
}

// Estados que se ofrecen en el filtro: «en disputa» solo si alguna cola lo trae (quien desempata).
export function estadosOfrecidos(estados, filas) {
  return estados.filter((e) => e !== "en_disputa" || filas.some((f) => f.estado === "en_disputa"));
}

// Hash de texto (FNV-1a de 32 bits) y generador pequeño con semilla (mulberry32).
function hashTexto(texto) {
  let h = 0x811c9dc5;
  for (let i = 0; i < texto.length; i += 1) {
    h ^= texto.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

export function generador(semilla) {
  let a = hashTexto(String(semilla));
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// `n` tramos pendientes elegidos con el generador de la semilla, sin priorizar: misma semilla y
// mismas filas, misma muestra.
export function muestraAlAzar(filas, n, semilla) {
  const pendientes = [...filas].filter(esPendiente).sort((a, b) => a.orden - b.orden);
  const azar = generador(semilla);
  const k = Math.min(n, pendientes.length);
  for (let i = 0; i < k; i += 1) {
    const j = i + Math.floor(azar() * (pendientes.length - i));
    [pendientes[i], pendientes[j]] = [pendientes[j], pendientes[i]];
  }
  return pendientes.slice(0, k);
}

// `?muestra=<n>&semilla=<texto>` → { n, semilla } o `null` sin muestra. Sin semilla se genera una
// con `generarSemilla` (inyectable) para que se muestre y pueda repetirse. Un `n` no válido (no
// entero positivo o por encima del máximo) se ignora.
export function parametrosMuestra(busqueda, generarSemilla = () => Math.random().toString(36).slice(2, 10)) {
  const params = new URLSearchParams(busqueda ?? "");
  const crudo = params.get("muestra");
  if (crudo === null || !/^[1-9][0-9]{0,5}$/.test(crudo)) return null;
  const n = Number(crudo);
  if (n > MUESTRA_MAXIMA) return null;
  const dada = (params.get("semilla") ?? "").trim().slice(0, SEMILLA_MAXIMA);
  return { n, semilla: dada === "" ? generarSemilla() : dada };
}
