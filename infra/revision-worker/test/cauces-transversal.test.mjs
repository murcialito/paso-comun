// Tests del cruce de cauce transversal en el Worker (historia #1022, hija C de #1017). Sin red: un
// `cauces.json` `cruces_cauce_backoffice@2` sintético (la hija B aún no lo produce). Los casos se
// llaman `H1022 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { filasDelAmbito } from "../public/js/cola-ambito-indicios.js";
import { modeloColaIndicios, validarMisDecisionesIndicios } from "../public/js/cola-indicios.js";
import { cargarCauces, rutaCauces, tramosCruceCauce, validarCauces } from "../public/js/cauces.js";
import { CONFIG, RUTA_PAQUETES_INDICIOS, TEXTOS_CRUCE_CAUCE, TEXTOS_CRUCE_CAUCE_TRANSVERSAL } from "../public/js/config.js";
import { arrancarColaAmbitoIndicios, arrancarInicioIndicios } from "../public/js/pagina-cola-indicios.js";
import { arrancarFichaIndicio } from "../public/js/pagina-ficha-indicio.js";
import { arrancarMunicipio } from "../public/js/pagina-municipio.js";
import { MUNICIPIOS_AMBITO } from "./ambito-piloto.mjs";
import { INE, RUTA_MIS, TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D, busquedaDe, indiceDe, mis, pedirFalso } from "./ayudantes-indicios.mjs";
import { documentoFalso, porClase, seccion, todos } from "./dom-falso.mjs";

const RUTA_CAUCES = rutaCauces(RUTA_PAQUETES_INDICIOS, INE);
const SHA = "c".repeat(64);
const texto = (n) => n?.textContent ?? "";
const todoTexto = (s) => [texto(s), ...todos(s).map(texto)].join(" ");
const orden = (m) => m.filas.map((f) => f.tramo);
const val = (decisiones) => validarMisDecisionesIndicios(mis({ decisiones }), INE);
const arbol = (n) => JSON.stringify((function v(x) { return { t: x.tagName, c: x.className, x: x.texto, a: x.atributos, h: x.children.map(v) }; })(n));

// B: a lo largo (con nombre); C: transversal con nombre; D: transversal sin nombre.
export function caucesV2(ids = [[TRAMO_B, "a_lo_largo", "Río Jarama"], [TRAMO_C, "transversal", "Río Jarama"], [TRAMO_D, "transversal", null]]) {
  return {
    esquema: "cruces_cauce_backoffice@2",
    municipio: INE,
    metodo: "cruce_cauce@2",
    umbrales: { fraccion_minima: 0.5, metros_minimos: 50, banda_m: 150, fraccion_banda_minima: 0.9, longitud_minima_m: 100, validados: true },
    capa: { sha256: SHA, fecha_descarga: "2026-11-29" },
    tramos: ids.map(([id, tipo, cauce]) => ({ tramo_id: id, tipo, fraccion: tipo === "transversal" ? 0.12 : 0.93, metros_dentro: tipo === "transversal" ? 30 : 352, metros_banda: tipo === "transversal" ? 260 : 360, longitud_m: tipo === "transversal" ? 260 : 380, cauce })),
  };
}

function caucesV1() {
  return {
    esquema: "cruces_cauce_backoffice@1",
    municipio: INE,
    metodo: "cruce_cauce@1",
    umbrales: { fraccion_minima: 0.5, metros_minimos: 50, validados: false },
    capa: { sha256: SHA, fecha_descarga: "2026-11-29" },
    tramos: [{ tramo_id: TRAMO_B, fraccion: 0.93, metros_dentro: 352, longitud_m: 380, cauce: "Río Jarama" }],
  };
}

async function ficha(id, cauces) {
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), [RUTA_CAUCES]: cauces });
  await arrancarFichaIndicio({ documento, pedir, busqueda: busquedaDe(id), L: null, caucesActivo: true });
  return documento.elementos.ficha;
}

async function cola(cauces) {
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), [RUTA_CAUCES]: cauces });
  const resultados = await arrancarInicioIndicios({ documento, pedir, municipios: [INE], caucesActivo: true });
  return { raiz: documento.elementos.lista, resultados };
}

