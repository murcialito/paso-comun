// Tests de la cola y la ficha de los trozos retirados por #416 (historia #784, ADR 0138 §5). Sin
// red: el `pedir` falso sirve las fixtures producidas por el código real de `paquete-franjas
// --retirados` (#783) con el documento y el Leaflet falsos. Los casos se llaman `H784 CA<n>: …`.

import assert from "node:assert/strict";
import test from "node:test";

import { modeloColaFranjas } from "../public/js/cola-franjas.js";
import { TEXTOS, TEXTOS_FRANJAS } from "../public/js/config.js";
import {
  analizarIdFranja,
  entradaDelIndiceFranjas,
  rutaPaqueteFranja,
  validarIndiceFranjas,
  validarParametrosFranja,
} from "../public/js/paquete-franja.js";
import { CLAVES_PAQUETE_RETIRADO, validarPaqueteRetirado } from "../public/js/paquete-retirado.js";
import {
  FIXTURES_RETIRADOS,
  ID_A,
  INE,
  RUTA_DECISIONES,
  RUTA_INDICE,
  RUTA_MIS,
  busquedaDe,
  indiceRetirados,
  paqueteRetirado,
  pintarColaFranjas,
  pintarFichaFranja,
  rutaPaquete,
} from "./ayudantes-franjas.mjs";
import { porClase, porEtiqueta, seccion, todos } from "./dom-falso.mjs";

const R1 = "retirado/2804302-2/1";
const R2 = "retirado/2804302-2/2";
const textoDe = (n) => n?.textContent ?? "";
const filasDe = (raiz) => porEtiqueta(porEtiqueta(raiz, "tbody")[0], "tr");
const esError = (r) => r.resultado.estado === "error" && textoDe(r.raiz).includes(TEXTOS_FRANJAS.ficha_error);
const botonesDe = (raiz) => porEtiqueta(seccion(raiz, "decision"), "button").filter((b) => b.hasAttribute("data-decision"));
const opciones = { fixtures: FIXTURES_RETIRADOS };

// --- CA3: la cola ------------------------------------------------------------------------------

test("H784 CA3: la cola muestra los trozos retirados en el orden del índice con su motivo y una marca de origen", async () => {
  const { raiz, resultado } = await pintarColaFranjas(opciones);
  assert.equal(resultado.estado, "cola");
  const indice = indiceRetirados();
  const filas = filasDe(raiz);
  assert.equal(filas.length, indice.franjas.length);
  assert.deepEqual(
    filas.map((tr) => porEtiqueta(tr, "a")[0].getAttribute("href")),
    indice.franjas.map((c) => `/ficha-franja?${new URLSearchParams({ municipio: INE, id: c.franja_id })}`),
  );
  const retirados = filas.filter((tr) => tr.getAttribute("data-origen") === "retirado");
  assert.equal(retirados.length, 2);
  for (const tr of retirados) {
    assert.ok(textoDe(tr).includes(TEXTOS_FRANJAS.origen_retirado));
    assert.equal(porClase(tr, "pc-cola__motivo").length, 1);
  }
  // El motivo visible es el del índice, tal cual.
  const motivos = indice.franjas.filter((c) => c.origen === "retirado").map((c) => c.motivo);
  assert.deepEqual(retirados.map((tr) => textoDe(porClase(tr, "pc-cola__motivo")[0])), motivos);
  // Las franjas no llevan marca ni motivo.
  for (const tr of filas.filter((t) => t.getAttribute("data-origen") === null)) {
    assert.ok(!textoDe(tr).includes(TEXTOS_FRANJAS.origen_retirado));
    assert.equal(porClase(tr, "pc-cola__motivo").length, 0);
  }
  assert.ok(textoDe(raiz).includes(TEXTOS_FRANJAS.retirado_cola_nota));
});

test("H784 CA3: la cola de un índice sin trozos retirados es la de siempre: sin marca, sin motivo y sin nota", async () => {
  const { raiz } = await pintarColaFranjas();
  assert.ok(!textoDe(raiz).includes(TEXTOS_FRANJAS.origen_retirado));
  assert.ok(!textoDe(raiz).includes(TEXTOS_FRANJAS.retirado_cola_nota));
  assert.equal(porClase(raiz, "pc-cola__motivo").length, 0);
});

