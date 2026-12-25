// Tests de la cola y la ficha de los indicios del backoffice (historia #567, ADR 0107 §8). Sin red:
// el `pedir` falso sirve las fixtures producidas por el código real de `paquete-indicios` (#563)
// con el documento y el Leaflet falsos. Los casos se llaman `H567 CA<n>: …` y pytest los cuenta
// por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { ESTADOS_INDICIOS, modeloColaIndicios, validarMisDecisionesIndicios } from "../public/js/cola-indicios.js";
import { CONFIG, RUTA_PAQUETES_INDICIOS, TEXTOS, TEXTOS_INDICIOS } from "../public/js/config.js";
import { rutaCauces } from "../public/js/cauces.js";
import { rutaCruces } from "../public/js/cruces.js";
import { DECISIONES_INDICIOS, prepararDecision } from "../public/js/decision.js";
import {
  CLAVES_OPCIONALES_INDICIO,
  CLAVES_PAQUETE_INDICIO,
  entradaDelIndiceIndicios,
  validarIndiceIndicios,
  validarPaqueteIndicio,
  validarParametrosIndicio,
} from "../public/js/paquete-indicio.js";
import {
  INE,
  RUTA_DECISIONES,
  RUTA_INDICE,
  RUTA_MIS,
  TRAMO_A,
  TRAMO_B,
  TRAMO_C,
  TRAMO_D,
  busquedaDe,
  copia,
  huellaDe,
  indiceDe,
  mis,
  paqueteDe,
  pintarColaIndicios,
  pintarFichaIndicio,
  propia,
  rutaPaquete,
} from "./ayudantes-indicios.mjs";
import { porClase, porEtiqueta, seccion, todos } from "./dom-falso.mjs";

const textoDe = (n) => n?.textContent ?? "";
const filasDe = (raiz) => porEtiqueta(porEtiqueta(raiz, "tbody")[0], "tr");
const esError = (r) => r.resultado.estado === "error" && textoDe(r.raiz).includes(TEXTOS_INDICIOS.ficha_error);
// Botones de la caja de decisión. Desde #760 la caja puede llevar también el «?» del glosario
// (calificativo); no es un botón de decisión y se comprueba aparte que sea solo eso.
const todosLosBotones = (raiz) => porEtiqueta(seccion(raiz, "decision"), "button");
const botonesDe = (raiz) => todosLosBotones(raiz).filter((b) => b.hasAttribute("data-decision"));

// --- CA1: cola de indicios ----------------------------------------------------------------------

test("H567 CA1: los tramos salen en el orden del índice, con rótulo o motivo sin eje, tipo, confianza y longitud", async () => {
  const { raiz } = await pintarColaIndicios();
  const indice = indiceDe();
  const filas = filasDe(raiz);
  assert.equal(filas.length, indice.indicios.length);
  filas.forEach((tr, i) => {
    const c = indice.indicios[i];
    const [a] = porEtiqueta(tr, "a");
    assert.equal(a.getAttribute("href"), `/ficha-indicio?municipio=${INE}&tramo=${c.tramo_id}`);
    assert.equal(textoDe(tr.children[0]), String(i + 1));
    const fila = textoDe(tr);
    assert.ok(fila.includes(c.rotulo ?? TEXTOS_INDICIOS.sin_eje_cola), c.tramo_id);
    assert.ok(fila.includes(c.tipo) && fila.includes(c.confianza));
    if (c.longitud_m !== null) assert.ok(fila.includes("m"));
    assert.equal(fila.includes(TEXTOS_INDICIOS.muy_corto), c.muy_corto === true, c.tramo_id);
  });
});

test("H567 CA1: la cola nunca reordena: un índice con otro orden sale con ese orden", async () => {
  const indice = indiceDe();
  indice.indicios.reverse();
  const { raiz } = await pintarColaIndicios({ respuestas: { [RUTA_INDICE]: indice } });
  const ids = filasDe(raiz).map((tr) => porEtiqueta(tr, "a")[0].getAttribute("href").split("tramo=")[1]);
  assert.deepEqual(ids, [TRAMO_D, TRAMO_C, TRAMO_B, TRAMO_A]);
});

