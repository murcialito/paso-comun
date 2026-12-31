// Cinta de tramos del modo Ruta (historia #865; ejes secundarios, #906). Módulo puro: sin DOM, sin imports y sin globales.
// Lo importa solo app.js, que lo inyecta en el controlador (el controlador no importa nada).
//
// La cinta es una línea de 0 a la longitud del eje de una vía pecuaria (`longitud_eje_m` de
// `vias.json`), con los indicios publicados `con_eje` en su `km_inicio`–`km_fin` (ADR 0091/0097) y
// el resto, sin indicios en las fuentes consultadas. No dice si se puede pasar: solo qué partes
// conviene comprobar. Nunca lleva nombres de personas ni de fincas: solo km y el id del tramo.

// Holgura al comparar km con la longitud del eje (los km publicados van redondeados a metros).
const HOLGURA_KM = 0.002;
// Huecos de menos de 10 m (al principio o entre dos indicios) no se pintan como tramo sin indicios:
// los km publicados son orientativos y un gris de unos metros solo sería ruido.
const HUECO_MINIMO_KM = 0.01;

const numeroFinito = (v) => typeof v === "number" && Number.isFinite(v);

// Longitud del eje en km, o `null` si la vía no tiene eje calculado (o el dato no vale).
export function longitudKm(via) {
  const m = via?.longitud_eje_m;
  return numeroFinito(m) && m > 0 ? m / 1000 : null;
}

// Indicio publicado `con_eje` de la vía con km válidos dentro del eje: `{kmInicio, kmFin}` o null.
function kmDelTramo(tramo, largo) {
  if (tramo === null || typeof tramo !== "object" || tramo.estado !== "con_eje") return null;
  const a = tramo.km_inicio;
  const b = tramo.km_fin;
  if (!numeroFinito(a) || !numeroFinito(b) || a < 0 || b < a || b > largo + HOLGURA_KM) return null;
  return { kmInicio: a, kmFin: Math.min(b, largo) };
}

// Ejes secundarios de una vía (historia #906, ADR 0160): ramales y partes separadas de `vias.json`
// (`ejes_secundarios: [{n, tipo, sale_de, km_empalme_m, longitud_eje_m}]`). Devuelve los válidos en
// orden de número: `n` entero ≥ 1 y único, tipo `ramal` o `parte`, longitud finita > 0; un ramal
// sale de un eje anterior ya válido (0 = principal) en un km del eje padre. Lo que no cumple se
// descarta (sus tramos no se pueden situar). `{n, tipo, saleDe, kmEmpalme, longitudKm}`.
export function ejesSecundarios(via) {
  const largoPrincipal = longitudKm(via);
  const crudos = Array.isArray(via?.ejes_secundarios) ? via.ejes_secundarios : [];
  if (largoPrincipal === null) return [];
  const largos = new Map([[0, largoPrincipal]]);
  const validos = [];
  for (const e of [...crudos].filter((x) => x !== null && typeof x === "object").sort((x, y) => x.n - y.n)) {
    if (!Number.isInteger(e.n) || e.n < 1 || largos.has(e.n) || !numeroFinito(e.longitud_eje_m) || e.longitud_eje_m <= 0) continue;
    if (e.tipo === "parte") {
      validos.push({ n: e.n, tipo: "parte", saleDe: null, kmEmpalme: null, longitudKm: e.longitud_eje_m / 1000 });
    } else if (e.tipo === "ramal") {
      const padre = largos.get(e.sale_de);
      if (padre === undefined || !numeroFinito(e.km_empalme_m) || e.km_empalme_m < 0 || e.km_empalme_m / 1000 > padre + HOLGURA_KM) continue;
      validos.push({ n: e.n, tipo: "ramal", saleDe: e.sale_de, kmEmpalme: Math.min(e.km_empalme_m / 1000, padre), longitudKm: e.longitud_eje_m / 1000 });
    } else continue;
    largos.set(e.n, e.longitud_eje_m / 1000);
  }
  return validos;
}

