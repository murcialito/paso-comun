// Tests de los enlaces a servicios externos de las fichas del backoffice (historia #682). Sin red:
// solo se construyen URLs y se pinta con el documento falso. Los casos se llaman `H682 CA<n>: …`
// y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { ENLACES_EXTERNOS_VALIDADOS, TEXTOS, TEXTOS_ENLACES_EXTERNOS, TEXTOS_INDICIOS } from "../public/js/config.js";
import { enlacesExternos, puntoMedio } from "../public/js/enlaces-externos.js";
import { crearVistaFicha } from "../public/js/vista-ficha.js";
import { crearVistaFichaIndicio } from "../public/js/vista-ficha-indicio.js";
import { pintarEnlacesExternos } from "../public/js/vista-enlaces-externos.js";
import { DOS_PARTES, pintar } from "./ayudantes-ficha.mjs";
import { TRAMO_A, TRAMO_C, paqueteDe, pintarFichaIndicio } from "./ayudantes-indicios.mjs";
import { documentoFalso, porClase, porEtiqueta, seccion } from "./dom-falso.mjs";

const LINEA = { type: "LineString", coordinates: [[-3.38, 40.1], [-3.378, 40.101]] };
const textoDe = (n) => n?.textContent ?? "";
const enlacesDe = (raiz) => seccion(raiz, "enlaces-externos");

// Vuelve a pintar una ficha ya cargada con los textos de los enlaces (como tras el visto bueno).
function repintarCandidato(modelo) {
  const doc = documentoFalso();
  const raiz = doc.elementos.ficha;
  crearVistaFicha(doc, TEXTOS, TEXTOS_ENLACES_EXTERNOS).pintarFicha(raiz, modelo, { fondos: [], fondoInicial: "mapa" });
  return raiz;
}

function repintarIndicio(modelo) {
  const doc = documentoFalso();
  const raiz = doc.elementos.ficha;
  crearVistaFichaIndicio(doc, TEXTOS, TEXTOS_INDICIOS, TEXTOS_ENLACES_EXTERNOS).pintarFicha(raiz, modelo, { fondos: [], fondoInicial: "mapa" });
  return raiz;
}

// --- CA1: punto medio ---------------------------------------------------------------------------

test("H682 CA1: el punto medio por longitud de una línea sale con 5 decimales", () => {
  assert.deepEqual(puntoMedio(LINEA), { lat: 40.1005, lng: -3.379 });
  // Tres vértices desiguales: el medio por longitud no es el medio de los vértices.
  const quebrada = { type: "LineString", coordinates: [[0, 40], [0.0001, 40], [0.0011, 40]] };
  assert.deepEqual(puntoMedio(quebrada), { lat: 40, lng: 0.00055 });
});

test("H682 CA1: en un MultiLineString se usa la línea más larga", () => {
  const multi = {
    type: "MultiLineString",
    coordinates: [[[-3.0, 40.0], [-3.0001, 40.0]], [[-3.2, 40.2], [-3.2, 40.202]]],
  };
  assert.deepEqual(puntoMedio(multi), { lat: 40.201, lng: -3.2 });
});

test("H682 CA1: en Polygon y MultiPolygon el punto es el centro de los límites", () => {
  const anillo = [[-3.4, 40.0], [-3.2, 40.0], [-3.2, 40.2], [-3.4, 40.2], [-3.4, 40.0]];
  assert.deepEqual(puntoMedio({ type: "Polygon", coordinates: [anillo] }), { lat: 40.1, lng: -3.3 });
  assert.deepEqual(puntoMedio({ type: "MultiPolygon", coordinates: [[anillo]] }), { lat: 40.1, lng: -3.3 });
});

test("H682 CA1: sin coordenadas válidas devuelve null y ningún enlace", () => {
  for (const g of [null, undefined, {}, { type: "LineString" }, { type: "LineString", coordinates: [] }, { type: "LineString", coordinates: [["a", "b"]] }, { type: "Point", coordinates: [-3, 40] }, { type: "MultiLineString", coordinates: [[]] }]) {
    assert.equal(puntoMedio(g), null);
    assert.deepEqual(enlacesExternos(g), []);
  }
});

// --- CA2: plantillas ----------------------------------------------------------------------------