test("H784 CA3: el índice con trozos valida y sus estados salen de las decisiones propias, también para un id retirado", async () => {
  const indice = indiceRetirados();
  assert.equal(validarIndiceFranjas(indice, INE).ok, true);
  const huella = indice.franjas.find((c) => c.franja_id === R1).franja_sha256;
  const mis = {
    esquema: "mis_decisiones_franjas@1",
    municipio: INE,
    decisiones: [{ franja_id: R1, franja_sha256: huella, decision: "aprobado", decidido_en: "2026-12-01T10:05:30Z", vigente: true }],
    cerrados: [R2],
  };
  const { raiz } = await pintarColaFranjas({ ...opciones, respuestas: { [RUTA_MIS]: mis } });
  const estados = Object.fromEntries(filasDe(raiz).map((tr) => [textoDe(porEtiqueta(tr, "a")[0]) + tr.getAttribute("data-origen"), tr.getAttribute("data-estado")]));
  const porId = filasDe(raiz).map((tr) => [porClase(tr, "pc-cola__id")[0].textContent.trim(), tr.getAttribute("data-estado")]);
  assert.deepEqual(Object.fromEntries(porId)[R1], "aprobado");
  assert.deepEqual(Object.fromEntries(porId)[R2], "completo");
  assert.ok(Object.keys(estados).length > 0);
  // Una entrada de trozo sin `origen` o sin `motivo`, o una franja con ellos, no vale.
  const sinOrigen = structuredClone(indice);
  delete sinOrigen.franjas.find((c) => c.franja_id === R1).origen;
  assert.equal(validarIndiceFranjas(sinOrigen, INE).ok, false);
  const sinMotivo = structuredClone(indice);
  delete sinMotivo.franjas.find((c) => c.franja_id === R1).motivo;
  assert.equal(validarIndiceFranjas(sinMotivo, INE).ok, false);
  const franjaConOrigen = structuredClone(indice);
  franjaConOrigen.franjas[0].origen = "retirado";
  assert.equal(validarIndiceFranjas(franjaConOrigen, INE).ok, false);
  assert.equal(modeloColaFranjas(indice, null).hayRetirados, true);
});

// --- CA4: la ficha -----------------------------------------------------------------------------

test("H784 CA4: la ficha pinta la pieza en trazo fino y, resaltado, el trozo, con motivo, longitud, km y señales", async () => {
  const { raiz, resultado, reg } = await pintarFichaFranja({ ...opciones, id: R1 });
  assert.equal(resultado.estado, "ficha");
  const p = paqueteRetirado(R1);
  assert.equal(reg.mapas.length, 1);
  const geometrias = reg.geojsons.flatMap((g) => g.datos.features.map((f) => JSON.stringify(f.geometry)));
  assert.ok(geometrias.includes(JSON.stringify(p.geometria)), "la pieza");
  assert.ok(geometrias.includes(JSON.stringify(p.geometria_trozo)), "el trozo");
  // El trozo se pinta después (encima) de la pieza.
  assert.ok(geometrias.lastIndexOf(JSON.stringify(p.geometria_trozo)) > geometrias.indexOf(JSON.stringify(p.geometria)));
  const resumen = textoDe(seccion(raiz, "resumen"));
  assert.ok(resumen.includes(p.motivo_texto));
  assert.ok(resumen.includes(p.nombre));
  assert.ok(resumen.includes("100 m"));
  assert.ok(resumen.includes("de 350 m a 450 m"));
  assert.equal(porClase(raiz, "pc-ficha-motivo-retirada").length, 1);
  const senales = seccion(raiz, "senales");
  for (const s of p.senales) {
    assert.ok(textoDe(senales).includes(s.evidencia));
    assert.ok(textoDe(senales).includes(s.confianza_texto));
    assert.ok(textoDe(senales).includes(TEXTOS_FRANJAS[`senal_${s.senal}`]));
  }
  assert.equal(porEtiqueta(raiz, "h1")[0].textContent.trim(), `${TEXTOS_FRANJAS.retirado_ficha_titulo} ${R1}`);
  assert.ok(textoDe(raiz).includes(TEXTOS.aviso));
});

