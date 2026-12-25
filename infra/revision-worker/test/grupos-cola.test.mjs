// Tests de la cola con grupos de tramos contenidos (historia #1026, hija C de #1018). Sin red: un
// `grupos.json` `grupos_tramos_backoffice@1` sintético (la hija A aún no lo produce). Los casos se
// llaman `H1026 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { filasDelAmbito, filtrar } from "../public/js/cola-ambito-indicios.js";
import { modeloColaIndicios, validarMisDecisionesIndicios } from "../public/js/cola-indicios.js";
import { CALIFICATIVOS_INFORMATIVOS, CONFIG, RUTA_PAQUETES_INDICIOS, TEXTOS_GRUPOS } from "../public/js/config.js";
import { esPendiente } from "../public/js/filtro-pendientes.js";
import { cargarGrupos, estadoDeGrupo, rutaGrupos, validarGrupos } from "../public/js/grupos.js";
import { arrancarColaAmbitoIndicios, arrancarInicioIndicios } from "../public/js/pagina-cola-indicios.js";
import { arrancarMunicipio } from "../public/js/pagina-municipio.js";
import { MUNICIPIOS_AMBITO } from "./ambito-piloto.mjs";
import { INE, RUTA_MIS, TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D, indiceDe, mis, pedirFalso, propia } from "./ayudantes-indicios.mjs";
import { documentoFalso, porClase, todos } from "./dom-falso.mjs";

const RUTA_GRUPOS = rutaGrupos(RUTA_PAQUETES_INDICIOS, INE);
const texto = (n) => n?.textContent ?? "";
const orden = (m) => m.filas.map((f) => f.tramo);
const arbol = (n) => JSON.stringify((function v(x) { return { t: x.tagName, c: x.className, x: x.texto, a: x.atributos, h: x.children.map(v) }; })(n));
const val = (decisiones, extra = {}) => validarMisDecisionesIndicios({ ...mis({ decisiones }), ...extra }, INE);
const tandas = [{ tanda: "t1", estado: "en_revision", municipios: [{ ine: INE, nombre: "Colmenar" }] }];

// Largo y corto del grupo (por defecto A, de 1200 m, y D, de 800 m: A va antes en el índice).
export function gruposDoc(largo = TRAMO_A, corto = TRAMO_D) {
  return {
    esquema: "grupos_tramos_backoffice@1",
    municipio: INE,
    metodo: "tramo_contenido@1",
    umbrales: { fraccion_minima: 0.9, tolerancia_m: 10, longitud_minima_m: 50, proporcion_minima: 0.5 },
    tramos_ambiguos: 0,
    grupos: [{ largo, corto, fraccion: 0.97, longitud_largo_m: 1200, longitud_corto_m: 800 }],
  };
}
const mapa = (largo = TRAMO_A, corto = TRAMO_D) => {
  const v = validarGrupos(gruposDoc(largo, corto), INE, indiceDe());
  assert.equal(v.ok, true);
  return v.grupos;
};
const dec = (id, d, vigente = true) => propia(id, d, vigente);
const estadoDe = (decisiones, extra = {}, cerrados = [], disputas) =>
  estadoDeGrupo([TRAMO_A, TRAMO_D], validarMisDecisionesIndicios({ ...mis({ decisiones, cerrados, ...(disputas ? { disputas } : {}) }), ...extra }, INE));

async function cola(respuestas, opciones = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), ...respuestas });
  const resultados = await arrancarInicioIndicios({ documento, pedir, municipios: [INE], caucesActivo: false, ...opciones });
  return { raiz: documento.elementos.lista, resultados, pedir };
}
async function ambito(respuestas, opciones = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), ...respuestas });
  const datos = await arrancarColaAmbitoIndicios({ documento, pedir, tandas, caucesActivo: false, ...opciones });
  return { raiz: documento.elementos.lista, datos, pedir };
}
async function municipio(respuestas, opciones = {}) {
  const documento = documentoFalso(["municipio"]);
  const misCandidatos = { esquema: "mis_decisiones@1", municipio: INE, decisiones: [], cerrados: [] };
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), [`/api/mis-decisiones?municipio=${INE}`]: misCandidatos, ...respuestas });
  await arrancarMunicipio({ documento, pedir, municipios: MUNICIPIOS_AMBITO, busqueda: `?ine=${INE}`, L: null, crucesActivo: false, caucesActivo: false, ...opciones });
  return { raiz: documento.elementos.municipio, pedir };
}
const filasDom = (raiz) => todos(raiz).filter((n) => n.tagName === "tr" && n.getAttribute("data-estado") !== null);
const enlacesFicha = (raiz) => todos(raiz).filter((n) => n.tagName === "a" && (n.getAttribute("href") ?? "").includes("tramo="));

