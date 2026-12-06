// Tests de la API del registro privado de comprobaciones de campo (historia #656, ADR 0123 §4).
// Sin red. Registro aparte de las decisiones: prefijo `campo/`, rutas `/api/campo/…`.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { OPERACIONES_MAX } from "../src/api.js";
import { CANDIDATOS, INDICIOS } from "../src/colecciones.js";
import { MAX_CUERPO } from "../src/decisiones.js";
import { CABECERAS } from "../src/respuestas.js";
import { escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const TRAMO = "00000000000000a1";
const TRAMO2 = "00000000000000a2-1";
const CAND = "0000000000000001";
const INDICE_INDICIOS = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  indicios: [
    { tramo_id: TRAMO, indicio: "ind-publico-1", tramo_sha256: SHA(1), fichero: `${TRAMO}.json` },
    { tramo_id: TRAMO2, indicio: "ind-publico-2", tramo_sha256: SHA(2), fichero: `${TRAMO2}.json` },
  ],
};
const INDICE_CANDIDATOS = {
  esquema: "indice_paquetes@1",
  municipio: INE,
  candidatos: [{ candidate_id: CAND, candidate_sha256: SHA(3) }],
};
const FECHA = "2027-01-14T12:00:00+01:00";
const NOTA = "Portillo cerrado con alambre, se ve el camino al otro lado.";

const PERSONAS = [
  { correo: "ana@ejemplo.test", alias: "pc-1", roles: ["revisora"] },
  { correo: "beto@ejemplo.test", alias: "pc-2", roles: ["revisora"] },
  { correo: "fundador@ejemplo.test", alias: "murcialito", roles: ["revisora", "desempate", "exportar"] },
  { correo: "solo-exportar@ejemplo.test", alias: "pc-9", roles: ["exportar"] },
];

let claves;
const jwts = {};
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  for (const p of PERSONAS) jwts[p.alias] = await jwtValido(claves, { carga: { email: p.correo } });
});

after(() => restaurar());

async function montar({ indicesIndicios = { [INE]: INDICE_INDICIOS }, indices = { [INE]: INDICE_CANDIDATOS } } = {}) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices,
    indicesIndicios,
    env: { REVISION_DOBLE: "0" },
  });
  const yo = (alias) => ({
    registrar: async (cuerpo, { cabeceras = {}, texto } = {}) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/campo/registros", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN, ...cabeceras },
        cuerpo: texto ?? JSON.stringify(cuerpo),
      });
    },
    mias: (ine = INE) => e.pedir(`/api/campo/mis-registros?municipio=${ine}`, { jwt: jwts[alias] }),
    exportar: (ine = INE) => e.pedir(`/api/campo/exportar?municipio=${ine}`, { jwt: jwts[alias] }),
  });
  return { e, yo };
}

const cuerpoDe = (coleccion, id, extra = {}) => ({
  municipio: INE,
  coleccion,
  id,
  huella: coleccion === "indicios" ? SHA(id === TRAMO ? 1 : 2) : SHA(3),
  resultado: "comprobado_en_campo",
  comprobado_en: FECHA,
  ...extra,
});

const leer = async (r) => JSON.parse(await r.text());
const claves_ = (e) => [...e.decisiones.objetos.keys()];
const quitar = (obj, clave) => {
  const copia = { ...obj };
  delete copia[clave];
  return copia;
};

// --- CA1 ----------------------------------------------------------------------------------------