test("H567 CA1: el estado es el de quien mira (pendiente, aprobado, rechazado, caducada, completo) con resumen", async () => {
  const respuesta = mis({
    decisiones: [propia(TRAMO_A, "aprobado"), propia(TRAMO_B, "rechazado"), propia(TRAMO_C, "aprobado", false)],
    cerrados: [TRAMO_D],
  });
  const { raiz } = await pintarColaIndicios({ respuestas: { [RUTA_MIS]: respuesta } });
  const estados = filasDe(raiz).map((tr) => tr.getAttribute("data-estado"));
  assert.deepEqual(estados, ["aprobado", "rechazado", "caducada", "completo"]);
  const resumen = porClase(raiz, "pc-cola-resumen__estado").map((n) => n.getAttribute("data-estado"));
  assert.deepEqual(resumen, ["pendiente", "aprobado", "rechazado", "caducada", "completo"]);
  assert.ok(!resumen.includes("dudoso") && !resumen.includes("en_disputa"));
  assert.ok(!ESTADOS_INDICIOS.includes("dudoso"));
});

test("H567 CA1: «en disputa» solo lo ve quien desempata, sin alias ni decisiones ajenas", async () => {
  const disputa = {
    tramo_id: TRAMO_A,
    tramo_sha256: huellaDe(TRAMO_A),
    decisiones: [
      { revisora: "ana-g", decision: "aprobado", decidido_en: "2026-12-01T09:00:00Z" },
      { revisora: "luis-r", decision: "rechazado", decidido_en: "2026-12-01T09:30:00Z" },
    ],
  };
  const con = await pintarColaIndicios({ respuestas: { [RUTA_MIS]: mis({ disputas: [disputa] }) } });
  assert.equal(filasDe(con.raiz)[0].getAttribute("data-estado"), "en_disputa");
  assert.ok(!textoDe(con.raiz).includes("ana-g") && !textoDe(con.raiz).includes("luis-r"));
  const sin = await pintarColaIndicios();
  assert.equal(porClase(sin.raiz, "pc-estado--en_disputa").length, 0);
});

test("H567 CA1: un municipio sin índice desplegado sale «sin paquetes desplegados» sin romper los demás", async () => {
  const { raiz, pedir, resultados } = await pintarColaIndicios({ municipios: ["28013", INE, "28052"] });
  const secciones = porClase(raiz, "pc-ficha-seccion");
  assert.equal(secciones.length, 3);
  assert.ok(textoDe(secciones[0]).includes(TEXTOS_INDICIOS.sin_paquetes));
  assert.ok(textoDe(secciones[2]).includes(TEXTOS_INDICIOS.sin_paquetes));
  assert.equal(filasDe(secciones[1]).length, 4);
  assert.equal(resultados[0].modelo, null);
  // Sin índice no se piden las decisiones de ese municipio.
  assert.deepEqual(pedir.rutas().filter((r) => r.startsWith("/api/")), [RUTA_MIS]);
});

test("H567 CA1: sin respuesta de la API la cola no inventa estados", async () => {
  const { raiz } = await pintarColaIndicios({ respuestas: { [RUTA_MIS]: 503 } });
  assert.ok(textoDe(raiz).includes(TEXTOS.errorDecisiones));
  for (const tr of filasDe(raiz)) assert.ok(textoDe(tr).includes(TEXTOS.estadoNoDisponible));
});

test("H567 CA1: validarMisDecisionesIndicios rechaza «dudoso», otro esquema, otro municipio y ids malos", () => {
  assert.notEqual(validarMisDecisionesIndicios(mis(), INE), null);
  assert.equal(validarMisDecisionesIndicios(mis({ decisiones: [{ ...propia(TRAMO_A, "dudoso") }] }), INE), null);
  assert.equal(validarMisDecisionesIndicios({ ...mis(), esquema: "mis_decisiones@1" }, INE), null);
  assert.equal(validarMisDecisionesIndicios(mis({ municipio: "28013" }), INE), null);
  assert.equal(validarMisDecisionesIndicios(mis({ cerrados: ["no-es-un-id"] }), INE), null);
  assert.equal(validarMisDecisionesIndicios(null, INE), null);
  const indice = validarIndiceIndicios(indiceDe(), INE);
  assert.ok(indice.ok);
  assert.equal(modeloColaIndicios(indice.indice, null).decisionesDisponibles, false);
});

