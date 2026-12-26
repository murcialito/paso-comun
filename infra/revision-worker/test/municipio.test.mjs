// Tests de la interfaz de la historia #760 (ADR 0134): portada con buscador, página del municipio
// con pestañas y mapa, vuelta desde la ficha, franja de fuentes plegable, «Tu motivo», imágenes de
// revisión, glosario y calificativo. Sin red: los `pedir` falsos sirven las fixtures producidas
// por el código real (`paquete-indicios` y `paquete-evidencia`) con el documento y el Leaflet
// falsos. Los casos se llaman `H760 CA<n>: …` y pytest los cuenta por nombre.

import { MUNICIPIOS_AMBITO } from "./ambito-piloto.mjs";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";

import { modeloColaIndicios, validarMisDecisionesIndicios } from "../public/js/cola-indicios.js";
import {
  CALIFICATIVOS_INDICIOS,
  GLOSARIO,
  GUIA_VALIDACION,
  GUIA_VALIDADA,
  TEXTOS,
  TEXTOS_GUIA,
  TEXTOS_NAVEGACION,
  textoCanonicoGuia,
} from "../public/js/config.js";
import { prepararDecision } from "../public/js/decision.js";
import { guiaDeLaFicha } from "../public/js/guia.js";
import { centroDe, enlaceVolver, urlMunicipio, validarEstadoMunicipio, validarZona } from "../public/js/municipio.js";
import { arrancarFichaIndicio } from "../public/js/pagina-ficha-indicio.js";
import { motivoDe, rutaMiNota, rutaMiNotaIndicio } from "../public/js/pagina-decision.js";
import { arrancarMunicipio, casosDe } from "../public/js/pagina-municipio.js";
import { arrancarPortada } from "../public/js/pagina-portada.js";
import { modeloFichaIndicio, validarPaqueteIndicio } from "../public/js/paquete-indicio.js";
import { buscarMunicipios, normalizar } from "../public/js/portada.js";
import { esUrlImagenAdmitida } from "../public/js/paquete.js";
import * as ficha from "./ayudantes-ficha.mjs";
import {
  FIXTURES,
  INE,
  RUTA_INDICE,
  RUTA_MIS,
  TRAMO_A,
  TRAMO_B,
  TRAMO_C,
  copia,
  huellaDe,
  indiceDe,
  mis,
  paqueteDe,
  pedirFalso,
  pintarFichaIndicio,
  propia,
} from "./ayudantes-indicios.mjs";
import { documentoFalso, porClase, porEtiqueta, seccion, todos } from "./dom-falso.mjs";
import { crearLFalso } from "./leaflet-falso.mjs";

const textoDe = (n) => n?.textContent ?? "";
const porAtributo = (raiz, nombre, valor = null) =>
  todos(raiz).filter((n) => n.hasAttribute?.(nombre) && (valor === null || n.getAttribute(nombre) === valor));

const SIN_VENTANA = JSON.parse(
  readFileSync(new URL("../paquetes_sin_ventana/28043/c3d4e5f607182930-2.json", FIXTURES), "utf-8"),
);
// Índice con la huella del paquete sin ventana (la fixture la cambia al quitar las ventanas).
function indiceSinVentana() {
  const indice = indiceDe();
  indice.indicios.find((c) => c.tramo_id === TRAMO_C).tramo_sha256 = SIN_VENTANA.tramo_sha256;
  return indice;
}
const GUIA = guiaDeLaFicha({ activa: true });

async function fichaIndicio({ id = TRAMO_A, respuestas = {}, busqueda, guia = null } = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), ...respuestas });
  const { L, reg } = crearLFalso();
  const resultado = await arrancarFichaIndicio({
    documento,
    pedir,
    busqueda: busqueda ?? `?municipio=${INE}&tramo=${id}`,
    L,
    guia,
    campoActivo: false,
    crucesActivo: false,
    // #1047: estos casos no eligen motivo; la ficha con el motivo se prueba en motivo-rechazo.test.mjs.
    motivoRechazoActivo: false,
  });
  return { raiz: documento.elementos.ficha, pedir, reg, resultado };
}

// --- Página del municipio ------------------------------------------------------------------------

const RUTA_INDICE_CANDIDATOS = `/paquetes/${INE}/indice.json`;
const RUTA_MIS_CANDIDATOS = `/api/mis-decisiones?municipio=${INE}`;
const misCandidatos = () => ({ esquema: "mis_decisiones@1", municipio: INE, decisiones: [], cerrados: [] });

// `pedir` que sirve las dos colecciones: indicios (fixture de #563) y candidatos (de #394).
function pedirMunicipio(respuestas = {}) {
  const indicios = pedirFalso({ [RUTA_MIS]: mis(), [RUTA_MIS_CANDIDATOS]: misCandidatos(), ...respuestas });
  const candidatos = ficha.pedirFalso("completa", respuestas);
  const llamadas = [];
  const pedir = async (ruta, init) => {
    llamadas.push(ruta);
    if (ruta.startsWith("/paquetes/") && !Object.hasOwn(respuestas, ruta)) return candidatos(ruta, init);
    return indicios(ruta, init);
  };
  pedir.llamadas = llamadas;
  return pedir;
}