test("H1026 CA1: el grupo sale en una sola fila, en la posición del largo, con su rótulo, la marca y el enlace del largo", async () => {
  const m = modeloColaIndicios(indiceDe(), val([]), null, mapa());
  assert.deepEqual(orden(m), [TRAMO_A, TRAMO_B, TRAMO_C]);
  assert.equal(m.filas[0].grupo.otro, TRAMO_D);
  assert.equal(m.filas[0].grupo.fuentes, 2);
  assert.equal(m.filas[0].posicion, 1);
  assert.ok(m.filas[0].rotulo.startsWith("km 0.0–1.2"));
  // Con el largo después del corto (D largo, A corto): la fila va en la posición del largo.
  const alReves = modeloColaIndicios(indiceDe(), val([]), null, mapa(TRAMO_D, TRAMO_A));
  assert.deepEqual(orden(alReves), [TRAMO_B, TRAMO_C, TRAMO_D]);
  assert.equal(alReves.filas[2].posicion, 4);
  // Cola del municipio (DOM): una fila menos, la marca una vez y el enlace a la ficha del largo.
  const c = await cola({ [RUTA_GRUPOS]: gruposDoc() }, { gruposActivo: true });
  assert.equal(filasDom(c.raiz).length, 3);
  const marcas = porClase(c.raiz, "pc-cola__grupo");
  assert.deepEqual(marcas.map(texto), [` · ${TEXTOS_GRUPOS.marca_fila}`]);
  assert.equal(TEXTOS_GRUPOS.marca_fila, "2 fuentes");
  assert.ok(enlacesFicha(c.raiz).some((a) => a.getAttribute("href").includes(TRAMO_A)));
  assert.ok(!enlacesFicha(c.raiz).some((a) => a.getAttribute("href").includes(TRAMO_D)));
  // Cola del ámbito.
  const a = await ambito({ [RUTA_GRUPOS]: gruposDoc() }, { gruposActivo: true });
  assert.equal(a.datos.filas.length, 3);
  assert.equal(porClase(a.raiz, "pc-cola__grupo").length, 1);
  assert.ok(!a.datos.filas.some((f) => f.tramo === TRAMO_D));
  // Página del municipio.
  const p = await municipio({ [RUTA_GRUPOS]: gruposDoc() }, { gruposActivo: true });
  assert.equal(porClase(p.raiz, "pc-cola__grupo").length, 1);
  // Cruce de cauce o informativo si lo es cualquiera de los dos; la partición estable no cambia.
  const cauces = new Map([[TRAMO_D, { tipo: "transversal" }]]);
  const conCauce = modeloColaIndicios(indiceDe(), val([]), cauces, mapa());
  assert.deepEqual(orden(conCauce), [TRAMO_B, TRAMO_C, TRAMO_A]);
  assert.equal(conCauce.filas[2].cruceCauce, true);
  assert.equal(conCauce.filas[2].tipoCauce, "transversal");
  const sinGrupo = modeloColaIndicios(indiceDe(), val([]), cauces);
  assert.deepEqual(orden(sinGrupo), [TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D]);
  const cauceLargo = new Map([[TRAMO_A, { tipo: "a_lo_largo" }]]);
  assert.deepEqual(orden(modeloColaIndicios(indiceDe(), val([]), cauceLargo, mapa())), [TRAMO_B, TRAMO_C, TRAMO_A]);
  assert.deepEqual(orden(modeloColaIndicios(indiceDe(), val([]), new Map([[TRAMO_A, { tipo: "a_lo_largo" }], [TRAMO_D, { tipo: "transversal" }]]), mapa())), [TRAMO_B, TRAMO_C, TRAMO_A]);
  assert.equal(modeloColaIndicios(indiceDe(), val([]), new Map([[TRAMO_A, { tipo: "a_lo_largo" }], [TRAMO_D, { tipo: "transversal" }]]), mapa()).filas[2].tipoCauce, "a_lo_largo");
  // Informativo vigente en cualquiera de los dos: el grupo va con los informativos, al final.
  const calificativo = CALIFICATIVOS_INFORMATIVOS[0];
  const informativo = modeloColaIndicios(indiceDe(), val([{ ...dec(TRAMO_D, "aprobado"), calificativos: [calificativo] }]), null, mapa());
  assert.deepEqual(orden(informativo), [TRAMO_B, TRAMO_C, TRAMO_A]);
  assert.deepEqual(informativo.filas[2].calificativos, [calificativo]);
});

