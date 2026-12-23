// Tests de la ficha del candidato (historia #394, ADR 0086). Sin red: el `pedir` falso sirve
// las fixtures producidas por el código real de `paquete-evidencia` (CA14), con el documento y el
// Leaflet falsos. Los casos se llaman `H394 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { CONFIG } from "../../../site/config.js";
import { CSP } from "../src/respuestas.js";
import { FONDOS, ROTULOS_SENAL, TEXTOS } from "../public/js/config.js";
import { escaparTexto } from "../public/js/mapa-ficha.js";
import {
  CABECERA,
  CLAVES_OPCIONALES_PAQUETE,
  HOSTS_IMAGEN,
  SECCIONES,
  esUrlImagenAdmitida,
  modeloFicha,
  validarIndice,
  validarPaquete,
  validarParametros,
  zonaSuperaTramo,
} from "../public/js/paquete.js";
import { crearVistaFicha } from "../public/js/vista-ficha.js";
import {
  CATASTRO,
  DOS_PARTES,
  INE,
  SIN_PRIORIDAD,
  busquedaDe,
  candidatosDe,
  copia,
  indiceDe,
  paqueteDe,
  pintar,
} from "./ayudantes-ficha.mjs";
import { clases, documentoFalso, porClase, porEtiqueta, seccion, todos } from "./dom-falso.mjs";

const RUTA_PAQUETE = (id) => `/paquetes/${INE}/${id}.json`;
const RUTA_INDICE = `/paquetes/${INE}/indice.json`;
const textoDe = (nodo) => nodo?.textContent ?? "";
const esError = (r) => r.resultado.estado === "error" && textoDe(r.raiz).includes(TEXTOS.errorFicha);

// --- CA1: mapa con las capas del paquete y la cita de procedencia ----------------------------

test("H394 CA1: el mapa dibuja el tramo, las tres capas y las zonas, todas encendidas al cargar", async () => {
  const { reg } = await pintar();
  const [mapa] = reg.mapas;
  assert.equal(reg.grupos.length, 5);
  for (const grupo of reg.grupos) assert.ok(mapa.hasLayer(grupo));
  const p = paqueteDe("completa", DOS_PARTES);
  const tramo = reg.grupos.at(-1).capas[1];
  assert.deepEqual(tramo.datos.features[0].geometry, p.tramo.geometria);
  const geometrias = reg.geojsons.flatMap((g) => g.datos.features.map((f) => JSON.stringify(f.geometry)));
  for (const capa of ["vias_pecuarias", "camino_actual", "camino_asfaltado"]) {
    for (const e of p.capas[capa].elementos) assert.ok(geometrias.includes(JSON.stringify(e.geometria)), capa);
  }
  for (const r of p.discrepancias.registros) assert.ok(geometrias.includes(JSON.stringify(r.zona)));
});

test("H394 CA1: cada capa con datos y el tramo citan su procedencia en la atribución del mapa", async () => {
  const { reg } = await pintar();
  const textos = reg.controles[0].textos;
  const p = paqueteDe("completa", DOS_PARTES);
  const fuentes = [p.tramo.procedencia, ...Object.values(p.capas).map((c) => c.procedencia)];
  for (const procedencia of fuentes) {
    assert.ok(textos.some((t) => t.includes(escaparTexto(procedencia.fuente))), procedencia.fuente);
    assert.ok(textos.some((t) => t.includes(escaparTexto(procedencia.licencia))));
  }
  const orto = FONDOS.find((f) => f.id === "ortofoto");
  for (const a of orto.atribuciones) assert.ok(textos.includes(a));
});

test("H394 CA1: lo que deriva de Catastro lleva su cita en la atribución y en la leyenda", async () => {
  const { reg, raiz } = await pintar({ id: CATASTRO });
  const p = paqueteDe("completa", CATASTRO);
  assert.ok(p.tramo.procedencia.cita.startsWith("Dirección General del Catastro"));
  assert.ok(reg.controles[0].textos.some((t) => t.includes(p.tramo.procedencia.cita)));
  assert.ok(textoDe(seccion(raiz, "mapa")).includes(p.tramo.procedencia.cita));
});

test("H394 CA1: la leyenda repite en texto la procedencia de cada capa", async () => {
  const { raiz } = await pintar();
  const leyenda = textoDe(porClase(raiz, "pc-ficha-leyenda")[0]);
  for (const titulo of Object.values(TEXTOS.capas)) assert.ok(leyenda.includes(titulo), titulo);
  assert.ok(leyenda.includes("via_pecuaria_oficial (sintético)"));
});

test("H394 CA1: el tooltip de una vía pecuaria es un nodo con nombre, tipo y anchura legal", async () => {
  const { reg } = await pintar();
  const vias = reg.geojsons.find((g) => g.subcapas.some((s) => s.tooltips.length));
  assert.ok(vias);
  const p = paqueteDe("completa", DOS_PARTES);
  vias.subcapas.forEach((sub, i) => {
    const [{ contenido, opciones }] = sub.tooltips;
    assert.equal(typeof contenido, "function");
    assert.equal(opciones.sticky, true);
    const nodo = contenido();
    assert.equal(typeof nodo, "object");
    const e = p.capas.vias_pecuarias.elementos[i];
    for (const t of [e.nombre, e.tipo, TEXTOS.anchuraLegal + e.anchura_legal.texto]) {
      assert.ok(nodo.textContent.includes(t), t);
    }
  });
});

