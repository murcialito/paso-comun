// Tests de los calificativos informativos del rechazo de un tramo a verificar y de la búsqueda de
// rechazos provisionales (historia #839, ADR 0156). Sin red: el Worker con dobles y el front con
// `pedirFalso`.

import { MUNICIPIOS } from "./ambito-piloto.mjs";
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { CALIFICATIVOS_CANDIDATOS, CALIFICATIVOS_INDICIOS, CANDIDATOS, FRANJAS, INDICIOS } from "../src/colecciones.js";
import { calificativosValidos, entradaDe, validarCuerpo } from "../src/decisiones.js";
import { modeloCola, rechazosSinCalificativo, validarMisDecisiones } from "../public/js/cola.js";
import * as config from "../public/js/config.js";
import { prepararDecision } from "../public/js/decision.js";
import { arrancarInicio } from "../public/js/pagina-cola.js";
import { validarIndice } from "../public/js/paquete.js";
import { buscarRechazosProvisionales, esNotaProvisional } from "../public/js/rechazos-provisionales.js";
import { CATASTRO, DOS_PARTES, INE, SIMPLE, SIN_PRIORIDAD, indiceDe, pedirFalso, pintar } from "./ayudantes-ficha.mjs";
import { escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";
import { documentoFalso, porEtiqueta, seccion, todos } from "./dom-falso.mjs";

const { TEXTOS_NAVEGACION } = config;
const textoDe = (n) => n?.textContent ?? "";
const porAtributo = (raiz, nombre, valor = null) =>
  todos(raiz).filter((n) => n.hasAttribute?.(nombre) && (valor === null || n.getAttribute(nombre) === valor));
const LISTA = ["desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"];
const DESPL = "desplazado_transitable";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const C1 = "0000000000000001";
const C2 = "0000000000000002";
const T1 = "00000000000000a1";
const INDICE_CANDIDATOS = {
  esquema: "indice_paquetes@1",
  municipio: INE,
  candidatos: [C1, C2].map((id, i) => ({ candidate_id: id, candidate_sha256: SHA(i + 1) })),
};
const INDICE_INDICIOS = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  indicios: [{ tramo_id: T1, indicio: "x", tramo_sha256: SHA(1), fichero: `${T1}.json` }],
};
const PERSONAS = [
  { correo: "ana@ejemplo.test", alias: "pc-1", roles: ["revisora", "exportar"] },
  { correo: "beto@ejemplo.test", alias: "pc-2", roles: ["revisora"] },
];
const NOTA = "Camino desplazado, transitable — baja prioridad";

let claves;
const jwts = {};
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  for (const p of PERSONAS) jwts[p.alias] = await jwtValido(claves, { carga: { email: p.correo } });
});

after(() => restaurar());

async function montar() {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices: { [INE]: INDICE_CANDIDATOS },
    indicesIndicios: { [INE]: INDICE_INDICIOS },
    env: { REVISION_DOBLE: "0" },
  });
  const como = (alias) => ({
    decidir: (cuerpo, ruta = "/api/decisiones") => {
      e.tiempo.avanzar(2000);
      return e.pedir(ruta, {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
        cuerpo: JSON.stringify(cuerpo),
      });
    },
    get: (ruta) => e.pedir(ruta, { jwt: jwts[alias] }),
  });
  return { e, como };
}

const tramo = (id, decision, extra = {}) => ({
  municipio: INE,
  candidate_id: id,
  candidate_sha256: id === C1 ? SHA(1) : SHA(2),
  decision,
  ...(decision === "aprobado" ? {} : { nota: "Se ve el camino." }),
  ...extra,
});
const leer = async (r) => JSON.parse(await r.text());

// --- CA1 ----------------------------------------------------------------------------------------