test("H1026 CA2: un caso por regla del estado de grupo", () => {
  assert.deepEqual(estadoDe([]), { estado: "pendiente", incompleto: false });
  // Conflicto propio: decisiones vigentes distintas.
  assert.deepEqual(estadoDe([dec(TRAMO_A, "aprobado"), dec(TRAMO_D, "rechazado")]), { estado: "conflicto", incompleto: false });
  // Las dos iguales: esa decisión, completa.
  assert.deepEqual(estadoDe([dec(TRAMO_A, "aprobado"), dec(TRAMO_D, "aprobado")]), { estado: "aprobado", incompleto: false });
  // Solo en uno: su decisión, incompleta (en cualquiera de los dos).
  assert.deepEqual(estadoDe([dec(TRAMO_A, "rechazado")]), { estado: "rechazado", incompleto: true });
  assert.deepEqual(estadoDe([dec(TRAMO_D, "aprobado")]), { estado: "aprobado", incompleto: true });
  // Una vigente y otra caducada: la vigente, incompleta.
  assert.deepEqual(estadoDe([dec(TRAMO_A, "aprobado"), dec(TRAMO_D, "aprobado", false)]), { estado: "aprobado", incompleto: true });
  // Sin vigentes y alguna caducada: caducada (antes que en disputa y completo).
  assert.deepEqual(estadoDe([dec(TRAMO_D, "aprobado", false)], {}, [TRAMO_A, TRAMO_D], [{ tramo_id: TRAMO_A, decisiones: [] }]), { estado: "caducada", incompleto: false });
  // En disputa si lo está cualquiera (antes que completo).
  assert.deepEqual(estadoDe([], {}, [TRAMO_A, TRAMO_D], [{ tramo_id: TRAMO_D, decisiones: [] }]), { estado: "en_disputa", incompleto: false });
  // Completo solo si lo están los dos; si no, pendiente.
  assert.deepEqual(estadoDe([], {}, [TRAMO_A, TRAMO_D]), { estado: "completo", incompleto: false });
  assert.deepEqual(estadoDe([], {}, [TRAMO_A]), { estado: "pendiente", incompleto: false });
  // `conflictos_grupo` (solo quien desempata): conflicto, en cualquier orden del par y aunque haya decisión propia.
  const delPar = { conflictos_grupo: [{ tramos: [TRAMO_D, TRAMO_A], decisiones: [] }] };
  assert.deepEqual(estadoDe([], delPar), { estado: "conflicto", incompleto: false });
  assert.deepEqual(estadoDe([dec(TRAMO_A, "aprobado"), dec(TRAMO_D, "aprobado")], delPar), { estado: "conflicto", incompleto: false });
  assert.deepEqual(estadoDe([], { conflictos_grupo: [] }), { estado: "pendiente", incompleto: false });
  assert.equal(validarMisDecisionesIndicios({ ...mis(), conflictos_grupo: "x" }, INE), null);
  assert.equal(validarMisDecisionesIndicios({ ...mis(), conflictos_grupo: [{ tramos: ["zz", TRAMO_A] }] }, INE), null);
  // La fila y el texto «en 1 de 2 tramos»; la marca de la fila lleva la decisión.
  const uno = modeloColaIndicios(indiceDe(), val([dec(TRAMO_D, "aprobado")]), null, mapa());
  assert.equal(uno.filas[0].estado, "aprobado");
  assert.equal(uno.filas[0].incompleto, true);
  assert.ok(uno.filas[0].estadoTexto.endsWith(" · en 1 de 2 tramos"));
  // `conflicto` solo aparece en el resumen si hay grupos, y cuenta por fila.
  const sinGrupos = modeloColaIndicios(indiceDe(), val([]));
  assert.ok(!sinGrupos.resumen.some((r) => r.estado === "conflicto"));
  const conGrupos = modeloColaIndicios(indiceDe(), val([dec(TRAMO_A, "aprobado"), dec(TRAMO_D, "rechazado")]), null, mapa());
  assert.deepEqual(conGrupos.resumen.find((r) => r.estado === "conflicto"), { estado: "conflicto", texto: "En conflicto", corto: "en conflicto", n: 1 });
  assert.equal(conGrupos.resumen.reduce((s, r) => s + r.n, 0), 3);
  assert.equal(conGrupos.filas[0].estado, "conflicto");
  // Sin decisiones (la API no respondió) no se inventa estado.
  assert.equal(modeloColaIndicios(indiceDe(), null, null, mapa()).filas[0].estado, null);
});

