// Tests de la cola y la ficha de los indicios de franja del backoffice (historia #774, ADR 0135
// §5). Sin red: el `pedir` falso sirve las fixtures producidas por el código real de
// `paquete-franjas` (#771) con el documento y el Leaflet falsos. Los casos se llaman
// `H774 CA<n>: …` y pytest los cuenta por nombre.

import { MUNICIPIOS_AMBITO } from "./ambito-piloto.mjs";
import assert from "node:assert/strict";
import test from "node:test";

import { modeloColaFranjas, validarMisDecisionesFranjas } from "../public/js/cola-franjas.js";
import { TEXTOS, TEXTOS_FRANJAS } from "../public/js/config.js";
import { DECISIONES_INDICIOS } from "../public/js/decision.js";
import { arrancarMunicipio } from "../public/js/pagina-municipio.js";
import {
  CLAVES_PAQUETE_FRANJA,
  entradaDelIndiceFranjas,
  porcentajeTexto,
  rutaPaqueteFranja,
  validarIndiceFranjas,
  validarPaqueteFranja,
  validarParametrosFranja,
} from "../public/js/paquete-franja.js";
import { SENALES_FRANJA as SENALES_WORKER, STRIP_ID_RE } from "../src/colecciones.js";
import {
  ID_A,
  ID_B,
  ID_C,
  ID_COMA,
  ID_D,
  INE,
  RUTA_DECISIONES,
  RUTA_INDICE,
  RUTA_MIS,
  busquedaDe,
  copia,
  huellaDe,
  indiceDe,
  indiceReal,
  mis,
  paqueteComa,
  paqueteReal,
  pedirFalso,
  pintarColaFranjas,
  pintarFichaFranja,
  propia,
  rutaPaquete,
} from "./ayudantes-franjas.mjs";
import { documentoFalso, porClase, porEtiqueta, seccion, todos } from "./dom-falso.mjs";
import { SENALES_FRANJA } from "../public/js/paquete-franja.js";

const textoDe = (n) => n?.textContent ?? "";
const filasDe = (raiz) => porEtiqueta(porEtiqueta(raiz, "tbody")[0], "tr");
const esError = (r) => r.resultado.estado === "error" && textoDe(r.raiz).includes(TEXTOS_FRANJAS.ficha_error);
const botonesDe = (raiz) => porEtiqueta(seccion(raiz, "decision"), "button").filter((b) => b.hasAttribute("data-decision"));

// --- CA1: cola de franjas -----------------------------------------------------------------------

test("H774 CA1: las franjas salen en el orden del índice, con nombre, señal, confianza en palabras y fracción en porcentaje", async () => {
  const { raiz, resultado } = await pintarColaFranjas();
  assert.equal(resultado.estado, "cola");
  const indice = indiceReal();
  const filas = filasDe(raiz);
  assert.equal(filas.length, indice.franjas.length);
  filas.forEach((tr, i) => {
    const c = indice.franjas[i];
    const [a] = porEtiqueta(tr, "a");
    assert.equal(a.textContent, c.nombre);
    assert.equal(a.getAttribute("href"), `/ficha-franja?${new URLSearchParams({ municipio: INE, id: c.franja_id })}`);
    const celdas = porEtiqueta(tr, "td").map(textoDe);
    assert.equal(celdas[0], String(i + 1));
    assert.ok(celdas.includes(TEXTOS_FRANJAS[`senal_${c.senal}`]));
    assert.ok(celdas.includes(TEXTOS_FRANJAS[`confianza_${c.confianza}`]));
    assert.ok(celdas.includes(porcentajeTexto(c.fraccion_afectada)));
  });
  // Estrechamiento 0,20 → afectada 0,80: «80 %», no «20 %».
  assert.ok(textoDe(filas[0]).includes("80 %"));
  assert.ok(textoDe(raiz).includes(TEXTOS_FRANJAS.cola_titulo));
});

test("H774 CA1: porcentajeTexto redondea medio hacia arriba y dice «menos del 1 %» si sale 0", () => {
  assert.equal(porcentajeTexto(0.285), "29 %");
  assert.equal(porcentajeTexto(0.6), "60 %");
  assert.equal(porcentajeTexto(1), "100 %");
  assert.equal(porcentajeTexto(0.004), TEXTOS_FRANJAS.menos_de_uno);
});