// --- CA2: ficha del indicio ---------------------------------------------------------------------

test("H567 CA2: los parámetros se validan antes de pedir nada", async () => {
  for (const busqueda of [
    "",
    `?municipio=${INE}`,
    `?tramo=${TRAMO_A}`,
    `?municipio=${INE}&tramo=no-es-un-tramo`,
    `?municipio=1&tramo=${TRAMO_A}`,
    `?municipio=${INE}&municipio=${INE}&tramo=${TRAMO_A}`,
    `?municipio=${INE}&tramo=${TRAMO_A}&tramo=${TRAMO_B}`,
    `?municipio=${INE}&tramo=${TRAMO_A}-0`,
    `?municipio=${INE}&candidato=${TRAMO_A}`,
  ]) {
    assert.equal(validarParametrosIndicio(busqueda).ok, false, busqueda);
    const r = await pintarFichaIndicio({ busqueda });
    assert.ok(esError(r), busqueda);
    assert.equal(r.pedir.llamadas.length, 0, busqueda);
  }
  assert.deepEqual(validarParametrosIndicio(busquedaDe(TRAMO_C)), { ok: true, municipio: INE, tramo: TRAMO_C });
});

test("H567 CA2: un paquete que no vale, sin la huella del índice o fuera del índice da un mensaje fijo sin repetir valores", async () => {
  const malos = [];
  const sinClave = paqueteDe(TRAMO_A);
  delete sinClave.entorno;
  malos.push(sinClave);
  malos.push({ ...paqueteDe(TRAMO_A), extra: "x" });
  malos.push({ ...paqueteDe(TRAMO_A), esquema: "paquete@2" });
  malos.push({ ...paqueteDe(TRAMO_A), tramo_id: TRAMO_B });
  malos.push({ ...paqueteDe(TRAMO_A), municipio: "28013" });
  malos.push({ ...paqueteDe(TRAMO_A), tramo_sha256: "no-es-una-huella" });
  malos.push({ ...paqueteDe(TRAMO_A), geometria: { type: "Point", coordinates: [0, 0] } });
  malos.push({ ...paqueteDe(TRAMO_A), entorno: { vias_pecuarias: { estado: "sin_datos" }, camino_actual: { estado: "sin_datos", motivo: "x" } } });
  for (const paquete of malos) {
    const r = await pintarFichaIndicio({ respuestas: { [rutaPaquete(TRAMO_A)]: paquete } });
    assert.ok(esError(r));
    assert.ok(!textoDe(r.raiz).includes("paquete@2") && !textoDe(r.raiz).includes("no-es-una-huella"));
  }
  const otraHuella = paqueteDe(TRAMO_A);
  otraHuella.tramo_sha256 = "f".repeat(64);
  assert.ok(esError(await pintarFichaIndicio({ respuestas: { [rutaPaquete(TRAMO_A)]: otraHuella } })));
  const fuera = indiceDe();
  fuera.indicios = fuera.indicios.filter((c) => c.tramo_id !== TRAMO_A);
  assert.ok(esError(await pintarFichaIndicio({ respuestas: { [RUTA_INDICE]: fuera } })));
  assert.ok(esError(await pintarFichaIndicio({ respuestas: { [RUTA_INDICE]: 404 } })));
  assert.ok(esError(await pintarFichaIndicio({ respuestas: { [rutaPaquete(TRAMO_A)]: "{no es json" } })));
  assert.ok(esError(await pintarFichaIndicio({ id: "ffffffffffffffff" })));
  const indice = indiceDe();
  assert.equal(entradaDelIndiceIndicios(indice, TRAMO_A, "0".repeat(64)), null);
  assert.equal(validarIndiceIndicios({ ...indice, municipio: "28013" }, INE).ok, false);
  assert.equal(validarIndiceIndicios({ ...indice, indicios: [indice.indicios[0], indice.indicios[0]] }, INE).ok, false);
  assert.equal(validarPaqueteIndicio(paqueteDe(TRAMO_A), { municipio: INE, tramo: TRAMO_B }).ok, false);
});