test("H656 CA1: un registro válido da 201 y deja un registro_campo@1 bajo campo/ con sus customMetadata", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").registrar(
    cuerpoDe("indicios", TRAMO, { nota: NOTA, fotos: ["valla-1.jpg", "valla_2.HEIC"] }),
  );
  assert.equal(r.status, 201);
  const texto = await r.text();
  assert.ok(!texto.includes("Portillo"), "la respuesta no repite la nota");
  const { registro_id: id, registrado_en: instante } = JSON.parse(texto);
  assert.deepEqual(Object.keys(JSON.parse(texto)).sort(), ["registrado_en", "registro_id"]);
  assert.match(id, /^[0-9a-f]{16}$/);
  assert.match(instante, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
  const [clave] = claves_(e);
  assert.equal(clave, `campo/${INE}/indicios/${TRAMO}/pc-1/${instante.replace(/[-:]/g, "")}-${id}.json`);
  const objeto = e.decisiones.objetos.get(clave);
  assert.deepEqual(JSON.parse(objeto.valor), {
    esquema: "registro_campo@1",
    registro_id: id,
    municipio: INE,
    coleccion: "indicios",
    id: TRAMO,
    huella: SHA(1),
    resultado: "comprobado_en_campo",
    comprobado_en: FECHA,
    revisora: "pc-1",
    registrado_en: instante,
    nota: NOTA,
    fotos: ["valla-1.jpg", "valla_2.HEIC"],
  });
  assert.deepEqual(objeto.customMetadata, {
    resultado: "comprobado_en_campo",
    sha: SHA(1),
    mes: "2027-01",
    fotos: "2",
  });
  assert.equal(r.headers.get("Cache-Control"), CABECERAS["Cache-Control"]);
});

test("H656 CA1: un candidato, el rol desempate, sin nota ni fotos, y el mes sale del propio desfase", async () => {
  const { e, yo } = await montar();
  const r = await yo("murcialito").registrar(
    cuerpoDe("candidatos", CAND, { resultado: "no_comprobable", comprobado_en: "2027-01-01T00:30:00+05:00" }),
  );
  assert.equal(r.status, 201);
  const [clave] = claves_(e);
  assert.ok(clave.startsWith(`campo/${INE}/candidatos/${CAND}/murcialito/`));
  const objeto = e.decisiones.objetos.get(clave);
  assert.deepEqual(objeto.customMetadata, { resultado: "no_comprobable", sha: SHA(3), mes: "2027-01", fotos: "0" });
  const doc = JSON.parse(objeto.valor);
  assert.ok(!("nota" in doc) && !("fotos" in doc));
});

test("H656 CA1: una huella que no es la del índice da 409 huella_caducada y un put que no se completa da 409 conflicto", async () => {
  const { e, yo } = await montar();
  const mala = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { huella: SHA(9) }));
  assert.equal(mala.status, 409);
  assert.deepEqual(await leer(mala), { error: "huella_caducada" });
  const original = e.decisiones.put.bind(e.decisiones);
  e.decisiones.put = async () => null;
  const choque = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO));
  assert.equal(choque.status, 409);
  assert.deepEqual(await leer(choque), { error: "conflicto" });
  e.decisiones.put = original;
  assert.equal(claves_(e).length, 0);
});

// --- CA2 ----------------------------------------------------------------------------------------

test("H656 CA2: el cuerpo se valida cerrado y cada fallo da su código sin escribir nada", async () => {
  const { e, yo } = await montar();
  const ok = cuerpoDe("indicios", TRAMO);
  const malos = [
    ["clave de más", { ...ok, extra: 1 }],
    ["sin municipio", quitar(ok, "municipio")],
    ["sin huella", quitar(ok, "huella")],
    ["municipio con forma mala", { ...ok, municipio: "2804" }],
    ["coleccion desconocida", { ...ok, coleccion: "tramos" }],
    ["coleccion no cadena", { ...ok, coleccion: 1 }],
    ["id de candidato con sufijo", { ...cuerpoDe("candidatos", CAND), id: `${CAND}-1` }],
    ["id de indicio corto", { ...ok, id: "abc" }],
    ["huella con forma mala", { ...ok, huella: "xyz" }],
    ["resultado fuera de la lista", { ...ok, resultado: "dudoso" }],
    ["fecha sin hora", { ...ok, comprobado_en: "2027-01-14" }],
    ["fecha sin zona", { ...ok, comprobado_en: "2027-01-14T12:00:00" }],
    ["fecha con milisegundos", { ...ok, comprobado_en: "2027-01-14T12:00:00.000Z" }],
    ["fecha no cadena", { ...ok, comprobado_en: 1 }],
    ["nota no cadena", { ...ok, nota: 5 }],
    ["cuerpo lista", [ok]],
  ];
  for (const [nombre, cuerpo] of malos) {
    const r = await yo("pc-1").registrar(cuerpo);
    assert.equal(r.status, 400, nombre);
    assert.deepEqual(await leer(r), { error: "peticion_no_valida" }, nombre);
  }
  const noJson = await yo("pc-1").registrar(undefined, { texto: "{no es json" });
  assert.equal(noJson.status, 400);
  const fechas = [
    ["antes de 2026", "2025-12-31T23:59:59Z"],
    ["más de 24 h por delante", "2027-01-16T09:00:00Z"],
    ["mes imposible", "2027-13-01T10:00:00Z"],
    ["día imposible", "2027-02-30T10:00:00Z"],
    ["hora imposible", "2027-01-14T25:00:00Z"],
    ["desfase imposible", "2027-01-14T10:00:00+25:00"],
  ];
  for (const [nombre, fecha] of fechas) {
    const r = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { comprobado_en: fecha }));
    assert.equal(r.status, 422, nombre);
    assert.deepEqual(await leer(r), { error: "fecha_no_valida" }, nombre);
  }
  const justo = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { comprobado_en: "2027-01-16T07:59:00Z" }));
  assert.equal(justo.status, 201, "dentro de las 24 h por delante");
  assert.equal(claves_(e).length, 1);
});