test("H682 CA2: salen cuatro enlaces, en orden y con las plantillas literales", () => {
  const e = enlacesExternos(LINEA);
  assert.deepEqual(e.map((x) => x.id), ["google", "streetview", "bing", "copernicus"]);
  assert.equal(e[0].url, "https://www.google.com/maps/@?api=1&map_action=map&center=40.1005%2C-3.379&zoom=18&basemap=satellite");
  assert.equal(e[1].url, "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=40.1005%2C-3.379");
  assert.equal(e[2].url, "https://www.bing.com/maps/default.aspx?cp=40.1005~-3.379&lvl=18&style=a");
  assert.equal(
    e[3].url,
    "https://browser.dataspace.copernicus.eu/?zoom=15&lat=40.1005&lng=-3.379&datasetId=S2_L2A_CDAS&layerId=1_TRUE_COLOR&date=latest&cloudCoverage=30",
  );
});

test("H682 CA2: con la geometría de un candidato de la fixture los números llevan punto decimal", () => {
  const g = { type: "MultiLineString", coordinates: [[[-3.469106, 40.073316], [-3.467934, 40.07332]], [[-3.467582, 40.073322], [-3.466878, 40.073325]]] };
  const e = enlacesExternos(g);
  assert.equal(e[0].url, "https://www.google.com/maps/@?api=1&map_action=map&center=40.07332%2C-3.46852&zoom=18&basemap=satellite");
  for (const x of e) assert.ok(!x.url.includes(","), x.id);
});

// --- CA3: solo coordenadas ----------------------------------------------------------------------

test("H682 CA3: ningún id del paquete aparece en las URLs y cada una es https de un dominio fijo", () => {
  const p = paqueteDe(TRAMO_A);
  const e = enlacesExternos(p.geometria);
  assert.equal(e.length, 4);
  const dominios = new Set(["www.google.com", "www.bing.com", "browser.dataspace.copernicus.eu"]);
  for (const x of e) {
    const u = new URL(x.url);
    assert.equal(u.protocol, "https:");
    assert.ok(dominios.has(u.hostname), x.url);
    for (const secreto of [p.tramo_id, p.municipio, p.tramo_sha256, p.rotulo].filter((s) => typeof s === "string" && s.length >= 5)) {
      assert.ok(!x.url.includes(secreto), `${x.id} contiene ${secreto}`);
    }
    // El único dato variable son las dos coordenadas.
    const fija = x.url.replace(/-?\d+\.\d+/g, "N");
    assert.equal(fija, enlacesExternos({ type: "LineString", coordinates: [[-3.1, 40.9], [-3.1, 40.91]] }).find((y) => y.id === x.id).url.replace(/-?\d+\.\d+/g, "N"));
  }
});

// --- CA4: sin geometría -------------------------------------------------------------------------

test("H682 CA4: un tramo sin geometría utilizable no pinta enlaces ni falla, y el resto se pinta", () => {
  const doc = documentoFalso();
  assert.equal(pintarEnlacesExternos(doc, [], TEXTOS_ENLACES_EXTERNOS), null);
  assert.equal(pintarEnlacesExternos(doc, enlacesExternos(null), TEXTOS_ENLACES_EXTERNOS), null);
});

test("H682 CA4: sin textos aprobados no hay sección; con la marca del fundador las páginas la pintan", async () => {
  // Sin textos aprobados (la vista recibe `null`), no hay sección y el mapa sigue.
  const { resultado } = await pintar({ id: DOS_PARTES });
  const docCandidato = documentoFalso();
  crearVistaFicha(docCandidato, TEXTOS, null).pintarFicha(docCandidato.elementos.ficha, resultado.modelo, { fondos: [], fondoInicial: "mapa" });
  assert.equal(enlacesDe(docCandidato.elementos.ficha), null);
  assert.ok(seccion(docCandidato.elementos.ficha, "mapa"));
  const ind = await pintarFichaIndicio({ id: TRAMO_A });
  const docIndicio = documentoFalso();
  crearVistaFichaIndicio(docIndicio, TEXTOS, TEXTOS_INDICIOS, null).pintarFicha(docIndicio.elementos.ficha, ind.resultado.modelo, { fondos: [], fondoInicial: "mapa" });
  assert.equal(enlacesDe(docIndicio.elementos.ficha), null);
  assert.ok(seccion(docIndicio.elementos.ficha, "mapa"));
  // Con la marca del fundador (#682, 2026-12-07) el interruptor está activo y las páginas la pintan.
  assert.equal(ENLACES_EXTERNOS_VALIDADOS, true);
  assert.ok(enlacesDe((await pintar({ id: DOS_PARTES })).raiz));
  assert.ok(enlacesDe(ind.raiz));
});