test("H394 CA1: encuadre al tramo y aviso de fondo si falla una tesela, con las capas dibujadas", async () => {
  const { reg, raiz } = await pintar();
  const [mapa] = reg.mapas;
  const [{ limites, opciones }] = mapa.encuadres;
  const coords = paqueteDe("completa", DOS_PARTES).tramo.geometria.coordinates.flat();
  const lons = coords.map((c) => c[0]);
  const lats = coords.map((c) => c[1]);
  assert.deepEqual(limites, [
    [Math.min(...lats), Math.min(...lons)],
    [Math.max(...lats), Math.max(...lons)],
  ]);
  assert.ok(opciones.padding);
  const aviso = porClase(raiz, "pc-ficha-mapa__aviso")[0];
  assert.ok(aviso.hasAttribute("hidden"));
  reg.tiles.find((t) => mapa.hasLayer(t)).disparar("tileerror");
  assert.ok(!aviso.hasAttribute("hidden"));
  assert.equal(textoDe(aviso), TEXTOS.mapaBaseNoDisponible);
  assert.equal(TEXTOS.mapaBaseNoDisponible, CONFIG.textos.mapaBaseNoDisponible);
  for (const grupo of reg.grupos) assert.ok(mapa.hasLayer(grupo));
});

test("H394 CA1: el control de capas apaga y enciende cada capa y cambia de fondo", async () => {
  const { reg, raiz } = await pintar();
  const [mapa] = reg.mapas;
  const cajas = porEtiqueta(raiz, "input").filter((i) => i.getAttribute("type") === "checkbox" && i.getAttribute("value") !== null);
  const tramo = cajas.find((c) => c.getAttribute("value") === "tramo");
  const grupoTramo = reg.grupos.at(-1);
  tramo.checked = false;
  tramo.disparar("change");
  assert.ok(!mapa.hasLayer(grupoTramo));
  tramo.checked = true;
  tramo.disparar("change");
  assert.ok(mapa.hasLayer(grupoTramo));
  const radio = porEtiqueta(raiz, "input").find((i) => i.getAttribute("value") === "mapa");
  radio.disparar("change");
  const gris = reg.tiles.find((t) => t.datos === FONDOS[0].url);
  assert.ok(mapa.hasLayer(gris));
  assert.ok(reg.controles[0].textos.includes(FONDOS[0].atribuciones[0]));
});

// --- CA2: serie de ortofotos una junto a otra ------------------------------------------------

test("H394 CA2: cada ortofoto en el orden del paquete, con su año, su atribución y su trazo", async () => {
  const { raiz } = await pintar();
  const p = paqueteDe("completa", DOS_PARTES);
  const [ventana] = p.imagenes.ventanas;
  const figuras = porClase(seccion(raiz, "imagenes"), "pc-ficha-figura");
  assert.equal(figuras.length, ventana.imagenes.length);
  figuras.forEach((figura, i) => {
    const esperada = ventana.imagenes[i];
    const [img] = porEtiqueta(figura, "img");
    assert.equal(img.getAttribute("src"), esperada.url);
    assert.equal(img.getAttribute("width"), String(ventana.ancho_px));
    assert.equal(img.getAttribute("height"), String(ventana.alto_px));
    assert.equal(img.getAttribute("alt"), esperada.texto_alternativo);
    assert.equal(img.getAttribute("loading"), "lazy");
    assert.equal(img.getAttribute("decoding"), "async");
    assert.equal(img.getAttribute("referrerpolicy"), "no-referrer");
    assert.equal(textoDe(porClase(figura, "pc-ficha-periodo")[0]), esperada.periodo);
    assert.ok(textoDe(figura).includes(esperada.atribucion));
    const [svg] = porEtiqueta(figura, "svg");
    assert.equal(svg.getAttribute("viewBox"), `0 0 ${ventana.ancho_px} ${ventana.alto_px}`);
    const lineas = porEtiqueta(svg, "polyline");
    assert.equal(lineas.length, ventana.trazo_px.length);
    assert.equal(lineas[0].getAttribute("points"), ventana.trazo_px[0].map(([x, y]) => `${x},${y}`).join(" "));
  });
});

test("H394 CA2: el interruptor «Mostrar el trazo» oculta el trazo de todas las imágenes", async () => {
  const { raiz } = await pintar();
  const s = seccion(raiz, "imagenes");
  const caja = porEtiqueta(s, "input")[0];
  assert.ok(textoDe(s).includes(TEXTOS.mostrarTrazo));
  assert.ok(caja.checked);
  caja.checked = false;
  caja.disparar("change");
  for (const tira of porClase(s, "pc-ficha-serie")) assert.ok(clases(tira).includes("pc-ficha-serie--sin-trazo"));
  caja.checked = true;
  caja.disparar("change");
  for (const tira of porClase(s, "pc-ficha-serie")) assert.ok(!clases(tira).includes("pc-ficha-serie--sin-trazo"));
});

test("H394 CA2: una imagen que no carga deja «Imagen no disponible» con su año y atribución", async () => {
  const { raiz } = await pintar();
  const figura = porClase(seccion(raiz, "imagenes"), "pc-ficha-figura")[1];
  porEtiqueta(figura, "img")[0].disparar("error");
  assert.equal(porEtiqueta(figura, "img").length, 0);
  assert.ok(textoDe(figura).includes(TEXTOS.imagenNoDisponible));
  assert.equal(TEXTOS.imagenNoDisponible, CONFIG.textos.imagenNoDisponible);
  const esperada = paqueteDe("completa", DOS_PARTES).imagenes.ventanas[0].imagenes[1];
  assert.ok(textoDe(figura).includes(esperada.periodo));
  assert.ok(textoDe(figura).includes(esperada.atribucion));
});