test("H656 CA2: el orden de comprobaciones es el de POST /api/decisiones y no repite el cuerpo ni un alias", async () => {
  const { e, yo } = await montar({ indicesIndicios: {} });
  const ok = cuerpoDe("indicios", TRAMO);
  const sinPermiso = await yo("pc-9").registrar(ok);
  assert.equal(sinPermiso.status, 403);
  assert.deepEqual(await leer(sinPermiso), { error: "sin_permiso" });
  const tipo = await yo("pc-1").registrar(ok, { cabeceras: { "Content-Type": "text/plain" } });
  assert.equal(tipo.status, 415);
  assert.deepEqual(await leer(tipo), { error: "tipo_no_admitido" });
  const origen = await yo("pc-1").registrar(ok, { cabeceras: { Origin: "https://otro.ejemplo" } });
  assert.equal(origen.status, 403);
  assert.deepEqual(await leer(origen), { error: "origen_no_admitido" });
  const grande = await yo("pc-1").registrar(undefined, { texto: " ".repeat(MAX_CUERPO + 1) });
  assert.equal(grande.status, 413);
  assert.deepEqual(await leer(grande), { error: "cuerpo_demasiado_grande" });
  const sinIndice = await yo("pc-1").registrar(ok);
  assert.equal(sinIndice.status, 404);
  assert.deepEqual(await leer(sinIndice), { error: "municipio_desconocido" });
  const texto = JSON.stringify([sinPermiso, tipo, origen, grande, sinIndice].map((r) => r.status));
  assert.ok(!texto.includes("pc-1"));
  assert.equal(claves_(e).length, 0);
});

// --- CA3 ----------------------------------------------------------------------------------------

test("H656 CA3: una nota que no pasa la barrera da 422 nota_no_valida con texto fijo", async () => {
  const { e, yo } = await montar();
  const malas = [
    ["vacía", ""],
    ["solo espacios", "   "],
    ["demasiado larga", "a".repeat(1001)],
    ["referencia catastral", "ver parcela 1234567VK1234N0001AB junto al camino"],
    ["localizador", "https://ejemplo.test/?poligono=3&parcela=5"],
    ["palabra vetada", "Parece una USURPACIÓN del paso"],
    ["palabra vetada sin tilde", "el titular lo cerró"],
    ["DNI", "me dio 12345678Z como contacto"],
    ["NIF de sociedad", "constructora A1234567B"],
    ["correo", "escribid a alguien@ejemplo.test"],
    ["sociedad", "Fincas Norte S.L. puso la cadena"],
    ["sociedad SA", "propiedad de Agro SA"],
    ["marca don", "Habló con DON Antonio en el bar"],
    ["marca doña con tilde", "lo dijo doña Ana"],
    ["marca doña sin tilde", "lo dijo Dona Ana"],
    ["marca sr.", "preguntar al Sr. de la casa"],
    ["marca herederos", "los herederos lo cerraron"],
    ["marca polígono", "dentro del polígono industrial"],
  ];
  for (const [nombre, nota] of malas) {
    const r = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { nota }));
    assert.equal(r.status, 422, nombre);
    assert.equal(await r.text(), JSON.stringify({ error: "nota_no_valida" }), nombre);
  }
  const buenas = ["La finca está cerrada con una cadena.", "Dónde sigue el camino abierto.", "Hay una parcela vallada", "a".repeat(1000)];
  for (const nota of buenas) {
    const r = await yo("pc-2").registrar(cuerpoDe("indicios", TRAMO, { nota }));
    assert.equal(r.status, 201, nota.slice(0, 20));
  }
  assert.equal(claves_(e).length, buenas.length);
});