async function municipio({ busqueda = `?ine=${INE}`, respuestas = {}, conMapa = true } = {}) {
  const documento = documentoFalso(["municipio"]);
  const pedir = pedirMunicipio(respuestas);
  const { L, reg } = crearLFalso();
  const urls = [];
  const historial = { replaceState: (_e, _t, url) => urls.push(url) };
  const resultado = await arrancarMunicipio({ documento, pedir, municipios: MUNICIPIOS_AMBITO, busqueda, historial, L: conMapa ? L : null, crucesActivo: false });
  return { raiz: documento.elementos.municipio, pedir, reg, resultado, urls };
}

const boton = (raiz, atributo, valor) => porAtributo(raiz, atributo, valor)[0];

// --- CA1: vuelta desde la ficha -------------------------------------------------------------------

test("H760 CA1: «Volver» de la ficha regresa al municipio con la pestaña, la vista, la zona y el caso", async () => {
  const busqueda = `?municipio=${INE}&tramo=${TRAMO_A}&desde=indicios&vista=mapa&zona=40.10050,-3.37900,15`;
  const { raiz } = await fichaIndicio({ busqueda });
  const volver = porClase(raiz, "pc-volver")[0];
  assert.equal(
    volver.getAttribute("href"),
    `/municipio?ine=${INE}&pestana=indicios&vista=mapa&zona=40.10050%2C-3.37900%2C15&sel=${TRAMO_A}`,
  );
  assert.equal(textoDe(volver), TEXTOS_NAVEGACION.volver_al_municipio);
});

test("H760 CA1: sin parámetros de vuelta, «Volver» va a la pestaña de su colección; los que no valen se ignoran", () => {
  assert.equal(
    enlaceVolver(`?municipio=${INE}&candidato=x`, { municipio: INE, pestana: "candidatos", id: "86222d6687cc556a" }),
    `/municipio?ine=${INE}&pestana=candidatos&vista=lista&sel=86222d6687cc556a`,
  );
  assert.equal(
    enlaceVolver("?desde=<script>&vista=otra&zona=99,999,40", { municipio: INE, pestana: "indicios", id: TRAMO_B }),
    `/municipio?ine=${INE}&pestana=indicios&vista=lista&sel=${TRAMO_B}`,
  );
});

test("H760 CA1: la ficha del tramo a verificar también vuelve al municipio y sigue encuadrando el tramo", async () => {
  const { raiz, reg } = await ficha.pintar({ busqueda: `?municipio=${INE}&candidato=${ficha.DOS_PARTES}&desde=candidatos&vista=lista` });
  const volver = porClase(raiz, "pc-volver")[0];
  assert.equal(volver.getAttribute("href"), `/municipio?ine=${INE}&pestana=candidatos&vista=lista&sel=${ficha.DOS_PARTES}`);
  assert.equal(reg.mapas[0].encuadres.length, 1);
});

test("H760 CA1: en el mapa del municipio el caso de `sel` sale resaltado y en la zona de la URL", async () => {
  const { reg, raiz } = await municipio({ busqueda: `?ine=${INE}&vista=mapa&zona=40.10050,-3.37900,15&sel=${TRAMO_B}` });
  const mapa = reg.mapas[0];
  assert.deepEqual(mapa.vista, { centro: [40.1005, -3.379], zoom: 15 });
  assert.equal(mapa.encuadres.length, 0);
  const elegido = reg.marcadores.find((m) => m.icono.opciones.className.includes("pc-marca--sel"));
  assert.ok(elegido);
  assert.ok(textoDe(porAtributo(raiz, "data-seleccion")[0]).includes(TRAMO_B));
});

// --- CA2: el mapa del municipio -------------------------------------------------------------------

test("H760 CA2: al pinchar un marcador sale su rótulo, estado, confianza y el enlace a la ficha, sin popup", async () => {
  const respuestas = { [RUTA_MIS]: mis({ decisiones: [propia(TRAMO_A, "aprobado")] }) };
  const { reg, raiz, urls } = await municipio({ busqueda: `?ine=${INE}&vista=mapa`, respuestas });
  const indice = indiceDe();
  assert.equal(reg.marcadores.length, indice.indicios.length);
  reg.marcadores[0].disparar("click");
  const tarjeta = porAtributo(raiz, "data-seleccion")[0];
  const texto = textoDe(tarjeta);
  const entrada = indice.indicios[0];
  assert.ok(texto.includes(entrada.rotulo ?? ""), texto);
  assert.ok(texto.includes(TEXTOS.estados.aprobado) && texto.includes(entrada.confianza), texto);
  const enlace = porEtiqueta(tarjeta, "a")[0];
  assert.match(enlace.getAttribute("href"), new RegExp(`^/ficha-indicio\\?municipio=${INE}&tramo=${entrada.tramo_id}&desde=indicios&vista=mapa`));
  assert.ok(urls.at(-1).includes(`sel=${entrada.tramo_id}`));
});