test("H394 CA2: las franjas omitidas salen tal cual y la tira es una región con foco", async () => {
  const { raiz } = await pintar();
  const s = seccion(raiz, "imagenes");
  for (const o of paqueteDe("completa", DOS_PARTES).imagenes.ventanas[0].omitidas) {
    assert.ok(textoDe(s).includes(`${o.franja}: ${o.texto}`));
  }
  const [tira] = porClase(s, "pc-ficha-serie");
  assert.equal(tira.getAttribute("role"), "region");
  assert.ok(tira.getAttribute("aria-label"));
  assert.equal(tira.getAttribute("tabindex"), "0");
});

test("H394 CA2: un tramo largo con varias ventanas pinta una tira por ventana sin reordenar", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  const otra = copia(p.imagenes.ventanas[0]);
  otra.imagenes.reverse();
  p.imagenes.ventanas.push(otra);
  const { raiz } = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
  const tiras = porClase(seccion(raiz, "imagenes"), "pc-ficha-serie");
  assert.equal(tiras.length, 2);
  const periodos = porClase(tiras[1], "pc-ficha-periodo").map(textoDe);
  assert.deepEqual(periodos, otra.imagenes.map((i) => i.periodo));
});

// --- CA3: señales, medición, convergencia, prioridad y hojas históricas -----------------------

test("H394 CA3: señales con su código y rótulo, evidencia y procedencias", async () => {
  const { raiz } = await pintar();
  const s = textoDe(seccion(raiz, "senales"));
  const [senal] = paqueteDe("completa", DOS_PARTES).senales;
  assert.ok(s.includes(senal.senal));
  assert.ok(s.includes(ROTULOS_SENAL[senal.senal]));
  assert.ok(s.includes("70\u00a0%"));
  assert.ok(s.includes(senal.procedencia[0].cita));
  assert.ok(s.includes("longitud_tramo_m"));
});

test("H394 CA3: una señal de código desconocido sale con el código solo", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  p.senales[0].senal = "senal_futura";
  const { raiz } = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
  const titulo = porClase(seccion(raiz, "senales"), "pc-ficha-senal__titulo")[0];
  assert.equal(textoDe(titulo), "senal_futura");
});

test("H394 CA3: medición con sus cifras y sus textos tal cual", async () => {
  const { raiz } = await pintar();
  const s = textoDe(seccion(raiz, "medicion"));
  for (const t of paqueteDe("completa", DOS_PARTES).medicion.texto) assert.ok(s.includes(t));
});

test("H394 CA3: convergencia en una tabla con caption, una fila por fuente y su aviso", async () => {
  const { raiz } = await pintar();
  const s = seccion(raiz, "convergencia");
  const c = paqueteDe("completa", DOS_PARTES).convergencia;
  const [tabla] = porEtiqueta(s, "table");
  assert.equal(textoDe(porEtiqueta(tabla, "caption")[0]), c.titulo);
  const filas = porEtiqueta(porEtiqueta(tabla, "tbody")[0], "tr");
  assert.equal(filas.length, c.filas.length);
  filas.forEach((tr, i) => {
    const th = porEtiqueta(tr, "th")[0];
    assert.equal(th.getAttribute("scope"), "row");
    assert.equal(textoDe(th), c.filas[i].rotulo);
    assert.ok(textoDe(tr).includes(c.filas[i].texto));
    for (const a of c.filas[i].atribucion) assert.ok(textoDe(tr).includes(a));
    for (const e of c.filas[i].enlaces) assert.ok(porEtiqueta(tr, "a").some((a) => a.getAttribute("href") === e));
  });
  for (const t of [c.aviso, c.metodo, c.criterio]) assert.ok(textoDe(s).includes(t));
});

test("H394 CA3: prioridad con resultado, puntuación, descripción y la tabla de pesos", async () => {
  const { raiz } = await pintar();
  const s = seccion(raiz, "prioridad");
  const pr = paqueteDe("completa", DOS_PARTES).prioridad;
  for (const t of [pr.resultado, String(pr.puntuacion), pr.descripcion]) assert.ok(textoDe(s).includes(t));
  const filas = porEtiqueta(porEtiqueta(s, "tbody")[0], "tr");
  assert.equal(filas.length, pr.pesos.length);
  assert.ok(textoDe(filas[0]).includes(pr.pesos[0].clave));
});

test("H394 CA3: intervalo de desaparición, conexiones y lo que dicen las hojas históricas", async () => {
  const { raiz } = await pintar();
  const p = paqueteDe("completa", DOS_PARTES);
  const d = seccion(raiz, "desaparicion");
  assert.ok(textoDe(d).includes(p.desaparicion.texto));
  for (const extremo of [p.desaparicion.visible, p.desaparicion.no_visible]) {
    assert.ok(textoDe(d).includes(extremo.periodo));
    assert.ok(textoDe(d).includes(extremo.atribucion));
    for (const url of extremo.urls) assert.ok(porEtiqueta(d, "img").some((i) => i.getAttribute("src") === url));
  }
  assert.ok(textoDe(seccion(raiz, "conexiones")).includes(TEXTOS.sinConexiones));
  const h = textoDe(seccion(raiz, "hojas_renovacion"));
  assert.ok(h.includes(TEXTOS.sinDatos + p.hojas_renovacion.motivo));
  assert.ok(h.includes(TEXTOS.hojasRemite));
  const filasHistoricas = p.convergencia.filas.filter((f) => /planimetr|mtn50/i.test(f.fuente));
  assert.ok(filasHistoricas.length >= 3);
  for (const f of filasHistoricas) assert.ok(textoDe(seccion(raiz, "convergencia")).includes(f.rotulo));
});