test("H839 CA1: la ficha del tramo pinta «Calificativo del rechazo» con las tres casillas, tras los motivos rápidos", async () => {
  const { raiz } = await pintar({ respuestas: { [`/api/mis-decisiones?municipio=${INE}`]: { esquema: "mis_decisiones@1", municipio: INE, decisiones: [], cerrados: [] } } });
  const decision = seccion(raiz, "decision");
  const cajas = porAtributo(decision, "data-calificativo");
  assert.deepEqual(cajas.map((c) => c.getAttribute("data-calificativo")), LISTA);
  const texto = textoDe(decision);
  assert.ok(texto.includes(TEXTOS_NAVEGACION.calificativo_leyenda_rechazo));
  assert.ok(texto.includes(TEXTOS_NAVEGACION.calificativo_solo_rechazar));
  assert.ok(!texto.includes(TEXTOS_NAVEGACION.calificativo_leyenda));
  for (const id of LISTA) assert.ok(texto.includes(TEXTOS_NAVEGACION.calificativos[id]), id);
  // Orden de nodos: los motivos rápidos y luego el grupo del calificativo.
  const nodos = todos(decision);
  const motivos = nodos.findIndex((n) => n.hasAttribute?.("data-motivos-rapidos"));
  const grupo = nodos.findIndex((n) => n.className === "pc-decision__calificativos");
  assert.ok(motivos >= 0 && grupo > motivos);
  // Sin «?»: ninguno es el estrechamiento.
  assert.ok(!cajas.some((c) => c.getAttribute("data-calificativo") === "estrechamiento_requiere_deslinde"));
});

test("H839 CA1: con casilla marcada, «Aprobar» y «Dudoso» no envían nada y sale calificativo_sin_rechazo; «Rechazar» envía de 0 a 3", async () => {
  const posts = [];
  const respuestas = {
    [`/api/mis-decisiones?municipio=${INE}`]: { esquema: "mis_decisiones@1", municipio: INE, decisiones: [], cerrados: [] },
    "/api/decisiones": (init) => {
      posts.push(JSON.parse(init.body));
      return new Response(JSON.stringify({ decision_id: "0123456789abcdef", decidido_en: "2026-12-21T10:00:00Z" }), { status: 201 });
    },
  };
  const { raiz, resultado } = await pintar({ respuestas });
  const caja = (id) => porAtributo(seccion(raiz, "decision"), "data-calificativo", id)[0];
  for (const decision of ["aprobado", "dudoso"]) {
    caja(DESPL).checked = true;
    const r = await resultado.decision.decidir(decision);
    assert.equal(r.estado, "no_enviada");
    assert.equal(r.motivo, "calificativo_sin_rechazo");
    assert.ok(textoDe(seccion(raiz, "decision")).includes(TEXTOS_NAVEGACION.calificativo_sin_rechazo));
  }
  assert.equal(posts.length, 0);
  for (const id of LISTA) caja(id).checked = true;
  resultado.vistaDecision.campoNota.value = NOTA;
  const r = await resultado.decision.decidir("rechazado");
  assert.equal(r.estado, "registrada");
  assert.deepEqual(posts[0].calificativos, LISTA);
  // Tu decisión muestra los rótulos cortos.
  assert.ok(textoDe(seccion(raiz, "decision")).includes(` · ${TEXTOS_NAVEGACION.calificativos_cortos[DESPL]}`));
  // Sin casillas, el rechazo va sin la clave.
  const sin = prepararDecision({ decision: "rechazado", nota: "x", municipio: INE, candidato: C1, huella: SHA(1), calificable: "rechazado" });
  assert.equal(sin.peticion.calificativos, undefined);
  // La regla de indicios no cambia: por defecto, solo con «aprobado» y su texto de siempre.
  assert.equal(prepararDecision({ decision: "rechazado", nota: "x", municipio: INE, candidato: C1, huella: "x", calificativos: [DESPL] }).motivo, "calificativo_con_rechazo");
  assert.equal(prepararDecision({ decision: "aprobado", municipio: INE, candidato: C1, huella: "x", calificativos: [DESPL] }).ok, true);
});

// --- CA2 ----------------------------------------------------------------------------------------