test("H567 CA2: arriba va el aviso del paquete y después la ficha publicada, el tramo, la convergencia y el estado jurídico", async () => {
  const { raiz, resultado } = await pintarFichaIndicio();
  assert.equal(resultado.estado, "ficha");
  const p = paqueteDe(TRAMO_A);
  const cabecera = porClase(raiz, "pc-ficha-cabecera")[0];
  // #760 (CA13): primero el aviso del backoffice (el de todas las páginas) y luego el del paquete.
  assert.deepEqual(porClase(cabecera, "pc-ficha-aviso").map(textoDe), [TEXTOS.aviso, p.aviso]);
  assert.equal(raiz.children[0], cabecera);
  const orden = raiz.children.map((n) => n.getAttribute("data-seccion"));
  // #760 (CA15): la ficha publicada (el resumen llano) va antes que la decisión.
  assert.deepEqual(orden.slice(1), ["ficha", "decision", "tramo", "mapa", "convergencia", "estado_juridico", "imagenes", "evidencia"]);
  const ficha = textoDe(seccion(raiz, "ficha"));
  for (const t of [p.propiedades.etiqueta, p.propiedades.texto, p.propiedades.confianza, p.propiedades.criterio, p.propiedades.aviso]) {
    assert.ok(ficha.includes(t), t);
  }
  const tramo = textoDe(seccion(raiz, "tramo"));
  assert.ok(tramo.includes(p.propiedades.tramo.rotulo) && tramo.includes(p.propiedades.tramo.aviso));
  const conv = textoDe(seccion(raiz, "convergencia"));
  for (const f of p.propiedades.convergencia.filas) assert.ok(conv.includes(f.rotulo) && conv.includes(f.texto));
  const juridico = textoDe(seccion(raiz, "estado_juridico"));
  for (const e of p.propiedades.estado_juridico) {
    assert.ok(juridico.includes(e.texto));
    for (const a of e.actos) assert.ok(juridico.includes(a.cita));
  }
  const evidencia = textoDe(seccion(raiz, "evidencia"));
  for (const e of p.propiedades.evidencia) assert.ok(evidencia.includes(e.fuente));
});

test("H567 CA2: un tramo sin eje dice su motivo y un indicio sin estado jurídico lo dice", async () => {
  const { raiz } = await pintarFichaIndicio({ id: TRAMO_C });
  const p = paqueteDe(TRAMO_C);
  const tramo = textoDe(seccion(raiz, "tramo"));
  assert.ok(tramo.includes(TEXTOS_INDICIOS.sin_eje + p.propiedades.tramo.motivo));
  const b = await pintarFichaIndicio({ id: TRAMO_B });
  assert.ok(textoDe(seccion(b.raiz, "tramo")).includes(TEXTOS_INDICIOS.muy_corto));
  assert.ok(textoDe(seccion(b.raiz, "estado_juridico")).includes(TEXTOS_INDICIOS.sin_estado_juridico));
});

test("H567 CA2: «antes y ahora» solo carga imágenes de los hosts de la CSP y sin ellos avisa", async () => {
  const { raiz } = await pintarFichaIndicio();
  const imgs = porEtiqueta(seccion(raiz, "imagenes"), "img");
  const p = paqueteDe(TRAMO_A);
  assert.equal(imgs.length, p.propiedades.imagenes_comparacion.ventanas[0].imagenes.length);
  for (const img of imgs) assert.equal(new URL(img.getAttribute("src")).hostname, "www.ign.es");
  const mala = paqueteDe(TRAMO_A);
  mala.propiedades.imagenes_comparacion.ventanas[0].imagenes[0].url = "https://ejemplo.invalid/x.png";
  const r = await pintarFichaIndicio({ respuestas: { [rutaPaquete(TRAMO_A)]: mala } });
  assert.equal(porEtiqueta(seccion(r.raiz, "imagenes"), "img").length, 1);
  assert.ok(textoDe(seccion(r.raiz, "imagenes")).includes(TEXTOS.enlaceNoAdmitido));
});