test("H394 CA3: conexiones con elementos los listan con su tipo y descripción", async () => {
  const id = candidatosDe("completa").find((c) => paqueteDe("completa", c).conexiones.elementos?.length);
  assert.ok(id, "la fixture completa tiene un candidato con conexiones");
  const { raiz } = await pintar({ id });
  for (const e of paqueteDe("completa", id).conexiones.elementos) {
    assert.ok(textoDe(seccion(raiz, "conexiones")).includes(e.descripcion));
  }
});

test("H394 CA3: el parcelario de Catastro va en imágenes con su fecha, cita y aviso; la historia «Sin datos»", async () => {
  const { raiz } = await pintar();
  const s = seccion(raiz, "parcelas_camino");
  const pc = paqueteDe("completa", DOS_PARTES).parcelas_camino;
  const imgs = porEtiqueta(s, "img");
  assert.deepEqual(imgs.map((i) => i.getAttribute("src")), pc.wms.map((w) => w.url));
  const periodos = porClase(s, "pc-ficha-periodo").map(textoDe);
  assert.deepEqual(periodos, pc.wms.map((w) => w.fecha ?? TEXTOS.actual));
  for (const t of [pc.cita, pc.aviso, TEXTOS.sinDatos + pc.historia.motivo]) assert.ok(textoDe(s).includes(t));
});

test("H394 CA3: discrepancias con tipo, descripción, confianza y la zona omitida de Catastro", async () => {
  const { raiz } = await pintar({ id: CATASTRO });
  const s = textoDe(seccion(raiz, "discrepancias"));
  const [r] = paqueteDe("completa", CATASTRO).discrepancias.registros;
  for (const t of [r.tipo, r.descripcion, r.zona_omitida, r.contraparte.fuente]) assert.ok(s.includes(t));
});

test("H394 CA3: procedencias sin repetir, con la URL como texto si no es https", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  p.capas.camino_actual.procedencia.url = "ftp://example.invalid/capa";
  const { raiz } = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
  const s = seccion(raiz, "procedencias");
  const items = porClase(s, "pc-ficha-procedencia");
  const textos = items.map(textoDe);
  assert.equal(new Set(textos).size, textos.length);
  assert.ok(!porEtiqueta(s, "a").some((a) => a.getAttribute("href") === "ftp://example.invalid/capa"));
  assert.ok(textoDe(s).includes("ftp://example.invalid/capa"));
});

test("Procedencias agrupadas: una fuente consultada por teselas sale una vez, con todas sus URL plegadas", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  const base = p.capas.camino_actual.procedencia;
  p.senales[0].procedencia = [1, 2, 3].map((i) => ({ ...base, url: `https://example.invalid/tesela?i=${i}`, fecha_descarga: `2026-12-0${i}` }));
  const { raiz } = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
  const s = seccion(raiz, "procedencias");
  const delGrupo = porClase(s, "pc-ficha-procedencia").filter((li) => textoDe(li).includes("tesela?i=1"));
  assert.equal(delGrupo.length, 1);
  const [desplegable] = porClase(delGrupo[0], "pc-ficha-consultas");
  assert.equal(desplegable.tagName, "details");
  assert.ok(!desplegable.hasAttribute("open"));
  assert.ok(textoDe(desplegable).includes("4 consultas"));
  for (const i of [1, 2, 3]) assert.ok(textoDe(desplegable).includes(`tesela?i=${i}`));
  assert.ok(textoDe(delGrupo[0]).includes("– 2026-12-03"));
});

test("H394 CA3: en móvil las secciones 6 a 14 van plegadas y en escritorio abiertas", async () => {
  const plegables = ["senales", "discrepancias", "medicion", "convergencia", "parcelas_franja", "prioridad", "desaparicion", "conexiones", "hojas_renovacion", "procedencias"];
  const movil = await pintar({ abiertas: false });
  const escritorio = await pintar({ abiertas: true });
  for (const id of plegables) {
    assert.equal(seccion(movil.raiz, id).tagName, "details", id);
    assert.ok(!seccion(movil.raiz, id).hasAttribute("open"), id);
    assert.ok(seccion(escritorio.raiz, id).hasAttribute("open"), id);
    assert.ok(porEtiqueta(seccion(movil.raiz, id), "summary").length === 1, id);
  }
});

// --- CA4: sin sesión no se ve nada; sin titularidad ni referencias -----------------------------
// El barrido del texto pintado lo hace pytest (volcar.mjs); aquí, que la página no muestra nada
// del paquete si no ha validado.

test("H394 CA4: sin parámetros válidos ni paquete no se pinta ningún dato del paquete", async () => {
  const r = await pintar({ busqueda: "" });
  assert.ok(esError(r));
  assert.ok(!textoDe(r.raiz).includes(DOS_PARTES));
});

// --- CA5: vocabulario de indicios -------------------------------------------------------------

test("H394 CA5: el aviso del paquete va arriba en la ficha, en la carga y en el error", async () => {
  const { raiz } = await pintar();
  const primero = todos(raiz).find((n) => clases(n).includes("pc-ficha-aviso"));
  assert.equal(textoDe(primero), paqueteDe("completa", DOS_PARTES).aviso);
  assert.equal(TEXTOS.aviso, paqueteDe("completa", DOS_PARTES).aviso);
  const error = await pintar({ busqueda: "?municipio=x" });
  assert.equal(textoDe(porClase(error.raiz, "pc-ficha-aviso")[0]), TEXTOS.aviso);
  const doc = documentoFalso();
  crearVistaFicha(doc, TEXTOS).pintarCargando(doc.elementos.ficha);
  assert.equal(textoDe(porClase(doc.elementos.ficha, "pc-ficha-aviso")[0]), TEXTOS.aviso);
});

