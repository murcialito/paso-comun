// Tests de los cruces con infraestructura del backoffice (historia #747, hija de #737). Sin red:
// un `cruces.json` sintético (el formato cerrado `cruces_backoffice@2`; #745 y #746 aún no lo
// producen) y el documento falso. Los casos se llaman `H747 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { CONFIG, ENLACES_EXTERNOS_VALIDADOS, RUTA_PAQUETES_INDICIOS, TEXTOS, TEXTOS_CRUCES, TEXTOS_CRUCES_ORIGEN, TEXTOS_ENLACES_EXTERNOS } from "../public/js/config.js";
import { crucesDelIndicio, kmTexto, modeloCruces, rutaCruces, validarCruces } from "../public/js/cruces.js";
import { arrancarFichaIndicio } from "../public/js/pagina-ficha-indicio.js";
import { arrancarInicioIndicios } from "../public/js/pagina-cola-indicios.js";
import { arrancarPaginaCruces } from "../public/js/pagina-cruces.js";
import { documentoFalso, porEtiqueta, seccion, todos } from "./dom-falso.mjs";
import { INE, RUTA_MIS, TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D, busquedaDe, copia, mis, pedirFalso } from "./ayudantes-indicios.mjs";

const RUTA_CRUCES = rutaCruces(RUTA_PAQUETES_INDICIOS, INE);
const INDICIO_AB = "aa00bb11cc22dd33"; // indicio de los tramos A y B de la fixture
const INDICIO_D = "dd44ee55ff660077";
const INDICIO_RETIRADO = "ee55ff6600770088"; // retirado entero: sin tramos publicados

// Cruces de prueba: el de km 2.000 va antes en el documento que el de km 1.200 (el orden se aplica).
export function crucesDePrueba() {
  return {
    esquema: "cruces_backoffice@2",
    municipio: INE,
    nombre_municipio: "Colmenar de Oreja",
    regla: {
      metodo: "retirada_trozos@2",
      umbral_m: 25.0,
      umbral_red_ign_m: 5.0,
      clases_planeamiento: ["Suelo No Urbanizable Protegido. Infraestructuras"],
    },
    cruces: [
      { indicio: INDICIO_AB, origen: "planeamiento", via: "vp-2804301", km: [[2000, 2064]], metros: 64, punto: [-3.379, 40.1005], tramos: [TRAMO_A, TRAMO_B] },
      { indicio: INDICIO_AB, origen: "planeamiento", via: "vp-2804301", km: [[1200, 1264]], metros: 64, punto: [-3.38, 40.1], tramos: [TRAMO_A, TRAMO_B] },
      { indicio: INDICIO_D, origen: "planeamiento", via: null, km: [], metros: 30, punto: [-3.4, 40.2], tramos: [TRAMO_D] },
      { indicio: INDICIO_RETIRADO, origen: "planeamiento", via: "vp-2804302", km: [[500, 600]], metros: 100, punto: [-3.41, 40.15], tramos: [] },
    ],
  };
}

const textoDe = (n) => n?.textContent ?? "";

// Árbol serializado de un nodo del documento falso (para comparar «byte a byte» dos fichas).
function arbol(nodo) {
  return JSON.stringify(
    (function volcar(n) {
      return { t: n.tagName, c: n.className, x: n.texto, a: n.atributos, h: n.children.map(volcar) };
    })(nodo),
  );
}

async function ficha({ id = TRAMO_A, cruces, activo = true, redIgn = false, respuestas = {} } = {}) {
  const documento = documentoFalso();
  const rs = { [RUTA_MIS]: mis(), ...respuestas };
  if (cruces !== undefined) rs[RUTA_CRUCES] = cruces;
  const pedir = pedirFalso(rs);
  const resultado = await arrancarFichaIndicio({ documento, pedir, busqueda: busquedaDe(id), L: null, crucesActivo: activo, redIgnActivo: redIgn });
  return { raiz: documento.elementos.ficha, pedir, resultado };
}

// --- CA1: la ficha con la sección encendida ------------------------------------------------------