test("H1026 CA3: las copias trasladadas cuentan en el estado de grupo igual que las directas", () => {
  const copia = (id, d) => ({ ...dec(id, d), trasladada: true });
  const directa = estadoDe([dec(TRAMO_A, "aprobado")]);
  assert.deepEqual(estadoDe([copia(TRAMO_A, "aprobado")]), directa);
  assert.deepEqual(estadoDe([copia(TRAMO_A, "aprobado"), copia(TRAMO_D, "aprobado")]), { estado: "aprobado", incompleto: false });
  assert.deepEqual(estadoDe([copia(TRAMO_A, "aprobado"), dec(TRAMO_D, "rechazado")]), { estado: "conflicto", incompleto: false });
  const m = modeloColaIndicios(indiceDe(), val([copia(TRAMO_D, "rechazado")]), null, mapa());
  assert.equal(m.filas[0].estado, "rechazado");
  assert.equal(m.filas[0].incompleto, true);
});

test("H1026 CA4: con «Solo pendientes» un grupo en conflicto o incompleto se muestra", async () => {
  assert.equal(esPendiente({ estado: "conflicto" }), true);
  assert.equal(esPendiente({ estado: "aprobado", incompleto: true }), true);
  assert.equal(esPendiente({ estado: "aprobado", incompleto: false }), false);
  assert.equal(esPendiente({ estado: "aprobado" }), false);
  assert.equal(esPendiente({ estado: "pendiente" }), true);
  const decisiones = [dec(TRAMO_A, "aprobado"), dec(TRAMO_D, "rechazado"), dec(TRAMO_B, "aprobado")];
  // Cola del municipio: con el filtro por defecto, el grupo en conflicto se ve y la aprobada no.
  const c = await cola({ [RUTA_GRUPOS]: gruposDoc(), [RUTA_MIS]: mis({ decisiones }) }, { gruposActivo: true });
  const visibles = filasDom(c.raiz).filter((f) => !f.hasAttribute("hidden")).map((f) => f.getAttribute("data-estado"));
  assert.deepEqual(visibles.sort(), ["conflicto", "pendiente"]);
  // Cola del ámbito: el filtro solo_pendientes.
  const a = await ambito({ [RUTA_GRUPOS]: gruposDoc(), [RUTA_MIS]: mis({ decisiones: [dec(TRAMO_D, "aprobado")] }) }, { gruposActivo: true });
  assert.deepEqual(filtrar(a.datos.filas, { estado: "solo_pendientes" }).map((f) => f.tramo), [TRAMO_A, TRAMO_B, TRAMO_C]);
  const enConflicto = await ambito({ [RUTA_GRUPOS]: gruposDoc(), [RUTA_MIS]: mis({ decisiones: [dec(TRAMO_A, "aprobado"), dec(TRAMO_D, "rechazado")] }) }, { gruposActivo: true });
  assert.deepEqual(filtrar(enConflicto.datos.filas, { estado: "solo_pendientes" }).map((f) => f.tramo), [TRAMO_A, TRAMO_B, TRAMO_C]);
  assert.deepEqual(filtrar(enConflicto.datos.filas, { estado: "conflicto" }).map((f) => f.tramo), [TRAMO_A]);
  assert.ok(todos(enConflicto.raiz).some((n) => n.tagName === "option" && texto(n) === "en conflicto"));
  const hecho = await ambito({ [RUTA_GRUPOS]: gruposDoc(), [RUTA_MIS]: mis({ decisiones: [dec(TRAMO_A, "aprobado"), dec(TRAMO_D, "aprobado")] }) }, { gruposActivo: true });
  assert.deepEqual(filtrar(hecho.datos.filas, { estado: "solo_pendientes" }).map((f) => f.tramo), [TRAMO_B, TRAMO_C]);
});