// --- CA7: cobertura del paquete -----------------------------------------------------------------

test("H394 CA7: SECCIONES y CABECERA cubren todas las claves de primer nivel del paquete", () => {
  // Las claves opcionales (#840, ADR 0158) no son secciones: se quitan antes de comparar.
  const claves = Object.keys(paqueteDe("completa", DOS_PARTES))
    .filter((c) => !CLAVES_OPCIONALES_PAQUETE.includes(c))
    .sort();
  assert.deepEqual([...CABECERA, ...SECCIONES].sort(), claves);
  assert.equal(new Set([...CABECERA, ...SECCIONES]).size, claves.length);
});

test("H394 CA7: un paquete con un bloque de primer nivel desconocido no se pinta", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  p.bloque_nuevo = { estado: "sin_datos", motivo: "x" };
  assert.ok(esError(await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } })));
});

// --- CA8: «Sin datos» siempre visible ------------------------------------------------------------

const BLOQUES_SIN_DATOS = ["discrepancias", "imagenes", "medicion", "convergencia", "parcelas_franja", "prioridad", "desaparicion", "conexiones", "hojas_renovacion"];

test("H394 CA8: con la fixture «faltan datos», cada bloque sale «Sin datos: <motivo>» tal cual", async () => {
  for (const id of candidatosDe("faltan")) {
    const { raiz } = await pintar({ conjunto: "faltan", id });
    const p = paqueteDe("faltan", id);
    for (const b of BLOQUES_SIN_DATOS) {
      assert.equal(p[b].estado, "sin_datos", b);
      const s = seccion(raiz, b);
      assert.ok(s, b);
      assert.ok(porClase(s, "pc-ficha-sin-datos").some((n) => textoDe(n) === TEXTOS.sinDatos + p[b].motivo), b);
    }
    const mapa = seccion(raiz, "mapa");
    for (const capa of ["vias_pecuarias", "camino_actual", "camino_asfaltado"]) {
      assert.ok(textoDe(mapa).includes(TEXTOS.sinDatos + p.capas[capa].motivo), capa);
    }
    const historia = seccion(raiz, "parcelas_camino");
    assert.ok(porClase(historia, "pc-ficha-sin-datos").some((n) => textoDe(n) === TEXTOS.sinDatos + p.parcelas_camino.historia.motivo));
  }
});

test("H394 CA8: ninguna sección se omite ni queda vacía, con o sin datos", async () => {
  for (const [conjunto, id] of [["faltan", DOS_PARTES], ["completa", DOS_PARTES], ["completa", CATASTRO]]) {
    const { raiz } = await pintar({ conjunto, id });
    for (const s of todos(raiz).filter((n) => n.hasAttribute?.("data-seccion"))) {
      assert.ok(s.children.length >= 2, `${conjunto} ${s.getAttribute("data-seccion")}`);
    }
    const ids = todos(raiz).filter((n) => n.hasAttribute?.("data-seccion")).map((n) => n.getAttribute("data-seccion"));
    assert.deepEqual(ids, [
      // #760 (CA15): el resumen llano es lo primero tras el título; «Tu decisión» (#464) va después.
      "resumen",
      "decision",
      "mapa",
      "enlaces-externos", // historia #682, con la marca del fundador
      "imagenes",
      "parcelas_camino",
      "senales",
      "discrepancias",
      "medicion",
      "convergencia",
      "parcelas_franja",
      "prioridad",
      "desaparicion",
      "conexiones",
      "hojas_renovacion",
      "procedencias",
    ]);
  }
});

test("H394 CA8: la anchura legal «sin datos» de una vía sale con su motivo en el tooltip y el modelo", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  p.capas.vias_pecuarias.elementos[1].anchura_legal = { estado: "sin_datos", motivo: "sin orden de clasificación localizada" };
  const { reg, resultado } = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
  const vias = resultado.modelo.mapa.capas.find((c) => c.id === "vias_pecuarias");
  assert.equal(vias.elementos[1].anchura, TEXTOS.sinDatos + "sin orden de clasificación localizada");
  const capa = reg.geojsons.find((g) => g.subcapas.some((s) => s.tooltips.length));
  assert.ok(capa.subcapas[1].tooltips[0].contenido().textContent.includes(TEXTOS.anchuraLegal + TEXTOS.sinDatos + "sin orden de clasificación localizada"));
});

// --- CA9: entradas validadas ----------------------------------------------------------------------

test("H394 CA9: sin municipio de 5 cifras y candidato de 16 hexadecimales no se pide nada", async () => {
  for (const busqueda of [
    "",
    "?municipio=28043",
    `?candidato=${DOS_PARTES}`,
    `?municipio=2804&candidato=${DOS_PARTES}`,
    `?municipio=28043&candidato=${DOS_PARTES.toUpperCase()}`,
    `?municipio=28043&candidato=${DOS_PARTES}0`,
    `?municipio=28043&candidato=../${DOS_PARTES}`,
    `?municipio=28043&municipio=28052&candidato=${DOS_PARTES}`,
    `?municipio=28043&candidato=${DOS_PARTES}&candidato=${SIN_PRIORIDAD}`,
  ]) {
    const r = await pintar({ busqueda });
    assert.deepEqual(r.pedir.llamadas, [], busqueda);
    assert.ok(esError(r), busqueda);
    assert.equal(validarParametros(busqueda).ok, false);
  }
  assert.deepEqual(validarParametros(busquedaDe(DOS_PARTES)), { ok: true, municipio: INE, candidato: DOS_PARTES });
});