test("H567 CA2: el mapa dibuja el tramo y el entorno, y lo que no hay sale «Sin datos: <motivo>»", async () => {
  const { reg, raiz } = await pintarFichaIndicio();
  const p = paqueteDe(TRAMO_A);
  assert.equal(reg.mapas.length, 1);
  const geometrias = reg.geojsons.flatMap((g) => g.datos.features.map((f) => JSON.stringify(f.geometry)));
  assert.ok(geometrias.includes(JSON.stringify(p.geometria)));
  for (const f of p.entorno.vias_pecuarias.features) assert.ok(geometrias.includes(JSON.stringify(f.geometria)));
  const leyenda = textoDe(porClase(raiz, "pc-ficha-leyenda")[0]);
  assert.ok(leyenda.includes(`${TEXTOS_INDICIOS.capa_camino_actual}: ${TEXTOS.sinDatos}${p.entorno.camino_actual.motivo}`));
  assert.ok(leyenda.includes(TEXTOS_INDICIOS.capa_tramo));
  const sinMapa = await pintarFichaIndicio({ conMapa: false });
  assert.equal(sinMapa.resultado.mapa, null);
});

test("H567 CA2: el modelo cubre todas las claves del paquete (una clave nueva rompe este test)", () => {
  // #760: `imagenes_revision` es opcional (solo en los indicios sin ventana publicada).
  const obligatorias = CLAVES_PAQUETE_INDICIO.filter((k) => !CLAVES_OPCIONALES_INDICIO.includes(k));
  assert.deepEqual(obligatorias.sort(), Object.keys(paqueteDe(TRAMO_A)).sort());
  assert.equal(validarPaqueteIndicio(paqueteDe(TRAMO_A), { municipio: INE, tramo: TRAMO_A }).ok, true);
});

// --- CA3: la ficha es ciega ----------------------------------------------------------------------

test("H567 CA3: la ficha solo pide el paquete, el índice y `mis-decisiones` de indicios", async () => {
  const { pedir } = await pintarFichaIndicio();
  // Con los cruces encendidos (#747) pide además el `cruces.json` de su municipio: solo lectura y
  // sin decisiones de nadie, así que la ficha sigue ciega.
  const cruces = CONFIG.cruces.activo ? [rutaCruces(RUTA_PAQUETES_INDICIOS, INE)] : [];
  // Y, con los cruces de cauce encendidos (#1011), el `cauces.json` de su municipio (igual).
  const cauces = CONFIG.cauces.activo ? [rutaCauces(RUTA_PAQUETES_INDICIOS, INE)] : [];
  assert.deepEqual([...pedir.rutas()].sort(), [rutaPaquete(TRAMO_A), RUTA_INDICE, RUTA_MIS, ...cruces, ...cauces].sort());
  assert.ok(pedir.llamadas.every((l) => l.metodo === "GET"));
  assert.ok(!pedir.rutas().some((r) => r.includes("exportar") || r.startsWith("/api/mis-decisiones")));
});

test("H567 CA3: no muestra decisiones de otras personas salvo las de la disputa a quien desempata", async () => {
  const disputa = {
    tramo_id: TRAMO_A,
    tramo_sha256: huellaDe(TRAMO_A),
    decisiones: [
      { revisora: "ana-g", decision: "aprobado", decidido_en: "2026-12-01T09:00:00Z" },
      { revisora: "luis-r", decision: "rechazado", decidido_en: "2026-12-01T09:30:00Z" },
    ],
  };
  const con = await pintarFichaIndicio({ respuestas: { [RUTA_MIS]: mis({ disputas: [disputa] }) } });
  const texto = textoDe(seccion(con.raiz, "decision"));
  assert.ok(texto.includes("ana-g: Aprobado · 2026-12-01 09:00 UTC"));
  assert.ok(texto.includes("luis-r: Rechazado · 2026-12-01 09:30 UTC"));
  const sin = await pintarFichaIndicio();
  assert.ok(!textoDe(sin.raiz).includes("ana-g"));
  assert.ok(porClase(sin.raiz, "pc-decision__desempate")[0].hasAttribute("hidden"));
  const cerrado = await pintarFichaIndicio({ respuestas: { [RUTA_MIS]: mis({ cerrados: [TRAMO_A] }) } });
  assert.ok(textoDe(seccion(cerrado.raiz, "decision")).includes(TEXTOS.cerradoTexto));
});