test("H1026 CA5: sin grupos.json o con uno que no vale la cola es la de siempre; apagado no se pide y sale byte a byte igual", async () => {
  const base = await cola({}, { gruposActivo: false });
  assert.ok(!base.pedir.rutas().includes(RUTA_GRUPOS));
  const apagado = await cola({ [RUTA_GRUPOS]: gruposDoc() }, { gruposActivo: false });
  assert.ok(!apagado.pedir.rutas().includes(RUTA_GRUPOS));
  assert.deepEqual(apagado.pedir.rutas(), base.pedir.rutas());
  assert.equal(arbol(apagado.raiz), arbol(base.raiz));
  const ambitoBase = await ambito({}, { gruposActivo: false });
  const ambitoApagado = await ambito({ [RUTA_GRUPOS]: gruposDoc() }, { gruposActivo: false });
  assert.ok(!ambitoApagado.pedir.rutas().includes(RUTA_GRUPOS));
  assert.equal(arbol(ambitoApagado.raiz), arbol(ambitoBase.raiz));
  const muniBase = await municipio({}, { gruposActivo: false });
  const muniApagado = await municipio({ [RUTA_GRUPOS]: gruposDoc() }, { gruposActivo: false });
  assert.ok(!muniApagado.pedir.rutas().includes(RUTA_GRUPOS));
  assert.deepEqual(muniApagado.pedir.rutas(), muniBase.pedir.rutas());
  assert.equal(arbol(muniApagado.raiz), arbol(muniBase.raiz));
  // Encendido, pero ausente o inválido (cada motivo): la cola de siempre y ninguna nota.
  const malos = [
    { ...gruposDoc(), extra: 1 },
    { ...gruposDoc(), municipio: "28000" },
    { ...gruposDoc(), esquema: "otro" },
    { ...gruposDoc(), grupos: [{ ...gruposDoc().grupos[0], largo: "ffffffffffffffff" }] },
    { ...gruposDoc(), grupos: [{ ...gruposDoc().grupos[0], extra: 1 }] },
    { ...gruposDoc(), grupos: [{ ...gruposDoc().grupos[0], corto: TRAMO_A }] },
    { ...gruposDoc(), grupos: [gruposDoc().grupos[0], { ...gruposDoc().grupos[0], largo: TRAMO_D, corto: TRAMO_B }] },
    { ...gruposDoc(), grupos: [] },
    { ...gruposDoc(), tramos_ambiguos: -1 },
    { ...gruposDoc(), umbrales: { fraccion_minima: 0.9 } },
    { ...gruposDoc(), grupos: [{ ...gruposDoc().grupos[0], fraccion: 0.123 }] },
    { ...gruposDoc(), grupos: [{ ...gruposDoc().grupos[0], fraccion: 0.97, longitud_largo_m: "1200" }] },
    { ...gruposDoc(), relleno: "x".repeat(200000) },
  ];
  for (const malo of malos) {
    assert.equal(validarGrupos(malo, INE, indiceDe()).ok, false);
    const c = await cola({ [RUTA_GRUPOS]: malo }, { gruposActivo: true });
    assert.equal(arbol(c.raiz), arbol(base.raiz));
  }
  for (const respuesta of [404, 500, "no es json"]) {
    const c = await cola({ [RUTA_GRUPOS]: respuesta }, { gruposActivo: true });
    assert.equal(arbol(c.raiz), arbol(base.raiz));
  }
  const ausente = await cargarGrupos(pedirFalso(), RUTA_PAQUETES_INDICIOS, INE, indiceDe());
  assert.equal(ausente.estado, "ausente");
  const invalido = await cargarGrupos(pedirFalso({ [RUTA_GRUPOS]: 500 }), RUTA_PAQUETES_INDICIOS, INE, indiceDe());
  assert.equal(invalido.estado, "invalido");
  const ok = await cargarGrupos(pedirFalso({ [RUTA_GRUPOS]: gruposDoc() }), RUTA_PAQUETES_INDICIOS, INE, Promise.resolve(indiceDe()));
  assert.equal(ok.estado, "ok");
  assert.equal(ok.grupos.get(TRAMO_D).rol, "corto");
  // El fichero válido pero con un id que no está en el índice se ignora entero.
  assert.equal(validarGrupos(gruposDoc(TRAMO_A, "0123456789abcdef"), INE, indiceDe()).ok, false);
  // Un `grupos.json` válido no cambia el modelo si no se le pasa.
  assert.deepEqual(modeloColaIndicios(indiceDe(), val([])).filas, modeloColaIndicios(indiceDe(), val([]), null, null).filas);
  assert.ok(filasDelAmbito(tandas, [{ municipio: INE, modelo: modeloColaIndicios(indiceDe(), val([]), null, mapa()) }]).filas.length === 3);
});

test("H1026 CA6: TEXTOS_GRUPOS y el interruptor (la comparación con Python y el veto están en la aceptación)", () => {
  assert.equal(Object.isFrozen(TEXTOS_GRUPOS), true);
  assert.equal(CONFIG.grupos.activo, false);
  assert.deepEqual(Object.keys(TEXTOS_GRUPOS).sort(), ["conflicto_personas", "conflicto_propio", "cuerpo", "en_1_de_2", "estado_conflicto", "estado_conflicto_corto", "incompleto_fila", "marca_fila", "titulo", "tramo_saltado"]);
});
