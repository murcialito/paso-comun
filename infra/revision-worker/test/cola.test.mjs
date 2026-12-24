// Tests de la cola de revisión y de «Tu decisión» (historia #464, ADR 0086 y 0089). Sin red: la
// API se simula con `pedirFalso` (las rutas `/api/…` devuelven lo que diga cada caso).

import { MUNICIPIOS } from "./ambito-piloto.mjs";
import assert from "node:assert/strict";
import test from "node:test";

import { ESTADOS, estadoDe, modeloCola, validarMisDecisiones } from "../public/js/cola.js";
import { TEXTOS } from "../public/js/config.js";
import { prepararDecision } from "../public/js/decision.js";
import { arrancarInicio } from "../public/js/pagina-cola.js";
import { validarIndice } from "../public/js/paquete.js";
import { CATASTRO, DOS_PARTES, INE, SIMPLE, SIN_PRIORIDAD, indiceDe, paqueteDe, pedirFalso, pintar } from "./ayudantes-ficha.mjs";
import { documentoFalso, porClase, porEtiqueta, seccion, todos } from "./dom-falso.mjs";

const textoDe = (n) => n?.textContent ?? "";
const RUTA_MIS = `/api/mis-decisiones?municipio=${INE}`;
const HUELLA = (id) => indiceDe("completa").candidatos.find((c) => c.candidate_id === id).candidate_sha256;

function mis({ decisiones = [], cerrados = [], disputas } = {}) {
  const cuerpo = { esquema: "mis_decisiones@1", municipio: INE, decisiones, cerrados };
  if (disputas !== undefined) cuerpo.disputas = disputas;
  return cuerpo;
}

const propia = (id, decision, vigente = true) => ({
  candidate_id: id,
  candidate_sha256: HUELLA(id),
  decision,
  decidido_en: "2026-12-01T10:05:30Z",
  decision_id: "0123456789abcdef",
  vigente,
});

async function cola(respuestas = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalso("completa", respuestas);
  const resultados = await arrancarInicio({ municipios: MUNICIPIOS, documento, pedir });
  return { raiz: documento.elementos.lista, pedir, resultados };
}

const filasDe = (raiz) => porEtiqueta(porEtiqueta(raiz, "tbody")[0], "tr");

// --- CA1 ------------------------------------------------------------------------------------

test("H464 CA1: los candidatos salen en el orden del índice, con puntuación o «sin prioridad: motivo», confianza, longitud y condiciones", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis() });
  const indice = indiceDe("completa");
  const filas = filasDe(raiz);
  assert.equal(filas.length, indice.candidatos.length);
  filas.forEach((tr, i) => {
    const c = indice.candidatos[i];
    const [a] = porEtiqueta(tr, "a");
    assert.equal(a.getAttribute("href"), `/ficha?municipio=${INE}&candidato=${c.candidate_id}`);
    assert.equal(textoDe(a), c.candidate_id);
    assert.equal(textoDe(tr.children[0]), String(i + 1));
    const fila = textoDe(tr);
    assert.ok(fila.includes(`${c.longitud_m} m`));
    assert.ok(fila.includes(c.condiciones.join(", ")));
    if (c.puntuacion === null) assert.ok(fila.includes(TEXTOS.sinPrioridad + c.sin_prioridad));
  });
  const modelo = modeloCola(validarIndice(indice, INE).indice, null);
  assert.equal(modelo.filas.find((f) => f.candidato === DOS_PARTES).confianza, "0,45");
});

test("H464 CA1: cada estado sale con texto y la cola cuenta los suyos", async () => {
  const dos = DOS_PARTES;
  const respuesta = mis({
    decisiones: [propia(SIMPLE, "aprobado"), propia(dos, "dudoso"), propia(CATASTRO, "rechazado"), propia(SIN_PRIORIDAD, "aprobado", false)],
  });
  const { raiz } = await cola({ [RUTA_MIS]: respuesta });
  const filas = filasDe(raiz);
  const estados = filas.map((tr) => tr.getAttribute("data-estado"));
  assert.deepEqual(estados, ["aprobado", "dudoso", "rechazado", "caducada"]);
  for (const [tr, estado] of filas.map((tr, i) => [tr, estados[i]])) {
    assert.ok(textoDe(tr).includes(TEXTOS.estados[estado]), estado);
  }
  const resumen = porClase(raiz, "pc-cola-resumen")[0];
  const cuenta = (e) => textoDe(porClase(resumen, `pc-estado--${e}`)[0]).trim();
  assert.equal(cuenta("aprobado"), `1 ${TEXTOS.estadosCortos.aprobado}`);
  assert.equal(cuenta("pendiente"), `0 ${TEXTOS.estadosCortos.pendiente}`);
  assert.equal(porClase(resumen, "pc-estado--en_disputa").length, 0);
});

