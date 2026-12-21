// Búsqueda de rechazos provisionales (historia #839, ADR 0156 §7). Puro: sin DOM; `pedir` se inyecta.
//
// Antes de #839, un tramo que no era un corte pero sí «trazado desplazado, transitable» se rechazaba
// con esa nota. La nota solo vive en R2 (a `curated/` llega un texto fijo), así que la única forma de
// encontrarlos es preguntar a `GET /api/mi-nota` por cada rechazo propio sin calificativo: esa ruta
// solo da la nota de quien pregunta (ADR 0089), nunca la de otra persona. La nota se evalúa y se
// descarta en el acto: no se devuelve, no se pinta y no se guarda en ningún sitio.

import { motivoDe, rutaMiNota } from "./pagina-decision.js";

export const ESQUEMA_NOTA = "mi_nota@1";
export const CONCURRENCIA = 3;

const sinTildes = (texto) => texto.normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();

// La nota es la del criterio provisional: contiene «desplazado» y «transitable», sin distinguir
// mayúsculas ni tildes.
export function esNotaProvisional(nota) {
  if (typeof nota !== "string") return false;
  const t = sinTildes(nota);
  return t.includes("desplazado") && t.includes("transitable");
}

// `ids`: los `candidate_id` de los rechazos propios sin calificativo (`rechazosSinCalificativo`).
// Devuelve `{ provisionales: Set, leidos, fallidos }`; como mucho `concurrencia` peticiones a la vez.
export async function buscarRechazosProvisionales({ pedir, municipio, ids, concurrencia = CONCURRENCIA }) {
  const provisionales = new Set();
  let leidos = 0;
  let fallidos = 0;
  const pendientes = [...ids];

  async function una(id) {
    let json = null;
    try {
      const respuesta = await pedir(rutaMiNota(municipio, id));
      json = respuesta?.ok ? await respuesta.json() : null;
    } catch {
      json = null;
    }
    const valida =
      json !== null && typeof json === "object" && json.esquema === ESQUEMA_NOTA && json.municipio === municipio && json.candidate_id === id;
    if (!valida) {
      fallidos += 1;
      return;
    }
    leidos += 1;
    const motivo = motivoDe(json, {
      esquema: ESQUEMA_NOTA,
      municipio,
      campoId: "candidate_id",
      campoHuella: "candidate_sha256",
      id,
      huella: null,
    });
    const sinCalificativo = !Object.hasOwn(json, "calificativos");
    if (json.decision === "rechazado" && sinCalificativo && motivo !== null && esNotaProvisional(motivo.nota)) provisionales.add(id);
  }

  async function trabajador() {
    while (pendientes.length > 0) await una(pendientes.shift());
  }
  const n = Math.max(1, Math.min(concurrencia, pendientes.length));
  await Promise.all(Array.from({ length: n }, trabajador));
  return { provisionales, leidos, fallidos };
}
