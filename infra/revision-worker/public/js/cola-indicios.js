// Cola de revisión de los indicios (historia #567, ADR 0107 §5 y §8). Une `indice.json` (en el orden
// del fichero publicado; solo pasan al final los de prioridad baja, #820) con `mis_decisiones_indicios@1` y da el estado de
// cada tramo PARA QUIEN MIRA. Puro: sin DOM, sin red. Solo usa las decisiones propias, la lista de
// tramos cerrados y, a quien puede desempatar, los tramos en disputa; nunca el contenido de
// decisiones ajenas.

import { CALIFICATIVOS_INDICIOS, CALIFICATIVOS_INFORMATIVOS, TEXTOS, TEXTOS_GRUPOS, TEXTOS_INDICIOS } from "./config.js";
import { claveGrupo, estadoDeGrupo } from "./grupos.js";
import { metrosTexto } from "./paquete.js";
import { enlaceFichaIndicio, TRAMO_RE } from "./paquete-indicio.js";

// Los estados de la cola de candidatos sin «dudoso»: los indicios solo se aprueban o se rechazan.
export const ESTADOS_INDICIOS = Object.freeze([
  "pendiente",
  "aprobado",
  "rechazado",
  "caducada",
  "completo",
  "en_disputa",
]);

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);

// `mis_decisiones_indicios@1` tal como la da la API; `null` si no vale. Devuelve la misma forma que
// `validarMisDecisiones` de los candidatos (`propias`, `cerrados`, `disputas`), con `tramo_id`.
export function validarMisDecisionesIndicios(json, municipio) {
  try {
    if (!esObjeto(json) || json.esquema !== "mis_decisiones_indicios@1" || json.municipio !== municipio) return null;
    if (!Array.isArray(json.decisiones) || !Array.isArray(json.cerrados)) return null;
    const propias = new Map();
    for (const d of json.decisiones) {
      if (!esObjeto(d) || typeof d.tramo_id !== "string" || !TRAMO_RE.test(d.tramo_id)) return null;
      if (!["aprobado", "rechazado"].includes(d.decision)) return null;
      if (typeof d.decidido_en !== "string" || typeof d.vigente !== "boolean") return null;
      // #760: `calificativos` solo llega si la decisión los tiene, de la lista cerrada.
      const calificativos = Object.hasOwn(d, "calificativos") ? d.calificativos : [];
      if (!Array.isArray(calificativos) || !calificativos.every((c) => CALIFICATIVOS_INDICIOS.includes(c))) return null;
      propias.set(d.tramo_id, {
        decision: d.decision,
        decidido_en: d.decidido_en,
        vigente: d.vigente,
        tramo_sha256: typeof d.tramo_sha256 === "string" ? d.tramo_sha256 : null,
        calificativos: [...calificativos],
      });
    }
    if (!json.cerrados.every((c) => typeof c === "string" && TRAMO_RE.test(c))) return null;
    let disputas = null;
    if (Object.hasOwn(json, "disputas")) {
      if (!Array.isArray(json.disputas)) return null;
      disputas = new Map();
      for (const d of json.disputas) {
        if (!esObjeto(d) || typeof d.tramo_id !== "string" || !TRAMO_RE.test(d.tramo_id)) return null;
        if (!Array.isArray(d.decisiones)) return null;
        const decisiones = [];
        for (const e of d.decisiones) {
          if (!esObjeto(e) || typeof e.revisora !== "string" || typeof e.decidido_en !== "string") return null;
          if (!["aprobado", "rechazado"].includes(e.decision)) return null;
          decisiones.push({ revisora: e.revisora, decision: e.decision, decidido_en: e.decidido_en });
        }
        disputas.set(d.tramo_id, decisiones);
      }
    }
    // #1026: `conflictos_grupo` solo llega a quien desempata y con grupos; si está, se guarda el
    // conjunto de pares en conflicto (`claveGrupo`). Sin la clave, el resultado es el de siempre.
    if (Object.hasOwn(json, "conflictos_grupo")) {
      if (!Array.isArray(json.conflictos_grupo)) return null;
      const conflictosGrupo = new Set();
      for (const g of json.conflictos_grupo) {
        if (!esObjeto(g) || !Array.isArray(g.tramos) || g.tramos.length !== 2) return null;
        if (!g.tramos.every((t) => typeof t === "string" && TRAMO_RE.test(t))) return null;
        conflictosGrupo.add(claveGrupo(g.tramos[0], g.tramos[1]));
      }
      return { propias, cerrados: new Set(json.cerrados), disputas, conflictosGrupo };
    }
    return { propias, cerrados: new Set(json.cerrados), disputas };
  } catch {
    return null;
  }
}

// Estado de un tramo para quien mira: su última decisión vigente > caducada > en disputa >
// completo > pendiente (la misma precedencia que la cola de candidatos).
export function estadoDeIndicio(tramo, mis) {
  const propia = mis.propias.get(tramo);
  if (propia !== undefined) return propia.vigente ? propia.decision : "caducada";
  if (mis.disputas?.has(tramo)) return "en_disputa";
  if (mis.cerrados.has(tramo)) return "completo";
  return "pendiente";
}

function rotuloDe(c) {
  if (c.estado_tramo === "con_eje" && typeof c.rotulo === "string") return c.rotulo;
  return TEXTOS_INDICIOS.sin_eje_cola;
}