// Rótulo de la cinta de un eje secundario con las plantillas aprobadas («Ramal {n} · sale del km
// {km}», «Parte {n} · separada del resto de la vía»), o `null` si faltan.
export function rotuloDeEje(eje, textos) {
  const plantilla = eje?.tipo === "ramal" ? textos?.ramal : eje?.tipo === "parte" ? textos?.parte : null;
  if (typeof plantilla !== "string") return null;
  return plantilla.replaceAll("{n}", String(eje.n)).replaceAll("{km}", eje.kmEmpalme === null ? "" : kmLegible(eje.kmEmpalme));
}

// Tramos de un eje de `largo` km, en orden de km y sin huecos ni solapes: los indicios que se solapan
// se funden en uno (con todos sus ids, el primero el de menor km) y los huecos se rellenan.
function tramosDeEje(largo, situables) {
  situables.sort((x, y) => x.kmInicio - y.kmInicio || x.kmFin - y.kmFin || (x.id < y.id ? -1 : 1));
  const indicios = [];
  for (const s of situables) {
    const ultimo = indicios.at(-1);
    if (ultimo !== undefined && s.kmInicio <= ultimo.kmFin) {
      ultimo.kmFin = Math.max(ultimo.kmFin, s.kmFin);
      ultimo.ids.push(s.id);
      ultimo.muyCorto = ultimo.muyCorto && s.muyCorto;
      continue;
    }
    indicios.push({ kmInicio: s.kmInicio, kmFin: s.kmFin, tipo: "indicio", ids: [s.id], muyCorto: s.muyCorto });
  }
  const tramos = [];
  let cursor = 0;
  for (const t of indicios) {
    if (t.kmInicio - cursor > HUECO_MINIMO_KM) {
      tramos.push({ kmInicio: cursor, kmFin: t.kmInicio, tipo: "sin_indicio", ids: [], muyCorto: false });
    } else {
      // Hueco despreciable (al principio o entre dos indicios): se pega, sin tramo gris.
      t.kmInicio = cursor;
    }
    tramos.push(t);
    cursor = t.kmFin;
  }
  if (largo - cursor > HUECO_MINIMO_KM || tramos.length === 0) {
    tramos.push({ kmInicio: cursor, kmFin: largo, tipo: "sin_indicio", ids: [], muyCorto: false });
  } else {
    tramos.at(-1).kmFin = largo;
  }
  return tramos;
}

// Historia #1156: km (en km) del eje fuera de la zona analizada, de `fuera_ambito_km_m` (m), dentro
// de [0, largo], crecientes y sin solapes; lo que no cumple se descarta.
function fueraDe(crudo, largo) {
  const fuera = [];
  let previo = 0;
  for (const par of Array.isArray(crudo) ? crudo : []) {
    if (!Array.isArray(par) || par.length !== 2 || !par.every(numeroFinito)) continue;
    const a = Math.max(par[0] / 1000, previo);
    const b = Math.min(par[1] / 1000, largo);
    if (b - a <= HUECO_MINIMO_KM) continue;
    fuera.push([a, b]);
    previo = b;
  }
  return fuera;
}

// Parte los tramos sin indicio por lo que queda fuera de la zona analizada (`tipo: "fuera"`): el gris
// solo dice «sin marcas» de lo mirado. Un indicio no se parte.
function conFuera(tramos, fuera) {
  if (fuera.length === 0) return tramos;
  const resultado = [];
  for (const t of tramos) {
    if (t.tipo !== "sin_indicio") {
      resultado.push(t);
      continue;
    }
    let cursor = t.kmInicio;
    for (const [a, b] of fuera) {
      const ini = Math.max(a, t.kmInicio);
      const fin = Math.min(b, t.kmFin);
      if (fin - ini <= HUECO_MINIMO_KM) continue;
      if (ini - cursor > HUECO_MINIMO_KM) resultado.push({ ...t, kmInicio: cursor, kmFin: ini });
      resultado.push({ kmInicio: ini - cursor > HUECO_MINIMO_KM ? ini : cursor, kmFin: fin, tipo: "fuera", ids: [], muyCorto: false });
      cursor = fin;
    }
    if (t.kmFin - cursor > HUECO_MINIMO_KM) resultado.push({ ...t, kmInicio: cursor, kmFin: t.kmFin });
    else if (resultado.at(-1) && cursor !== t.kmFin) resultado.at(-1).kmFin = t.kmFin;
  }
  return resultado;
}