test("H774 CA1: marca las franjas ya decididas por la revisora, solo con sus propias decisiones", async () => {
  const respuestas = {
    [RUTA_MIS]: mis({ decisiones: [propia(ID_A, "aprobado"), propia(ID_B, "rechazado", false)], cerrados: [ID_C] }),
  };
  const { raiz, pedir } = await pintarColaFranjas({ respuestas });
  const estados = filasDe(raiz).map((tr) => tr.getAttribute("data-estado"));
  assert.deepEqual(estados, ["aprobado", "caducada", "completo", "pendiente"]);
  assert.ok(textoDe(filasDe(raiz)[0]).includes(TEXTOS.estados.aprobado));
  // Ciega: solo el índice y las decisiones propias de franjas.
  assert.deepEqual([...pedir.rutas()].sort(), [RUTA_INDICE, RUTA_MIS].sort());
  assert.ok(pedir.llamadas.every((l) => l.metodo === "GET"));
  assert.ok(!pedir.rutas().some((r) => r.includes("exportar") || r.startsWith("/api/mis-decisiones") || r.startsWith("/api/indicios")));
});

test("H774 CA1: «en disputa» solo lo ve quien desempata; el resumen cuenta los estados", async () => {
  const sin = await pintarColaFranjas();
  const estadosSin = porClase(sin.raiz, "pc-cola-resumen")[0];
  assert.ok(!porEtiqueta(estadosSin, "li").some((li) => li.getAttribute("data-estado") === "en_disputa"));
  const disputa = { franja_id: ID_A, franja_sha256: huellaDe(ID_A), decisiones: [{ revisora: "ana-g", decision: "aprobado", decidido_en: "2026-12-01T09:00:00Z" }] };
  const con = await pintarColaFranjas({ respuestas: { [RUTA_MIS]: mis({ disputas: [disputa] }) } });
  assert.equal(filasDe(con.raiz)[0].getAttribute("data-estado"), "en_disputa");
  // Nunca el contenido de una decisión ajena en la cola.
  assert.ok(!textoDe(con.raiz).includes("ana-g"));
});

test("H774 CA1: sin respuesta de la API la cola no inventa estados; sin índice no pide decisiones", async () => {
  const sinApi = await pintarColaFranjas({ respuestas: { [RUTA_MIS]: 503 } });
  assert.ok(textoDe(sinApi.raiz).includes(TEXTOS.errorDecisiones));
  for (const tr of filasDe(sinApi.raiz)) assert.ok(textoDe(tr).includes(TEXTOS.estadoNoDisponible));
  const sinIndice = await pintarColaFranjas({ respuestas: { [RUTA_INDICE]: 404 } });
  assert.ok(textoDe(sinIndice.raiz).includes(TEXTOS_FRANJAS.sin_paquetes));
  assert.ok(!sinIndice.pedir.rutas().includes(RUTA_MIS));
});

test("H774 CA1: un municipio que no vale o fuera del ámbito da un mensaje fijo y no pide nada", async () => {
  for (const busqueda of ["", "?municipio=1", "?municipio=99999", `?municipio=${INE}&municipio=${INE}`, "?ine=28043"]) {
    const r = await pintarColaFranjas({ busqueda });
    assert.equal(r.resultado.estado, "desconocido", busqueda);
    assert.ok(textoDe(r.raiz).includes(TEXTOS_FRANJAS.cola_desconocida), busqueda);
    assert.equal(r.pedir.llamadas.length, 0, busqueda);
  }
});

test("H774 CA1: validarMisDecisionesFranjas rechaza «dudoso», otro esquema, otro municipio y ids malos", () => {
  assert.notEqual(validarMisDecisionesFranjas(mis(), INE), null);
  assert.equal(validarMisDecisionesFranjas(mis({ decisiones: [propia(ID_A, "dudoso")] }), INE), null);
  assert.equal(validarMisDecisionesFranjas({ ...mis(), esquema: "mis_decisiones_indicios@1" }, INE), null);
  assert.equal(validarMisDecisionesFranjas(mis({ municipio: "28013" }), INE), null);
  assert.equal(validarMisDecisionesFranjas(mis({ cerrados: ["no-es-un-id"] }), INE), null);
  assert.equal(validarMisDecisionesFranjas(mis({ cerrados: ["otra_senal/2804301"] }), INE), null);
  assert.equal(validarMisDecisionesFranjas(null, INE), null);
  const indice = validarIndiceFranjas(indiceReal(), INE);
  assert.ok(indice.ok);
  assert.equal(modeloColaFranjas(indice.indice, null).decisionesDisponibles, false);
});