// --- CA4: Tu decisión -----------------------------------------------------------------------------

const visibles = (raiz) => botonesDe(raiz).filter((b) => !b.hasAttribute("hidden"));

test("H567 CA4: solo hay dos botones, Aprobar y Rechazar, y ninguno dice «Dudoso»", async () => {
  const { raiz } = await pintarFichaIndicio();
  const botones = botonesDe(raiz);
  assert.deepEqual(botones.map((b) => b.getAttribute("data-decision")), ["aprobado", "rechazado"]);
  const otros = todosLosBotones(raiz).filter((b) => !b.hasAttribute("data-decision") && !b.hasAttribute("data-motivo-rapido"));
  assert.ok(otros.every((b) => b.className === "pc-guia__boton" && b.textContent === "?"));
  assert.ok(!textoDe(seccion(raiz, "decision")).includes("Dudoso"));
  assert.deepEqual(DECISIONES_INDICIOS, ["aprobado", "rechazado"]);
  assert.equal(prepararDecision({ decision: "dudoso", municipio: INE, candidato: TRAMO_A, huella: "x", admitidas: DECISIONES_INDICIOS }).ok, false);
});

test("H567 CA4: aprobar envía POST /api/indicios/decisiones con el tramo y la huella del paquete abierto", async () => {
  const { raiz, pedir, resultado } = await pintarFichaIndicio({
    respuestas: { [RUTA_DECISIONES]: () => new Response(JSON.stringify({ decidido_en: "2026-12-05T10:00:00Z" }), { status: 201 }) },
  });
  assert.equal(visibles(raiz).length, 2);
  const enviada = await resultado.decision.decidir("aprobado");
  assert.equal(enviada.estado, "registrada");
  const [post] = pedir.llamadas.filter((l) => l.metodo === "POST");
  assert.equal(post.ruta, RUTA_DECISIONES);
  assert.deepEqual(JSON.parse(post.cuerpo), {
    municipio: INE,
    tramo_id: TRAMO_A,
    tramo_sha256: paqueteDe(TRAMO_A).tramo_sha256,
    decision: "aprobado",
  });
  assert.ok(textoDe(seccion(raiz, "decision")).includes(TEXTOS.decisionRegistrada));
});

test("H567 CA4: la huella enviada es la del paquete abierto aunque el índice haya cambiado después", async () => {
  const { resultado, pedir } = await pintarFichaIndicio({
    respuestas: { [RUTA_DECISIONES]: () => new Response("{}", { status: 409 }) },
  });
  await resultado.decision.decidir("aprobado");
  assert.equal(JSON.parse(pedir.llamadas.at(-1).cuerpo).tramo_sha256, huellaDe(TRAMO_A));
});