test("H656 CA3: las fotos son de 1 a 10 nombres sin rutas y pasan la misma barrera", async () => {
  const { e, yo } = await montar();
  const nombres = Array.from({ length: 11 }, (_, i) => `f${i}.jpg`);
  const malas = [
    ["no es lista", "foto.jpg"],
    ["lista vacía", []],
    ["más de 10", nombres],
    ["no es cadena", [1]],
    ["con ruta", ["fotos/valla.jpg"]],
    ["con ruta absoluta", ["/tmp/valla.jpg"]],
    ["con barra invertida", ["a\\valla.jpg"]],
    ["extensión no admitida", ["valla.gif"]],
    ["empieza por punto", [".valla.jpg"]],
    ["con espacio", ["mi valla.jpg"]],
    ["más de 100 caracteres", ["a".repeat(101) + ".jpg"]],
    ["con forma de correo", ["a@b.co.jpg"]],
    ["con forma de DNI", ["12345678Z.jpg"]],
    ["con forma de referencia", ["1234567VK1234N0001AB.jpg"]],
    ["con palabra vetada", ["delito.jpg"]],
    ["con marca", ["don.jpg"]],
  ];
  for (const [nombre, fotos] of malas) {
    const r = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { fotos }));
    assert.equal(r.status, 422, nombre);
    assert.equal(await r.text(), JSON.stringify({ error: "fotos_no_validas" }), nombre);
  }
  const buena = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { fotos: nombres.slice(0, 10) }));
  assert.equal(buena.status, 201);
  assert.equal(claves_(e).length, 1);
});

test("H656 CA3: el cuerpo sigue limitado a MAX_CUERPO y ningún binario llega al Worker", async () => {
  const { e, yo } = await montar();
  assert.equal(MAX_CUERPO, 4096);
  const grande = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { nota: "a".repeat(MAX_CUERPO) }));
  assert.equal(grande.status, 413);
  const declarado = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO), {
    cabeceras: { "Content-Length": String(MAX_CUERPO + 1) },
  });
  assert.equal(declarado.status, 413);
  assert.equal(claves_(e).length, 0);
});

// --- CA4 ----------------------------------------------------------------------------------------

test("H656 CA4: mis-registros da solo lo propio, el último por elemento, con vigente y sin nota ni fotos ni fecha", async () => {
  const { yo } = await montar();
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { nota: NOTA, fotos: ["a.jpg"] }));
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { resultado: "no_comprobable", comprobado_en: "2027-01-10T10:00:00Z" }));
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO2));
  await yo("pc-1").registrar(cuerpoDe("candidatos", CAND));
  await yo("pc-2").registrar(cuerpoDe("indicios", TRAMO, { nota: NOTA }));
  const r = await yo("pc-1").mias();
  assert.equal(r.status, 200);
  const texto = await r.text();
  const cuerpo = JSON.parse(texto);
  assert.equal(cuerpo.esquema, "mis_registros_campo@1");
  assert.equal(cuerpo.municipio, INE);
  assert.deepEqual(
    cuerpo.registros.map((x) => [x.coleccion, x.id, x.resultado, x.mes, x.vigente]),
    [
      ["candidatos", CAND, "comprobado_en_campo", "2027-01", true],
      ["indicios", TRAMO, "no_comprobable", "2027-01", true],
      ["indicios", TRAMO2, "comprobado_en_campo", "2027-01", true],
    ],
  );
  for (const x of cuerpo.registros) {
    assert.deepEqual(Object.keys(x).sort(), ["coleccion", "id", "mes", "registrado_en", "resultado", "vigente"]);
  }
  for (const vetado of ["\"nota\"", "\"fotos\"", "\"comprobado_en\"", "pc-2", "a.jpg", "Portillo"]) {
    assert.ok(!texto.includes(vetado), vetado);
  }
  const otra = await yo("pc-2").mias();
  assert.equal((await leer(otra)).registros.length, 1);
});