test("H1022 CA1: la fila transversal lleva su rótulo, va en el grupo final y la ficha da el motivo transversal", async () => {
  const v = validarCauces(caucesV2(), INE);
  assert.equal(v.ok, true);
  const m = modeloColaIndicios(indiceDe(), val([]), tramosCruceCauce(v.doc));
  assert.deepEqual(orden(m), [TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D]);
  assert.deepEqual(m.filas.map((f) => f.tipoCauce), [null, "a_lo_largo", "transversal", "transversal"]);
  assert.equal(m.conCruceCauce, 3);
  // Cola del municipio: el rótulo de cada tipo.
  const c = await cola(caucesV2());
  assert.deepEqual(porClase(c.raiz, "pc-cola__cauce").map(texto), [" · Cruce de cauce", " · Cruce de cauce (transversal)", " · Cruce de cauce (transversal)"]);
  // Cola del ámbito.
  const tandas = [{ tanda: "t1", estado: "en_revision", municipios: [{ ine: INE, nombre: "Colmenar" }] }];
  const { filas } = filasDelAmbito(tandas, [{ municipio: INE, modelo: m }]);
  assert.deepEqual(filas.filter((f) => f.cruceCauce).map((f) => f.tipoCauce).sort(), ["a_lo_largo", "transversal", "transversal"]);
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), [RUTA_CAUCES]: caucesV2() });
  await arrancarColaAmbitoIndicios({ documento, pedir, tandas, caucesActivo: true });
  assert.equal(porClase(documento.elementos.lista, "pc-cola__cauce").map(texto).filter((t) => t.includes("transversal")).length, 2);
  // Página del municipio.
  const municipio = documentoFalso(["municipio"]);
  const misCandidatos = { esquema: "mis_decisiones@1", municipio: INE, decisiones: [], cerrados: [] };
  await arrancarMunicipio({ documento: municipio, pedir: pedirFalso({ [RUTA_MIS]: mis(), [`/api/mis-decisiones?municipio=${INE}`]: misCandidatos, [RUTA_CAUCES]: caucesV2() }), municipios: MUNICIPIOS_AMBITO, busqueda: `?ine=${INE}`, L: null, crucesActivo: false, caucesActivo: true });
  assert.ok(porClase(municipio.elementos.municipio, "pc-cola__cauce").map(texto).some((t) => t.includes("(transversal)")));
  // Ficha con nombre: el motivo transversal con el cauce, la línea del cauce y la de metros de hoy.
  const conNombre = seccion(await ficha(TRAMO_C, caucesV2()), "cruce-cauce");
  assert.ok(conNombre);
  const t = todoTexto(conNombre);
  assert.ok(t.includes("La vía cruza el río o arroyo Río Jarama de lado a lado sin que haya un camino cartografiado en la orilla. Es lo normal donde no hay puente ni vado: compruébalo antes de darlo por corte."));
  assert.ok(t.includes("Cruce de cauce") && t.includes("30 m del eje dentro del cauce (12 % del tramo)"));
  // Ficha sin nombre: la variante sin cauce y la línea «cauce sin nombre».
  const sinNombre = todoTexto(seccion(await ficha(TRAMO_D, caucesV2()), "cruce-cauce"));
  assert.ok(sinNombre.includes("La vía cruza el río o arroyo de lado a lado sin que haya un camino cartografiado en la orilla."));
  assert.ok(sinNombre.includes("cauce sin nombre") && !sinNombre.includes("{cauce}"));
  // El «a lo largo» conserva el motivo de hoy.
  assert.ok(todoTexto(seccion(await ficha(TRAMO_B, caucesV2()), "cruce-cauce")).includes(TEXTOS_CRUCE_CAUCE.motivo));
});

test("H1022 CA2: con el interruptor transversal apagado los tramos transversal se descartan al cargar", async () => {
  const pedir = pedirFalso({ [RUTA_CAUCES]: caucesV2() });
  const apagado = await cargarCauces(pedir, RUTA_PAQUETES_INDICIOS, INE, { transversalActivo: false });
  assert.equal(apagado.estado, "ok");
  assert.deepEqual([...apagado.cauces.keys()], [TRAMO_B]);
  const solo = await cargarCauces(pedirFalso({ [RUTA_CAUCES]: caucesV2([[TRAMO_B, "a_lo_largo", "Río Jarama"]]) }), RUTA_PAQUETES_INDICIOS, INE, { transversalActivo: false });
  assert.deepEqual(apagado.cauces, solo.cauces);
  const m = modeloColaIndicios(indiceDe(), val([]), apagado.cauces);
  const sin = modeloColaIndicios(indiceDe(), val([]), solo.cauces);
  assert.deepEqual(m.filas, sin.filas);
  // Sin argumento manda `CONFIG.cauces.transversal.activo`.
  const porDefecto = await cargarCauces(pedir, RUTA_PAQUETES_INDICIOS, INE);
  assert.equal(porDefecto.cauces.has(TRAMO_C), CONFIG.cauces.transversal.activo);
  // Un documento solo con transversales y el interruptor apagado deja la cola como sin señal.
  const soloT = await cargarCauces(pedirFalso({ [RUTA_CAUCES]: caucesV2([[TRAMO_C, "transversal", null]]) }), RUTA_PAQUETES_INDICIOS, INE, { transversalActivo: false });
  assert.deepEqual(modeloColaIndicios(indiceDe(), val([]), soloT.cauces).filas, modeloColaIndicios(indiceDe(), val([]), null).filas);
  assert.equal(seccion(await ficha(TRAMO_A, caucesV2()), "cruce-cauce"), null);
});