test("H784 CA4: la ficha pinta la procedencia (señal, capa y retirada) y el cuadro de imágenes", async () => {
  const { raiz } = await pintarFichaFranja({ ...opciones, id: R1 });
  const p = paqueteRetirado(R1);
  const procedencia = textoDe(seccion(raiz, "procedencia"));
  for (const s of p.procedencia.senal) assert.ok(procedencia.includes(s.fuente) && procedencia.includes(s.fecha_descarga));
  assert.ok(procedencia.includes(p.procedencia.capa.fuente));
  assert.ok(procedencia.includes(TEXTOS_FRANJAS.procedencia_retirada));
  assert.ok(procedencia.includes(p.procedencia.retirada.metodo));
  assert.ok(procedencia.includes(p.procedencia.retirada.huella_publicacion.slice(0, 12)));
  const imagenes = seccion(raiz, "imagenes");
  const imgs = todos(imagenes).filter((n) => n.tagName === "img");
  assert.equal(imgs.length, p.imagenes_revision.ventanas.flatMap((v) => v.imagenes).length);
  assert.ok(imgs.length > 0);
  assert.ok(imgs.every((i) => i.getAttribute("referrerpolicy") === "no-referrer"));
});

test("H784 CA4: dos botones con los textos del trozo, y un aviso visible de que la decisión no publica nada", async () => {
  const { raiz } = await pintarFichaFranja({ ...opciones, id: R1 });
  const botones = botonesDe(raiz);
  assert.deepEqual(botones.map((b) => b.getAttribute("data-decision")), ["aprobado", "rechazado"]);
  assert.deepEqual(botones.map(textoDe), ["La señal de franja es real (a comprobar en campo)", "Es calle urbana"]);
  assert.equal(TEXTOS_FRANJAS.boton_aprobar_retirado, "La señal de franja es real (a comprobar en campo)");
  assert.equal(TEXTOS_FRANJAS.boton_rechazar_retirado, "Es calle urbana");
  assert.ok(textoDe(seccion(raiz, "decision")).includes(TEXTOS_FRANJAS.aviso_sin_publicar));
  assert.ok(!textoDe(seccion(raiz, "decision")).includes("Dudoso"));
  // La ficha de una franja conserva sus textos de siempre.
  const franja = await pintarFichaFranja({ id: ID_A });
  assert.deepEqual(botonesDe(franja.raiz).map(textoDe), [TEXTOS.aprobar, TEXTOS.rechazar]);
  assert.ok(!textoDe(franja.raiz).includes(TEXTOS_FRANJAS.aviso_sin_publicar));
});

test("H784 CA4: aprobar envía el id del trozo y la huella del paquete; rechazar exige nota", async () => {
  const { resultado, pedir } = await pintarFichaFranja({
    ...opciones,
    id: R1,
    respuestas: { [RUTA_DECISIONES]: () => new Response(JSON.stringify({ decidido_en: "2026-12-05T10:00:00Z" }), { status: 201 }) },
  });
  resultado.vistaDecision.campoNota.value = "";
  assert.deepEqual(await resultado.decision.decidir("rechazado"), { estado: "no_enviada", motivo: "notaObligatoria" });
  assert.equal(pedir.llamadas.filter((l) => l.metodo === "POST").length, 0);
  assert.equal((await resultado.decision.decidir("aprobado")).estado, "registrada");
  const [post] = pedir.llamadas.filter((l) => l.metodo === "POST");
  assert.equal(post.ruta, RUTA_DECISIONES);
  assert.deepEqual(JSON.parse(post.cuerpo), { municipio: INE, franja_id: R1, franja_sha256: paqueteRetirado(R1).franja_sha256, decision: "aprobado" });
});