test("H839 CA2: un rechazo de tramo con calificativos queda en R2 como decision@2, en el cuerpo y en los metadatos, en el orden de la lista", async () => {
  const { e, como } = await montar();
  const r = await como("pc-1").decidir(tramo(C1, "rechazado", { calificativos: ["desdibujado_sin_ocupacion", DESPL] }));
  assert.equal(r.status, 201);
  const [objeto] = [...e.decisiones.objetos.values()];
  const doc = JSON.parse(objeto.valor);
  assert.equal(doc.esquema, "decision@2");
  assert.deepEqual(doc.calificativos, [DESPL, "desdibujado_sin_ocupacion"]);
  assert.equal(objeto.customMetadata.calificativos, `${DESPL},desdibujado_sin_ocupacion`);
  // Sin calificativos, `decision@2` sin la clave.
  await como("pc-1").decidir(tramo(C2, "aprobado"));
  const otro = [...e.decisiones.objetos.values()].map((o) => JSON.parse(o.valor)).find((d) => d.candidate_id === C2);
  assert.equal(otro.esquema, "decision@2");
  assert.ok(!("calificativos" in otro));
});

test("H839 CA2: el Worker responde 400 a calificativos fuera de lista, lista vacía, repetidos o con «aprobado»/«dudoso»; indicios y franjas siguen igual", async () => {
  const { e, como } = await montar();
  const malos = [
    tramo(C1, "rechazado", { calificativos: ["otro"] }),
    tramo(C1, "rechazado", { calificativos: ["estrechamiento_requiere_deslinde"] }),
    tramo(C1, "rechazado", { calificativos: [] }),
    tramo(C1, "rechazado", { calificativos: [DESPL, DESPL] }),
    tramo(C1, "aprobado", { calificativos: [DESPL] }),
    tramo(C1, "dudoso", { calificativos: [DESPL] }),
  ];
  for (const cuerpo of malos) {
    const r = await como("pc-1").decidir(cuerpo);
    assert.equal(r.status, 400, JSON.stringify(cuerpo));
    assert.deepEqual(await leer(r), { error: "peticion_no_valida" });
  }
  const indicio = { municipio: INE, tramo_id: T1, tramo_sha256: SHA(1), decision: "rechazado", nota: "No.", calificativos: [DESPL] };
  const ri = await como("pc-1").decidir(indicio, "/api/indicios/decisiones");
  assert.equal(ri.status, 400);
  assert.equal(e.decisiones.objetos.size, 0);
  // Reglas puras por colección.
  assert.equal(CANDIDATOS.decisionCalificable, "rechazado");
  assert.equal(INDICIOS.decisionCalificable, "aprobado");
  assert.equal(FRANJAS.calificativos, undefined);
  assert.deepEqual(calificativosValidos([DESPL], "rechazado", CANDIDATOS), [DESPL]);
  assert.equal(calificativosValidos([DESPL], "rechazado", INDICIOS), null);
  assert.equal(calificativosValidos([DESPL], "rechazado", FRANJAS), null);
  assert.equal(validarCuerpo({ municipio: INE, franja_id: "estrechamiento_via_pecuaria/2804301", franja_sha256: SHA(1), decision: "rechazado", nota: "x", calificativos: [DESPL] }, FRANJAS), null);
  const base = { key: `decisiones/${INE}/${C1}/pc-1/20270101T000000Z-0123456789abcdef.json` };
  const meta = { decision: "rechazado", sha: SHA(1), nota: "1" };
  assert.deepEqual(entradaDe({ ...base, customMetadata: { ...meta, calificativos: DESPL } }, CANDIDATOS).calificativos, [DESPL]);
  assert.equal(entradaDe({ ...base, customMetadata: { ...meta, decision: "aprobado", calificativos: DESPL } }, CANDIDATOS), null);
});

// --- CA3 ----------------------------------------------------------------------------------------