test("H656 CA4: mis-registros marca no vigente la huella caducada y exige permiso, municipio y un índice", async () => {
  const { e, yo } = await montar();
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO));
  e.assets.fetch = ((original) => async (request) => {
    const r = await original(request);
    if (!request.url.endsWith("/paquetes-indicios/28043/indice.json")) return r;
    const doc = JSON.parse(await r.text());
    doc.indicios[0].tramo_sha256 = SHA(8);
    return new Response(JSON.stringify(doc), { status: 200 });
  })(e.assets.fetch.bind(e.assets));
  const r = await yo("pc-1").mias();
  assert.equal((await leer(r)).registros[0].vigente, false);
  assert.equal((await yo("pc-9").mias()).status, 403);
  const sinMunicipio = await e.pedir("/api/campo/mis-registros", { jwt: jwts["pc-1"] });
  assert.equal(sinMunicipio.status, 400);
  const otroParam = await e.pedir(`/api/campo/mis-registros?municipio=${INE}&x=1`, { jwt: jwts["pc-1"] });
  assert.equal(otroParam.status, 400);
  assert.equal((await yo("pc-1").mias("28999")).status, 404);
});

// --- CA5 ----------------------------------------------------------------------------------------

test("H656 CA5: exportar da el último por revisora, colección y id con huella vigente, y nunca nota, fotos ni fecha", async () => {
  const { yo } = await montar();
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { nota: NOTA, fotos: ["a.jpg", "b.jpg"] }));
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { resultado: "no_comprobable" }));
  await yo("pc-2").registrar(cuerpoDe("indicios", TRAMO, { nota: NOTA }));
  await yo("pc-1").registrar(cuerpoDe("candidatos", CAND, { fotos: ["c.png"] }));
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO2));
  const r = await yo("murcialito").exportar();
  assert.equal(r.status, 200);
  const texto = await r.text();
  const cuerpo = JSON.parse(texto);
  assert.equal(cuerpo.esquema, "exportacion_campo@1");
  assert.equal(cuerpo.municipio, INE);
  assert.match(cuerpo.exportado_en, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
  assert.deepEqual(
    cuerpo.registros.map((x) => [x.coleccion, x.id, x.revisora, x.resultado, x.mes, x.indicio]),
    [
      ["candidatos", CAND, "pc-1", "comprobado_en_campo", "2027-01", undefined],
      ["indicios", TRAMO, "pc-1", "no_comprobable", "2027-01", "ind-publico-1"],
      ["indicios", TRAMO, "pc-2", "comprobado_en_campo", "2027-01", "ind-publico-1"],
      ["indicios", TRAMO2, "pc-1", "comprobado_en_campo", "2027-01", "ind-publico-2"],
    ],
  );
  for (const x of cuerpo.registros) {
    assert.match(x.registro_id, /^[0-9a-f]{16}$/);
    assert.match(x.registrado_en, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
    const esperadas = ["coleccion", "id", "huella", "resultado", "mes", "revisora", "registrado_en", "registro_id"];
    if (x.coleccion === "indicios") esperadas.push("indicio");
    assert.deepEqual(Object.keys(x).sort(), esperadas.sort());
  }
  assert.deepEqual(cuerpo.resumen, {
    registros_leidos: 5,
    registros_exportados: 4,
    no_exportados: { huella_caducada: 0, fuera_del_indice: 0 },
    con_fotos: 2,
  });
  assert.deepEqual(Object.keys(cuerpo.resumen.no_exportados), ["huella_caducada", "fuera_del_indice"]);
  for (const vetado of ["\"nota\"", "\"fotos\"", "\"comprobado_en\"", "a.jpg", "c.png", "Portillo", "2027-01-14T12"]) {
    assert.ok(!texto.includes(vetado), vetado);
  }
});