test("H464 CA1: estadoDe sigue el orden propio > caducada > en disputa > completo > pendiente", () => {
  const m = validarMisDecisiones(
    mis({
      decisiones: [propia(SIMPLE, "dudoso"), propia(DOS_PARTES, "aprobado", false)],
      cerrados: [DOS_PARTES, CATASTRO, SIN_PRIORIDAD],
      disputas: [{ candidate_id: SIN_PRIORIDAD, decisiones: [] }],
    }),
    INE,
  );
  assert.equal(estadoDe(SIMPLE, m), "dudoso");
  assert.equal(estadoDe(DOS_PARTES, m), "caducada");
  assert.equal(estadoDe(SIN_PRIORIDAD, m), "en_disputa");
  assert.equal(estadoDe(CATASTRO, m), "completo");
  assert.equal(estadoDe("0000000000000000", m), "pendiente");
  assert.deepEqual([...ESTADOS].sort(), Object.keys(TEXTOS.estados).sort());
});

test("H464 CA1: el filtro «solo pendientes» oculta el resto y se puede quitar", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis({ decisiones: [propia(SIMPLE, "aprobado")] }) });
  const [caja] = porEtiqueta(raiz, "input");
  assert.equal(caja.getAttribute("type"), "checkbox");
  const ocultas = () => filasDe(raiz).filter((tr) => tr.hasAttribute("hidden")).length;
  // #841: marcada por defecto, las decididas salen ocultas.
  assert.equal(caja.checked, true);
  assert.equal(ocultas(), 1);
  caja.checked = false;
  caja.disparar("change");
  assert.equal(ocultas(), 0);
  caja.checked = true;
  caja.disparar("change");
  assert.equal(ocultas(), 1);
  assert.ok(textoDe(raiz).includes(TEXTOS.soloPendientes));
});

test("H464 CA1: sin respuesta de la API, la cola lo dice y no inventa estados", async () => {
  for (const respuesta of [404, "{roto", { esquema: "mis_decisiones@2" }]) {
    const { raiz } = await cola({ [RUTA_MIS]: respuesta });
    assert.ok(textoDe(raiz).includes(TEXTOS.errorDecisiones));
    assert.equal(filasDe(raiz).length, indiceDe("completa").candidatos.length);
    for (const tr of filasDe(raiz)) assert.ok(textoDe(tr).includes(TEXTOS.estadoNoDisponible));
    assert.equal(porEtiqueta(raiz, "input").length, 0);
  }
});

// --- CA2 ------------------------------------------------------------------------------------

async function fichaConEnvio(respuestaPost, misDecisiones = mis()) {
  const envios = [];
  const respuestas = {
    [RUTA_MIS]: misDecisiones,
    "/api/decisiones": (init) => {
      envios.push({ init, cuerpo: JSON.parse(init.body) });
      return respuestaPost;
    },
  };
  const p = await pintar({ respuestas });
  return { ...p, envios };
}

const crear = (estado, cuerpo) => new Response(JSON.stringify(cuerpo), { status: estado });

test("H464 CA2: aprobar envía la huella del paquete abierto y, tras 201, muestra la decisión con su hora", async () => {
  const { raiz, resultado, envios } = await fichaConEnvio(crear(201, { decision_id: "0123456789abcdef", decidido_en: "2026-12-01T10:05:30Z" }));
  const final = await resultado.decision.decidir("aprobado");
  assert.equal(final.estado, "registrada");
  assert.equal(envios.length, 1);
  assert.equal(envios[0].init.method, "POST");
  assert.equal(envios[0].init.headers["Content-Type"], "application/json");
  assert.deepEqual(envios[0].cuerpo, {
    municipio: INE,
    candidate_id: DOS_PARTES,
    candidate_sha256: paqueteDe("completa", DOS_PARTES).candidate_sha256,
    decision: "aprobado",
  });
  const texto = textoDe(seccion(raiz, "decision"));
  assert.ok(texto.includes(TEXTOS.decisionPropia + TEXTOS.estadosCortos.aprobado));
  assert.ok(texto.includes("2026-12-01 10:05 UTC"));
  assert.ok(texto.includes(TEXTOS.decisionRegistrada));
});

