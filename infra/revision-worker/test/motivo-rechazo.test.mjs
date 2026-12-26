// Tests del motivo de rechazo de lista cerrada de un indicio (historia #1047, parte de #1040).
// Sin red: el Worker con dobles y la ficha del indicio con `pedirFalso` y el documento falso.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { CANDIDATOS, EXIGIR_MOTIVO_RECHAZO_INDICIOS, FRANJAS, INDICIOS, MOTIVOS_RECHAZO_INDICIOS } from "../src/colecciones.js";
import { entradaDe, motivoRechazoValido, validarCuerpo } from "../src/decisiones.js";
import { CONFIG, MOTIVOS_RECHAZO_INDICIOS as MOTIVOS_FRONT, TEXTOS_MOTIVO_RECHAZO } from "../public/js/config.js";
import { prepararDecision } from "../public/js/decision.js";
import { arrancarFichaIndicio } from "../public/js/pagina-ficha-indicio.js";
import { INE as INE_FICHA, RUTA_DECISIONES, RUTA_MIS, TRAMO_A, busquedaDe, huellaDe, mis, pedirFalso } from "./ayudantes-indicios.mjs";
import { escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";
import { documentoFalso, seccion, todos } from "./dom-falso.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const T1 = "00000000000000a1";
const T2 = "00000000000000a2";
const LISTA = [
  "cruce_de_cauce",
  "via_o_carretera",
  "camino_desplazado",
  "tramos_solapados",
  "trozo_corto_o_artefacto",
  "zona_edificada_o_urbana",
  "trazado_no_coincide",
  "otro",
];
const INDICE = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  indicios: [T1, T2].map((id, i) => ({ tramo_id: id, indicio: "x", tramo_sha256: SHA(i + 1), fichero: `${id}.json` })),
};
const INDICE_FRANJAS = { esquema: "indice_paquetes_franjas@1", municipio: INE, franjas: [] };
const PERSONAS = [
  { correo: "ana@ejemplo.test", alias: "pc-1", roles: ["revisora", "exportar"] },
  { correo: "beto@ejemplo.test", alias: "pc-2", roles: ["revisora"] },
];
const NOTA = "El eje cruza el río por un puente.";

let claves;
const jwts = {};
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  for (const p of PERSONAS) jwts[p.alias] = await jwtValido(claves, { carga: { email: p.correo } });
});

after(() => restaurar());