// Marcas de empalme de la cinta del eje `n`: los ramales que salen de él, por número.
const empalmesDe = (n, ejes) => ejes.filter((e) => e.tipo === "ramal" && e.saleDe === n).map((e) => ({ n: e.n, km: e.kmEmpalme }));

// `via`: entrada de `vias.json`; `features`: rasgos de la capa de indicios (`discrepancias`) de los
// municipios cargados, con `id` (el del mapa o el del fichero) y `properties.tramo`. Devuelve
//   { sinEje, longitudKm, tramos: [{kmInicio, kmFin, tipo: "indicio"|"sin_indicio", ids, muyCorto}],
//     sinSituar: [{id, rotulo}], empalmes: [{n, km}],
//     secundarios: [{n, tipo, saleDe, kmEmpalme, longitudKm, tramos, empalmes}] }
// `tramos` es la cinta del eje principal. Los tramos van en orden de km, sin huecos ni solapes, de 0
// a la longitud. Un rasgo repetido (mismo id) cuenta una vez. Los indicios de la vía que no se
// pueden situar (`sin_eje`, km fuera del eje o no finitos) van a `sinSituar`.
//
// Historia #906: un indicio con `tramo.eje` (ramal o parte separada) nunca se pinta en la cinta del
// principal: va a la de su eje, con los km de ese eje. Con `ejesSecundarios: true` (solo si están
// aprobados los rótulos) hay una cinta por eje de `vias.json`, y el principal marca cada empalme;
// sin ello (o si el eje no existe) esos indicios van a `sinSituar` y `secundarios` es `[]`.
export function tramosDeCinta(via, features, { ejesSecundarios: conEjes = false } = {}) {
  const largo = longitudKm(via);
  const idVia = typeof via?.id === "string" ? via.id : null;
  const ejes = conEjes ? ejesSecundarios(via) : [];
  const porEje = new Map([[0, { largo, situables: [] }], ...ejes.map((e) => [e.n, { largo: e.longitudKm, situables: [] }])]);
  const vistos = new Set();
  const sinSituar = [];
  for (const f of Array.isArray(features) ? features : []) {
    const tramo = f?.properties?.tramo;
    if (idVia === null || tramo?.via !== idVia) continue;
    const id = f?.id === undefined || f?.id === null ? null : String(f.id);
    if (id === null || vistos.has(id)) continue;
    vistos.add(id);
    const n = tramo.eje !== null && typeof tramo.eje === "object" ? tramo.eje.n : 0;
    const destino = Number.isInteger(n) ? porEje.get(n) : undefined;
    const km = destino === undefined || destino.largo === null ? null : kmDelTramo(tramo, destino.largo);
    if (km === null) {
      const rotulo = typeof f.properties.etiqueta === "string" ? f.properties.etiqueta : null;
      sinSituar.push({ id, rotulo });
      continue;
    }
    destino.situables.push({ ...km, id, muyCorto: tramo.muy_corto === true });
  }
  if (largo === null) return { sinEje: true, longitudKm: null, tramos: [], sinSituar, empalmes: [], secundarios: [] };
  // #1156: lo que queda fuera de la zona analizada, por eje (0 = principal).
  const crudos = new Map((Array.isArray(via.ejes_secundarios) ? via.ejes_secundarios : []).map((e) => [e?.n, e?.fuera_ambito_km_m]));
  return {
    sinEje: false,
    longitudKm: largo,
    tramos: conFuera(tramosDeEje(largo, porEje.get(0).situables), fueraDe(via.fuera_ambito_km_m, largo)),
    sinSituar,
    empalmes: empalmesDe(0, ejes),
    secundarios: ejes.map((e) => ({
      ...e,
      tramos: conFuera(tramosDeEje(e.longitudKm, porEje.get(e.n).situables), fueraDe(crudos.get(e.n), e.longitudKm)),
      empalmes: empalmesDe(e.n, ejes),
    })),
  };
}