test("H464 CA2: los tres botones existen con su texto y la nota cuenta sus caracteres", async () => {
  const { raiz, resultado } = await fichaConEnvio(crear(201, { decision_id: "0123456789abcdef", decidido_en: "2026-12-01T10:05:30Z" }));
  const botones = porEtiqueta(seccion(raiz, "decision"), "button").filter((b) => b.hasAttribute("data-decision"));
  assert.deepEqual(botones.map(textoDe), [TEXTOS.aprobar, TEXTOS.rechazar, TEXTOS.dudoso]);
  const campo = resultado.vistaDecision.campoNota;
  campo.value = "x".repeat(37);
  campo.disparar("input");
  assert.ok(textoDe(porClase(raiz, "pc-decision__contador")[0]).includes("37 de 500"));
});

test("H464 CA2: rechazar sin nota (o con una nota en blanco) no se envía; con nota sí", async () => {
  const { resultado, envios, raiz } = await fichaConEnvio(crear(201, { decision_id: "0123456789abcdef", decidido_en: "2026-12-01T10:05:30Z" }));
  for (const nota of ["", "   \n "]) {
    resultado.vistaDecision.campoNota.value = nota;
    const r = await resultado.decision.decidir("rechazado");
    assert.deepEqual([r.estado, r.motivo], ["no_enviada", "notaObligatoria"]);
  }
  assert.equal(envios.length, 0);
  assert.ok(textoDe(seccion(raiz, "decision")).includes(TEXTOS.notaObligatoria));
  resultado.vistaDecision.campoNota.value = "  Sin continuidad en la ortofoto de 1956.  ";
  assert.equal((await resultado.decision.decidir("rechazado")).estado, "registrada");
  assert.equal(envios[0].cuerpo.nota, "Sin continuidad en la ortofoto de 1956.");
});

test("H464 CA2: una nota de más de 500 caracteres no se envía; «dudoso» no exige nota", async () => {
  const { resultado, envios } = await fichaConEnvio(crear(201, { decision_id: "0123456789abcdef", decidido_en: "2026-12-01T10:05:30Z" }));
  resultado.vistaDecision.campoNota.value = "x".repeat(501);
  assert.equal((await resultado.decision.decidir("aprobado")).motivo, "notaLarga");
  resultado.vistaDecision.campoNota.value = "";
  assert.equal((await resultado.decision.decidir("dudoso")).estado, "registrada");
  assert.equal(envios.length, 1);
  assert.equal(Object.hasOwn(envios[0].cuerpo, "nota"), false);
});

test("H464 CA2: al desempatar la nota es obligatoria también para aprobar", () => {
  const base = { municipio: INE, candidato: DOS_PARTES, huella: "a".repeat(64), nota: "" };
  assert.equal(prepararDecision({ ...base, decision: "aprobado", desempate: true }).motivo, "notaObligatoria");
  assert.equal(prepararDecision({ ...base, decision: "aprobado", desempate: false }).ok, true);
  assert.equal(prepararDecision({ ...base, decision: "dudoso", desempate: true }).ok, true);
});

test("H464 CA2: un segundo clic mientras se envía no envía otra petición", async () => {
  let liberar;
  const lenta = new Promise((ok) => {
    liberar = ok;
  });
  const envios = [];
  const respuestas = {
    [RUTA_MIS]: mis(),
    "/api/decisiones": () => {
      envios.push(1);
      return lenta;
    },
  };
  const { resultado, raiz } = await pintar({ respuestas });
  const primera = resultado.decision.decidir("aprobado");
  assert.equal((await resultado.decision.decidir("aprobado")).estado, "enviando");
  // #760: la ficha tiene otros botones (plegar las fuentes del mapa); aquí cuentan los de decidir.
  const deDecidir = () => porEtiqueta(raiz, "button").filter((b) => b.hasAttribute("data-decision"));
  assert.ok(deDecidir().every((b) => b.hasAttribute("disabled")));
  liberar(crear(201, { decision_id: "0123456789abcdef", decidido_en: "2026-12-01T10:05:30Z" }));
  await primera;
  assert.equal(envios.length, 1);
  assert.ok(deDecidir().every((b) => !b.hasAttribute("disabled")));
});