async function montar({ exigir } = {}) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indicesIndicios: { [INE]: INDICE },
    indicesFranjas: { [INE]: INDICE_FRANJAS },
    env: { REVISION_DOBLE: "0" },
    exigirMotivoRechazo: exigir,
  });
  const como = (alias) => ({
    decidir: (cuerpo, ruta = "/api/indicios/decisiones") => {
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

const cuerpoDe = (id, decision, extra = {}) => ({
  municipio: INE,
  tramo_id: id,
  tramo_sha256: SHA([T1, T2].indexOf(id) + 1),
  decision,
  ...(decision === "rechazado" ? { nota: NOTA } : {}),
  ...extra,
});
const leer = async (r) => JSON.parse(await r.text());

// --- CA1: la lista cerrada ---------------------------------------------------------------------

test("H1047 CA1: la lista cerrada de 8 motivos es la misma en el Worker y en el front, en este orden", () => {
  assert.deepEqual([...MOTIVOS_RECHAZO_INDICIOS], LISTA);
  assert.deepEqual([...MOTIVOS_FRONT], LISTA);
  assert.equal(LISTA.at(-1), "otro");
  assert.equal(LISTA.at(-2), "trazado_no_coincide");
  // Solo los indicios la tienen.
  assert.equal(CANDIDATOS.motivosRechazo, undefined);
  assert.equal(FRANJAS.motivosRechazo, undefined);
  assert.deepEqual([...INDICIOS.motivosRechazo], LISTA);
});

// --- CA2 y CA3: el Worker acepta solo la lista, solo con «rechazado» y solo en indicios ----------

test("H1047 CA2: un rechazo de indicio con motivo queda en R2 (cuerpo y metadatos), en mis-decisiones, mi-nota y la exportación", async () => {
  const { e, como } = await montar();
  const r = await como("pc-1").decidir(cuerpoDe(T1, "rechazado", { motivo: "cruce_de_cauce" }));
  assert.equal(r.status, 201);
  const [clave, objeto] = [...e.decisiones.objetos.entries()][0];
  assert.match(clave, /^decisiones-indicios\//);
  const doc = JSON.parse(objeto.valor);
  assert.equal(doc.esquema, "decision_indicio@1");
  assert.equal(doc.motivo, "cruce_de_cauce");
  assert.equal(objeto.customMetadata.motivo, "cruce_de_cauce");
  const propias = await leer(await como("pc-1").get(`/api/indicios/mis-decisiones?municipio=${INE}`));
  assert.equal(propias.decisiones[0].motivo, "cruce_de_cauce");
  const nota = await leer(await como("pc-1").get(`/api/indicios/mi-nota?municipio=${INE}&tramo_id=${T1}`));
  assert.equal(nota.motivo, "cruce_de_cauce");
  const salida = await leer(await como("pc-1").get(`/api/indicios/exportar?municipio=${INE}`));
  assert.equal(salida.esquema, "exportacion_indicios@1");
  assert.equal(salida.decisiones[0].motivo, "cruce_de_cauce");
  assert.ok(!JSON.stringify(salida).includes(NOTA));
});

test("H1047 CA2: cada motivo de la lista se acepta y una decisión sin motivo (o una aprobación) no lleva la clave", async () => {
  const { e, como } = await montar();
  for (const motivo of LISTA) assert.equal((await como("pc-1").decidir(cuerpoDe(T1, "rechazado", { motivo }))).status, 201, motivo);
  assert.equal((await como("pc-1").decidir(cuerpoDe(T2, "rechazado"))).status, 201);
  assert.equal((await como("pc-1").decidir(cuerpoDe(T2, "aprobado"))).status, 201);
  const docs = [...e.decisiones.objetos.values()].map((o) => JSON.parse(o.valor));
  assert.equal(docs.filter((d) => Object.hasOwn(d, "motivo")).length, LISTA.length);
  const sin = docs.filter((d) => d.tramo_id === T2);
  assert.ok(sin.every((d) => !Object.hasOwn(d, "motivo")));
  const salida = await leer(await como("pc-1").get(`/api/indicios/exportar?municipio=${INE}`));
  assert.equal(salida.decisiones.find((d) => d.tramo_id === T1).motivo, "otro");
  assert.ok(salida.decisiones.filter((d) => d.tramo_id === T2).every((d) => !Object.hasOwn(d, "motivo")));
});

test("H1047 CA3: fuera de la lista, texto libre, vacío, con «aprobado» o en candidatos y franjas, el Worker responde 400 y no guarda nada", async () => {
  const { e, como } = await montar();
  const malos = [
    cuerpoDe(T1, "rechazado", { motivo: "Se ve un puente" }),
    cuerpoDe(T1, "rechazado", { motivo: "" }),
    cuerpoDe(T1, "rechazado", { motivo: "OTRO" }),
    cuerpoDe(T1, "rechazado", { motivo: ["otro"] }),
    cuerpoDe(T1, "rechazado", { motivo: null }),
    cuerpoDe(T1, "aprobado", { motivo: "otro" }),
  ];
  for (const cuerpo of malos) {
    const r = await como("pc-1").decidir(cuerpo);
    assert.equal(r.status, 400, JSON.stringify(cuerpo.motivo));
    assert.deepEqual(await leer(r), { error: "peticion_no_valida" });
  }
  const otras = [
    ["/api/decisiones", { municipio: INE, candidate_id: "0000000000000001", candidate_sha256: SHA(1), decision: "rechazado", nota: NOTA, motivo: "otro" }],
    ["/api/franjas/decisiones", { municipio: INE, franja_id: "estrechamiento_via_pecuaria/CD_VP01", franja_sha256: SHA(1), decision: "rechazado", nota: NOTA, motivo: "otro" }],
  ];
  for (const [ruta, cuerpo] of otras) assert.equal((await como("pc-1").decidir(cuerpo, ruta)).status, 400, ruta);
  assert.equal(e.decisiones.objetos.size, 0);
  // La función pura dice lo mismo.
  assert.equal(motivoRechazoValido("otro", "aprobado", INDICIOS), null);
  assert.equal(motivoRechazoValido("otro", "rechazado", CANDIDATOS), null);
  assert.equal(validarCuerpo(cuerpoDe(T1, "rechazado", { motivo: "otro" }), INDICIOS).motivo, "otro");
  assert.equal(validarCuerpo(cuerpoDe(T1, "rechazado"), INDICIOS).motivo, undefined);
});

test("H1047 CA3: un metadato `motivo` roto descarta la entrada y una decisión antigua sin motivo se sigue leyendo", () => {
  const base = { key: `decisiones-indicios/${INE}/${T1}/pc-1/20261225T100000Z-0123456789abcdef.json` };
  const meta = { decision: "rechazado", sha: SHA(1), nota: "1" };
  assert.equal(entradaDe({ ...base, customMetadata: { ...meta, motivo: "otro" } }, INDICIOS).motivo, "otro");
  assert.equal(entradaDe({ ...base, customMetadata: { ...meta, motivo: "texto libre" } }, INDICIOS), null);
  assert.equal(entradaDe({ ...base, customMetadata: { ...meta, decision: "aprobado", motivo: "otro" } }, INDICIOS), null);
  const antigua = entradaDe({ ...base, customMetadata: meta }, INDICIOS);
  assert.notEqual(antigua, null);
  assert.equal(Object.hasOwn(antigua, "motivo"), false);
});

// --- CA4: obligatorio con el interruptor --------------------------------------------------------

test("H1047 CA4: con el interruptor del Worker, rechazar un indicio sin motivo da 422 motivo_obligatorio y no guarda; aprobar no lo exige", async () => {
  const { e, como } = await montar({ exigir: true });
  const r = await como("pc-1").decidir(cuerpoDe(T1, "rechazado"));
  assert.equal(r.status, 422);
  assert.deepEqual(await leer(r), { error: "motivo_obligatorio" });
  assert.equal(e.decisiones.objetos.size, 0);
  assert.equal((await como("pc-1").decidir(cuerpoDe(T1, "rechazado", { motivo: "otro" }))).status, 201);
  assert.equal((await como("pc-1").decidir(cuerpoDe(T2, "aprobado"))).status, 201);
  // Los candidatos y las franjas no lo exigen nunca.
  const c = { municipio: INE, candidate_id: "0000000000000001", candidate_sha256: SHA(1), decision: "rechazado", nota: NOTA };
  assert.notEqual((await como("pc-1").decidir(c, "/api/decisiones")).status, 422);
});

test("H1047 CA4: apagado (como está desplegado hasta la marca) el motivo no se exige y las lecturas de antes siguen valiendo", async () => {
  assert.equal(EXIGIR_MOTIVO_RECHAZO_INDICIOS, false);
  const { como } = await montar();
  assert.equal((await como("pc-1").decidir(cuerpoDe(T1, "rechazado"))).status, 201);
  const propias = await leer(await como("pc-1").get(`/api/indicios/mis-decisiones?municipio=${INE}`));
  assert.equal(Object.hasOwn(propias.decisiones[0], "motivo"), false);
});

// --- CA5: la ficha -------------------------------------------------------------------------------

const textoDe = (n) => n?.textContent ?? "";
const porAtributo = (raiz, nombre) => todos(raiz).filter((n) => n.hasAttribute?.(nombre));

async function pintarFicha({ activo }) {
  const documento = documentoFalso();
  const posts = [];
  const pedir = pedirFalso({
    [RUTA_MIS]: mis(),
    [RUTA_DECISIONES]: (init) => {
      posts.push(JSON.parse(init.body));
      return new Response(JSON.stringify({ decision_id: "0123456789abcdef", decidido_en: "2026-12-25T10:00:00Z" }), { status: 201 });
    },
  });
  const resultado = await arrancarFichaIndicio({ documento, pedir, busqueda: busquedaDe(TRAMO_A), L: null, motivoRechazoActivo: activo });
  return { documento, raiz: documento.elementos.ficha, posts, resultado };
}

test("H1047 CA5: con el interruptor apagado la ficha no pinta el grupo ni envía motivo; el interruptor sale apagado", async () => {
  assert.equal(CONFIG.motivoRechazo.activo, false);
  const { raiz, posts, resultado } = await pintarFicha({ activo: false });
  assert.equal(porAtributo(seccion(raiz, "decision"), "data-motivo-rechazo").length, 0);
  assert.ok(!textoDe(seccion(raiz, "decision")).includes(TEXTOS_MOTIVO_RECHAZO.leyenda));
  resultado.vistaDecision.campoNota.value = NOTA;
  assert.equal((await resultado.decision.decidir("rechazado")).estado, "registrada");
  assert.equal(Object.hasOwn(posts[0], "motivo"), false);
});

test("H1047 CA5: encendido, la ficha pinta los 8 motivos con sus textos y rechazar sin elegir no envía nada", async () => {
  const { raiz, posts, resultado } = await pintarFicha({ activo: true });
  const decision = seccion(raiz, "decision");
  const radios = porAtributo(decision, "data-motivo-rechazo-opcion");
  assert.deepEqual(radios.map((r) => r.getAttribute("data-motivo-rechazo-opcion")), LISTA);
  const texto = textoDe(decision);
  assert.ok(texto.includes(TEXTOS_MOTIVO_RECHAZO.leyenda) && texto.includes(TEXTOS_MOTIVO_RECHAZO.ayuda));
  for (const id of LISTA) assert.ok(texto.includes(TEXTOS_MOTIVO_RECHAZO[`motivo.${id}`]), id);
  // Con la nota escrita pero sin motivo: texto fijo y ninguna petición.
  resultado.vistaDecision.campoNota.value = NOTA;
  const r = await resultado.decision.decidir("rechazado");
  assert.deepEqual([r.estado, r.motivo], ["no_enviada", "motivoObligatorio"]);
  assert.ok(textoDe(seccion(raiz, "decision")).includes(TEXTOS_MOTIVO_RECHAZO.obligatorio));
  assert.equal(posts.length, 0);
});

test("H1047 CA5: con un motivo elegido el rechazo lo envía una vez y limpia la elección; aprobar nunca lo envía", async () => {
  const { raiz, posts, resultado } = await pintarFicha({ activo: true });
  const radio = (id) => porAtributo(seccion(raiz, "decision"), "data-motivo-rechazo-opcion").find((r) => r.getAttribute("data-motivo-rechazo-opcion") === id);
  radio("camino_desplazado").checked = true;
  assert.equal((await resultado.decision.decidir("aprobado")).estado, "registrada");
  assert.equal(Object.hasOwn(posts[0], "motivo"), false);
  radio("camino_desplazado").checked = true;
  resultado.vistaDecision.campoNota.value = NOTA;
  assert.equal((await resultado.decision.decidir("rechazado")).estado, "registrada");
  assert.equal(posts[1].motivo, "camino_desplazado");
  assert.equal(posts[1].tramo_sha256, huellaDe(TRAMO_A));
  assert.equal(INE_FICHA, INE);
  assert.equal(resultado.vistaDecision.leerMotivoRechazo(), null);
});

test("H1047 CA5: prepararDecision exige un motivo de la lista solo al rechazar y solo si se le da la lista", () => {
  const base = { municipio: INE, candidato: T1, huella: SHA(1), campoId: "tramo_id", campoHuella: "tramo_sha256", admitidas: ["aprobado", "rechazado"] };
  assert.equal(prepararDecision({ ...base, decision: "rechazado", nota: "x", motivosRechazo: LISTA }).motivo, "motivoObligatorio");
  assert.equal(prepararDecision({ ...base, decision: "rechazado", nota: "x", motivosRechazo: LISTA, motivoRechazo: "texto libre" }).motivo, "motivoObligatorio");
  assert.equal(prepararDecision({ ...base, decision: "rechazado", nota: "x", motivosRechazo: LISTA, motivoRechazo: "otro" }).peticion.motivo, "otro");
  assert.equal(prepararDecision({ ...base, decision: "aprobado", motivosRechazo: LISTA, motivoRechazo: "otro" }).peticion.motivo, undefined);
  // Sin lista (candidatos, franjas o interruptor apagado) todo sigue como antes.
  assert.equal(prepararDecision({ ...base, decision: "rechazado", nota: "x" }).ok, true);
});

// --- CA6: textos e interruptores a la par ----------------------------------------------------------

test("H1047 CA6: los textos de la ficha cubren cada motivo de la lista y los interruptores del Worker y del front van a la par (apagados hasta la marca)", () => {
  const claves = Object.keys(TEXTOS_MOTIVO_RECHAZO).filter((k) => k.startsWith("motivo."));
  assert.deepEqual(claves, LISTA.map((id) => `motivo.${id}`));
  assert.equal(CONFIG.motivoRechazo.activo, EXIGIR_MOTIVO_RECHAZO_INDICIOS);
  // El texto de la aprobación de un indicio y de los tramos a verificar no cambia.
  assert.equal(CANDIDATOS.calificativos.length, 3);
});