test("H839 CA3: mi-nota lee decision@1 y decision@2 de tramos, y ningún otro esquema", async () => {
  const { e, como } = await montar();
  const consulta = (id) => `/api/mi-nota?${new URLSearchParams({ municipio: INE, candidate_id: id })}`;
  // Una `decision@1` guardada antes del cambio.
  await como("pc-1").decidir(tramo(C1, "rechazado", { nota: NOTA }));
  const [clave, objeto] = [...e.decisiones.objetos.entries()][0];
  const viejo = { ...JSON.parse(objeto.valor), esquema: "decision@1" };
  e.decisiones.objetos.set(clave, { ...objeto, valor: JSON.stringify(viejo) });
  const r1 = await leer(await como("pc-1").get(consulta(C1)));
  assert.equal(r1.nota, NOTA);
  assert.ok(!("calificativos" in r1));
  // Una `decision@2` con calificativos.
  await como("pc-1").decidir(tramo(C2, "rechazado", { nota: NOTA, calificativos: [DESPL] }));
  const r2 = await leer(await como("pc-1").get(consulta(C2)));
  assert.equal(r2.nota, NOTA);
  assert.deepEqual(r2.calificativos, [DESPL]);
  // Otro esquema: no se sirve.
  const otro = { ...viejo, esquema: "decision_indicio@1" };
  e.decisiones.objetos.set(clave, { ...objeto, valor: JSON.stringify(otro) });
  assert.equal((await como("pc-1").get(consulta(C1))).status, 503);
  // Mis decisiones y exportar las dan igual, con la clave opcional solo si la hay.
  const mias = await leer(await como("pc-1").get(`/api/mis-decisiones?municipio=${INE}`));
  assert.equal(mias.esquema, "mis_decisiones@1");
  assert.deepEqual(mias.decisiones.find((d) => d.candidate_id === C2).calificativos, [DESPL]);
  assert.ok(!("calificativos" in mias.decisiones.find((d) => d.candidate_id === C1)));
  const exportada = await leer(await como("pc-1").get(`/api/exportar?municipio=${INE}`));
  assert.equal(exportada.esquema, "exportacion@1");
  assert.deepEqual(exportada.decisiones.find((d) => d.candidate_id === C2).calificativos, [DESPL]);
  assert.ok(!("calificativos" in exportada.decisiones.find((d) => d.candidate_id === C1)));
});

// --- CA6 ----------------------------------------------------------------------------------------

const HUELLA = (id) => indiceDe("completa").candidatos.find((c) => c.candidate_id === id).candidate_sha256;
const propia = (id, decision, extra = {}) => ({
  candidate_id: id,
  candidate_sha256: HUELLA(id),
  decision,
  decidido_en: "2026-12-01T10:05:30Z",
  vigente: true,
  ...extra,
});
const misDe = (decisiones) => ({ esquema: "mis_decisiones@1", municipio: INE, decisiones, cerrados: [] });

test("H839 CA6: los tramos con rechazo propio vigente con calificativo van al final, en partición estable, con su recuento", () => {
  const indice = validarIndice(indiceDe("completa"), INE).indice;
  const orden = indice.candidatos.map((c) => c.candidate_id);
  const primero = orden[0];
  const mis = validarMisDecisiones(
    misDe([propia(primero, "rechazado", { calificativos: [DESPL] }), propia(orden[1], "rechazado", { calificativos: [DESPL], vigente: false })]),
    INE,
  );
  const modelo = modeloCola(indice, mis);
  assert.deepEqual(modelo.filas.map((f) => f.candidato), [...orden.slice(1), primero]);
  assert.equal(modelo.filas.at(-1).posicion, 1);
  assert.equal(modelo.conCalificativo, 1);
  // Un calificativo con una decisión que no es «rechazado», o fuera de la lista: no vale.
  assert.equal(validarMisDecisiones(misDe([propia(primero, "aprobado", { calificativos: [DESPL] })]), INE), null);
  assert.equal(validarMisDecisiones(misDe([propia(primero, "rechazado", { calificativos: ["estrechamiento_requiere_deslinde"] })]), INE), null);
});