test("H656 CA5: huella caducada y elementos fuera del índice se cuentan sin salir; solo el rol exportar exporta", async () => {
  const { e, yo } = await montar();
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { fotos: ["a.jpg"] }));
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO2));
  await yo("pc-1").registrar(cuerpoDe("candidatos", CAND));
  const original = e.assets.fetch.bind(e.assets);
  e.assets.fetch = async (request) => {
    const r = await original(request);
    const url = request.url;
    if (url.endsWith("/paquetes-indicios/28043/indice.json")) {
      const doc = JSON.parse(await r.text());
      doc.indicios = doc.indicios.filter((i) => i.tramo_id !== TRAMO2);
      doc.indicios[0].tramo_sha256 = SHA(8);
      return new Response(JSON.stringify(doc), { status: 200 });
    }
    return r;
  };
  const cuerpo = await leer(await yo("murcialito").exportar());
  assert.deepEqual(cuerpo.registros.map((x) => x.id), [CAND]);
  assert.deepEqual(cuerpo.resumen, {
    registros_leidos: 3,
    registros_exportados: 1,
    no_exportados: { huella_caducada: 1, fuera_del_indice: 1 },
    con_fotos: 1,
  });
  assert.equal((await yo("pc-1").exportar()).status, 403);
  assert.equal((await yo("pc-9").exportar()).status, 200);
  assert.equal((await yo("pc-9").exportar("28999")).status, 404);
  const sinMunicipio = await e.pedir("/api/campo/exportar", { jwt: jwts["pc-9"] });
  assert.equal(sinMunicipio.status, 400);
});

// --- CA6 ----------------------------------------------------------------------------------------

test("H656 CA6: las rutas de decisiones no ven campo/ y el registro de campo no ve las decisiones", async () => {
  const { e, yo } = await montar();
  const decidir = (ruta, cuerpo) =>
    e.pedir(ruta, {
      jwt: jwts["murcialito"],
      metodo: "POST",
      cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
      cuerpo: JSON.stringify(cuerpo),
    });
  e.tiempo.avanzar(2000);
  const d1 = await decidir("/api/decisiones", {
    municipio: INE,
    candidate_id: CAND,
    candidate_sha256: SHA(3),
    decision: "aprobado",
  });
  assert.equal(d1.status, 201);
  e.tiempo.avanzar(2000);
  const d2 = await decidir("/api/indicios/decisiones", {
    municipio: INE,
    tramo_id: TRAMO,
    tramo_sha256: SHA(1),
    decision: "aprobado",
  });
  assert.equal(d2.status, 201);
  const antes = {
    candidatos: await (await yo("murcialito").exportar()).text(),
    mis: await (await e.pedir(`/api/mis-decisiones?municipio=${INE}`, { jwt: jwts["murcialito"] })).text(),
    exp: await (await e.pedir(`/api/exportar?municipio=${INE}`, { jwt: jwts["murcialito"] })).text(),
    expIndicios: await (await e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts["murcialito"] })).text(),
  };
  assert.equal((JSON.parse(antes.candidatos)).resumen.registros_leidos, 0);
  for (let i = 0; i < 3; i += 1) {
    assert.equal((await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { nota: NOTA }))).status, 201);
  }
  assert.equal((await yo("pc-1").registrar(cuerpoDe("candidatos", CAND))).status, 201);
  assert.equal(claves_(e).filter((k) => k.startsWith("campo/")).length, 4);
  const despues = {
    mis: await (await e.pedir(`/api/mis-decisiones?municipio=${INE}`, { jwt: jwts["murcialito"] })).text(),
    exp: await (await e.pedir(`/api/exportar?municipio=${INE}`, { jwt: jwts["murcialito"] })).text(),
    expIndicios: await (await e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts["murcialito"] })).text(),
  };
  assert.equal(despues.mis, antes.mis);
  const sinReloj = (t) => t.replace(/"exportado_en":"[^"]+"/, "");
  assert.equal(sinReloj(despues.exp), sinReloj(antes.exp));
  assert.equal(sinReloj(despues.expIndicios), sinReloj(antes.expIndicios));
  assert.equal(CANDIDATOS.prefijo, "decisiones");
  assert.equal(INDICIOS.prefijo, "decisiones-indicios");
  // Y al revés: los registros de campo solo cuentan los objetos de `campo/`.
  const campo = await leer(await yo("murcialito").exportar());
  assert.equal(campo.resumen.registros_leidos, 4);
});