// Posición en px de un km sobre una cinta de `ancho` px (0 a la izquierda, extremo oeste).
export function posicion(km, largoKm, ancho) {
  if (!numeroFinito(km) || !numeroFinito(largoKm) || largoKm <= 0 || !numeroFinito(ancho) || ancho <= 0) return 0;
  return (Math.min(Math.max(km, 0), largoKm) / largoKm) * ancho;
}

// Caja en px de un tramo: `{x, ancho, ampliada}`. Un tramo con indicio de menos de `umbral` px se
// dibuja con `minimo` px (tocable), centrado en su posición y sin salirse de la cinta.
export function cajaDeTramo(tramo, largoKm, ancho, { minimo = 8, umbral = 4 } = {}) {
  const x0 = posicion(tramo.kmInicio, largoKm, ancho);
  const x1 = posicion(tramo.kmFin, largoKm, ancho);
  const w = x1 - x0;
  if (tramo.tipo !== "indicio" || w >= umbral) return { x: x0, ancho: w, ampliada: false };
  const lado = Math.min(minimo, ancho);
  const x = Math.min(Math.max((x0 + x1) / 2 - lado / 2, 0), ancho - lado);
  return { x, ancho: lado, ampliada: true };
}

// Marcas de km: paso «redondo» (0,5 · 1 · 2 · 5 · 10 · 20 · 50 km) con como mucho `maximo` marcas
// interiores, más el 0 y el final. `[{km, final}]` en orden.
export function marcasKm(largoKm, maximo = 5) {
  if (!numeroFinito(largoKm) || largoKm <= 0) return [];
  const pasos = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100];
  const paso = pasos.find((p) => largoKm / p <= maximo + 1) ?? pasos.at(-1);
  const marcas = [{ km: 0, final: false }];
  // La última marca interior deja sitio al rótulo del final («7,0 km»).
  for (let k = paso; k < largoKm - paso * 0.6; k += paso) marcas.push({ km: Math.round(k * 10) / 10, final: false });
  marcas.push({ km: largoKm, final: true });
  return marcas;
}

// Km legible con coma decimal: «2,1». Con `decimales` fijos (por defecto 1).
export function kmLegible(km, decimales = 1) {
  return (Math.round(km * 10 ** decimales) / 10 ** decimales).toFixed(decimales).replace(".", ",");
}

// «2,1–2,8»: con un decimal; si los dos extremos quedarían iguales, con más (hasta 3).
export function intervaloKm(kmInicio, kmFin) {
  for (const d of [1, 2, 3]) {
    const a = kmLegible(kmInicio, d);
    const b = kmLegible(kmFin, d);
    if (a !== b || d === 3) return `${a}–${b}`;
  }
  return "";
}

// Texto de cada tramo para el lector de pantalla y el título: «km 2,1–2,8: indicio a verificar».
export function textoDeTramo(tramo, textos) {
  const que = tramo.tipo === "indicio" ? textos.indicio : tramo.tipo === "fuera" && typeof textos.fuera === "string" ? textos.fuera : textos.sinIndicio;
  return `km ${intervaloKm(tramo.kmInicio, tramo.kmFin)}: ${que.charAt(0).toLowerCase()}${que.slice(1)}`;
}