test("H760 CA2: el estado de cada marcador va en su texto (title) y en su símbolo, no solo en el color", async () => {
  const respuestas = { [RUTA_MIS]: mis({ decisiones: [propia(TRAMO_A, "aprobado"), propia(TRAMO_B, "rechazado")] }) };
  const { reg, raiz } = await municipio({ busqueda: `?ine=${INE}&vista=mapa`, respuestas });
  const [a, b] = reg.marcadores;
  assert.ok(a.opciones.title.endsWith(TEXTOS.estados.aprobado));
  assert.ok(b.opciones.title.endsWith(TEXTOS.estados.rechazado));
  assert.equal(textoDe(a.icono.opciones.html), "✓");
  assert.equal(textoDe(b.icono.opciones.html), "✕");
  assert.equal(typeof a.icono.opciones.html, "object", "el icono es un nodo, nunca una cadena HTML");
  const leyenda = textoDe(porClase(raiz, "pc-municipio__leyenda")[0]);
  for (const e of ["aprobado", "rechazado", "pendiente"]) assert.ok(leyenda.includes(TEXTOS.estadosCortos[e]), e);
});

test("H760 CA2: mover el mapa reescribe la zona en la URL y en el enlace de la ficha elegida", async () => {
  const { reg, raiz, urls } = await municipio({ busqueda: `?ine=${INE}&vista=mapa&zona=40.10000,-3.37000,14` });
  reg.marcadores[1].disparar("click");
  reg.mapas[0].setView([40.2, -3.4], 16);
  reg.mapas[0].disparar("moveend");
  assert.ok(urls.at(-1).includes("zona=40.20000%2C-3.40000%2C16"), urls.at(-1));
  const enlace = porEtiqueta(porAtributo(raiz, "data-seleccion")[0], "a")[0];
  assert.ok(enlace.getAttribute("href").includes("zona=40.20000%2C-3.40000%2C16"));
});

test("H760 CA2: los tramos a verificar salen en el mapa como «Tramo N» con su estado", async () => {
  const { reg } = await municipio({ busqueda: `?ine=${INE}&pestana=candidatos&vista=mapa` });
  const indice = ficha.indiceDe("completa");
  assert.equal(reg.marcadores.length, indice.candidatos.length);
  assert.ok(reg.marcadores[0].opciones.title.startsWith(TEXTOS_NAVEGACION.caso_tramo.replace("{n}", "1")));
});

// --- CA3: franja de fuentes plegable --------------------------------------------------------------

test("H760 CA3: la franja de fuentes del mapa nace plegada tras un botón con nombre y se despliega y repliega", async () => {
  for (const { raiz } of [await fichaIndicio(), await ficha.pintar()]) {
    const b = porAtributo(seccion(raiz, "mapa"), "data-plegable", "fuentes-mapa")[0];
    assert.equal(b.tagName, "button");
    assert.equal(b.getAttribute("aria-expanded"), "false");
    assert.equal(b.getAttribute("aria-controls"), "fuentes-mapa");
    assert.ok(textoDe(b).includes(TEXTOS_NAVEGACION.mostrar_fuentes));
    const panel = todos(raiz).find((n) => n.getAttribute?.("id") === "fuentes-mapa");
    assert.ok(panel.hasAttribute("hidden"));
    assert.ok(textoDe(panel).includes(TEXTOS.leyendaProcedencia));
    b.disparar("click");
    assert.equal(b.getAttribute("aria-expanded"), "true");
    assert.ok(!panel.hasAttribute("hidden"));
    b.disparar("click");
    assert.ok(panel.hasAttribute("hidden"));
  }
});

test("H760 CA3: con la franja plegada, las atribuciones obligatorias siguen en el control del mapa", async () => {
  const { reg } = await fichaIndicio();
  const textos = reg.controles[0].textos;
  assert.ok(textos.length > 0);
  assert.ok(textos.some((t) => t.includes("CC")), textos.join(" | "));
});

// --- CA4: portada y buscador ----------------------------------------------------------------------

test("H760 CA4: la portada lista los municipios con su nombre y enlaza a su página", () => {
  const documento = documentoFalso();
  arrancarPortada({ documento, municipios: MUNICIPIOS_AMBITO });
  const raiz = documento.elementos.lista;
  const items = porClase(raiz, "pc-portada__municipio");
  assert.equal(items.length, MUNICIPIOS_AMBITO.length);
  const colmenar = items.find((n) => n.getAttribute("data-ine") === INE);
  assert.ok(textoDe(colmenar).includes("Colmenar de Oreja"));
  assert.equal(porEtiqueta(colmenar, "a")[0].getAttribute("href"), `/municipio?ine=${INE}`);
  assert.equal(textoDe(porClase(raiz, "pc-ficha-aviso")[0]), TEXTOS.aviso);
});

test("H760 CA4: el buscador casa sin tildes ni mayúsculas por nombre, provincia, comunidad y código INE", () => {
  const nombres = (q) => buscarMunicipios(MUNICIPIOS_AMBITO, q).map((m) => m.nombre);
  assert.deepEqual(nombres("CHINCHON"), ["Chinchón"]);
  assert.deepEqual(nombres("salvanés"), ["Villarejo de Salvanés"]);
  assert.deepEqual(nombres("28043"), ["Colmenar de Oreja"]);
  assert.equal(nombres("madrid").length, MUNICIPIOS_AMBITO.length);
  assert.equal(nombres("comunidad de madrid").length, MUNICIPIOS_AMBITO.length);
  assert.deepEqual(nombres("  "), MUNICIPIOS_AMBITO.map((m) => m.nombre));
  assert.equal(normalizar("ÁÉÍÓÚÑ"), "aeioun");
});