// --- CA5: ficha del candidato -------------------------------------------------------------------

test("H682 CA5: la ficha del candidato trae bajo los controles los cuatro botones y los avisos", async () => {
  const { resultado } = await pintar({ id: DOS_PARTES });
  assert.equal(resultado.modelo.mapa.enlaces.length, 4);
  const raiz = repintarCandidato(resultado.modelo);
  const bloque = enlacesDe(raiz);
  assert.ok(bloque);
  assert.deepEqual(porEtiqueta(bloque, "a").map(textoDe), [
    TEXTOS_ENLACES_EXTERNOS.enlaces_google,
    TEXTOS_ENLACES_EXTERNOS.enlaces_streetview,
    TEXTOS_ENLACES_EXTERNOS.enlaces_bing,
    TEXTOS_ENLACES_EXTERNOS.enlaces_copernicus,
  ]);
  const texto = textoDe(bloque) + porEtiqueta(bloque, "p").map(textoDe).join("|");
  for (const clave of ["enlaces_titulo", "enlaces_privacidad", "enlaces_streetview_nota", "enlaces_terceros"]) {
    assert.ok(texto.includes(TEXTOS_ENLACES_EXTERNOS[clave]) || porEtiqueta(bloque, "h3").map(textoDe).includes(TEXTOS_ENLACES_EXTERNOS[clave]), clave);
  }
  // Va dentro de la sección del mapa, después de los controles.
  const mapa = seccion(raiz, "mapa");
  const clases = porClase(mapa, "pc-ficha-controles");
  assert.equal(clases.length, 1);
  assert.ok(porClase(mapa, "pc-ficha-enlaces").length === 1);
});

// --- CA6: ficha del indicio ---------------------------------------------------------------------

test("H682 CA6: la ficha del indicio trae los mismos botones, de la geometría de su paquete", async () => {
  const { resultado } = await pintarFichaIndicio({ id: TRAMO_A });
  const raiz = repintarIndicio(resultado.modelo);
  const bloque = enlacesDe(raiz);
  assert.ok(bloque);
  const hrefs = porEtiqueta(bloque, "a").map((a) => a.getAttribute("href"));
  assert.deepEqual(hrefs, enlacesExternos(paqueteDe(TRAMO_A).geometria).map((e) => e.url));
  assert.equal(hrefs.length, 4);
});

test("H682 CA6: un indicio sin eje con geometría de entorno también la tiene resuelta o no pinta nada", async () => {
  const { resultado } = await pintarFichaIndicio({ id: TRAMO_C });
  const raiz = repintarIndicio(resultado.modelo);
  const hay = enlacesExternos(paqueteDe(TRAMO_C).geometria).length;
  assert.equal(enlacesDe(raiz) !== null, hay > 0);
});

// --- CA7: atributos de seguridad ----------------------------------------------------------------

test("H682 CA7: cada enlace abre en otra pestaña sin opener ni referrer", () => {
  const doc = documentoFalso();
  const bloque = pintarEnlacesExternos(doc, enlacesExternos(LINEA), TEXTOS_ENLACES_EXTERNOS);
  const enlaces = porEtiqueta(bloque, "a");
  assert.equal(enlaces.length, 4);
  for (const a of enlaces) {
    assert.equal(a.getAttribute("target"), "_blank");
    assert.equal(a.getAttribute("rel"), "noopener noreferrer");
    assert.equal(a.getAttribute("referrerpolicy"), "no-referrer");
  }
});

test("H682 CA7: un enlace cuya URL no empieza por un prefijo fijo no se pinta", () => {
  const doc = documentoFalso();
  const malos = [
    { id: "google", url: "https://evil.example/maps/@?api=1&x" },
    { id: "bing", url: "http://www.bing.com/maps/default.aspx?cp=1~1" },
    { id: "copernicus", url: "javascript:alert(1)" },
    { id: "streetview", url: "https://www.google.com.evil.example/maps/@?api=1&" },
  ];
  const bloque = pintarEnlacesExternos(doc, [...malos, enlacesExternos(LINEA)[2]], TEXTOS_ENLACES_EXTERNOS);
  assert.equal(porEtiqueta(bloque, "a").length, 1);
});