// `indice` ya validado; `mis` es lo que devuelve `validarMisDecisionesIndicios` o `null` (la API no
// respondió: los estados no se conocen y se dice, no se inventan).
// `cauces` (#1010): el mapa de `tramosCruceCauce` o `null` (sin señal: el orden de siempre).
// `grupos` (#1026): el mapa de `validarGrupos` o `null`. Con grupos, la fila del tramo corto
// desaparece y la del largo es la fila del grupo (`grupo`, `incompleto`), con el estado de grupo.
export function modeloColaIndicios(indice, mis, cauces = null, grupos = null) {
  const conteo = Object.fromEntries([...ESTADOS_INDICIOS, "conflicto"].map((e) => [e, 0]));
  const filasPublicadas = indice.indicios.flatMap((c, i) => {
    const g = grupos?.get(c.tramo_id) ?? null;
    if (g !== null && g.rol === "corto") return [];
    const ids = g === null ? [c.tramo_id] : [c.tramo_id, g.otro];
    const deGrupo = g === null || mis === null ? null : estadoDeGrupo(ids, mis);
    const estado = mis === null ? null : deGrupo === null ? estadoDeIndicio(c.tramo_id, mis) : deGrupo.estado;
    if (estado !== null) conteo[estado] += 1;
    // Calificativo vigente (#760, CA20): solo el de una aprobación propia vigente.
    const propia = mis?.propias.get(c.tramo_id);
    let calificativos = estado === "aprobado" && propia ? propia.calificativos : [];
    if (g !== null) {
      // Un grupo aprobado lleva los calificativos vigentes de sus dos tramos, sin repetir.
      const vigentes = ids.map((id) => mis?.propias.get(id)).filter((p) => p?.vigente === true);
      calificativos = estado === "aprobado" ? [...new Set(vigentes.flatMap((p) => p.calificativos))] : [];
    }
    const estadoTexto =
      estado === null
        ? TEXTOS.estadoNoDisponible
        : estado === "conflicto"
          ? TEXTOS_GRUPOS.estado_conflicto
          : deGrupo?.incompleto === true
            ? `${TEXTOS.estados[estado]} · ${TEXTOS_GRUPOS.incompleto_fila}`
            : TEXTOS.estados[estado];
    return [{
      posicion: i + 1,
      tramo: c.tramo_id,
      enlace: enlaceFichaIndicio(indice.municipio, c.tramo_id),
      rotulo: rotuloDe(c),
      tipo: c.tipo,
      confianza: c.confianza,
      longitud: c.longitud_m === null ? "—" : metrosTexto(c.longitud_m),
      muyCorto: c.muy_corto === true,
      estado,
      estadoTexto,
      calificativos,
      centro: c.centro ?? null,
      // Un grupo es de cruce de cauce si lo es cualquiera de sus tramos; el tipo, el del primero
      // que lo tenga, empezando por el largo (#1026).
      cruceCauce: cauces !== null && ids.some((id) => cauces.has(id)),
      tipoCauce: ids.map((id) => cauces?.get(id)?.tipo).find((t) => t !== undefined) ?? null,
      ...(g === null ? {} : { grupo: { otro: g.otro, fuentes: 2 }, incompleto: deGrupo?.incompleto === true }),
    }];
  });
  // #820: los tramos con un calificativo informativo vigente van al final; el resto conserva el orden
  // publicado (partición estable). `posicion` sigue siendo la del fichero publicado.
  const informativo = (f) => f.calificativos.some((c) => CALIFICATIVOS_INFORMATIVOS.includes(c));
  // #1010: tres grupos estables: el resto, los de cruce de cauce y los informativos (un tramo de los
  // dos va con los informativos).
  const filas = [
    ...filasPublicadas.filter((f) => !informativo(f) && !f.cruceCauce),
    ...filasPublicadas.filter((f) => !informativo(f) && f.cruceCauce),
    ...filasPublicadas.filter(informativo),
  ];
  // «en disputa» solo lo ve quien desempata (la API da `disputas` solo a esa persona).
  const mostrados = mis === null || mis.disputas === null ? ESTADOS_INDICIOS.filter((e) => e !== "en_disputa") : ESTADOS_INDICIOS;
  const ids = new Set(indice.indicios.map((c) => c.tramo_id));
  const huerfanas = mis === null ? 0 : [...mis.propias.keys()].filter((id) => !ids.has(id)).length;
  return {
    municipio: indice.municipio,
    huerfanas,
    nombreMunicipio: indice.nombre_municipio,
    decisionesDisponibles: mis !== null,
    filas,
    conCruceCauce: filas.filter((f) => f.cruceCauce).length,
    conCalificativo: filas.filter((f) => f.calificativos.length > 0).length,
    resumen: [
      ...mostrados.map((estado) => ({ estado, texto: TEXTOS.estados[estado], n: conteo[estado] })),
      // «En conflicto» solo aparece si hay grupos (#1026).
      ...(grupos === null ? [] : [{ estado: "conflicto", texto: TEXTOS_GRUPOS.estado_conflicto, corto: TEXTOS_GRUPOS.estado_conflicto_corto, n: conteo.conflicto }]),
    ],
  };
}