test("H839 CA6: la cola cuenta «con calificativo», filtra «Solo con calificativo» y añade el rótulo corto a la fila", async () => {
  const documento = documentoFalso();
  const pedir = pedirFalso("completa", { [`/api/mis-decisiones?municipio=${INE}`]: misDe([propia(SIMPLE, "rechazado", { calificativos: [DESPL] }), propia(CATASTRO, "aprobado")]) });
  await arrancarInicio({ municipios: MUNICIPIOS, documento, pedir, almacen: null });
  const raiz = documento.elementos.lista;
  const recuento = porAtributo(raiz, "data-estado", "calificativo").find((n) => n.tagName === "li");
  assert.equal(textoDe(recuento).trim(), `1 ${TEXTOS_NAVEGACION.con_calificativo.toLowerCase()}`);
  const caja = todos(raiz).find((n) => n.getAttribute?.("id") === `solo-pendientes-${INE}-calificativo`);
  assert.ok(textoDe(raiz).includes(TEXTOS_NAVEGACION.solo_calificativo));
  caja.checked = true;
  caja.disparar("change");
  const visibles = porEtiqueta(porEtiqueta(raiz, "tbody")[0], "tr").filter((tr) => !tr.hasAttribute("hidden"));
  assert.equal(visibles.length, 1);
  assert.ok(textoDe(visibles[0]).includes(SIMPLE));
  assert.ok(textoDe(visibles[0]).includes(` · ${TEXTOS_NAVEGACION.calificativos_cortos[DESPL]}`));
  // Sin textos públicos nuevos: el glosario no lleva nada de #839.
  assert.ok(!JSON.stringify(config.GLOSARIO ?? {}).includes("rechazos provisionales"));
});

// --- CA7 ----------------------------------------------------------------------------------------

test("H839 CA7: esNotaProvisional exige «desplazado» y «transitable», sin mayúsculas ni tildes", () => {
  assert.equal(esNotaProvisional(NOTA), true);
  assert.equal(esNotaProvisional("TRAZADO DESPLAZADO; TRÁNSITABLE"), true);
  assert.equal(esNotaProvisional("Desplazado"), false);
  assert.equal(esNotaProvisional("transitable"), false);
  assert.equal(esNotaProvisional(null), false);
});

function pedirNotas(notas, { fallan = [] } = {}) {
  const llamadas = [];
  let enCurso = 0;
  let maximo = 0;
  const pedir = async (ruta) => {
    llamadas.push(ruta);
    enCurso += 1;
    maximo = Math.max(maximo, enCurso);
    await new Promise((r) => setTimeout(r, 2));
    enCurso -= 1;
    const id = new URL(ruta, "https://x").searchParams.get("candidate_id");
    if (fallan.includes(id)) return new Response("", { status: 503 });
    return new Response(
      JSON.stringify({ esquema: "mi_nota@1", municipio: INE, candidate_id: id, candidate_sha256: SHA(1), decision: "rechazado", decidido_en: "2026-12-01T10:05:30Z", nota: notas[id] ?? null }),
      { status: 200 },
    );
  };
  return { pedir, llamadas, maximo: () => maximo };
}

test("H839 CA7: buscar rechazos provisionales pide mi-nota solo de los rechazos propios sin calificativo, como mucho 3 a la vez", async () => {
  const ids = ["00000000000000b1", "00000000000000b2", "00000000000000b3", "00000000000000b4", "00000000000000b5"];
  const notas = { [ids[0]]: NOTA, [ids[1]]: "No se ve.", [ids[2]]: "desplazado y transitable", [ids[3]]: "Transitable", [ids[4]]: NOTA };
  const { pedir, llamadas, maximo } = pedirNotas(notas, { fallan: [ids[4]] });
  const r = await buscarRechazosProvisionales({ pedir, municipio: INE, ids });
  assert.deepEqual([...r.provisionales].sort(), [ids[0], ids[2]]);
  assert.equal(r.leidos, 4);
  assert.equal(r.fallidos, 1);
  assert.ok(maximo() <= 3);
  assert.ok(llamadas.every((l) => l.startsWith("/api/mi-nota?")));
  // Solo rechazos propios sin calificativo.
  const mis = validarMisDecisiones(
    misDe([propia(SIMPLE, "rechazado"), propia(CATASTRO, "rechazado", { calificativos: [DESPL] }), propia(DOS_PARTES, "aprobado"), propia(SIN_PRIORIDAD, "rechazado", { vigente: false })]),
    INE,
  );
  assert.deepEqual(rechazosSinCalificativo(mis), [SIMPLE, SIN_PRIORIDAD].sort());
});