test("H394 CA9: paquete o índice que no cargan (404, red, JSON roto) dan el mensaje fijo", async () => {
  const lanzar = () => {
    throw new Error("red caída");
  };
  for (const respuestas of [
    { [RUTA_PAQUETE(DOS_PARTES)]: 404 },
    { [RUTA_PAQUETE(DOS_PARTES)]: lanzar },
    { [RUTA_PAQUETE(DOS_PARTES)]: "{roto" },
    { [RUTA_INDICE]: 404 },
    { [RUTA_INDICE]: "no es json" },
  ]) {
    const r = await pintar({ respuestas });
    assert.ok(esError(r));
    assert.equal(r.reg.mapas.length, 0);
    assert.equal(seccion(r.raiz, "mapa"), null);
  }
});

test("H394 CA9: esquema, municipio, candidato o bloque que no casan dan el mensaje fijo sin valores", async () => {
  const cambios = [
    (p) => (p.esquema = "paquete@1"),
    (p) => (p.municipio = "28052"),
    (p) => (p.candidate_id = SIN_PRIORIDAD),
    (p) => (p.medicion = { estado: "quizas", motivo: "x" }),
    (p) => (p.capas.camino_actual = { estado: "sin_datos" }),
    (p) => (p.parcelas_camino.historia = { estado: "otro" }),
    (p) => (p.capas.vias_pecuarias.elementos[0].anchura_legal = { estado: "x" }),
    (p) => (p.candidate_sha256 = "no-es-una-huella"),
    (p) => delete p.prioridad,
  ];
  for (const cambiar of cambios) {
    const p = paqueteDe("completa", DOS_PARTES);
    cambiar(p);
    const r = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
    assert.ok(esError(r), String(cambiar));
    for (const valor of ["paquete@1", "28052", SIN_PRIORIDAD, "quizas", DOS_PARTES]) {
      assert.ok(!textoDe(r.raiz).includes(valor), valor);
    }
  }
});

test("H394 CA9: el candidato debe estar en el índice con la misma huella", async () => {
  const sinEl = indiceDe("completa");
  sinEl.candidatos = sinEl.candidatos.filter((c) => c.candidate_id !== DOS_PARTES);
  assert.ok(esError(await pintar({ respuestas: { [RUTA_INDICE]: sinEl } })));
  const otraHuella = indiceDe("completa");
  otraHuella.candidatos.find((c) => c.candidate_id === DOS_PARTES).candidate_sha256 = "0".repeat(64);
  const r = await pintar({ respuestas: { [RUTA_INDICE]: otraHuella } });
  assert.ok(esError(r));
  assert.ok(!textoDe(r.raiz).includes("0".repeat(64)));
  const otroMunicipio = indiceDe("completa");
  otroMunicipio.municipio = "28052";
  assert.ok(esError(await pintar({ respuestas: { [RUTA_INDICE]: otroMunicipio } })));
  assert.equal(validarIndice(indiceDe("completa"), INE).ok, true);
});

test("H394 CA9: el error enlaza a la lista y no repite nada leído", async () => {
  const r = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: 404 } });
  assert.ok(porEtiqueta(r.raiz, "a").some((a) => a.getAttribute("href") === "/"));
  assert.ok(!textoDe(r.raiz).includes(DOS_PARTES));
  assert.ok(!textoDe(r.raiz).includes(INE));
});

test("H394 CA9: la ficha pide solo el paquete, el índice y mis decisiones de la URL, y pinta la longitud del índice", async () => {
  const { pedir, raiz } = await pintar();
  assert.deepEqual([...pedir.llamadas].sort(), [RUTA_INDICE, RUTA_PAQUETE(DOS_PARTES), `/api/mis-decisiones?municipio=${INE}`].sort());
  const entrada = indiceDe("completa").candidatos.find((c) => c.candidate_id === DOS_PARTES);
  assert.ok(textoDe(seccion(raiz, "resumen")).includes(`${entrada.longitud_m} m`));
});

test("H394 CA9: todas las fixtures validan y se pintan", async () => {
  for (const conjunto of ["completa", "faltan"]) {
    for (const id of candidatosDe(conjunto)) {
      const r = await pintar({ conjunto, id });
      assert.equal(r.resultado.estado, "ficha", `${conjunto} ${id}`);
      assert.equal(validarPaquete(paqueteDe(conjunto, id), { municipio: INE, candidato: id }).ok, true);
    }
  }
});

// --- CA10: solo servicios oficiales -----------------------------------------------------------------

test("H394 CA10: HOSTS_IMAGEN es exactamente el img-src de la CSP, sin 'self'", () => {
  const imgSrc = CSP.split(";").map((d) => d.trim()).find((d) => d.startsWith("img-src"));
  const hosts = imgSrc.split(/\s+/).slice(1).filter((h) => h !== "'self'").map((h) => new URL(h).hostname);
  assert.deepEqual([...HOSTS_IMAGEN].sort(), hosts.sort());
});