test("H1022 CA3: un @1 como el de hoy sale como hoy y sus tramos son a_lo_largo", async () => {
  const v = validarCauces(caucesV1(), INE);
  assert.equal(v.ok, true);
  const mapa = tramosCruceCauce(v.doc);
  assert.equal(mapa.get(TRAMO_B).tipo, "a_lo_largo");
  const c = await cola(caucesV1());
  assert.deepEqual(porClase(c.raiz, "pc-cola__cauce").map(texto), [" · Cruce de cauce"]);
  assert.ok(todoTexto(seccion(await ficha(TRAMO_B, caucesV1()), "cruce-cauce")).includes(TEXTOS_CRUCE_CAUCE.motivo));
  // Y la cola es la misma que con el mismo tramo en un @2 sin transversales.
  assert.equal(arbol((await cola(caucesV2([[TRAMO_B, "a_lo_largo", "Río Jarama"]]))).raiz), arbol(c.raiz));
});

test("H1022 CA4: validarCauces rechaza cada violación de la lista blanca del @2 y del @1", async () => {
  const malo = (cambio, base = caucesV2) => {
    const d = base();
    cambio(d);
    return validarCauces(d, INE).ok;
  };
  const casos = {
    "clave de más en el documento": (d) => { d.otra = 1; },
    "umbrales de menos": (d) => { delete d.umbrales.banda_m; },
    "umbrales de más": (d) => { d.umbrales.x = 1; },
    "umbrales banda no número": (d) => { d.umbrales.banda_m = "150"; },
    "tramo sin tipo": (d) => { delete d.tramos[0].tipo; },
    "tipo desconocido": (d) => { d.tramos[0].tipo = "otro"; },
    "tipo nulo": (d) => { d.tramos[0].tipo = null; },
    "tramo con clave de más": (d) => { d.tramos[0].extra = 1; },
    "metros_banda sin": (d) => { delete d.tramos[0].metros_banda; },
    "metros_banda no entero": (d) => { d.tramos[0].metros_banda = 260.5; },
    "metros_banda texto": (d) => { d.tramos[0].metros_banda = "260"; },
    "metros_banda menor que metros_dentro": (d) => { d.tramos[1].metros_banda = 29; },
    "metros_banda mayor que longitud_m": (d) => { d.tramos[1].metros_banda = 261; },
    "metodo del otro esquema": (d) => { d.metodo = "cruce_cauce@1"; },
    "metodo vacío": (d) => { d.metodo = ""; },
    "esquema desconocido": (d) => { d.esquema = "cruces_cauce_backoffice@3"; },
    "municipio de otro": (d) => { d.municipio = "28001"; },
  };
  for (const [nombre, cambio] of Object.entries(casos)) assert.equal(malo(cambio), false, nombre);
  assert.equal(malo(() => {}), true);
  const casosV1 = {
    "@1 con tipo": (d) => { d.tramos[0].tipo = "a_lo_largo"; },
    "@1 con metros_banda": (d) => { d.tramos[0].metros_banda = 360; },
    "@1 con banda_m": (d) => { d.umbrales.banda_m = 150; },
    "@1 con metodo @2": (d) => { d.metodo = "cruce_cauce@2"; },
  };
  for (const [nombre, cambio] of Object.entries(casosV1)) assert.equal(malo(cambio, caucesV1), false, nombre);
  // Un fichero no válido: la cola sale en su orden de siempre con la nota `error_cola`.
  const invalido = caucesV2();
  invalido.tramos[0].tipo = "otro";
  const c = await cola(invalido);
  assert.deepEqual(orden(c.resultados[0].modelo), [TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D]);
  assert.equal(c.resultados[0].modelo.caucesError, true);
  assert.ok(todos(c.raiz).some((n) => n.getAttribute?.("data-cauces") === "error"));
});

test("H1022 CA5: los textos transversales pasan el veto y el interruptor va a la par con su marca", () => {
  assert.deepEqual(Object.keys(TEXTOS_CRUCE_CAUCE_TRANSVERSAL).sort(), ["motivo", "motivo_sin_nombre", "rotulo_cola"]);
  assert.ok(TEXTOS_CRUCE_CAUCE_TRANSVERSAL.motivo.includes("{cauce}"));
  assert.ok(!TEXTOS_CRUCE_CAUCE_TRANSVERSAL.motivo_sin_nombre.includes("{cauce}"));
  // Veto de palabras del proyecto (`BANNED_WORDS` de `domain/public_card.py`).
  const vetadas = ["ilegal", "ilegalidad", "usurpacion", "usurpado", "delito", "invasion", "apropiacion", "propietario", "dueno", "titular"];
  for (const [clave, valor] of Object.entries(TEXTOS_CRUCE_CAUCE_TRANSVERSAL)) {
    const t = valor.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
    for (const v of vetadas) assert.ok(!t.includes(v), `${clave}: ${v}`);
  }
  assert.equal(CONFIG.cauces.transversal.activo, true);
  assert.equal(CONFIG.cauces.activo, true);
});