test("H784 CA4: la URL y la ruta del paquete llevan el id con barras y coma codificados", async () => {
  assert.equal(rutaPaqueteFranja("/paquetes-franjas/", INE, R1), `/paquetes-franjas/${INE}/retirado/2804302-2/1.json`);
  assert.equal(rutaPaqueteFranja("/paquetes-franjas/", INE, "retirado/2804301,2-3/2"), `/paquetes-franjas/${INE}/retirado/2804301%2C2-3/2.json`);
  assert.equal(rutaPaquete(R1), `/paquetes-franjas/${INE}/retirado/2804302-2/1.json`);
  assert.deepEqual(validarParametrosFranja(busquedaDe(R1)), { ok: true, municipio: INE, id: R1, pieza: "2804302-2", trozo: 1 });
  assert.ok(busquedaDe(R1).includes("%2F"));
  for (const id of ["retirado/2804302-2/0", "retirado/2804302-2/10000", "retirado/2804302-2/01", "retirado/2804302-2", "retirado/2804302-2/1/2"]) {
    assert.equal(validarParametrosFranja(busquedaDe(id)).ok, false, id);
    assert.equal(analizarIdFranja(id), null, id);
  }
  const r = await pintarFichaFranja({ ...opciones, id: R1 });
  assert.ok(r.pedir.rutas().includes(rutaPaquete(R1)));
  assert.deepEqual([...r.pedir.rutas()].sort(), [rutaPaquete(R1), RUTA_INDICE, RUTA_MIS].sort());
  assert.ok(r.pedir.llamadas.every((l) => l.metodo === "GET"));
});

test("H784 CA4: un paquete de trozo que no vale, sin la huella del índice o con otro esquema da un mensaje fijo", async () => {
  const base = () => paqueteRetirado(R1);
  const malos = [];
  const sinClave = base();
  delete sinClave.motivo_texto;
  malos.push(sinClave, { ...base(), extra: "x" }, { ...base(), esquema: "paquete_franja@1" }, { ...base(), franja_id: R2 });
  malos.push({ ...base(), trozo: 2 }, { ...base(), pieza: "2804301" }, { ...base(), municipio: "28013" });
  malos.push({ ...base(), franja_sha256: "no-es-una-huella" }, { ...base(), senales: [] }, { ...base(), km: [[1]] });
  malos.push({ ...base(), geometria_trozo: { type: "Point", coordinates: [0, 0] } });
  malos.push({ ...base(), procedencia: { senal: [], capa: base().procedencia.capa } });
  for (const paquete of malos) {
    const r = await pintarFichaFranja({ ...opciones, id: R1, respuestas: { [rutaPaquete(R1)]: paquete } });
    assert.ok(esError(r));
    assert.ok(!textoDe(r.raiz).includes("no-es-una-huella") && !textoDe(r.raiz).includes("paquete_franja@1"));
  }
  const otraHuella = base();
  otraHuella.franja_sha256 = "f".repeat(64);
  assert.ok(esError(await pintarFichaFranja({ ...opciones, id: R1, respuestas: { [rutaPaquete(R1)]: otraHuella } })));
  assert.ok(esError(await pintarFichaFranja({ ...opciones, id: "retirado/2804302-2/3" })));
  assert.equal(entradaDelIndiceFranjas(indiceRetirados(), R1, "0".repeat(64)), null);
  assert.equal(validarPaqueteRetirado(base(), { municipio: INE, id: R2 }).ok, false);
  assert.equal(validarPaqueteRetirado(base(), { municipio: INE, id: ID_A }).ok, false);
});

test("H784 CA4: las claves del paquete de trozo son las del dominio y el nuevo paquete no se pinta con la vista de franjas", () => {
  const real = paqueteRetirado(R1);
  for (const clave of Object.keys(real)) assert.ok(CLAVES_PAQUETE_RETIRADO.includes(clave), clave);
  assert.equal(real.esquema, "paquete_trozo_retirado@1");
});

// --- CA5: textos -------------------------------------------------------------------------------

test("H784 CA5: los textos del trozo retirado y los motivos de la retirada existen en la copia de config.js", () => {
  for (const clave of [
    "origen_retirado",
    "retirado_cola_nota",
    "retirado_ficha_titulo",
    "aviso_sin_publicar",
    "boton_aprobar_retirado",
    "boton_rechazar_retirado",
    "motivo_parcelacion_catalogada",
    "motivo_zona_edificada",
    "motivo_suelo_urbano",
    "motivo_suelo_urbanizable",
  ]) {
    assert.equal(typeof TEXTOS_FRANJAS[clave], "string", clave);
  }
  // El motivo del paquete es el de la copia (y la copia coincide con el texto del índice).
  const indice = indiceRetirados();
  const entrada = indice.franjas.find((c) => c.franja_id === R1);
  assert.equal(TEXTOS_FRANJAS[`motivo_${paqueteRetirado(R1).motivo}`], entrada.motivo);
});