test("H567 CA4: la nota es obligatoria al rechazar y al desempatar, con tope de 500", async () => {
  const { resultado, pedir, vistaDecision } = await (async () => {
    const r = await pintarFichaIndicio();
    return { ...r.resultado, pedir: r.pedir, resultado: r.resultado };
  })();
  vistaDecision.campoNota.value = "   ";
  const sin = await resultado.decision.decidir("rechazado");
  assert.deepEqual(sin, { estado: "no_enviada", motivo: "notaObligatoria" });
  vistaDecision.campoNota.value = "x".repeat(501);
  assert.deepEqual(await resultado.decision.decidir("rechazado"), { estado: "no_enviada", motivo: "notaLarga" });
  assert.equal(pedir.llamadas.filter((l) => l.metodo === "POST").length, 0);
  const disputa = {
    tramo_id: TRAMO_A,
    tramo_sha256: huellaDe(TRAMO_A),
    decisiones: [
      { revisora: "ana-g", decision: "aprobado", decidido_en: "2026-12-01T09:00:00Z" },
      { revisora: "luis-r", decision: "rechazado", decidido_en: "2026-12-01T09:30:00Z" },
    ],
  };
  const d = await pintarFichaIndicio({ respuestas: { [RUTA_MIS]: mis({ disputas: [disputa] }) } });
  d.resultado.vistaDecision.campoNota.value = "";
  assert.deepEqual(await d.resultado.decision.decidir("aprobado"), { estado: "no_enviada", motivo: "notaObligatoria" });
  d.resultado.vistaDecision.campoNota.value = "x".repeat(500);
  d.pedir.llamadas.length = 0;
  await d.resultado.decision.decidir("aprobado");
  assert.equal(d.pedir.llamadas.filter((l) => l.metodo === "POST").length, 1);
});

test("H567 CA4: los errores de la API salen con los textos fijos existentes, sin repetir lo recibido", async () => {
  const casos = [
    [403, "sin_permiso", "sin_permiso"],
    [409, "huella_caducada", "huella_caducada"],
    [409, "revision_completa", "revision_completa"],
    [409, "conflicto", "conflicto"],
    [422, "nota_no_valida", "nota_no_valida"],
    [500, "otra-cosa-sensible", "general"],
  ];
  for (const [estado, codigo, clave] of casos) {
    const r = await pintarFichaIndicio({
      respuestas: { [RUTA_DECISIONES]: () => new Response(JSON.stringify({ error: codigo }), { status: estado }) },
    });
    const salida = await r.resultado.decision.decidir("aprobado");
    assert.equal(salida.clave, clave);
    const texto = textoDe(seccion(r.raiz, "decision"));
    assert.ok(texto.includes(TEXTOS.errores[clave]));
    assert.ok(!texto.includes("otra-cosa-sensible"));
  }
  const red = await pintarFichaIndicio({
    respuestas: {
      [RUTA_DECISIONES]: () => {
        throw new Error("sin red");
      },
    },
  });
  assert.equal((await red.resultado.decision.decidir("aprobado")).clave, "red");
});

// --- CA5: textos nuevos ---------------------------------------------------------------------------

test("H567 CA5: TEXTOS_INDICIOS está congelado y todos sus textos son cadenas no vacías", () => {
  assert.ok(Object.isFrozen(TEXTOS_INDICIOS));
  for (const [clave, valor] of Object.entries(TEXTOS_INDICIOS)) {
    assert.equal(typeof valor, "string", clave);
    assert.ok(valor.trim() !== "", clave);
  }
});

// --- CA6: nada se rompe ---------------------------------------------------------------------------

test("H567 CA6: las páginas pintadas no llevan referencias catastrales ni titularidad", async () => {
  const f = await pintarFichaIndicio();
  const c = await pintarColaIndicios();
  const REF = /\b\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2}\b/;
  for (const nodo of [f.raiz, c.raiz]) {
    for (const n of [nodo, ...todos(nodo)]) assert.ok(!REF.test(textoDe(n)));
  }
  assert.ok(copia(paqueteDe(TRAMO_D)).propiedades.ids_anteriores.length === 1);
});

// --- H648: cada celda lleva el rótulo de su columna ------------------------------------------

const rotulosDe = (raiz) => porEtiqueta(porEtiqueta(raiz, "thead")[0], "th").map(textoDe);
function celdasConRotulo(raiz) {
  const rotulos = rotulosDe(raiz);
  const filas = filasDe(raiz);
  assert.ok(filas.length > 0);
  for (const tr of filas) {
    assert.equal(tr.children.length, rotulos.length);
    tr.children.forEach((celda, i) => assert.equal(celda.getAttribute("data-etiqueta"), rotulos[i]));
  }
}

test("H648 CA7: cada celda de la cola de indicios lleva `data-etiqueta` igual a su cabecera", async () => {
  const { raiz } = await pintarColaIndicios();
  celdasConRotulo(raiz);
});