test("H774 CA1: desde la página del municipio hay enlace a la cola de franjas solo cuando hay índice", async () => {
  const ejecutar = async (respuestas) => {
    const documento = documentoFalso(["municipio"]);
    const pedir = pedirFalso(respuestas);
    const resultado = await arrancarMunicipio({ documento, pedir, municipios: MUNICIPIOS_AMBITO, busqueda: `?ine=${INE}` });
    return { raiz: documento.elementos.municipio, resultado, pedir };
  };
  const con = await ejecutar({});
  const [enlace] = todos(con.raiz).filter((n) => n.getAttribute?.("data-enlace") === "franjas");
  const a = porEtiqueta(enlace, "a")[0];
  assert.equal(a.getAttribute("href"), `/franjas?municipio=${INE}`);
  assert.equal(a.textContent, TEXTOS_FRANJAS.enlace_a_franjas_n.replace("{n}", "4"));
  const sin = await ejecutar({ [RUTA_INDICE]: 404 });
  assert.equal(todos(sin.raiz).filter((n) => n.getAttribute?.("data-enlace") === "franjas").length, 0);
});

// --- CA2: ficha de la franja --------------------------------------------------------------------

test("H774 CA2: los parámetros se validan antes de pedir nada", async () => {
  for (const busqueda of [
    "",
    `?municipio=${INE}`,
    `?id=${ID_A}`,
    `?municipio=${INE}&id=no-es-un-id`,
    `?municipio=1&id=${ID_A}`,
    `?municipio=${INE}&municipio=${INE}&id=${ID_A}`,
    `?municipio=${INE}&id=${ID_A}&id=${ID_B}`,
    `?municipio=${INE}&id=ocupacion_franja_sigpac/2804301`,
    `?municipio=${INE}&id=${ID_A}-`,
    `?municipio=${INE}&id=${ID_A}/../x`,
    `?municipio=${INE}&tramo=${ID_A}`,
  ]) {
    assert.equal(validarParametrosFranja(busqueda).ok, false, busqueda);
    const r = await pintarFichaFranja({ busqueda });
    assert.ok(esError(r), busqueda);
    assert.equal(r.pedir.llamadas.length, 0, busqueda);
  }
  assert.deepEqual(validarParametrosFranja(busquedaDe(ID_COMA)), { ok: true, municipio: INE, id: ID_COMA, senal: "estrechamiento_via_pecuaria", pieza: "2804301,1" });
});

test("H774 CA2: pinta la pieza sobre el mapa, la evidencia, la procedencia y el cuadro de imágenes", async () => {
  const { raiz, resultado, reg } = await pintarFichaFranja();
  assert.equal(resultado.estado, "ficha");
  const p = paqueteReal(ID_A);
  assert.equal(reg.mapas.length, 1);
  const geometrias = reg.geojsons.flatMap((g) => g.datos.features.map((f) => JSON.stringify(f.geometry)));
  assert.ok(geometrias.includes(JSON.stringify(p.geometria)));
  const resumen = seccion(raiz, "resumen");
  assert.ok(textoDe(resumen).includes(p.evidencia));
  assert.ok(textoDe(resumen).includes(p.nombre));
  assert.ok(textoDe(resumen).includes(p.confianza_texto));
  assert.ok(textoDe(resumen).includes("20 %") && textoDe(resumen).includes("80 %"));
  const procedencia = textoDe(seccion(raiz, "procedencia"));
  for (const s of p.procedencia.senal) assert.ok(procedencia.includes(s.fuente) && procedencia.includes(s.fecha_descarga));
  assert.ok(procedencia.includes(p.procedencia.capa.fuente));
  const imagenes = seccion(raiz, "imagenes");
  assert.ok(textoDe(imagenes).includes(TEXTOS_FRANJAS.aviso_imagenes));
  const imgs = todos(imagenes).filter((n) => n.tagName === "img");
  assert.equal(imgs.length, p.imagenes_revision.ventanas.flatMap((v) => v.imagenes).length);
  assert.ok(imgs.length > 0);
  assert.ok(imgs.every((i) => i.getAttribute("referrerpolicy") === "no-referrer"));
  assert.equal(porEtiqueta(raiz, "h1")[0].textContent.trim(), `${TEXTOS_FRANJAS.ficha_titulo} ${ID_A}`);
  assert.ok(textoDe(raiz).includes(TEXTOS.aviso));
});