// --- CA3 ------------------------------------------------------------------------------------

const NOTA = "NOTA-DE-PRUEBA-que-no-debe-repetirse";

async function error(respuestaPost) {
  const p = await fichaConEnvio(respuestaPost);
  p.resultado.vistaDecision.campoNota.value = NOTA;
  const r = await p.resultado.decision.decidir("rechazado");
  return { ...p, r, texto: textoDe(porClase(p.raiz, "pc-decision__mensaje")[0]) };
}

test("H464 CA3: 409 huella_caducada dice que la evidencia cambió, que no se registró nada y que hay que recargar", async () => {
  const { r, texto, raiz } = await error(crear(409, { error: "huella_caducada" }));
  assert.equal(r.clave, "huella_caducada");
  assert.equal(texto, TEXTOS.errores.huella_caducada);
  assert.ok(texto.includes("ha cambiado") && texto.includes("No se ha registrado") && texto.includes("recarga"));
  assert.ok(!textoDe(seccion(raiz, "decision")).includes(TEXTOS.decisionRegistrada));
});

test("H464 CA3: cada error de la API tiene su texto fijo y ninguno repite la nota", async () => {
  const casos = [
    [crear(409, { error: "revision_completa" }), "revision_completa"],
    [crear(422, { error: "nota_no_valida" }), "nota_no_valida"],
    [crear(409, { error: "conflicto" }), "conflicto"],
    [crear(403, {}), "sin_permiso"],
    [new Response("", { status: 403 }), "sin_permiso"],
    [crear(503, { error: "no_disponible" }), "general"],
    [crear(400, { error: NOTA }), "general"],
  ];
  for (const [respuesta, clave] of casos) {
    const { r, texto } = await error(respuesta);
    assert.equal(r.clave, clave);
    assert.equal(texto, TEXTOS.errores[clave]);
    assert.ok(!texto.includes(NOTA));
  }
});

test("H464 CA3: un fallo de red tiene su texto fijo y no registra la decisión", async () => {
  const p = await fichaConEnvio(null);
  p.resultado.vistaDecision.campoNota.value = NOTA;
  const r = await p.resultado.decision.decidir("rechazado");
  assert.equal(r.clave, "red");
  assert.equal(textoDe(porClase(p.raiz, "pc-decision__mensaje")[0]), TEXTOS.errores.red);
  assert.ok(!textoDe(p.raiz).includes(NOTA));
});

test("H464 CA3: una decisión caducada se ve como tal y se puede volver a decidir", async () => {
  const { raiz } = await fichaConEnvio(crear(201, {}), mis({ decisiones: [propia(DOS_PARTES, "rechazado", false)] }));
  const texto = textoDe(seccion(raiz, "decision"));
  assert.ok(texto.includes(TEXTOS.decisionPropiaCaducada));
  assert.equal(porEtiqueta(seccion(raiz, "decision"), "button").filter((b) => b.hasAttribute("data-decision")).length, 3);
});

// --- CA4 ------------------------------------------------------------------------------------

test("H464 CA4: la cola y la ficha solo piden `mis-decisiones` y nunca pintan decisiones ajenas", async () => {
  const ajena = { revisora: "otra-persona", decision: "aprobado", decidido_en: "2026-12-01T09:00:00Z" };
  const respuesta = mis({ cerrados: [CATASTRO] });
  const { raiz, pedir } = await cola({ [RUTA_MIS]: respuesta });
  assert.ok(pedir.llamadas.every((r) => r.startsWith("/paquetes/") || r === RUTA_MIS), pedir.llamadas.join());
  assert.ok(!textoDe(raiz).includes(ajena.revisora));
  const completo = filasDe(raiz).find((tr) => tr.getAttribute("data-estado") === "completo");
  assert.ok(textoDe(completo).includes(TEXTOS.estados.completo));
  const f = await pintar({ respuestas: { [RUTA_MIS]: mis({ cerrados: [DOS_PARTES] }) } });
  assert.ok(f.pedir.llamadas.every((r) => r.startsWith("/paquetes/") || r === RUTA_MIS));
  const decision = textoDe(seccion(f.raiz, "decision"));
  assert.ok(decision.includes(TEXTOS.cerradoTexto));
  assert.equal(porEtiqueta(seccion(f.raiz, "decision"), "button").filter((b) => b.hasAttribute("data-decision") && !b.hasAttribute("hidden")).length, 3);
});