test("H760 CA4: sin coincidencias dice «Sin resultados», no una lista vacía muda", () => {
  const documento = documentoFalso();
  const { buscar, campo } = arrancarPortada({ documento, municipios: MUNICIPIOS_AMBITO });
  const raiz = documento.elementos.lista;
  campo.value = "zzz";
  campo.disparar("input");
  const vacio = porAtributo(raiz, "data-sin-resultados")[0];
  assert.ok(!vacio.hasAttribute("hidden"));
  assert.ok(textoDe(vacio).includes(TEXTOS_NAVEGACION.sin_resultados));
  assert.ok(porClase(raiz, "pc-portada__lista")[0].hasAttribute("hidden"));
  assert.equal(buscar("villa").length, 2);
  assert.ok(vacio.hasAttribute("hidden"));
});

// --- CA5: municipio con dos pestañas y URL --------------------------------------------------------

test("H760 CA5: el municipio sale con su nombre y dos pestañas con su recuento", async () => {
  const { raiz, resultado } = await municipio();
  assert.ok(textoDe(porEtiqueta(raiz, "h1")[0]).includes("Colmenar de Oreja"));
  const pestanas = porAtributo(raiz, "role", "tab");
  assert.deepEqual(pestanas.map((p) => p.getAttribute("data-pestana")), ["indicios", "candidatos"]);
  assert.ok(textoDe(pestanas[0]).includes(TEXTOS_NAVEGACION.pestana_indicios));
  assert.ok(textoDe(pestanas[0]).includes(String(indiceDe().indicios.length)));
  assert.ok(textoDe(pestanas[1]).includes(String(ficha.indiceDe("completa").candidatos.length)));
  assert.equal(pestanas[0].getAttribute("aria-selected"), "true");
  assert.equal(resultado.recuentos.indicios, indiceDe().indicios.length);
});

test("H760 CA5: cambiar de pestaña y de vista conserva el estado en la URL y pinta su lista con sus filtros", async () => {
  const { raiz, urls } = await municipio();
  boton(raiz, "data-pestana", "candidatos").disparar("click");
  assert.equal(urls.at(-1), `/municipio?ine=${INE}&pestana=candidatos&vista=lista`);
  const panel = porAtributo(raiz, "role", "tabpanel")[0];
  assert.equal(panel.getAttribute("aria-labelledby"), "pestana-candidatos");
  const enlaces = porEtiqueta(panel, "a").map((a) => a.getAttribute("href"));
  assert.ok(enlaces.every((h) => h.startsWith("/ficha?") && h.includes("&desde=candidatos&vista=lista")), enlaces.join(" "));
  assert.ok(porClase(panel, "pc-cola-filtros").length === 1);
  boton(raiz, "data-vista", "mapa").disparar("click");
  assert.equal(urls.at(-1), `/municipio?ine=${INE}&pestana=candidatos&vista=mapa`);
  assert.equal(boton(raiz, "data-vista", "mapa").getAttribute("aria-pressed"), "true");
});

test("H760 CA5: la URL se valida; lo que no vale toma su valor por defecto y un INE ajeno no carga nada", async () => {
  assert.deepEqual(validarEstadoMunicipio(`?ine=${INE}&pestana=x&vista=y&zona=1,2&sel=<b>`), {
    ok: true, ine: INE, pestana: "indicios", vista: "lista", zona: null, sel: null,
  });
  assert.equal(validarEstadoMunicipio("?ine=28043&ine=28013").ok, false);
  assert.equal(validarZona("40.1,-3.4,15").zoom, 15);
  assert.equal(validarZona("91,0,10"), null);
  assert.equal(urlMunicipio({ ine: INE }), `/municipio?ine=${INE}&pestana=indicios&vista=lista`);
  const { raiz, pedir, resultado } = await municipio({ busqueda: "?ine=99999" });
  assert.equal(resultado.estado, "desconocido");
  assert.equal(pedir.llamadas.length, 0);
  assert.ok(textoDe(raiz).includes(TEXTOS_NAVEGACION.municipio_desconocido));
});

// --- CA6: municipio sin paquetes ------------------------------------------------------------------

test("H760 CA6: sin índice en una pestaña dice «Sin paquetes desplegados» y la otra sigue", async () => {
  const { raiz } = await municipio({ respuestas: { [RUTA_INDICE]: 404 } });
  const pestanas = porAtributo(raiz, "role", "tab");
  assert.ok(textoDe(pestanas[0]).includes("—"));
  assert.ok(textoDe(porAtributo(raiz, "role", "tabpanel")[0]).includes(TEXTOS_NAVEGACION.sin_paquetes));
  boton(raiz, "data-pestana", "candidatos").disparar("click");
  assert.equal(porEtiqueta(porAtributo(raiz, "role", "tabpanel")[0], "tbody").length, 1);
});

// --- CA7: centro en los índices -------------------------------------------------------------------

test("H760 CA7: un índice sin `centro` se sigue leyendo; la vista de mapa lo dice y se queda en la lista", async () => {
  const antiguo = indiceDe();
  for (const c of antiguo.indicios) delete c.centro;
  const { raiz, reg } = await municipio({ busqueda: `?ine=${INE}&vista=mapa`, respuestas: { [RUTA_INDICE]: antiguo } });
  assert.equal(reg.mapas.length, 0);
  const panel = porAtributo(raiz, "role", "tabpanel")[0];
  assert.ok(textoDe(panel).includes(TEXTOS_NAVEGACION.mapa_sin_posiciones));
  assert.equal(porEtiqueta(panel, "tbody").length, 1);
});