test("H394 CA10: una URL se admite solo si es https y de un host de la lista", () => {
  for (const ok of [
    "https://www.ign.es/wms/pnoa-historico?layers=PNOA2006",
    "https://idem.comunidad.madrid/geoidem/wms?x=1",
    "https://ovc.catastro.meh.es/Cartografia/WMS/ServidorWMS.aspx?x=1",
  ]) assert.equal(esUrlImagenAdmitida(ok), true, ok);
  for (const no of [
    "http://www.ign.es/wms",
    "https://www.ign.es.example.invalid/wms",
    "https://example.invalid/?h=www.ign.es",
    "https://usuario@www.ign.es/wms",
    "https://www.ign.es:8443/wms",
    "javascript:alert(1)",
    "data:image/png;base64,AAAA",
    "//www.ign.es/wms",
    "",
    null,
  ]) assert.equal(esUrlImagenAdmitida(no), false, String(no));
});

test("H394 CA10: una imagen de un host no admitido no se carga y sale «enlace no admitido»", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  p.imagenes.ventanas[0].imagenes[0].url = "https://example.invalid/imagen.jpg";
  p.parcelas_camino.wms[0].url = "http://ovc.catastro.meh.es/x";
  p.desaparicion.visible.urls = ["https://example.invalid/x.jpg"];
  const { raiz } = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
  const srcs = porEtiqueta(raiz, "img").map((i) => i.getAttribute("src"));
  for (const no of ["https://example.invalid/imagen.jpg", "http://ovc.catastro.meh.es/x", "https://example.invalid/x.jpg"]) {
    assert.ok(!srcs.includes(no), no);
  }
  for (const id of ["imagenes", "parcelas_camino", "desaparicion"]) {
    assert.ok(textoDe(seccion(raiz, id)).includes(TEXTOS.enlaceNoAdmitido), id);
  }
  const figura = porClase(seccion(raiz, "imagenes"), "pc-ficha-figura")[0];
  assert.ok(textoDe(figura).includes(p.imagenes.ventanas[0].imagenes[0].periodo));
});

test("H394 CA10: todas las imágenes llevan referrerpolicy no-referrer y un host admitido", async () => {
  for (const conjunto of ["completa", "faltan"]) {
    for (const id of candidatosDe(conjunto)) {
      const { raiz } = await pintar({ conjunto, id });
      for (const img of porEtiqueta(raiz, "img")) {
        assert.equal(img.getAttribute("referrerpolicy"), "no-referrer");
        assert.ok(esUrlImagenAdmitida(img.getAttribute("src")));
      }
    }
  }
});

// --- CA11: sin HTML inyectado ----------------------------------------------------------------------

test("H394 CA11: las atribuciones del mapa se escapan y los textos del paquete van como texto", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  const trampa = '<img src=x onerror="alert(1)">';
  p.capas.vias_pecuarias.procedencia.fuente = trampa;
  p.capas.vias_pecuarias.elementos[0].nombre = trampa;
  p.convergencia.filas[0].texto = trampa;
  const { reg, raiz } = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
  const textos = reg.controles[0].textos;
  assert.ok(!textos.some((t) => t.includes("<img")));
  assert.ok(textos.some((t) => t.includes(escaparTexto(trampa))));
  assert.ok(textoDe(raiz).includes(trampa));
  assert.equal(porEtiqueta(raiz, "img").filter((i) => i.getAttribute("src") === "x").length, 0);
  const vias = reg.geojsons.find((g) => g.subcapas.some((s) => s.tooltips.length));
  const nodo = vias.subcapas[0].tooltips[0].contenido();
  assert.ok(nodo.textContent.includes(trampa));
  assert.equal(porEtiqueta(nodo, "img").length, 0);
});

test("H394 CA11: pintar todas las fixtures no usa innerHTML ni atributos style ni manejadores", async () => {
  // El documento falso lanza en cualquiera de ellos.
  for (const conjunto of ["completa", "faltan"]) {
    for (const id of candidatosDe(conjunto)) {
      const r = await pintar({ conjunto, id });
      assert.equal(r.resultado.estado, "ficha");
    }
  }
});

// --- CA12: copias fieles del visor --------------------------------------------------------------------

test("H394 CA12: los fondos del mapa son copia de CONFIG.fondos del visor", () => {
  assert.deepEqual(JSON.parse(JSON.stringify(FONDOS)), JSON.parse(JSON.stringify(CONFIG.fondos)));
});

test("H394 CA12: el modelo no mide nada: la longitud sale del índice, tal cual", () => {
  const p = paqueteDe("completa", DOS_PARTES);
  const modelo = modeloFicha(p, { longitud_m: 12345 });
  assert.equal(modelo.resumen.longitud, "12.345 m");
});

// --- Historia #468: parcelas dentro de la franja (paquete@2) -------------------------------------

test("H468 CA5: una fila por pieza con la vía, el valor y la confianza de cada fuente, la coincidencia y el aviso", async () => {
  const { raiz } = await pintar();
  const s = seccion(raiz, "parcelas_franja");
  const b = paqueteDe("completa", DOS_PARTES).parcelas_franja;
  assert.equal(b.estado, "con_datos");
  const [tabla] = porEtiqueta(s, "table");
  assert.equal(textoDe(porEtiqueta(tabla, "caption")[0]), b.titulo);
  const filas = porEtiqueta(porEtiqueta(tabla, "tbody")[0], "tr");
  assert.equal(filas.length, b.piezas.length);
  filas.forEach((tr, i) => {
    const pieza = b.piezas[i];
    const texto = textoDe(tr);
    assert.equal(porEtiqueta(tr, "th")[0].getAttribute("scope"), "row");
    assert.ok(texto.includes(pieza.via) && texto.includes(pieza.codigo_via));
    assert.ok(texto.includes(TEXTOS.franja.valores[pieza.catastro.valor]));
    assert.ok(texto.includes(TEXTOS.franja.valores[pieza.sigpac.valor]));
    assert.ok(texto.includes(TEXTOS.franja.coincidencias[pieza.coincidencia]));
    if (pieza.catastro.confianza) assert.ok(texto.includes(pieza.catastro.confianza));
  });
  assert.ok(textoDe(s).includes(b.aviso));
  assert.ok(textoDe(s).includes(TEXTOS.franja.coincidencias[b.coincidencia]));
  assert.equal(b.coincidencia, "convergente");
});