test("H656 CA6: las rutas de campo solo admiten su método y no cambian el 404 de las desconocidas", async () => {
  const { e } = await montar();
  const pedir = (ruta, metodo) => e.pedir(ruta, { jwt: jwts["murcialito"], metodo });
  assert.equal((await pedir("/api/campo/registros", "GET")).status, 404);
  assert.equal((await pedir(`/api/campo/mis-registros?municipio=${INE}`, "POST")).status, 404);
  assert.equal((await pedir(`/api/campo/exportar?municipio=${INE}`, "POST")).status, 404);
  assert.equal((await pedir("/api/campo", "GET")).status, 404);
  assert.equal((await pedir("/api/campo/otra", "GET")).status, 404);
});

// --- CA7 ----------------------------------------------------------------------------------------

test("H656 CA7: exportar y mis-registros no hacen get y gastan menos que el tope de operaciones", async () => {
  const { e, yo } = await montar();
  await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO, { fotos: ["a.jpg"] }));
  let gets = 0;
  const get = e.decisiones.get.bind(e.decisiones);
  e.decisiones.get = async (k) => {
    gets += 1;
    return get(k);
  };
  const listas = [];
  const lista = e.decisiones.list.bind(e.decisiones);
  e.decisiones.list = async (opciones) => {
    listas.push(opciones);
    return lista(opciones);
  };
  e.decisiones.operaciones = 0;
  e.assets.llamadas.length = 0;
  assert.equal((await yo("murcialito").exportar()).status, 200);
  assert.equal(gets, 0);
  assert.ok(e.decisiones.operaciones + e.assets.llamadas.length <= OPERACIONES_MAX);
  assert.deepEqual(listas[0].include, ["customMetadata"]);
  assert.equal(listas[0].prefix, `campo/${INE}/`);
  assert.equal((await yo("pc-1").mias()).status, 200);
  assert.equal(gets, 0);
  e.decisiones.operaciones = 0;
  e.assets.llamadas.length = 0;
  assert.equal((await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO2))).status, 201);
  assert.ok(e.decisiones.operaciones + e.assets.llamadas.length <= OPERACIONES_MAX);
});

test("H656 CA7: al agotar el tope de operaciones responde 503 no_disponible sin repetir nada", async () => {
  const { e, yo } = await montar();
  for (let i = 0; i < 1005; i += 1) {
    const k = `campo/${INE}/indicios/${TRAMO}/pc-${i % 7}/20270114T${String(100000 + i).slice(1)}Z-${String(i).padStart(16, "0")}.json`;
    e.decisiones.objetos.set(k, { valor: "{}", customMetadata: { resultado: "no_comprobable", sha: SHA(1), mes: "2027-01", fotos: "0" } });
  }
  // Con 1.005 objetos hay dos páginas: cabe. Con el tope reducido a la fuerza, no.
  const ok = await yo("murcialito").exportar();
  assert.equal(ok.status, 200);
  const lista = e.decisiones.list.bind(e.decisiones);
  e.decisiones.list = async (opciones) => {
    const p = await lista(opciones);
    return { ...p, truncated: true, cursor: "0" };
  };
  const r = await yo("murcialito").exportar();
  assert.equal(r.status, 503);
  assert.equal(await r.text(), JSON.stringify({ error: "no_disponible" }));
  const m = await yo("pc-1").mias();
  assert.equal(m.status, 503);
  e.decisiones.put = async () => {
    throw new Error("R2 caído");
  };
  const caido = await yo("pc-1").registrar(cuerpoDe("indicios", TRAMO));
  assert.equal(caido.status, 503);
  assert.equal(await caido.text(), JSON.stringify({ error: "no_disponible" }));
});