test("H774 CA2: solo hay dos botones, Aprobar y Rechazar, y ninguno dice «Dudoso»", async () => {
  const { raiz } = await pintarFichaFranja();
  assert.deepEqual(botonesDe(raiz).map((b) => b.getAttribute("data-decision")), ["aprobado", "rechazado"]);
  assert.ok(!textoDe(seccion(raiz, "decision")).includes("Dudoso"));
  assert.deepEqual(DECISIONES_INDICIOS, ["aprobado", "rechazado"]);
});

test("H774 CA2: aprobar envía POST /api/franjas/decisiones con la franja y la huella del paquete abierto", async () => {
  const { raiz, pedir, resultado } = await pintarFichaFranja({
    respuestas: { [RUTA_DECISIONES]: () => new Response(JSON.stringify({ decidido_en: "2026-12-05T10:00:00Z" }), { status: 201 }) },
  });
  const enviada = await resultado.decision.decidir("aprobado");
  assert.equal(enviada.estado, "registrada");
  const [post] = pedir.llamadas.filter((l) => l.metodo === "POST");
  assert.equal(post.ruta, RUTA_DECISIONES);
  assert.deepEqual(JSON.parse(post.cuerpo), { municipio: INE, franja_id: ID_A, franja_sha256: paqueteReal(ID_A).franja_sha256, decision: "aprobado" });
  assert.ok(textoDe(seccion(raiz, "decision")).includes(TEXTOS.decisionRegistrada));
});

test("H774 CA2: rechazar exige nota (con tope de 500) y la huella enviada es la del paquete, no la del índice", async () => {
  const { resultado, pedir } = await pintarFichaFranja({
    respuestas: { [RUTA_DECISIONES]: () => new Response("{}", { status: 409 }) },
  });
  const campo = resultado.vistaDecision.campoNota;
  campo.value = "   ";
  assert.deepEqual(await resultado.decision.decidir("rechazado"), { estado: "no_enviada", motivo: "notaObligatoria" });
  campo.value = "x".repeat(501);
  assert.deepEqual(await resultado.decision.decidir("rechazado"), { estado: "no_enviada", motivo: "notaLarga" });
  assert.equal(pedir.llamadas.filter((l) => l.metodo === "POST").length, 0);
  campo.value = "Motivo de la revisión.";
  await resultado.decision.decidir("rechazado");
  const [post] = pedir.llamadas.filter((l) => l.metodo === "POST");
  assert.deepEqual(JSON.parse(post.cuerpo), { municipio: INE, franja_id: ID_A, franja_sha256: huellaDe(ID_A), decision: "rechazado", nota: "Motivo de la revisión." });
});

test("H774 CA2: un id con «,» se codifica en la URL y en la ruta del paquete y se abre bien", async () => {
  const busqueda = busquedaDe(ID_COMA);
  assert.ok(busqueda.includes("%2C") && busqueda.includes("%2F"), busqueda);
  assert.equal(rutaPaqueteFranja("/paquetes-franjas/", INE, ID_COMA), `/paquetes-franjas/${INE}/estrechamiento_via_pecuaria/2804301%2C1.json`);
  const paquete = paqueteComa();
  const indice = indiceDe({ conComa: true });
  assert.equal(validarIndiceFranjas(indice, INE).ok, true);
  const respuestas = { [rutaPaquete(ID_COMA)]: paquete, [RUTA_INDICE]: indice };
  const r = await pintarFichaFranja({ id: ID_COMA, respuestas });
  assert.equal(r.resultado.estado, "ficha");
  assert.ok(r.pedir.rutas().includes(`/paquetes-franjas/${INE}/estrechamiento_via_pecuaria/2804301%2C1.json`));
  r.resultado.vistaDecision.campoNota.value = "";
  const fin = await r.resultado.decision.decidir("aprobado");
  assert.ok(["registrada", "error"].includes(fin.estado));
  const [post] = r.pedir.llamadas.filter((l) => l.metodo === "POST");
  assert.equal(JSON.parse(post.cuerpo).franja_id, ID_COMA);
  // También el `pedir` falso lo sirve desde el fichero con la coma tal cual (como el Worker de assets).
  const real = await pintarFichaFranja({ id: ID_C });
  assert.equal(real.resultado.estado, "ficha");
});