test("H468 CA5: un candidato sin piezas de vía pecuaria sale «Sin datos: <motivo>»", async () => {
  const { raiz } = await pintar({ id: CATASTRO });
  const b = paqueteDe("completa", CATASTRO).parcelas_franja;
  assert.equal(b.estado, "sin_datos");
  const s = seccion(raiz, "parcelas_franja");
  assert.ok(porClase(s, "pc-ficha-sin-datos").some((n) => textoDe(n) === TEXTOS.sinDatos + b.motivo));
});

test("H468 CA5: todo valor y coincidencia de las fixtures tiene su rótulo", () => {
  for (const conjunto of ["completa", "faltan"]) {
    for (const id of candidatosDe(conjunto)) {
      const b = paqueteDe(conjunto, id).parcelas_franja;
      if (b.estado !== "con_datos") continue;
      assert.ok(b.coincidencia in TEXTOS.franja.coincidencias);
      for (const p of b.piezas) {
        assert.ok(p.coincidencia in TEXTOS.franja.coincidencias);
        assert.ok(p.catastro.valor in TEXTOS.franja.valores);
        assert.ok(p.sigpac.valor in TEXTOS.franja.valores);
      }
    }
  }
});

test("H468 CA5: un bloque parcelas_franja que no es con_datos ni sin_datos no se pinta", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  p.parcelas_franja = { estado: "otro" };
  assert.ok(esError(await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } })));
});

test("H468 CA5: un paquete paquete@1 se rechaza con el mensaje fijo de esquema", async () => {
  const p = paqueteDe("completa", DOS_PARTES);
  p.esquema = "paquete@1";
  delete p.parcelas_franja;
  const r = await pintar({ respuestas: { [RUTA_PAQUETE(DOS_PARTES)]: p } });
  assert.ok(esError(r));
  assert.ok(!textoDe(r.raiz).includes("paquete@1"));
});

// --- Historia #930 (ADR 0163): la zona de discrepancia sigue más allá del tramo -----------------

// La zona de un registro: el tramo del candidato alargado `metros` antes de su inicio, a lo largo
// de la prolongación de su primer segmento (metros locales, como `zonaSuperaTramo`).
function zonaAlargada(tramo, metros) {
  const [p0, p1] = tramo.coordinates;
  const k = (Math.PI / 180) * 6371008.8;
  const c = Math.cos((p0[1] * Math.PI) / 180);
  const dx = (p0[0] - p1[0]) * c * k;
  const dy = (p0[1] - p1[1]) * k;
  const l = Math.hypot(dx, dy);
  const antes = [p0[0] + ((dx / l) * metros) / (c * k), p0[1] + ((dy / l) * metros) / k];
  return { type: "LineString", coordinates: [antes, ...tramo.coordinates] };
}

function paqueteConZona(metros) {
  const p = copia(paqueteDe("completa", CATASTRO));
  for (const r of p.discrepancias.registros) r.zona = zonaAlargada(p.tramo.geometria, metros);
  return p;
}

test("H930 CA6: la ficha avisa con un texto fijo si la zona supera el tramo en 10 m o más", async () => {
  const supera = paqueteConZona(14);
  assert.equal(zonaSuperaTramo(supera.tramo.geometria, supera.discrepancias.registros[0].zona), true);
  const { raiz } = await pintar({ id: CATASTRO, respuestas: { [RUTA_PAQUETE(CATASTRO)]: supera } });
  const s = textoDe(seccion(raiz, "discrepancias"));
  assert.equal(s.split(TEXTOS.zonaSigueMasAlla).length - 1, 1, "una vez por ficha");
  assert.ok(!/\d/.test(TEXTOS.zonaSigueMasAlla), "sin valores");
  assert.equal(modeloFicha(supera, null).discrepancias.zonaSigue, true);
});

test("H930 CA6: sin aviso si la zona no llega a 10 m más allá del tramo", async () => {
  const noSupera = paqueteConZona(6);
  assert.equal(zonaSuperaTramo(noSupera.tramo.geometria, noSupera.discrepancias.registros[0].zona), false);
  const { raiz } = await pintar({ id: CATASTRO, respuestas: { [RUTA_PAQUETE(CATASTRO)]: noSupera } });
  assert.ok(!textoDe(seccion(raiz, "discrepancias")).includes(TEXTOS.zonaSigueMasAlla));
  assert.equal(modeloFicha(noSupera, null).discrepancias.zonaSigue, false);
  // La zona del paquete tal cual (igual que el tramo) tampoco avisa.
  const p = paqueteDe("completa", CATASTRO);
  assert.equal(modeloFicha(p, null).discrepancias.zonaSigue, false);
  // Una zona al lado del tramo, no más allá de sus extremos, no avisa.
  const [a, b] = p.tramo.geometria.coordinates;
  const lado = { type: "LineString", coordinates: [[a[0], a[1] + 0.0003], [b[0], b[1] + 0.0003]] };
  assert.equal(zonaSuperaTramo(p.tramo.geometria, lado), false);
});