test("H747 CA1: la ficha muestra cada cruce de su indicio, por km, con vía, km, metros y la nota", async () => {
  const { raiz } = await ficha({ cruces: crucesDePrueba() });
  const s = seccion(raiz, "cruces");
  assert.ok(s, "hay sección de cruces");
  const bloques = todos(s).filter((n) => n.getAttribute?.("data-cruce") === INDICIO_AB);
  assert.equal(bloques.length, 2);
  const [primero, segundo] = bloques.map(textoDe);
  // km de inicio y fin con el texto de `km_text`: 1,2–1,3 antes que 2,0–2,1.
  assert.ok(primero.includes("1,2–1,3") && segundo.includes("2,0–2,1"), `${primero} | ${segundo}`);
  for (const t of [primero, segundo]) {
    assert.ok(t.includes("vp-2804301") && t.includes("64 m"));
    assert.ok(t.includes(TEXTOS_CRUCES.nota));
  }
  assert.ok(!textoDe(s).includes(INDICIO_D));
});

test("H747 CA1: la ficha de otro indicio solo muestra los suyos y sin cruces no hay sección", async () => {
  const d = await ficha({ id: TRAMO_D, cruces: crucesDePrueba() });
  const bloques = todos(seccion(d.raiz, "cruces")).filter((n) => n.getAttribute?.("data-cruce"));
  assert.deepEqual(bloques.map((b) => b.getAttribute("data-cruce")), [INDICIO_D]);
  assert.ok(textoDe(bloques[0]).includes(TEXTOS_CRUCES.sin_via));
  const c = await ficha({ id: TRAMO_C, cruces: crucesDePrueba() });
  assert.equal(seccion(c.raiz, "cruces"), null);
});

test("H747 CA1: con los enlaces externos aprobados cada cruce lleva los del punto del cruce", async () => {
  assert.equal(ENLACES_EXTERNOS_VALIDADOS, true);
  const { raiz } = await ficha({ cruces: crucesDePrueba() });
  const enlaces = todos(seccion(raiz, "cruces")).filter((n) => n.getAttribute?.("data-seccion") === "enlaces-externos");
  assert.equal(enlaces.length, 2);
  const hrefs = porEtiqueta(enlaces[0], "a").map((a) => a.getAttribute("href"));
  assert.equal(hrefs.length, 4);
  // El primer cruce del orden por km es el de punto [-3.38, 40.1].
  for (const h of hrefs) assert.ok(h.includes("40.1") && h.includes("-3.38"), h);
  assert.ok(textoDe(enlaces[0]).includes(TEXTOS_ENLACES_EXTERNOS.enlaces_titulo));
});

test("H747 CA1: km_text sube de decimales cuando inicio y fin coinciden", () => {
  assert.equal(kmTexto(1200, 1264), "1,2–1,3");
  assert.equal(kmTexto(1200, 1210), "1,20–1,21");
  assert.equal(kmTexto(1200, 1201), "1,200–1,201");
});

// --- CA2: página de cruces del municipio ---------------------------------------------------------

async function pagina(busqueda, cruces) {
  const documento = documentoFalso();
  const pedir = pedirFalso(cruces === undefined ? {} : { [RUTA_CRUCES]: cruces });
  const resultado = await arrancarPaginaCruces({ documento, pedir, busqueda, crucesActivo: true });
  return { raiz: documento.elementos.lista, pedir, resultado };
}

test("H747 CA2: la página lista todos los cruces; los retirados enteros se marcan y los demás enlazan a la ficha", async () => {
  const { raiz, resultado } = await pagina(`?municipio=${INE}`, crucesDePrueba());
  assert.equal(resultado.estado, "pagina");
  const filas = todos(raiz).filter((n) => n.tagName === "tr" && n.getAttribute("data-cruce"));
  assert.equal(filas.length, 4);
  const retiradas = filas.filter((f) => f.getAttribute("data-retirado-entero") === "si");
  assert.equal(retiradas.length, 1);
  assert.ok(textoDe(retiradas[0]).includes(TEXTOS_CRUCES.retirado_entero));
  assert.equal(porEtiqueta(retiradas[0], "a").length, 0);
  const enlazadas = filas.filter((f) => f.getAttribute("data-retirado-entero") === "no");
  assert.ok(enlazadas.every((f) => !textoDe(f).includes(TEXTOS_CRUCES.retirado_entero)));
  const hrefs = enlazadas.flatMap((f) => porEtiqueta(f, "a").map((a) => a.getAttribute("href")));
  assert.ok(hrefs.includes(`/ficha-indicio?municipio=${INE}&tramo=${TRAMO_A}`));
  assert.ok(hrefs.includes(`/ficha-indicio?municipio=${INE}&tramo=${TRAMO_D}`));
  assert.ok(textoDe(raiz).includes(TEXTOS_CRUCES.nota));
});

