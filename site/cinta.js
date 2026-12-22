// Cinta de tramos del modo Ruta (historia #865). Módulo puro: sin DOM, sin imports y sin globales.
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

// `via`: entrada de `vias.json`; `features`: rasgos de la capa de indicios (`discrepancias`) de los
// municipios cargados, con `id` (el del mapa o el del fichero) y `properties.tramo`. Devuelve
//   { sinEje, longitudKm, tramos: [{kmInicio, kmFin, tipo: "indicio"|"sin_indicio", ids, muyCorto}],
//     sinSituar: [{id, rotulo}] }
// Los tramos van en orden de km, sin huecos ni solapes, de 0 a la longitud: los indicios que se
// solapan se funden en un solo tramo (con todos sus ids, el primero el de menor km) y los huecos se
// rellenan con tramos sin indicio. Un rasgo repetido (mismo id) cuenta una vez. Los indicios de la
// vía que no se pueden situar (`sin_eje`, km fuera del eje o no finitos) van a `sinSituar`.
export function tramosDeCinta(via, features) {
  const largo = longitudKm(via);
  const idVia = typeof via?.id === "string" ? via.id : null;
  const vistos = new Set();
  const situables = [];
  const sinSituar = [];
  for (const f of Array.isArray(features) ? features : []) {
    const tramo = f?.properties?.tramo;
    if (idVia === null || tramo?.via !== idVia) continue;
    const id = f?.id === undefined || f?.id === null ? null : String(f.id);
    if (id === null || vistos.has(id)) continue;
    vistos.add(id);
    const km = largo === null ? null : kmDelTramo(tramo, largo);
    if (km === null) {
      const rotulo = typeof f.properties.etiqueta === "string" ? f.properties.etiqueta : null;
      sinSituar.push({ id, rotulo });
      continue;
    }
    situables.push({ ...km, id, muyCorto: tramo.muy_corto === true });
  }
  if (largo === null) return { sinEje: true, longitudKm: null, tramos: [], sinSituar };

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
  return { sinEje: false, longitudKm: largo, tramos, sinSituar };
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
  const que = tramo.tipo === "indicio" ? textos.indicio : textos.sinIndicio;
  return `km ${intervaloKm(tramo.kmInicio, tramo.kmFin)}: ${que.charAt(0).toLowerCase()}${que.slice(1)}`;
}
