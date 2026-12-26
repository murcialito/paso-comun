// API de decisiones del backoffice (historia #463, ADR 0078 §4 y §5, ADR 0089).
//
// Rutas: POST /api/decisiones, GET /api/mis-decisiones, GET /api/mi-nota (#760) y
// GET /api/exportar, y sus hermanas de indicios (historia #564) bajo /api/indicios/…, con su
// propia colección (prefijo de R2, índice y esquemas; `colecciones.js`). Solo lee ASSETS (el
// índice de paquetes desplegado) y el bucket DECISIONES; ninguna otra llamada a red. Cada petición
// gasta como mucho OPERACIONES_MAX operaciones de R2/ASSETS. Los errores llevan un código fijo;
// nunca repiten el cuerpo, la nota ni el alias de otra persona.

import {
  MAX_CUERPO,
  MAX_TRASLADOS,
  MAX_TRASLADOS_TANDA,
  claveDecision,
  conTraslados,
  copiasDeTanda,
  decisivas,
  entradaDe,
  esIne,
  momento,
  notaProblema,
  otrasVigentes,
  puedeDecidir,
  puerta,
  resolverExportacion,
  ultimasPorPersona,
  validarCuerpo,
  validarCuerpoGrupo,
  validarTraslados,
  validarTrasladosTanda,
  enDisputa,
  esDesempatadora,
} from "./decisiones.js";
import { CANDIDATOS, EXIGIR_MOTIVO_RECHAZO_INDICIOS, FRANJAS, INDICIOS } from "./colecciones.js";
import {
  COLECCIONES_CAMPO,
  PREFIJO_CAMPO,
  claveCampo,
  conTrasladosCampo,
  copiasDeTandaEfectivas,
  sinSustituidasPorCopia,
  entradaCampoDe,
  ultimosPorPersonaYElemento,
  validarCuerpoCampo,
} from "./campo.js";
import { MAX_GRUPOS, conflictosDeGrupo, validarGrupos } from "./grupos.js";
import { json, vacia } from "./respuestas.js";
import { tieneRol } from "./revisoras.js";

export const OPERACIONES_MAX = 20;
const PAGINA = 1000;

const SIN_TRASLADOS = Object.freeze({ decisiones: new Map(), campo: new Map(), raices: new Set() });

const error = (estado, codigo, extra = {}) => json(estado, { error: codigo }, extra);

class Presupuesto extends Error {}