test("H760 CA7: `centro` es [lon, lat] finito y en rango; cualquier otra cosa es «sin posición»", () => {
  assert.deepEqual(centroDe({ centro: [-3.379, 40.1005] }), { lon: -3.379, lat: 40.1005 });
  for (const malo of [undefined, null, [1], ["a", 2], [200, 1], [1, 95], [Number.NaN, 1]]) {
    assert.equal(centroDe({ centro: malo }), null, String(malo));
  }
  const casos = casosDe("indicios", modeloColaIndicios(indiceDe(), null));
  assert.ok(casos.every((c) => c.centro !== null));
});

// --- CA8: tu motivo -------------------------------------------------------------------------------

const notaIndicio = (id, extra = {}) => ({
  esquema: "mi_nota_indicio@1",
  municipio: INE,
  tramo_id: id,
  tramo_sha256: huellaDe(id),
  decision: "rechazado",
  decidido_en: "2026-12-01T10:05:30Z",
  nota: "Sin continuidad en la ortofoto de 1956.",
  ...extra,
});

test("H760 CA8: con decisión propia y nota se ve «Tu decisión» y debajo «Tu motivo» tal cual", async () => {
  const respuestas = {
    [RUTA_MIS]: mis({ decisiones: [propia(TRAMO_A, "rechazado")] }),
    [rutaMiNotaIndicio(INE, TRAMO_A)]: notaIndicio(TRAMO_A, { nota: "<b>no es HTML</b> & sigue" }),
  };
  const { raiz, resultado } = await fichaIndicio({ respuestas });
  await resultado.decision.motivo;
  const decision = seccion(raiz, "decision");
  assert.ok(textoDe(decision).includes(`${TEXTOS.decisionPropia}${TEXTOS.estadosCortos.rechazado} · 2026-12-01 10:05 UTC`));
  const motivo = porAtributo(decision, "data-motivo")[0];
  assert.ok(!motivo.hasAttribute("hidden"));
  assert.equal(textoDe(porClase(motivo, "pc-decision__motivo-rotulo")[0]), TEXTOS_NAVEGACION.tu_motivo);
  assert.equal(textoDe(porClase(motivo, "pc-decision__motivo-texto")[0]), "<b>no es HTML</b> & sigue");
});

test("H760 CA8: sin nota (aprobación) o sin decisión propia no sale nada, y sin decisión no se pide la nota", async () => {
  const conAprobacion = {
    [RUTA_MIS]: mis({ decisiones: [propia(TRAMO_A, "aprobado")] }),
    [rutaMiNotaIndicio(INE, TRAMO_A)]: notaIndicio(TRAMO_A, { decision: "aprobado", nota: null }),
  };
  const a = await fichaIndicio({ respuestas: conAprobacion });
  assert.equal(await a.resultado.decision.motivo, null);
  assert.ok(porAtributo(a.raiz, "data-motivo")[0].hasAttribute("hidden"));
  const b = await fichaIndicio();
  assert.equal(await b.resultado.decision.motivo, null);
  assert.ok(!b.pedir.rutas().some((r) => r.includes("mi-nota")));
});

test("H760 CA8: la ficha del tramo a verificar pide `/api/mi-nota` con su id y pinta el motivo", async () => {
  const id = ficha.DOS_PARTES;
  const sha = ficha.indiceDe("completa").candidatos.find((c) => c.candidate_id === id).candidate_sha256;
  const respuestas = {
    [`/api/mis-decisiones?municipio=${INE}`]: {
      esquema: "mis_decisiones@1",
      municipio: INE,
      decisiones: [{ candidate_id: id, candidate_sha256: sha, decision: "dudoso", decidido_en: "2026-12-01T10:05:30Z", vigente: true }],
      cerrados: [],
    },
    [rutaMiNota(INE, id)]: { esquema: "mi_nota@1", municipio: INE, candidate_id: id, candidate_sha256: sha, decision: "dudoso", decidido_en: "2026-12-01T10:05:30Z", nota: "Linde dudosa." },
  };
  const { raiz, resultado } = await ficha.pintar({ respuestas });
  await resultado.decision.motivo;
  assert.ok(textoDe(seccion(raiz, "decision")).includes("Linde dudosa."));
});

// --- CA9: la lectura de la nota propia ------------------------------------------------------------

test("H760 CA9: con huella caducada el motivo sale marcado «de una versión anterior»", async () => {
  const respuestas = {
    [RUTA_MIS]: mis({ decisiones: [propia(TRAMO_A, "rechazado", false)] }),
    [rutaMiNotaIndicio(INE, TRAMO_A)]: notaIndicio(TRAMO_A, { tramo_sha256: "0".repeat(64) }),
  };
  const { raiz, resultado } = await fichaIndicio({ respuestas });
  assert.equal((await resultado.decision.motivo).anterior, true);
  const motivo = porAtributo(seccion(raiz, "decision"), "data-motivo")[0];
  assert.ok(textoDe(motivo).includes(TEXTOS_NAVEGACION.version_anterior));
  assert.equal(motivo.getAttribute("data-anterior"), "si");
});