test("H747 CA2: la cola de indicios enlaza a la página solo con el interruptor encendido", async () => {
  const con = documentoFalso();
  await arrancarInicioIndicios({ documento: con, pedir: pedirFalso({ [RUTA_MIS]: mis() }), municipios: [INE], crucesActivo: true });
  const enlaces = todos(con.elementos.lista).filter((n) => n.getAttribute?.("data-enlace") === "cruces");
  assert.equal(enlaces.length, 1);
  assert.equal(porEtiqueta(enlaces[0], "a")[0].getAttribute("href"), `/cruces?municipio=${INE}`);
  const sin = documentoFalso();
  await arrancarInicioIndicios({ documento: sin, pedir: pedirFalso({ [RUTA_MIS]: mis() }), municipios: [INE], crucesActivo: false });
  assert.ok(!textoDe(sin.elementos.lista).includes(TEXTOS_CRUCES.enlace_cola));
  assert.equal(todos(sin.elementos.lista).filter((n) => n.getAttribute?.("data-enlace") === "cruces").length, 0);
});

// --- CA3: apagado, nada cambia -------------------------------------------------------------------

test("H747 CA3: con el interruptor apagado no se pide cruces.json ni se crea ningún nodo", async () => {
  // El fundador lo encendió el 2026-12-10 (marca de #747): aquí se apaga de forma explícita.
  assert.equal(typeof CONFIG.cruces.activo, "boolean");
  assert.ok(Object.isFrozen(CONFIG.cruces));
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), [RUTA_CRUCES]: crucesDePrueba() });
  const resultado = await arrancarFichaIndicio({ documento, pedir, busqueda: busquedaDe(TRAMO_A), L: null, crucesActivo: false });
  assert.equal(resultado.estado, "ficha");
  assert.ok(!pedir.rutas().some((r) => r.includes("cruces")));
  assert.equal(seccion(documento.elementos.ficha, "cruces"), null);
  // El árbol es el de una ficha cuyo fichero de cruces no existe (la de antes de #747).
  const antes = await ficha({ activo: true });
  assert.equal(arbol(documento.elementos.ficha), arbol(antes.raiz));

  const cola = documentoFalso();
  const pedirCola = pedirFalso({ [RUTA_MIS]: mis(), [RUTA_CRUCES]: crucesDePrueba() });
  await arrancarInicioIndicios({ documento: cola, pedir: pedirCola, municipios: [INE], crucesActivo: false });
  assert.ok(!pedirCola.rutas().some((r) => r.includes("cruces")));
  const colaAntes = documentoFalso();
  await arrancarInicioIndicios({ documento: colaAntes, pedir: pedirFalso({ [RUTA_MIS]: mis() }), municipios: [INE], crucesActivo: false });
  assert.equal(arbol(cola.elementos.lista), arbol(colaAntes.elementos.lista));

  const paginaDoc = documentoFalso();
  const pedirPagina = pedirFalso({ [RUTA_CRUCES]: crucesDePrueba() });
  const r = await arrancarPaginaCruces({ documento: paginaDoc, pedir: pedirPagina, busqueda: `?municipio=${INE}`, crucesActivo: false });
  assert.equal(r.estado, "apagado");
  assert.equal(pedirPagina.llamadas.length, 0);
  assert.equal(paginaDoc.elementos.lista.children.length, 0);
});

test("H747 CA3: encendido pero sin cruces de ese indicio, la ficha es la de siempre", async () => {
  const sin = await ficha({ activo: false });
  const conOtros = await ficha({ id: TRAMO_C, cruces: crucesDePrueba() });
  const sinC = await ficha({ id: TRAMO_C, activo: false });
  assert.equal(arbol(conOtros.raiz), arbol(sinC.raiz));
  assert.notEqual(arbol(sin.raiz), "");
});

// --- CA4: sin fichero y fichero inválido ---------------------------------------------------------

test("H747 CA4: sin cruces.json (404) la sección no se pinta y la ficha no cambia", async () => {
  const sin = await ficha({ activo: false });
  const noEncontrado = await ficha({ cruces: 404 });
  assert.equal(seccion(noEncontrado.raiz, "cruces"), null);
  assert.equal(arbol(noEncontrado.raiz), arbol(sin.raiz));
  assert.equal(noEncontrado.resultado.estado, "ficha");
  const p = await pagina(`?municipio=${INE}`, 404);
  assert.equal(p.resultado.estado, "sin_cruces");
  assert.ok(textoDe(p.raiz).includes(TEXTOS_CRUCES.pagina_sin_cruces));
});