test("H774 CA2: un paquete que no vale, sin la huella del índice o fuera del índice da un mensaje fijo sin repetir valores", async () => {
  const malos = [];
  const sinClave = paqueteReal(ID_A);
  delete sinClave.evidencia;
  malos.push(sinClave);
  malos.push({ ...paqueteReal(ID_A), extra: "x" });
  malos.push({ ...paqueteReal(ID_A), esquema: "paquete@2" });
  malos.push({ ...paqueteReal(ID_A), franja_id: ID_B });
  malos.push({ ...paqueteReal(ID_A), municipio: "28013" });
  malos.push({ ...paqueteReal(ID_A), franja_sha256: "no-es-una-huella" });
  malos.push({ ...paqueteReal(ID_A), confianza: "baja-total" });
  malos.push({ ...paqueteReal(ID_A), fraccion: 3 });
  malos.push({ ...paqueteReal(ID_A), geometria: { type: "Point", coordinates: [0, 0] } });
  malos.push({ ...paqueteReal(ID_A), procedencia: { senal: [], capa: { fuente: 1 } } });
  for (const paquete of malos) {
    const r = await pintarFichaFranja({ respuestas: { [rutaPaquete(ID_A)]: paquete } });
    assert.ok(esError(r));
    assert.ok(!textoDe(r.raiz).includes("paquete@2") && !textoDe(r.raiz).includes("no-es-una-huella"));
  }
  const otraHuella = paqueteReal(ID_A);
  otraHuella.franja_sha256 = "f".repeat(64);
  assert.ok(esError(await pintarFichaFranja({ respuestas: { [rutaPaquete(ID_A)]: otraHuella } })));
  const fuera = indiceReal();
  fuera.franjas = fuera.franjas.filter((c) => c.franja_id !== ID_A);
  assert.ok(esError(await pintarFichaFranja({ respuestas: { [RUTA_INDICE]: fuera } })));
  assert.ok(esError(await pintarFichaFranja({ respuestas: { [RUTA_INDICE]: 404 } })));
  assert.ok(esError(await pintarFichaFranja({ respuestas: { [rutaPaquete(ID_A)]: "{no es json" } })));
  assert.ok(esError(await pintarFichaFranja({ id: "parcela_en_franja/ZZZZZZZ" })));
  const indice = indiceReal();
  assert.equal(entradaDelIndiceFranjas(indice, ID_A, "0".repeat(64)), null);
  assert.equal(validarIndiceFranjas({ ...indice, municipio: "28013" }, INE).ok, false);
  assert.equal(validarIndiceFranjas({ ...indice, franjas: [indice.franjas[0], indice.franjas[0]] }, INE).ok, false);
  assert.equal(validarPaqueteFranja(paqueteReal(ID_A), { municipio: INE, id: ID_B }).ok, false);
});

test("H774 CA2: la ficha solo pide el paquete, el índice y `mis-decisiones` de franjas (ciega a las demás)", async () => {
  const { pedir } = await pintarFichaFranja();
  assert.deepEqual([...pedir.rutas()].sort(), [rutaPaquete(ID_A), RUTA_INDICE, RUTA_MIS].sort());
  assert.ok(pedir.llamadas.every((l) => l.metodo === "GET"));
});

test("H774 CA2: las claves del paquete y las señales coinciden con el dominio y con el Worker", () => {
  const real = paqueteReal(ID_A);
  for (const clave of Object.keys(real)) assert.ok(CLAVES_PAQUETE_FRANJA.includes(clave), clave);
  assert.deepEqual([...SENALES_FRANJA], [...SENALES_WORKER]);
  for (const id of [ID_A, ID_B, ID_C, ID_D, ID_COMA]) assert.ok(STRIP_ID_RE.test(id), id);
  assert.equal(copia(indiceDe()).esquema, "indice_paquetes_franjas@1");
});