test("H760 CA9: un fallo o una respuesta ajena de `mi-nota` no rompe la ficha y no pinta nada", async () => {
  for (const respuesta of [500, "no es json", notaIndicio(TRAMO_B), { ...notaIndicio(TRAMO_A), esquema: "otro" }, () => Promise.reject(new Error("red"))]) {
    const respuestas = { [RUTA_MIS]: mis({ decisiones: [propia(TRAMO_A, "rechazado")] }), [rutaMiNotaIndicio(INE, TRAMO_A)]: respuesta };
    const { raiz, resultado } = await fichaIndicio({ respuestas });
    assert.equal(resultado.estado, "ficha");
    assert.equal(await resultado.decision.motivo, null);
    assert.ok(porAtributo(raiz, "data-motivo")[0].hasAttribute("hidden"));
  }
  const base = { esquema: "mi_nota@1", municipio: INE, campoId: "candidate_id", campoHuella: "candidate_sha256", id: "a".repeat(16), huella: "b".repeat(64) };
  assert.equal(motivoDe(null, base), null);
  assert.equal(motivoDe({ esquema: "mi_nota@1", municipio: INE, candidate_id: "a".repeat(16), candidate_sha256: "b".repeat(64), nota: "x" }, base).anterior, false);
});

test("H760 CA9: tras decidir con nota, el motivo es el recién enviado (sin otra petición)", async () => {
  const respuestas = {
    "/api/indicios/decisiones": () => new Response(JSON.stringify({ decision_id: "0123456789abcdef", decidido_en: "2026-12-02T09:00:00Z" }), { status: 201 }),
  };
  const { raiz, resultado, pedir } = await fichaIndicio({ respuestas });
  resultado.vistaDecision.campoNota.value = "Valla nueva en el km 2.";
  await resultado.decision.decidir("rechazado");
  assert.ok(textoDe(porAtributo(raiz, "data-motivo")[0]).includes("Valla nueva en el km 2."));
  assert.ok(!pedir.rutas().some((r) => r.includes("mi-nota")));
});

// --- CA10, CA11 y CA19: imágenes de revisión ------------------------------------------------------

test("H760 CA10: un indicio sin ventana publicada pinta la serie de revisión con atribución y el aviso fijo", async () => {
  const respuestas = { [`/paquetes-indicios/${INE}/${TRAMO_C}.json`]: SIN_VENTANA, [RUTA_INDICE]: indiceSinVentana() };
  const { raiz } = await fichaIndicio({ id: TRAMO_C, respuestas, guia: GUIA });
  const imagenes = seccion(raiz, "imagenes");
  assert.equal(textoDe(porAtributo(imagenes, "data-imagenes-revision")[0]).startsWith(TEXTOS_GUIA.aviso_imagenes_revision), true);
  const imgs = porEtiqueta(imagenes, "img");
  const esperadas = SIN_VENTANA.imagenes_revision.ventanas.flatMap((v) => v.imagenes);
  assert.equal(imgs.length, esperadas.length);
  for (const [i, img] of imgs.entries()) {
    assert.equal(img.getAttribute("src"), esperadas[i].url);
    assert.ok(esUrlImagenAdmitida(esperadas[i].url));
  }
  for (const e of esperadas) assert.ok(textoDe(imagenes).includes(e.atribucion), e.atribucion);
});

test("H760 CA10: si una imagen falla, «Imagen no disponible» solo en ese hueco", async () => {
  const respuestas = { [`/paquetes-indicios/${INE}/${TRAMO_C}.json`]: SIN_VENTANA, [RUTA_INDICE]: indiceSinVentana() };
  const { raiz } = await fichaIndicio({ id: TRAMO_C, respuestas, guia: GUIA });
  const imgs = porEtiqueta(seccion(raiz, "imagenes"), "img");
  imgs[0].disparar("error");
  const imagenes = seccion(raiz, "imagenes");
  assert.equal(porEtiqueta(imagenes, "img").length, imgs.length - 1);
  assert.equal(porClase(imagenes, "pc-ficha-imagen__aviso").filter((n) => textoDe(n) === TEXTOS.imagenNoDisponible).length, 1);
});

test("H760 CA10: con el interruptor de la guía apagado no se pintan imágenes de revisión", async () => {
  const respuestas = { [`/paquetes-indicios/${INE}/${TRAMO_C}.json`]: SIN_VENTANA, [RUTA_INDICE]: indiceSinVentana() };
  const { raiz } = await fichaIndicio({ id: TRAMO_C, respuestas, guia: null });
  assert.equal(porEtiqueta(seccion(raiz, "imagenes"), "img").length, 0);
  assert.equal(porAtributo(raiz, "data-imagenes-revision").length, 0);
});

test("H760 CA11: un indicio que ya trae ventanas se ve exactamente igual, con o sin bloque de revisión", () => {
  const p = paqueteDe(TRAMO_A);
  const entrada = indiceDe().indicios.find((c) => c.tramo_id === TRAMO_A);
  const antes = modeloFichaIndicio(p, entrada, { imagenesRevision: true });
  const conBloque = { ...copia(p), imagenes_revision: copia(SIN_VENTANA.imagenes_revision) };
  assert.equal(validarPaqueteIndicio(conBloque, { municipio: INE, tramo: TRAMO_A }).ok, true);
  assert.deepEqual(modeloFichaIndicio(conBloque, entrada, { imagenesRevision: true }).imagenes, antes.imagenes);
  assert.equal(antes.imagenes.revision, null);
  assert.deepEqual(antes.imagenes, modeloFichaIndicio(p, entrada, { imagenesRevision: false }).imagenes);
});