test("H839 CA7: el botón de la cola marca los provisionales, pinta el recuento y el filtro, sin pintar la nota ni escribir nada", async () => {
  const documento = documentoFalso();
  const escrituras = [];
  const almacen = { getItem: () => null, setItem: (...a) => escrituras.push(a) };
  const posts = [];
  const notaDe = { [SIMPLE]: NOTA, [SIN_PRIORIDAD]: "Otro motivo." };
  const respuestas = {
    [`/api/mis-decisiones?municipio=${INE}`]: misDe([propia(SIMPLE, "rechazado"), propia(SIN_PRIORIDAD, "rechazado"), propia(CATASTRO, "rechazado", { calificativos: [DESPL] })]),
  };
  for (const id of [SIMPLE, SIN_PRIORIDAD, CATASTRO]) {
    respuestas[`/api/mi-nota?${new URLSearchParams({ municipio: INE, candidate_id: id })}`] = (init) => {
      if (init?.method) posts.push(init);
      return new Response(JSON.stringify({ esquema: "mi_nota@1", municipio: INE, candidate_id: id, candidate_sha256: HUELLA(id), decision: "rechazado", decidido_en: "2026-12-01T10:05:30Z", nota: notaDe[id] ?? "x" }), { status: 200 });
    };
  }
  const pedir = pedirFalso("completa", respuestas);
  await arrancarInicio({ municipios: MUNICIPIOS, documento, pedir, almacen });
  const raiz = documento.elementos.lista;
  const boton = porEtiqueta(raiz, "button").find((b) => textoDe(b) === TEXTOS_NAVEGACION.rechazos_provisionales_buscar);
  assert.ok(boton);
  assert.equal(pedir.llamadas.filter((l) => l.startsWith("/api/mi-nota")).length, 0);
  boton.disparar("click");
  await new Promise((r) => setTimeout(r, 30));
  const notas = pedir.llamadas.filter((l) => l.startsWith("/api/mi-nota"));
  assert.deepEqual(notas.map((l) => new URL(l, "https://x").searchParams.get("candidate_id")).sort(), [SIMPLE, SIN_PRIORIDAD].sort());
  const texto = textoDe(raiz);
  assert.ok(texto.includes(TEXTOS_NAVEGACION.rechazos_provisionales_n.replace("{n}", "1")));
  assert.ok(!texto.includes(NOTA) && !texto.includes("Otro motivo."));
  const caja = todos(raiz).find((n) => n.getAttribute?.("id") === `solo-pendientes-${INE}-provisionales`);
  assert.ok(caja);
  caja.checked = true;
  caja.disparar("change");
  const visibles = porEtiqueta(porEtiqueta(raiz, "tbody")[0], "tr").filter((tr) => !tr.hasAttribute("hidden"));
  assert.deepEqual(visibles.map((tr) => porEtiqueta(tr, "a")[0].textContent), [SIMPLE]);
  assert.deepEqual(escrituras, []);
  assert.deepEqual(posts, []);
  // Si una petición falla, lo dice con un texto fijo.
  const doc2 = documentoFalso();
  const r2 = { ...respuestas, [`/api/mi-nota?${new URLSearchParams({ municipio: INE, candidate_id: SIN_PRIORIDAD })}`]: 503 };
  await arrancarInicio({ municipios: MUNICIPIOS, documento: doc2, pedir: pedirFalso("completa", r2), almacen });
  const b2 = porEtiqueta(doc2.elementos.lista, "button").find((b) => textoDe(b) === TEXTOS_NAVEGACION.rechazos_provisionales_buscar);
  b2.disparar("click");
  await new Promise((r) => setTimeout(r, 30));
  const aviso = porAtributo(doc2.elementos.lista, "role", "alert").find((n) => textoDe(n) === TEXTOS_NAVEGACION.rechazos_provisionales_error);
  assert.ok(aviso && !aviso.hasAttribute("hidden"));
});

// --- CA9 ----------------------------------------------------------------------------------------

test("H839 CA9: CALIFICATIVOS_CANDIDATOS es igual en el Worker y en el front, y es la parte informativa de la lista de indicios en su orden", () => {
  assert.deepEqual([...CALIFICATIVOS_CANDIDATOS], LISTA);
  assert.deepEqual([...config.CALIFICATIVOS_CANDIDATOS], LISTA);
  assert.deepEqual([...config.CALIFICATIVOS_INFORMATIVOS], LISTA);
  assert.deepEqual(CALIFICATIVOS_INDICIOS.filter((c) => LISTA.includes(c)), LISTA);
});