test("H464 CA4: solo el bloque `disputas` de la API se pinta, y solo al desempate", async () => {
  const disputa = {
    candidate_id: DOS_PARTES,
    candidate_sha256: HUELLA(DOS_PARTES),
    decisiones: [
      { revisora: "ana-g", decision: "aprobado", decidido_en: "2026-12-01T09:00:00Z" },
      { revisora: "luis-r", decision: "rechazado", decidido_en: "2026-12-01T09:30:00Z" },
    ],
  };
  const con = await pintar({ respuestas: { [RUTA_MIS]: mis({ disputas: [disputa] }) } });
  const texto = textoDe(seccion(con.raiz, "decision"));
  assert.ok(texto.includes(TEXTOS.desempateTitulo));
  assert.ok(texto.includes("ana-g: Aprobado · 2026-12-01 09:00 UTC"));
  assert.ok(texto.includes("luis-r: Rechazado · 2026-12-01 09:30 UTC"));
  const sin = await pintar({ respuestas: { [RUTA_MIS]: mis() } });
  assert.ok(!textoDe(seccion(sin.raiz, "decision")).includes("ana-g"));
  const vista = porClase(sin.raiz, "pc-decision__desempate")[0];
  assert.ok(vista.hasAttribute("hidden"));
  // En la cola solo se marca «en disputa»: ni alias ni decisiones.
  const { raiz } = await cola({ [RUTA_MIS]: mis({ disputas: [disputa] }) });
  assert.ok(textoDe(raiz).includes(TEXTOS.estados.en_disputa));
  assert.ok(!textoDe(raiz).includes("ana-g") && !textoDe(raiz).includes("luis-r"));
});

test("H464 CA4: sin el bloque `disputas` no hay estado «en disputa» ni su recuento", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis() });
  assert.equal(porClase(raiz, "pc-estado--en_disputa").length, 0);
});

// --- CA5 ------------------------------------------------------------------------------------

test("H464 CA5: los textos nuevos están en TEXTOS y hablan de indicio y tramo a verificar", () => {
  assert.ok(TEXTOS.aprobar.includes("tramo a verificar"));
  assert.ok(TEXTOS.estados.aprobado.includes("tramo a verificar"));
  assert.ok(TEXTOS.aviso.includes("Indicio a verificar"));
  assert.ok(TEXTOS.decisionIntro.includes("indicio"));
  for (const clave of ["huella_caducada", "revision_completa", "nota_no_valida", "conflicto", "sin_permiso", "red", "general"]) {
    assert.equal(typeof TEXTOS.errores[clave], "string", clave);
  }
});

test("H464 CA5: la ficha y la cola pintadas no llevan titularidad ni referencias catastrales", async () => {
  const f = await pintar({ respuestas: { [RUTA_MIS]: mis() } });
  const { raiz } = await cola({ [RUTA_MIS]: mis() });
  const REF = /\b\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2}\b/;
  for (const nodo of [f.raiz, raiz]) {
    for (const n of [nodo, ...todos(nodo)]) assert.ok(!REF.test(textoDe(n)));
  }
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

test("H648 CA7: cada celda de la cola de candidatos lleva `data-etiqueta` igual a su cabecera", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis() });
  celdasConRotulo(raiz);
});

// Historia #712: decisiones de elementos que ya no están en el índice y filtro «a revisar de nuevo».
import { pintarColaIndicios, mis as misIndicios, propia as propiaIndicio, TRAMO_A, RUTA_MIS as RUTA_MIS_INDICIOS } from "./ayudantes-indicios.mjs";