test("H760 CA11: un bloque de revisión mal formado invalida el paquete (mensaje fijo)", () => {
  for (const malo of [{ metodo: "otro", recortado: false, ventanas: [] }, { metodo: "imagenes_revision@1", recortado: "no", ventanas: [] }, []]) {
    const p = { ...copia(SIN_VENTANA), imagenes_revision: malo };
    assert.equal(validarPaqueteIndicio(p, { municipio: INE, tramo: TRAMO_C }).ok, false);
  }
});

test("H760 CA19: con `recortado` la ficha avisa de que solo se ven las cuatro primeras ventanas", async () => {
  const recortado = copia(SIN_VENTANA);
  recortado.imagenes_revision.recortado = true;
  const respuestas = { [`/paquetes-indicios/${INE}/${TRAMO_C}.json`]: recortado, [RUTA_INDICE]: indiceSinVentana() };
  const { raiz } = await fichaIndicio({ id: TRAMO_C, respuestas, guia: GUIA });
  assert.ok(textoDe(seccion(raiz, "imagenes")).includes(TEXTOS_GUIA.imagenes_recortadas));
});

// --- CA13: aviso --------------------------------------------------------------------------------

test("H760 CA13: el aviso íntegro sale en la portada, el municipio, las colas y las fichas", async () => {
  const documento = documentoFalso();
  arrancarPortada({ documento, municipios: MUNICIPIOS_AMBITO });
  const paginas = [documento.elementos.lista, (await municipio()).raiz, (await fichaIndicio()).raiz, (await ficha.pintar()).raiz];
  for (const raiz of paginas) {
    const avisos = porClase(raiz, "pc-ficha-aviso").map(textoDe);
    assert.ok(avisos.length >= 1);
    assert.ok(avisos.includes(TEXTOS.aviso), avisos.join(" | "));
  }
});

// --- CA14: glosario -------------------------------------------------------------------------------

test("H760 CA14: con la guía encendida, los términos técnicos llevan un «?» con nombre accesible que despliega la explicación", async () => {
  const { raiz } = await fichaIndicio({ guia: GUIA });
  const ayudas = porClase(raiz, "pc-guia__boton");
  const claves = new Set(ayudas.map((b) => b.getAttribute("data-guia")));
  for (const c of ["metodo", "huella", "confianza", "criterio"]) assert.ok(claves.has(c), c);
  const metodo = ayudas.find((b) => b.getAttribute("data-guia") === "metodo");
  assert.equal(metodo.getAttribute("aria-label"), `Qué significa «${GLOSARIO.metodo.termino}»`);
  const texto = todos(raiz).find((n) => n.getAttribute?.("id") === metodo.getAttribute("aria-controls"));
  assert.ok(texto.hasAttribute("hidden"));
  metodo.disparar("click");
  assert.equal(metodo.getAttribute("aria-expanded"), "true");
  assert.equal(textoDe(texto), GLOSARIO.metodo.texto);
  const candidato = await ficha.pintar();
  assert.equal(porClase(candidato.raiz, "pc-guia__boton").length, GUIA_VALIDADA ? porClase(candidato.raiz, "pc-guia__boton").length : 0);
});

test("H760 CA14: con la guía apagada no hay ningún «?»; el interruptor y la marca van a la par y la huella es la de los textos", async () => {
  const { raiz } = await fichaIndicio({ guia: null });
  assert.equal(porClase(raiz, "pc-guia__boton").length, 0);
  assert.equal(GUIA_VALIDADA, GUIA_VALIDACION !== null);
  const huella = createHash("sha256").update(textoCanonicoGuia(), "utf8").digest("hex");
  if (GUIA_VALIDACION !== null) assert.equal(GUIA_VALIDACION, huella, `huella actual ${huella}`);
  assert.equal(guiaDeLaFicha({ activa: false }), null);
  const otro = textoCanonicoGuia().replace("no se publica", "no se difunde");
  assert.notEqual(createHash("sha256").update(otro, "utf8").digest("hex"), huella);
});

test("H760 CA14: el glosario cubre los términos de la issue y explica en lenguaje llano qué mide y qué no", () => {
  for (const c of ["metodo", "huella", "version", "apoya", "contraparte", "conjunto", "pesos", "condiciones", "puntuacion", "confianza", "criterio", "tipo", "muy_corto", "sin_eje", "franja", "calificativo"]) {
    assert.ok(GLOSARIO[c]?.texto.length > 40, c);
  }
  assert.equal(
    GLOSARIO.calificativo.texto,
    "La franja parece ocupada en parte (por ejemplo, una carretera a pocos metros). Ir al terreno no lo resuelve; solo un deslinde de la Administración. Nota interna de la revisión: no se publica ni es un dictamen.",
  );
});

// --- CA15: orden ----------------------------------------------------------------------------------