test("H747 CA4: un cruces.json que no valida deja el error fijo y el resto de la ficha igual", async () => {
  const SENTINELA = "VALOR-LEIDO-QUE-NO-SE-REPITE";
  const malos = [];
  const m = (f) => {
    const d = copia(crucesDePrueba());
    f(d);
    malos.push(d);
  };
  m((d) => (d.esquema = SENTINELA));
  m((d) => (d.extra = SENTINELA));
  m((d) => (d.municipio = "28052"));
  m((d) => (d.cruces[0].indicio = SENTINELA));
  m((d) => (d.cruces[0].tramos = [SENTINELA]));
  m((d) => (d.cruces[0].km = [[10, 5]]));
  m((d) => (d.cruces[0].metros = 0));
  m((d) => (d.cruces[0].clave_nueva = SENTINELA));
  m((d) => (d.regla.extra = SENTINELA));
  m((d) => (d.cruces[0].punto = [SENTINELA, 40]));
  const sin = await ficha({ activo: false });
  for (const malo of malos) {
    assert.equal(validarCruces(malo, INE).ok, false);
    const { raiz, resultado } = await ficha({ cruces: malo });
    assert.equal(resultado.estado, "ficha");
    const s = seccion(raiz, "cruces");
    assert.ok(s, "sección con el error fijo");
    assert.ok(textoDe(s).includes(TEXTOS_CRUCES.error_seccion));
    assert.ok(!textoDe(raiz).includes(SENTINELA));
    // El resto de la ficha (sin la sección) es el de antes.
    const sinSeccion = { ...raiz, children: raiz.children.filter((h) => h !== s) };
    assert.equal(arbol(sinSeccion), arbol({ ...sin.raiz, children: sin.raiz.children }));
  }
  const p = await pagina(`?municipio=${INE}`, malos[0]);
  assert.equal(p.resultado.estado, "error");
  assert.ok(textoDe(p.raiz).includes(TEXTOS_CRUCES.pagina_error));
  assert.ok(!textoDe(p.raiz).includes(SENTINELA));
  for (const busqueda of ["", "?municipio=abc", "?municipio=28043&municipio=28052"]) {
    const r = await pagina(busqueda, crucesDePrueba());
    assert.equal(r.resultado.estado, "error", busqueda);
    assert.equal(r.pedir.llamadas.length, 0, busqueda);
  }
});

test("H747 CA4: el documento de prueba vale y su modelo ordena y cuenta", () => {
  const v = validarCruces(crucesDePrueba(), INE);
  assert.equal(v.ok, true);
  assert.deepEqual(crucesDelIndicio(v.doc, INDICIO_AB).map((c) => c.km), ["1,2–1,3", "2,0–2,1"]);
  assert.equal(modeloCruces(v.doc).cruces.length, 4);
  assert.equal(validarCruces(crucesDePrueba(), "28052").ok, false);
});

// --- H852: cruces con la red del IGN --------------------------------------------------------------

const INDICIO_IGN = "99aabbccddeeff00";

// Documento solo de planeamiento + uno mixto: el mixto añade un cruce `red_ign` en el indicio A/B,
// uno en el indicio D y uno en un indicio solo con red del IGN (que no tiene tramos publicados).
function crucesMixtos() {
  const d = crucesDePrueba();
  d.cruces.push(
    { indicio: INDICIO_AB, origen: "red_ign", via: "vp-2804301", km: [[3000, 3040]], metros: 40, punto: [-3.37, 40.101], tramos: [TRAMO_A, TRAMO_B] },
    { indicio: INDICIO_D, origen: "red_ign", via: null, km: [], metros: 20, punto: [-3.4, 40.2], tramos: [TRAMO_D] },
    { indicio: INDICIO_IGN, origen: "red_ign", via: "vp-2804303", km: [[10, 60]], metros: 50, punto: [-3.42, 40.16], tramos: [] },
  );
  return d;
}

test("H852 CA1: el documento exige el esquema @2 y un origen conocido", () => {
  assert.equal(validarCruces(crucesMixtos(), INE).ok, true);
  const viejo = copia(crucesDePrueba());
  viejo.esquema = "cruces_backoffice@1";
  assert.equal(validarCruces(viejo, INE).ok, false);
  const raro = copia(crucesMixtos());
  raro.cruces[0].origen = "otro";
  assert.equal(validarCruces(raro, INE).ok, false);
  const sin = copia(crucesMixtos());
  delete sin.cruces[0].origen;
  assert.equal(validarCruces(sin, INE).ok, false);
});