const AVISO_712 = (n) => TEXTOS.avisoHuerfanas.replace("{n}", String(n));
const ID_VIEJO = "0123456789abcdef";
const huerfanaCandidato = { ...propia(SIMPLE, "aprobado"), candidate_id: ID_VIEJO };
const huerfanaTramo = { ...propiaIndicio(TRAMO_A, "aprobado"), tramo_id: "ffffffffffffffff" };

test("H712 CA1: el aviso de decisiones huérfanas lleva el recuento, sin ids, y solo sale si N > 0", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis({ decisiones: [huerfanaCandidato, propia(CATASTRO, "aprobado")] }) });
  assert.ok(textoDe(raiz).includes(AVISO_712(1)));
  assert.ok(!textoDe(raiz).includes(ID_VIEJO));
  const { raiz: sin } = await cola({ [RUTA_MIS]: mis({ decisiones: [propia(CATASTRO, "aprobado")] }) });
  assert.ok(!textoDe(sin).includes("ya no existen"));
  const { raiz: noApi } = await cola({ [RUTA_MIS]: 404 });
  assert.ok(!textoDe(noApi).includes("ya no existen"));
});

test("H712 CA1: en la cola de tramos el aviso lleva el recuento, sin ids, y solo sale si N > 0", async () => {
  const { raiz } = await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: misIndicios({ decisiones: [huerfanaTramo, propiaIndicio(TRAMO_A, "aprobado")] }) } });
  assert.ok(textoDe(raiz).includes(AVISO_712(1)));
  assert.ok(!textoDe(raiz).includes("ffffffffffffffff"));
  const { raiz: sin } = await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: misIndicios({ decisiones: [propiaIndicio(TRAMO_A, "aprobado")] }) } });
  assert.ok(!textoDe(sin).includes("ya no existen"));
});

test("H712 CA4: el filtro «Solo a revisar de nuevo» muestra solo las filas caducadas, en candidatos y en tramos", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis({ decisiones: [propia(SIMPLE, "aprobado", false), propia(CATASTRO, "aprobado")] }) });
  const cajas = porEtiqueta(raiz, "input");
  // #839: la cola de tramos suma «Solo con calificativo» como tercera casilla.
  assert.equal(cajas.length, 3);
  assert.ok(textoDe(raiz).includes(TEXTOS.soloRevisar));
  const visibles = () => filasDe(raiz).filter((tr) => !tr.hasAttribute("hidden")).map((tr) => tr.getAttribute("data-estado"));
  cajas[0].checked = false;
  cajas[0].disparar("change");
  cajas[1].checked = true;
  cajas[1].disparar("change");
  assert.deepEqual(visibles(), ["caducada"]);
  cajas[1].checked = false;
  cajas[1].disparar("change");
  // #841: al soltarla vuelve la preferencia de «Solo pendientes» (marcada por defecto).
  assert.equal(cajas[0].checked, true);

  const { raiz: r2 } = await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: misIndicios({ decisiones: [propiaIndicio(TRAMO_A, "aprobado", false)] }) } });
  const c2 = porEtiqueta(r2, "input");
  assert.equal(c2.length, 2);
  c2[0].checked = false;
  c2[0].disparar("change");
  c2[1].checked = true;
  c2[1].disparar("change");
  const v2 = porEtiqueta(r2, "tr").filter((tr) => tr.getAttribute("data-estado") && !tr.hasAttribute("hidden"));
  assert.deepEqual(v2.map((tr) => tr.getAttribute("data-estado")), ["caducada"]);
});

test("H712 CA6: no se cambian los textos de estado aprobados y la huérfana no se enlaza con ningún elemento actual", async () => {
  assert.equal(TEXTOS.estados.caducada, "Decisión caducada: la evidencia cambió, hay que volver a decidir");
  const { raiz } = await cola({ [RUTA_MIS]: mis({ decisiones: [huerfanaCandidato] }) });
  assert.ok(filasDe(raiz).every((tr) => tr.getAttribute("data-estado") !== "caducada"));
});

test("H712 CA2: con N = 0 o sin respuesta de la API no aparece el aviso, ni en candidatos ni en tramos", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis({ decisiones: [propia(CATASTRO, "aprobado")] }) });
  assert.ok(!textoDe(raiz).includes("ya no existen"));
  const { raiz: sinApi } = await cola({ [RUTA_MIS]: 404 });
  assert.ok(!textoDe(sinApi).includes("ya no existen"));
  const { raiz: t } = await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: 404 } });
  assert.ok(!textoDe(t).includes("ya no existen"));
  const { raiz: t0 } = await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: misIndicios({ decisiones: [] }) } });
  assert.ok(!textoDe(t0).includes("ya no existen"));
});