test("H760 CA15: tras el título y el aviso, primero el resumen llano y después la decisión (DOM = orden visual)", async () => {
  const indicio = (await fichaIndicio()).raiz;
  const cabecera = indicio.children[0];
  const hijosCabecera = cabecera.children.map((n) => n.tagName === "h1" ? "titulo" : n.className);
  assert.ok(hijosCabecera.indexOf("titulo") < hijosCabecera.indexOf("pc-ficha-aviso"));
  assert.deepEqual(indicio.children.slice(1, 3).map((n) => n.getAttribute("data-seccion")), ["ficha", "decision"]);
  const candidato = (await ficha.pintar()).raiz;
  assert.deepEqual(candidato.children.slice(1, 3).map((n) => n.getAttribute("data-seccion")), ["resumen", "decision"]);
});

// --- CA20: calificativo en la ficha y en la pestaña -----------------------------------------------

test("H760 CA20: la ficha del indicio ofrece «Estrechamiento: requiere deslinde» y lo envía al aprobar", async () => {
  const enviados = [];
  const respuestas = {
    "/api/indicios/decisiones": (init) => {
      enviados.push(JSON.parse(init.body));
      return new Response(JSON.stringify({ decision_id: "0123456789abcdef", decidido_en: "2026-12-02T09:00:00Z" }), { status: 201 });
    },
  };
  const { raiz, resultado } = await fichaIndicio({ respuestas });
  const caja = porAtributo(raiz, "data-calificativo", "estrechamiento_requiere_deslinde")[0];
  assert.ok(textoDe(porClase(raiz, "pc-decision__calificativos")[0]).includes("Estrechamiento de la franja"));
  caja.checked = true;
  await resultado.decision.decidir("aprobado");
  assert.deepEqual(enviados[0].calificativos, ["estrechamiento_requiere_deslinde"]);
  assert.ok(textoDe(seccion(raiz, "decision")).includes(`${TEXTOS.estadosCortos.aprobado} · estrechamiento de la franja · 2026-12-02 09:00 UTC`));
  assert.equal(caja.checked, false);
});

test("H760 CA20: con «Rechazar» y el calificativo marcado no se envía nada y se explica", async () => {
  const { raiz, resultado, pedir } = await fichaIndicio();
  porAtributo(raiz, "data-calificativo")[0].checked = true;
  resultado.vistaDecision.campoNota.value = "Nota";
  const r = await resultado.decision.decidir("rechazado");
  assert.equal(r.motivo, "calificativo_con_rechazo");
  assert.ok(!pedir.llamadas.some((l) => l.metodo === "POST"));
  assert.ok(textoDe(seccion(raiz, "decision")).includes(TEXTOS_NAVEGACION.calificativo_con_rechazo));
  assert.equal(prepararDecision({ decision: "aprobado", calificativos: [], municipio: INE, candidato: TRAMO_A, huella: "x" }).peticion.calificativos, undefined);
});

test("H760 CA20: (cambiado por la historia 839) la ficha del tramo a verificar ofrece solo los calificativos del rechazo", async () => {
  const { raiz } = await ficha.pintar();
  assert.deepEqual(
    porAtributo(raiz, "data-calificativo").map((n) => n.getAttribute("data-calificativo")),
    ["desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"],
  );
});

test("H760 CA20: «Tu decisión» muestra el calificativo que trae mis-decisiones", async () => {
  const conCalificativo = { ...propia(TRAMO_A, "aprobado"), calificativos: ["estrechamiento_requiere_deslinde"] };
  const { raiz } = await fichaIndicio({ respuestas: { [RUTA_MIS]: mis({ decisiones: [conCalificativo] }) } });
  assert.ok(textoDe(seccion(raiz, "decision")).includes(`${TEXTOS.estadosCortos.aprobado} · estrechamiento de la franja · `));
});

test("H760 CA20: la pestaña Indicios cuenta y filtra los aprobados con calificativo vigente", async () => {
  const decisiones = [
    { ...propia(TRAMO_A, "aprobado"), calificativos: ["estrechamiento_requiere_deslinde"] },
    { ...propia(TRAMO_B, "aprobado", false), calificativos: ["estrechamiento_requiere_deslinde"] },
    propia(TRAMO_C, "aprobado"),
  ];
  const { raiz } = await municipio({ respuestas: { [RUTA_MIS]: mis({ decisiones }) } });
  const panel = porAtributo(raiz, "role", "tabpanel")[0];
  const recuento = porAtributo(panel, "data-estado", "calificativo").find((n) => n.tagName === "li");
  assert.equal(textoDe(recuento).trim().split(" ")[0], "1");
  const caja = todos(panel).find((n) => n.getAttribute?.("id") === `solo-pendientes-${INE}-calificativo`);
  caja.checked = true;
  caja.disparar("change");
  const visibles = porEtiqueta(porEtiqueta(panel, "tbody")[0], "tr").filter((tr) => !tr.hasAttribute("hidden"));
  assert.equal(visibles.length, 1);
  assert.ok(textoDe(visibles[0]).includes("estrechamiento de la franja"));
});

test("H760 CA20: mis-decisiones con un calificativo fuera de la lista cerrada no vale", () => {
  const malo = mis({ decisiones: [{ ...propia(TRAMO_A, "aprobado"), calificativos: ["otro"] }] });
  assert.equal(validarMisDecisionesIndicios(malo, INE), null);
  assert.deepEqual([...CALIFICATIVOS_INDICIOS], ["estrechamiento_requiere_deslinde", "desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"]);
});