function hex(bytes) {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

// Lee el cuerpo sin pasar de `max` bytes. `null` si lo supera.
async function leerCuerpo(request, max) {
  const declarado = request.headers.get("Content-Length");
  if (declarado !== null && Number(declarado) > max) return null;
  if (request.body === null) return new Uint8Array(0);
  const lector = request.body.getReader();
  const trozos = [];
  let total = 0;
  for (;;) {
    const { done, value } = await lector.read();
    if (done) break;
    total += value.byteLength;
    if (total > max) {
      await lector.cancel();
      return null;
    }
    trozos.push(value);
  }
  const todo = new Uint8Array(total);
  let pos = 0;
  for (const t of trozos) {
    todo.set(t, pos);
    pos += t.byteLength;
  }
  return todo;
}

const tipoJson = (request) =>
  (request.headers.get("Content-Type") ?? "").split(";")[0].trim().toLowerCase() === "application/json";

// `exigirMotivoRechazo` (#1047): el interruptor de «motivo obligatorio al rechazar un indicio»; por
// defecto, la constante de `colecciones.js`. Los tests lo encienden sin tocar la constante.
export function crearApi({ ahoraMs, aleatorio, exigirMotivoRechazo = EXIGIR_MOTIVO_RECHAZO_INDICIOS }) {
  return async function manejarApi(request, env, revisora) {
    const url = new URL(request.url);
    const ruta = url.pathname;
    const metodo = request.method;
    let gastadas = 0;
    const gastar = () => {
      gastadas += 1;
      if (gastadas > OPERACIONES_MAX) throw new Presupuesto();
    };

    // Índice desplegado de la colección: Map<id, sha> o `null` si no hay índice válido. Con
    // `col.campoOrigenes` (indicios, #759), el mapa lleva además `origenes`: Map<tramo_id de
    // origen, sha de origen> de las entradas unidas que lo traen.
    async function indice(col, ine) {
      gastar();
      const r = await env.ASSETS.fetch(new Request(url.origin + col.rutaIndice(ine)));
      if (r.status !== 200) return null;
      let doc;
      try {
        doc = JSON.parse(await r.text());
      } catch {
        return null;
      }
      if (doc?.esquema !== col.esquemaIndice || !Array.isArray(doc[col.listaIndice])) return null;
      const mapa = new Map();
      const origenes = new Map();
      for (const c of doc[col.listaIndice]) {
        if (typeof c?.[col.campoId] === "string" && typeof c?.[col.campoHuella] === "string") {
          mapa.set(c[col.campoId], c[col.campoHuella]);
          const lista = col.campoOrigenes ? c[col.campoOrigenes] : undefined;
          if (Array.isArray(lista)) {
            for (const o of lista) {
              if (typeof o?.[col.campoId] === "string" && typeof o?.[col.campoHuella] === "string") {
                origenes.set(o[col.campoId], o[col.campoHuella]);
              }
            }
          }
        }
      }
      if (col.campoOrigenes) mapa.origenes = origenes;
      return mapa;
    }

    // Historia #943 (ADR 0164): copias que `curated/` lleva al elemento actual, del fichero que deja
    // el armado en `/traslados/`. Un `gastar()` y un `ASSETS.fetch`. `null` si no hay fichero o si
    // no vale entero (esquema, municipio, colección, claves, formas, tope de bytes).
    async function trasladosFichero(col, ine) {
      gastar();
      const r = await env.ASSETS.fetch(new Request(url.origin + col.rutaTraslados(ine)));
      if (r.status !== 200) return null;
      const texto = await r.text();
      if (texto.length > MAX_TRASLADOS || new TextEncoder().encode(texto).length > MAX_TRASLADOS) return null;
      let doc;
      try {
        doc = JSON.parse(texto);
      } catch {
        return null;
      }
      return validarTraslados(doc, col, ine);
    }

    // Historia #1045 (ADR 0175): copias de una tanda en revisión, construidas al leer con las
    // decisiones de R2 sobre el id de origen y el mapa `traslados_tanda@1`. `alcance`: `huellas`
    // (el índice ya leído, o se lee aquí solo si el mapa existe); `entradas` y `registros` (todo lo
    // listado del municipio) o `ids` (los destinos de un elemento o un grupo: se lista el prefijo
    // de cada origen de su par, un `gastar()` por página). Sin mapa o si no vale, `SIN_TRASLADOS`.
    async function trasladosTanda(col, ine, alcance) {
      gastar();
      const r = await env.ASSETS.fetch(new Request(url.origin + col.rutaTrasladosTanda(ine)));
      if (r.status !== 200) return SIN_TRASLADOS;
      const texto = await r.text();
      if (texto.length > MAX_TRASLADOS_TANDA || new TextEncoder().encode(texto).length > MAX_TRASLADOS_TANDA) return SIN_TRASLADOS;
      let doc;
      try {
        doc = JSON.parse(texto);
      } catch {
        return SIN_TRASLADOS;
      }
      const huellas = alcance.huellas ?? (await indice(col, ine));
      if (huellas === null) return SIN_TRASLADOS;
      const mapa = validarTrasladosTanda(doc, ine, huellas);
      if (mapa === null) return SIN_TRASLADOS;
      let entradas = alcance.entradas;
      if (entradas === undefined) {
        entradas = [];
        const vistos = new Set();
        for (const id of alcance.ids ?? []) {
          for (const o of mapa.pares.get(id)?.origenes ?? []) {
            if (vistos.has(o.id)) continue;
            vistos.add(o.id);
            entradas.push(...(await listar(col, `${col.prefijo}/${ine}/${o.id}/`)));
          }
        }
      }
      let campoPorId;
      if (alcance.registros !== undefined) {
        campoPorId = new Map();
        for (const e of ultimosPorPersonaYElemento(alcance.registros)) {
          if (e.coleccion !== "indicios") continue;
          const k = `indicios|${e.id}`;
          if (!campoPorId.has(k)) campoPorId.set(k, new Map());
          campoPorId.get(k).set(e.alias.toLowerCase(), e);
        }
      }
      return { ...copiasDeTanda(mapa, ine, ultimasPorPersona(entradas), campoPorId), huellas, tanda: true };
    }

    // Copias de un elemento actual: primero el `traslados_backoffice@1` del armado; si no vale,
    // el mapa de tanda (solo indicios). Sin ninguno, sale vacío: como sin traslados.
    async function traslados(col, ine, alcance = {}) {
      if (col.rutaTraslados === undefined) return SIN_TRASLADOS;
      const propios = await trasladosFichero(col, ine);
      if (propios !== null) return propios;
      if (col.rutaTrasladosTanda === undefined) return SIN_TRASLADOS;
      return trasladosTanda(col, ine, alcance);
    }

    // Historia #1025: `grupos.json` del municipio, validado contra el índice (`huellas`). Un `gastar()`
    // y un `ASSETS.fetch`. `null` si no hay fichero o no vale entero (como sin grupos).
    async function grupos(col, ine, huellas) {
      if (col.rutaGrupos === undefined) return null;
      gastar();
      const r = await env.ASSETS.fetch(new Request(url.origin + col.rutaGrupos(ine)));
      if (r.status !== 200) return null;
      const texto = await r.text();
      if (texto.length > MAX_GRUPOS || new TextEncoder().encode(texto).length > MAX_GRUPOS) return null;
      let doc;
      try {
        doc = JSON.parse(texto);
      } catch {
        return null;
      }
      return validarGrupos(doc, ine, huellas);
    }

    // Todas las decisiones bajo un prefijo, por páginas de R2 (con los metadatos, sin `get`).
    async function listar(col, prefijo) {
      const entradas = [];
      let cursor;
      for (;;) {
        gastar();
        const pagina = await env.DECISIONES.list({
          prefix: prefijo,
          limit: PAGINA,
          cursor,
          include: ["customMetadata"],
        });
        for (const objeto of pagina.objects) {
          const e = entradaDe(objeto, col);
          if (e !== null) entradas.push(e);
        }
        if (!pagina.truncated) return entradas;
        cursor = pagina.cursor;
      }
    }

    // --- POST /api/decisiones --------------------------------------------------------------
    async function decidir(col) {
      if (!puedeDecidir(revisora)) return error(403, "sin_permiso");
      if (!tipoJson(request)) return error(415, "tipo_no_admitido");
      if (request.headers.get("Origin") !== url.origin) return error(403, "origen_no_admitido");
      const bytes = await leerCuerpo(request, MAX_CUERPO);
      if (bytes === null) return error(413, "cuerpo_demasiado_grande");
      let obj;
      try {
        obj = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
      } catch {
        return error(400, "peticion_no_valida");
      }
      const v = validarCuerpo(obj, col);
      if (v === null) return error(400, "peticion_no_valida");

      const tieneNota = v.nota !== undefined;
      if (tieneNota && notaProblema(v.nota) !== null) return error(422, "nota_no_valida");
      if (v.decision === "rechazado" && !tieneNota) return error(422, "nota_no_valida");
      // #1047: con el interruptor, rechazar un indicio exige un motivo de la lista cerrada.
      if (exigirMotivoRechazo === true && col.motivosRechazo !== undefined && v.decision === "rechazado" && v.motivo === undefined) {
        return error(422, "motivo_obligatorio");
      }

      const huellas = await indice(col, v.municipio);
      if (huellas === null) return error(404, "municipio_desconocido");
      if (huellas.get(v.id) !== v.sha) return error(409, "huella_caducada");

      const tr = await traslados(col, v.municipio, { huellas, ids: [v.id] });
      const previas = await listar(col, `${col.prefijo}/${v.municipio}/${v.id}/`);
      const personas = conTraslados(ultimasPorPersona(previas).get(v.id), tr.decisiones.get(v.id), v.sha);
      const { cerrado, desempate } = puerta(otrasVigentes(personas, revisora, v.sha), revisora);
      if (cerrado) return error(409, "revision_completa");
      if (desempate && v.decision !== "dudoso" && !tieneNota) return error(422, "nota_no_valida");

      const { iso, compacto } = momento(ahoraMs());
      const decisionId = hex(aleatorio(8));
      const documento = {
        esquema: col.esquemaDecision,
        decision_id: decisionId,
        municipio: v.municipio,
        [col.campoId]: v.id,
        [col.campoHuella]: v.sha,
        decision: v.decision,
        revisora: revisora.alias,
        decidido_en: iso,
      };
      if (tieneNota) documento.nota = v.nota;
      if (v.calificativos !== undefined) documento.calificativos = v.calificativos;
      if (v.motivo !== undefined) documento.motivo = v.motivo;
      const metadatos = { decision: v.decision, sha: v.sha, nota: tieneNota ? "1" : "0" };
      if (v.calificativos !== undefined) metadatos.calificativos = v.calificativos.join(",");
      if (v.motivo !== undefined) metadatos.motivo = v.motivo;
      gastar();
      const guardado = await env.DECISIONES.put(
        claveDecision(
          {
            municipio: v.municipio,
            candidato: v.id,
            alias: revisora.alias,
            compacto,
            decisionId,
          },
          col,
        ),
        JSON.stringify(documento),
        {
          onlyIf: { etagDoesNotMatch: "*" },
          httpMetadata: { contentType: "application/json" },
          customMetadata: metadatos,
        },
      );
      if (guardado === null || guardado === undefined) return error(409, "conflicto");
      return json(201, { decision_id: decisionId, decidido_en: iso });
    }

    // --- POST /api/indicios/decisiones-grupo (historia #1025, ADR de #1018 §3) -------------------
    // Una decisión sobre un grupo de dos tramos se guarda como dos decisiones ordinarias, una por
    // tramo. Todo se comprueba antes del primer `put`: grupo desplegado, las dos huellas y la puerta
    // de cada tramo. Un tramo cerrado para quien decide se salta. Si el segundo `put` falla, el
    // primero queda y la cola enseña el grupo «en 1 de 2» para repetirlo (503).
    async function decidirGrupo(col) {
      if (!puedeDecidir(revisora)) return error(403, "sin_permiso");
      if (!tipoJson(request)) return error(415, "tipo_no_admitido");
      if (request.headers.get("Origin") !== url.origin) return error(403, "origen_no_admitido");
      const bytes = await leerCuerpo(request, MAX_CUERPO);
      if (bytes === null) return error(413, "cuerpo_demasiado_grande");
      let obj;
      try {
        obj = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
      } catch {
        return error(400, "peticion_no_valida");
      }
      const v = validarCuerpoGrupo(obj, col);
      if (v === null) return error(400, "peticion_no_valida");

      const tieneNota = v.nota !== undefined;
      if (tieneNota && notaProblema(v.nota) !== null) return error(422, "nota_no_valida");
      if (v.decision === "rechazado" && !tieneNota) return error(422, "nota_no_valida");

      const huellas = await indice(col, v.municipio);
      if (huellas === null) return error(404, "municipio_desconocido");
      const g = await grupos(col, v.municipio, huellas);
      const [a, b] = v.tramos;
      if (g === null || g.get(a.id)?.otro !== b.id) return error(409, "grupo_desconocido");
      if (huellas.get(a.id) !== a.sha || huellas.get(b.id) !== b.sha) return error(409, "huella_caducada");

      const tr = await traslados(col, v.municipio, { huellas, ids: [a.id, b.id] });
      const abiertos = [];
      const saltados = [];
      let desempate = false;
      for (const t of v.tramos) {
        const previas = await listar(col, `${col.prefijo}/${v.municipio}/${t.id}/`);
        const personas = conTraslados(ultimasPorPersona(previas).get(t.id), tr.decisiones.get(t.id), t.sha);
        const p = puerta(otrasVigentes(personas, revisora, t.sha), revisora);
        if (p.cerrado) saltados.push(t.id);
        else {
          abiertos.push(t);
          desempate = desempate || p.desempate;
        }
      }
      if (abiertos.length === 0) return error(409, "revision_completa");
      if (desempate && v.decision !== "dudoso" && !tieneNota) return error(422, "nota_no_valida");

      const { iso, compacto } = momento(ahoraMs());
      const metadatos = { decision: v.decision, sha: "", nota: tieneNota ? "1" : "0" };
      if (v.calificativos !== undefined) metadatos.calificativos = v.calificativos.join(",");
      const escritos = [];
      for (const t of abiertos) {
        const decisionId = hex(aleatorio(8));
        const documento = {
          esquema: col.esquemaDecision,
          decision_id: decisionId,
          municipio: v.municipio,
          [col.campoId]: t.id,
          [col.campoHuella]: t.sha,
          decision: v.decision,
          revisora: revisora.alias,
          decidido_en: iso,
        };
        if (tieneNota) documento.nota = v.nota;
        if (v.calificativos !== undefined) documento.calificativos = v.calificativos;
        gastar();
        const guardado = await env.DECISIONES.put(
          claveDecision({ municipio: v.municipio, candidato: t.id, alias: revisora.alias, compacto, decisionId }, col),
          JSON.stringify(documento),
          {
            onlyIf: { etagDoesNotMatch: "*" },
            httpMetadata: { contentType: "application/json" },
            customMetadata: { ...metadatos, sha: t.sha },
          },
        );
        if (guardado === null || guardado === undefined) {
          // Nada escrito aún: es un conflicto de clave como en `decidir`. Con algo ya escrito, 503.
          if (escritos.length === 0) return error(409, "conflicto");
          throw new Error("escritura a medias");
        }
        escritos.push(t.id);
      }
      return json(201, { decidido_en: iso, tramos: escritos, saltados });
    }

    function municipioDe(admiteRaices = false) {
      // Historia #1078: `raices_tanda` solo lo admiten las exportaciones.
      const claves = [...url.searchParams.keys()].filter((k) => !(k === "raices_tanda" && admiteRaices && url.searchParams.getAll(k).length === 1));
      const ine = url.searchParams.get("municipio");
      if (claves.length !== 1 || !esIne(ine) || url.searchParams.getAll("municipio").length !== 1) return null;
      return ine;
    }

    // --- GET /api/mis-decisiones -----------------------------------------------------------
    async function misDecisiones(col) {
      if (!puedeDecidir(revisora)) return error(403, "sin_permiso");
      const ine = municipioDe();
      if (ine === null) return error(400, "peticion_no_valida");
      const huellas = await indice(col, ine);
      if (huellas === null) return error(404, "municipio_desconocido");
      const entradas = await listar(col, `${col.prefijo}/${ine}/`);
      const tr = await traslados(col, ine, { huellas, entradas });
      const porCandidato = ultimasPorPersona(entradas);
      const yo = revisora.alias.toLowerCase();
      const propias = [];
      const cerrados = [];
      const disputas = [];
      const desempatadora = esDesempatadora(revisora);
      const ids = [...new Set([...porCandidato.keys(), ...tr.decisiones.keys()])].sort((a, b) => (a < b ? -1 : 1));
      for (const candidato of ids) {
        const personas = conTraslados(porCandidato.get(candidato), tr.decisiones.get(candidato), huellas.get(candidato));
        let mia = personas.get(yo);
        // La decisión raíz de una copia mía no sale como propia sobre el id de origen (no es huérfana).
        if (
          mia !== undefined &&
          mia.trasladada !== true &&
          tr.raices.has(`${candidato}|${yo}|${mia.decidido_en}`) &&
          !tr.decisiones.get(candidato)?.has(yo)
        ) {
          mia = undefined;
        }
        if (mia !== undefined) {
          const propia = {
            [col.campoId]: candidato,
            [col.campoHuella]: mia.sha,
            decision: mia.decision,
            decidido_en: mia.decidido_en,
            vigente: huellas.get(candidato) === mia.sha,
          };
          if (mia.calificativos !== undefined) propia.calificativos = mia.calificativos;
          if (mia.motivo !== undefined) propia.motivo = mia.motivo;
          propias.push(propia);
        }
        const sha = huellas.get(candidato);
        if (sha === undefined) continue;
        const otras = otrasVigentes(personas, revisora, sha);
        if (puerta(otras, revisora).cerrado) cerrados.push(candidato);
        if (desempatadora && enDisputa(otras)) {
          disputas.push({
            [col.campoId]: candidato,
            [col.campoHuella]: sha,
            decisiones: otras.map((e) => ({ revisora: e.alias, decision: e.decision, decidido_en: e.decidido_en })),
          });
        }
      }
      const cuerpo = { esquema: col.esquemaMis, municipio: ine, decisiones: propias, cerrados };
      if (desempatadora) cuerpo.disputas = disputas;
      if (desempatadora) {
        // Historia #1025: grupos de dos tramos con decisiones vigentes que se contradicen. Solo para
        // quien desempata y solo con un `grupos.json` válido; para el resto, la respuesta no cambia.
        const g = await grupos(col, ine, huellas);
        if (g !== null) {
          cuerpo.conflictos_grupo = conflictosDeGrupo(g, huellas, (id) =>
            conTraslados(porCandidato.get(id), tr.decisiones.get(id), huellas.get(id)),
          );
        }
      }
      return json(200, cuerpo);
    }

    // --- GET /api/mi-nota y /api/indicios/mi-nota (historia #760, ADR 0134 §3) -------------
    // Solo la última decisión de quien pregunta sobre un caso, con su nota si la tiene. Una lista
    // del prefijo del caso y, si hay nota, un `get` de ese objeto. Nunca la de otra persona
    // (ADR 0089). `vigente` no se calcula: el front compara la huella con la de su paquete.
    async function miNota(col) {
      if (!puedeDecidir(revisora)) return error(403, "sin_permiso");
      const p = url.searchParams;
      const ine = p.get("municipio");
      const id = p.get(col.campoId);
      const claves = [...p.keys()];
      if (
        claves.length !== 2 ||
        p.getAll("municipio").length !== 1 ||
        p.getAll(col.campoId).length !== 1 ||
        !esIne(ine) ||
        typeof id !== "string" ||
        !col.idRe.test(id)
      ) {
        return error(400, "peticion_no_valida");
      }
      const base = { esquema: col.esquemaNota, municipio: ine, [col.campoId]: id };
      const yo = revisora.alias.toLowerCase();
      const tr = await traslados(col, ine, { ids: [id] });
      const copia = tr.decisiones.get(id);
      const entradas = await listar(col, `${col.prefijo}/${ine}/${id}/`);
      // Con una copia mía hace falta la huella del índice para el desempate entre ella y una directa.
      const sha = copia?.has(yo) ? (tr.huellas ?? (await indice(col, ine)))?.get(id) : undefined;
      const mia = conTraslados(ultimasPorPersona(entradas).get(id), copia, sha)?.get(yo);
      if (mia === undefined) return json(200, { ...base, decision: null, nota: null });
      // La nota de una copia vive en su decisión raíz de R2 (`origen.id`, mismo alias, instante y decisión).
      let fuente = mia;
      if (mia.trasladada === true) {
        const deOrigen = mia.origen.id === id ? entradas : await listar(col, `${col.prefijo}/${ine}/${mia.origen.id}/`);
        fuente =
          deOrigen.find(
            (e) =>
              e.candidato === mia.origen.id &&
              e.alias.toLowerCase() === yo &&
              e.decidido_en === mia.decidido_en &&
              e.decision === mia.decision,
          ) ?? null;
      }
      let nota = null;
      if (fuente?.nota) {
        gastar();
        const objeto = await env.DECISIONES.get(fuente.clave);
        if (objeto === null || objeto === undefined) return error(503, "no_disponible");
        const doc = JSON.parse(await objeto.text());
        if (
          !col.esquemasDecisionLeidos.includes(doc?.esquema) ||
          typeof doc.revisora !== "string" ||
          doc.revisora.toLowerCase() !== revisora.alias.toLowerCase() ||
          notaProblema(doc.nota) !== null
        ) {
          return error(503, "no_disponible");
        }
        nota = doc.nota;
      }
      const cuerpo = {
        ...base,
        [col.campoHuella]: mia.sha,
        decision: mia.decision,
        decidido_en: mia.decidido_en,
        nota,
      };
      if (mia.calificativos !== undefined) cuerpo.calificativos = mia.calificativos;
      if (mia.motivo !== undefined) cuerpo.motivo = mia.motivo;
      return json(200, cuerpo);
    }

    // --- GET /api/exportar -----------------------------------------------------------------
    async function exportar(col) {
      if (!tieneRol(revisora, "exportar")) return error(403, "sin_permiso");
      const ine = municipioDe(true);
      if (ine === null) return error(400, "peticion_no_valida");
      const huellas = await indice(col, ine);
      if (huellas === null) return error(404, "municipio_desconocido");
      // Historia #944 (ADR 0164): se resuelve con las efectivas (directas y copias trasladadas) pero
      // solo se emiten las directas; las copias ya están en `curated/` por el traslado.
      const entradas = await listar(col, `${col.prefijo}/${ine}/`);
      const tr = await traslados(col, ine, { huellas, entradas });
      const raices = url.searchParams.get("raices_tanda") === "1" && tr.tanda === true;
      const doble = env.REVISION_DOBLE === "1";
      const no = Object.fromEntries(col.motivos.map((m) => [m, 0]));
      const salen = [];
      // Historia #1078: elementos fuera del índice (con `raices_tanda=1`) y raíces ya emitidas.
      const sinIndice = [];
      const emitidas = new Set();
      const porCandidato = ultimasPorPersona(entradas);
      const ids = [...new Set([...porCandidato.keys(), ...tr.decisiones.keys()])].sort((a, b) => (a < b ? -1 : 1));
      const candidatos = ids.map((id) => [id, conTraslados(porCandidato.get(id), tr.decisiones.get(id), huellas.get(id))]);
      for (const [candidato, personas] of candidatos) {
        // Todas sus decisiones efectivas son copias: nada que exportar ni que contar (salvo que se
        // pidan las raíces de tanda: se resuelve, y lo que no resuelve ni se cuenta).
        const efectivas = decisivas(personas);
        const soloCopias = efectivas.length > 0 && efectivas.every((e) => e.trasladada === true);
        if (soloCopias && !raices) continue;
        let r = resolverExportacion(personas, huellas.get(candidato), doble);
        // Historia #759 (ADR 0133 §6): un rechazo sobre un tramo de origen de un tramo unido, con
        // su huella de origen, se exporta con ella. Nunca una aprobación.
        const origen = huellas.origenes?.get(candidato);
        if (r.salen === undefined && origen !== undefined && (r.motivo === "fuera_del_indice" || r.motivo === "huella_caducada")) {
          const otra = resolverExportacion(personas, origen, doble);
          if (otra.salen !== undefined && otra.salen.every((e) => e.decision === "rechazado")) r = otra;
        }
        if (r.salen === undefined) {
          if (r.motivo === "fuera_del_indice" && raices) sinIndice.push(personas);
          else if (r.motivo !== null && !soloCopias) no[r.motivo] += 1;
          continue;
        }
        const directas = r.salen.filter((e) => e.trasladada !== true);
        // Historia #1078: la raíz de cada copia de tanda efectiva, con su id y su huella de origen.
        const deRaiz = raices ? r.salen.filter((e) => e.trasladada === true && e.deTanda === true) : [];
        for (const e of [...directas, ...deRaiz]) {
          const raiz = e.trasladada === true;
          if (raiz) emitidas.add(`${e.origen.id}|${e.alias.toLowerCase()}|${e.decidido_en}`);
          const sale = {
            [col.campoId]: raiz ? e.origen.id : candidato,
            [col.campoHuella]: raiz ? e.origen.sha : e.sha,
            decision: e.decision,
            revisora: e.alias,
            decidido_en: e.decidido_en,
            decision_id: raiz ? e.origen.decision_id : e.decision_id,
            modalidad: r.modalidad,
          };
          if (e.calificativos !== undefined) sale.calificativos = e.calificativos;
          if (e.motivo !== undefined) sale.motivo = e.motivo;
          salen.push(sale);
        }
      }
      // Un elemento fuera del índice cuenta como siempre salvo que todas sus decisiones sean raíces ya emitidas.
      for (const personas of sinIndice) {
        if (!decisivas(personas).every((e) => emitidas.has(`${e.candidato}|${e.alias.toLowerCase()}|${e.decidido_en}`))) no.fuera_del_indice += 1;
      }
      return json(200, {
        esquema: col.esquemaExportacion,
        municipio: ine,
        exportado_en: momento(ahoraMs()).iso,
        regimen: doble ? "doble" : "transicion",
        decisiones: salen,
        resumen: {
          [col.resumenConDecisiones]: porCandidato.size,
          [col.resumenExportados]: new Set(salen.map((d) => d[col.campoId])).size,
          decisiones_exportadas: salen.length,
          no_exportados: no,
        },
      });
    }

    // --- Registro de campo (historia #656, ADR 0123 §4): colección y prefijo de R2 propios ----

    // Índice de una colección con el campo `indicio` si lo tiene: Map<id, {sha, indicio}> o `null`.
    async function indiceCampo(col, ine) {
      gastar();
      const r = await env.ASSETS.fetch(new Request(url.origin + col.rutaIndice(ine)));
      if (r.status !== 200) return null;
      let doc;
      try {
        doc = JSON.parse(await r.text());
      } catch {
        return null;
      }
      if (doc?.esquema !== col.esquemaIndice || !Array.isArray(doc[col.listaIndice])) return null;
      const mapa = new Map();
      for (const c of doc[col.listaIndice]) {
        if (typeof c?.[col.campoId] === "string" && typeof c?.[col.campoHuella] === "string") {
          mapa.set(c[col.campoId], { sha: c[col.campoHuella], indicio: c.indicio });
        }
      }
      return mapa;
    }

    async function listarCampo(ine) {
      const entradas = [];
      let cursor;
      for (;;) {
        gastar();
        const pagina = await env.DECISIONES.list({
          prefix: `${PREFIJO_CAMPO}/${ine}/`,
          limit: PAGINA,
          cursor,
          include: ["customMetadata"],
        });
        for (const objeto of pagina.objects) {
          const e = entradaCampoDe(objeto);
          if (e !== null) entradas.push(e);
        }
        if (!pagina.truncated) return entradas;
        cursor = pagina.cursor;
      }
    }

    async function registrarCampo() {
      if (!puedeDecidir(revisora)) return error(403, "sin_permiso");
      if (!tipoJson(request)) return error(415, "tipo_no_admitido");
      if (request.headers.get("Origin") !== url.origin) return error(403, "origen_no_admitido");
      const bytes = await leerCuerpo(request, MAX_CUERPO);
      if (bytes === null) return error(413, "cuerpo_demasiado_grande");
      let obj;
      try {
        obj = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
      } catch {
        return error(400, "peticion_no_valida");
      }
      const ahora = ahoraMs();
      const v = validarCuerpoCampo(obj, ahora);
      if (v.error === "fecha_no_valida" || v.error === "nota_no_valida" || v.error === "fotos_no_validas") {
        return error(422, v.error);
      }
      if (v.error !== undefined) return error(400, v.error);
      const { valor } = v;

      const huellas = await indiceCampo(COLECCIONES_CAMPO[valor.coleccion], valor.municipio);
      if (huellas === null) return error(404, "municipio_desconocido");
      if (huellas.get(valor.id)?.sha !== valor.sha) return error(409, "huella_caducada");

      const { iso, compacto } = momento(ahora);
      const registroId = hex(aleatorio(8));
      const documento = {
        esquema: "registro_campo@1",
        registro_id: registroId,
        municipio: valor.municipio,
        coleccion: valor.coleccion,
        id: valor.id,
        huella: valor.sha,
        resultado: valor.resultado,
        comprobado_en: valor.comprobado_en,
        revisora: revisora.alias,
        registrado_en: iso,
      };
      if (valor.nota !== undefined) documento.nota = valor.nota;
      if (valor.fotos !== undefined) documento.fotos = valor.fotos;
      gastar();
      const guardado = await env.DECISIONES.put(
        claveCampo({
          municipio: valor.municipio,
          coleccion: valor.coleccion,
          id: valor.id,
          alias: revisora.alias,
          compacto,
          registroId,
        }),
        JSON.stringify(documento),
        {
          onlyIf: { etagDoesNotMatch: "*" },
          httpMetadata: { contentType: "application/json" },
          customMetadata: {
            resultado: valor.resultado,
            sha: valor.sha,
            mes: valor.mes,
            fotos: String(valor.fotos === undefined ? 0 : valor.fotos.length),
          },
        },
      );
      if (guardado === null || guardado === undefined) return error(409, "conflicto");
      return json(201, { registro_id: registroId, registrado_en: iso });
    }

    // Índices de las dos colecciones; `null` si ninguno está desplegado.
    async function indicesCampo(ine) {
      const candidatos = await indiceCampo(CANDIDATOS, ine);
      const indicios = await indiceCampo(INDICIOS, ine);
      if (candidatos === null && indicios === null) return null;
      return { candidatos: candidatos ?? new Map(), indicios: indicios ?? new Map() };
    }

    async function misRegistrosCampo() {
      if (!puedeDecidir(revisora)) return error(403, "sin_permiso");
      const ine = municipioDe();
      if (ine === null) return error(400, "peticion_no_valida");
      const indices = await indicesCampo(ine);
      if (indices === null) return error(404, "municipio_desconocido");
      const entradas = await listarCampo(ine);
      const trC = await traslados(CANDIDATOS, ine);
      const trI = await traslados(INDICIOS, ine, {
        huellas: new Map([...indices.indicios].map(([id, x]) => [id, x.sha])),
        registros: entradas,
      });
      const yo = revisora.alias.toLowerCase();
      const propios = conTrasladosCampo(ultimosPorPersonaYElemento(entradas, yo), [trC, trI], yo, (c, id) => indices[c].get(id)?.sha);
      const registros = propios.map((e) => ({
        coleccion: e.coleccion,
        id: e.id,
        resultado: e.resultado,
        mes: e.mes,
        registrado_en: e.registrado_en,
        vigente: indices[e.coleccion].get(e.id)?.sha === e.sha,
      }));
      return json(200, { esquema: "mis_registros_campo@1", municipio: ine, registros });
    }

    async function exportarCampo() {
      if (!tieneRol(revisora, "exportar")) return error(403, "sin_permiso");
      const ine = municipioDe(true);
      if (ine === null) return error(400, "peticion_no_valida");
      const indices = await indicesCampo(ine);
      if (indices === null) return error(404, "municipio_desconocido");
      const entradas = await listarCampo(ine);
      const trC = await traslados(CANDIDATOS, ine);
      const trI = await traslados(INDICIOS, ine, {
        huellas: new Map([...indices.indicios].map(([id, x]) => [id, x.sha])),
        registros: entradas,
      });
      const raices = url.searchParams.get("raices_tanda") === "1" && trI.tanda === true;
      const no = { huella_caducada: 0, fuera_del_indice: 0 };
      const registros = [];
      // Historia #944 (ADR 0164): las comprobaciones sustituidas por una copia trasladada no salen.
      const propias = sinSustituidasPorCopia(ultimosPorPersonaYElemento(entradas), [trC, trI], (c, id) => indices[c].get(id)?.sha);
      for (const e of propias) {
        const actual = indices[e.coleccion].get(e.id);
        if (actual === undefined) {
          no.fuera_del_indice += 1;
          continue;
        }
        if (actual.sha !== e.sha) {
          no.huella_caducada += 1;
          continue;
        }
        const r = { coleccion: e.coleccion, id: e.id };
        if (e.coleccion === "indicios") r.indicio = actual.indicio;
        registros.push({
          ...r,
          huella: e.sha,
          resultado: e.resultado,
          mes: e.mes,
          revisora: e.alias,
          registrado_en: e.registrado_en,
          registro_id: e.registro_id,
        });
      }
      if (raices) {
        const directos = ultimosPorPersonaYElemento(entradas);
        // Sin `indicio`: el origen ya no está en el índice y no se copia del destino (ADR 0179 §4).
        for (const c of copiasDeTandaEfectivas(directos, [trI], (_c, id) => indices.indicios.get(id)?.sha)) {
          registros.push({
            coleccion: "indicios",
            id: c.origen.id,
            huella: c.origen.sha,
            resultado: c.resultado,
            mes: c.mes,
            revisora: c.alias,
            registrado_en: c.registrado_en,
            registro_id: c.origen.registro_id,
          });
        }
      }
      return json(200, {
        esquema: "exportacion_campo@1",
        municipio: ine,
        exportado_en: momento(ahoraMs()).iso,
        registros,
        resumen: {
          registros_leidos: entradas.length,
          registros_exportados: registros.length,
          no_exportados: no,
          con_fotos: entradas.filter((e) => e.fotos > 0).length,
        },
      });
    }

    try {
      if (ruta === "/api/decisiones" && metodo === "POST") return await decidir(CANDIDATOS);
      if (ruta === "/api/mis-decisiones" && metodo === "GET") return await misDecisiones(CANDIDATOS);
      if (ruta === "/api/exportar" && metodo === "GET") return await exportar(CANDIDATOS);
      if (ruta === "/api/indicios/decisiones" && metodo === "POST") return await decidir(INDICIOS);
      if (ruta === "/api/indicios/decisiones-grupo" && metodo === "POST") return await decidirGrupo(INDICIOS);
      if (ruta === "/api/indicios/mis-decisiones" && metodo === "GET") return await misDecisiones(INDICIOS);
      if (ruta === "/api/indicios/exportar" && metodo === "GET") return await exportar(INDICIOS);
      if (ruta === "/api/mi-nota" && metodo === "GET") return await miNota(CANDIDATOS);
      if (ruta === "/api/indicios/mi-nota" && metodo === "GET") return await miNota(INDICIOS);
      if (ruta === "/api/franjas/decisiones" && metodo === "POST") return await decidir(FRANJAS);
      if (ruta === "/api/franjas/mis-decisiones" && metodo === "GET") return await misDecisiones(FRANJAS);
      if (ruta === "/api/franjas/exportar" && metodo === "GET") return await exportar(FRANJAS);
      if (ruta === "/api/franjas/mi-nota" && metodo === "GET") return await miNota(FRANJAS);
      if (ruta === "/api/campo/registros" && metodo === "POST") return await registrarCampo();
      if (ruta === "/api/campo/mis-registros" && metodo === "GET") return await misRegistrosCampo();
      if (ruta === "/api/campo/exportar" && metodo === "GET") return await exportarCampo();
      return vacia(404);
    } catch {
      // Presupuesto agotado, R2 caído o dato corrupto: ni el error ni la causa salen.
      return error(503, "no_disponible");
    }
  };
}