test("H852 CA2: encendido, los cruces red_ign llevan su rótulo y su nota; los de planeamiento salen como antes", async () => {
  const { raiz } = await ficha({ cruces: crucesMixtos(), redIgn: true });
  const s = seccion(raiz, "cruces");
  const bloques = todos(s).filter((n) => n.getAttribute?.("data-cruce") === INDICIO_AB);
  assert.equal(bloques.length, 3);
  const [ign] = bloques.filter((b) => textoDe(b).includes(TEXTOS_CRUCES_ORIGEN.origen_red_ign));
  assert.ok(ign && textoDe(ign).includes(TEXTOS_CRUCES_ORIGEN.nota_red_ign));
  assert.ok(!textoDe(ign).includes(TEXTOS_CRUCES.nota));
  const planeamiento = bloques.filter((b) => !textoDe(b).includes(TEXTOS_CRUCES_ORIGEN.origen_red_ign));
  assert.equal(planeamiento.length, 2);
  assert.ok(planeamiento.every((b) => textoDe(b).includes(TEXTOS_CRUCES.nota) && !textoDe(b).includes(TEXTOS_CRUCES_ORIGEN.nota_red_ign)));
  // La página: filas de los dos orígenes; el rótulo solo en las red_ign.
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_CRUCES]: crucesMixtos() });
  const r = await arrancarPaginaCruces({ documento, pedir, busqueda: `?municipio=${INE}`, crucesActivo: true, redIgnActivo: true });
  assert.equal(r.estado, "pagina");
  const filas = todos(documento.elementos.lista).filter((n) => n.tagName === "tr" && n.getAttribute("data-cruce"));
  assert.equal(filas.length, 7);
  assert.equal(filas.filter((f) => textoDe(f).includes(TEXTOS_CRUCES_ORIGEN.origen_red_ign)).length, 3);
  for (const f of filas) assert.ok(!/ti-|[0-9]{7}[A-Z]{2}[0-9]{4}[A-Z]/.test(textoDe(f)));
});

test("H852 CA3: con el interruptor de la red del IGN apagado, el árbol es el de un fichero solo de planeamiento", async () => {
  assert.equal(CONFIG.cruces.redIgn.activo, true);
  assert.ok(Object.isFrozen(CONFIG.cruces.redIgn));
  for (const id of [TRAMO_A, TRAMO_D, TRAMO_C]) {
    const solo = await ficha({ id, cruces: crucesDePrueba() });
    const mixto = await ficha({ id, cruces: crucesMixtos() });
    assert.equal(arbol(mixto.raiz), arbol(solo.raiz), id);
  }
  // Un indicio que solo tiene cruces de la red del IGN no tiene sección.
  const soloIgn = copia(crucesDePrueba());
  soloIgn.cruces = [{ indicio: INDICIO_D, origen: "red_ign", via: null, km: [], metros: 20, punto: [-3.4, 40.2], tramos: [TRAMO_D] }];
  const sinSeccion = await ficha({ id: TRAMO_D, cruces: soloIgn });
  assert.equal(seccion(sinSeccion.raiz, "cruces"), null);
  // La página: igual que la de solo planeamiento, y sin cruces si todos son de la red del IGN.
  const pintar = async (doc) => {
    const documento = documentoFalso();
    const r = await arrancarPaginaCruces({ documento, pedir: pedirFalso({ [RUTA_CRUCES]: doc }), busqueda: `?municipio=${INE}`, crucesActivo: true , redIgnActivo: false });
    return { r, arbol: arbol(documento.elementos.lista) };
  };
  assert.equal((await pintar(crucesMixtos())).arbol, (await pintar(crucesDePrueba())).arbol);
  const vacio = await pintar(soloIgn);
  assert.equal(vacio.r.estado, "pagina");
  assert.equal(modeloCruces(soloIgn, { redIgn: false }).cruces.length, 0);
  assert.equal(modeloCruces(soloIgn, { redIgn: true }).cruces.length, 1);
  assert.equal(crucesDelIndicio(soloIgn, INDICIO_D).length, 0);
});

test("H852 CA4: TEXTOS_CRUCES_ORIGEN está congelado y trae las tres claves", () => {
  assert.ok(Object.isFrozen(TEXTOS_CRUCES_ORIGEN));
  assert.deepEqual(Object.keys(TEXTOS_CRUCES_ORIGEN).sort(), ["nota_red_ign", "origen_planeamiento", "origen_red_ign"]);
});