test("H712 CA3: una decisión caducada cuyo id sigue en el índice no cuenta en el aviso y sigue como «Caducada»", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis({ decisiones: [propia(SIMPLE, "aprobado", false)] }) });
  assert.ok(!textoDe(raiz).includes("ya no existen"));
  assert.ok(filasDe(raiz).some((tr) => tr.getAttribute("data-estado") === "caducada"));
  const { raiz: t } = await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: misIndicios({ decisiones: [propiaIndicio(TRAMO_A, "aprobado", false)] }) } });
  assert.ok(!textoDe(t).includes("ya no existen"));
  assert.ok(porEtiqueta(t, "tr").some((tr) => tr.getAttribute("data-estado") === "caducada"));
});

test("H712 CA4: sin decisiones disponibles no se muestra ninguna casilla de filtro", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: 404 });
  assert.equal(porEtiqueta(raiz, "input").length, 0);
  const { raiz: t } = await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: 404 } });
  assert.equal(porEtiqueta(t, "input").length, 0);
});

test("H712 CA5: marcar una casilla desmarca la otra y nunca se ocultan todas las filas", async () => {
  const { raiz } = await cola({ [RUTA_MIS]: mis({ decisiones: [propia(SIMPLE, "aprobado", false)] }) });
  for (const doc of [raiz, (await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: misIndicios({ decisiones: [propiaIndicio(TRAMO_A, "aprobado", false)] }) } })).raiz]) {
    const [pend, rev] = porEtiqueta(doc, "input");
    const filas = porEtiqueta(doc, "tr").filter((tr) => tr.getAttribute("data-estado"));
    pend.checked = true;
    pend.disparar("change");
    rev.checked = true;
    rev.disparar("change");
    assert.equal(pend.checked, false);
    assert.equal(rev.checked, true);
    assert.ok(filas.some((tr) => !tr.hasAttribute("hidden")));
    pend.checked = true;
    pend.disparar("change");
    assert.equal(rev.checked, false);
    assert.ok(filas.some((tr) => !tr.hasAttribute("hidden")));
  }
});

test("H712 CA6: los estados y los recuentos existentes no cambian con las decisiones huérfanas", async () => {
  const base = await cola({ [RUTA_MIS]: mis({ decisiones: [propia(SIMPLE, "aprobado", false)] }) });
  const con = await cola({ [RUTA_MIS]: mis({ decisiones: [propia(SIMPLE, "aprobado", false), huerfanaCandidato] }) });
  assert.deepEqual(con.resultados[0].modelo.resumen, base.resultados[0].modelo.resumen);
  assert.deepEqual(Object.keys(TEXTOS.estados), ["pendiente", "dudoso", "aprobado", "rechazado", "caducada", "completo", "en_disputa"]);
});

test("H712 CA7: el aviso y el filtro funcionan igual en la cola de candidatos y en la de tramos", async () => {
  const c = await cola({ [RUTA_MIS]: mis({ decisiones: [huerfanaCandidato, propia(SIMPLE, "aprobado", false)] }) });
  const t = await pintarColaIndicios({ respuestas: { [RUTA_MIS_INDICIOS]: misIndicios({ decisiones: [huerfanaTramo, propiaIndicio(TRAMO_A, "aprobado", false)] }) } });
  for (const { raiz } of [c, t]) {
    assert.ok(textoDe(raiz).includes(AVISO_712(1)));
    // #839: la cola de candidatos lleva además «Solo con calificativo», tras las dos de siempre.
    const cajas = porEtiqueta(raiz, "input").slice(0, 2);
    assert.deepEqual(cajas.map((x) => x.getAttribute("id").endsWith("-revisar")), [false, true]);
    cajas[1].checked = true;
    cajas[1].disparar("change");
    const vis = porEtiqueta(raiz, "tr").filter((tr) => tr.getAttribute("data-estado") && !tr.hasAttribute("hidden"));
    assert.deepEqual(vis.map((tr) => tr.getAttribute("data-estado")), ["caducada"]);
  }
});
