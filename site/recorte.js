// Recorte de la franja oficial por las zonas de planeamiento excluidas (historia #411, hija de #395).
// Módulo puro: no importa nada, no toca el DOM, no hace peticiones ni guarda nada. Todo en [lon, lat]
// (EPSG:4326); a la escala de un municipio la diferencia con un plano es despreciable. Sirve a
// `recorrer.js` (¿cae este punto en zona excluida?) y a `mapa.js` (dibujar solo lo que no cae).

const EPS = 1e-12;
const TOLERANCIA = 1e-10; // grados (~1 cm): un vértice a esa distancia de una arista está sobre ella
const LADO = 1e-9; // grados: desplazamiento a cada lado de un borde para saber qué hay a cada lado

const esNumero = (n) => typeof n === "number" && Number.isFinite(n);
const esPar = (p) => Array.isArray(p) && p.length >= 2 && esNumero(p[0]) && esNumero(p[1]);
const esAnillo = (a) => Array.isArray(a) && a.length >= 3 && a.every(esPar);

// Caja [oeste, sur, este, norte] de un anillo.
function cajaDe(anillo) {
  let oeste = Infinity;
  let sur = Infinity;
  let este = -Infinity;
  let norte = -Infinity;
  for (const [x, y] of anillo) {
    if (x < oeste) oeste = x;
    if (x > este) este = x;
    if (y < sur) sur = y;
    if (y > norte) norte = y;
  }
  return [oeste, sur, este, norte];
}

const cajasSeCruzan = (a, b) => a[0] <= b[2] && b[0] <= a[2] && a[1] <= b[3] && b[1] <= a[3];
const dentroDeCaja = (p, c) => p[0] >= c[0] && p[0] <= c[2] && p[1] >= c[1] && p[1] <= c[3];

// Par-impar sobre todos los anillos de un polígono (exterior y huecos): un punto dentro de un hueco
// queda fuera.
function dentroDeAnillos(punto, anillos) {
  let dentro = false;
  const [px, py] = punto;
  for (const anillo of anillos) {
    for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i, i += 1) {
      const [xi, yi] = anillo[i];
      const [xj, yj] = anillo[j];
      if (yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi) dentro = !dentro;
    }
  }
  return dentro;
}

// Polígonos (listas de anillos) de una geometría Polygon o MultiPolygon, o `null` si no lo es o no es
// utilizable. Un polígono con un anillo roto se descarta entero.
function poligonosDe(geometria) {
  if (geometria === null || typeof geometria !== "object") return null;
  if (geometria.type === "Polygon") return [geometria.coordinates];
  if (geometria.type === "MultiPolygon" && Array.isArray(geometria.coordinates)) return geometria.coordinates;
  return null;
}

const poligonoUtil = (p) => Array.isArray(p) && p.length > 0 && p.every(esAnillo);

// Zonas excluidas de una colección de planeamiento: lista de `{ caja, anillos }`, una por polígono de
// las features cuya `categoria` está en `categorias`. `null` si no hay colección (capa sin cargar);
// una geometría no utilizable se salta sin fallar. Pura.
export function zonasExcluidas(coleccion, categorias) {
  if (!Array.isArray(coleccion?.features) || !Array.isArray(categorias)) return null;
  const zonas = [];
  for (const rasgo of coleccion.features) {
    if (!categorias.includes(rasgo?.properties?.categoria)) continue;
    for (const poligono of poligonosDe(rasgo?.geometry) ?? []) {
      if (!poligonoUtil(poligono)) continue;
      zonas.push({ caja: cajaDe(poligono[0]), anillos: poligono });
    }
  }
  return zonas;
}

// ¿Cae el punto [lon, lat] en alguna zona excluida? `ignorar`: una zona que no cuenta. Pura.
export function enZonas(punto, zonas, ignorar = null) {
  if (!esPar(punto) || !Array.isArray(zonas)) return false;
  for (const zona of zonas) {
    if (zona === ignorar || !dentroDeCaja(punto, zona.caja)) continue;
    if (dentroDeAnillos(punto, zona.anillos)) return true;
  }
  return false;
}

// Cruce propio de dos segmentos a-b y c-d (los extremos no cuentan): `{ t, u, p }` o `null`.
function cruce(a, b, c, d) {
  const rx = b[0] - a[0];
  const ry = b[1] - a[1];
  const sx = d[0] - c[0];
  const sy = d[1] - c[1];
  const den = rx * sy - ry * sx;
  if (den === 0) return null;
  const qx = c[0] - a[0];
  const qy = c[1] - a[1];
  const t = (qx * sy - qy * sx) / den;
  const u = (qx * ry - qy * rx) / den;
  if (t <= EPS || t >= 1 - EPS || u <= EPS || u >= 1 - EPS) return null;
  return { t, u, p: [a[0] + t * rx, a[1] + t * ry] };
}

// Posición t (0..1, extremos excluidos) del punto p sobre el segmento a-b, o `null` si no está en él.
function posicionEnSegmento(p, a, b) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const largo2 = dx * dx + dy * dy;
  const t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / largo2;
  if (t <= EPS || t >= 1 - EPS) return null;
  const distancia = Math.abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / Math.sqrt(largo2);
  return distancia <= TOLERANCIA ? t : null;
}

// Parte las aristas de zonas distintas en sus cruces y en los vértices de una que caen sobre la otra
// (bordes compartidos o solapados), para que cada trozo quede entero a un lado de las demás zonas.
function partirEntreZonas(aristasZ) {
  for (let i = 0; i < aristasZ.length; i += 1) {
    for (let j = i + 1; j < aristasZ.length; j += 1) {
      const e1 = aristasZ[i];
      const e2 = aristasZ[j];
      if (e1.dueno === e2.dueno || !cajasSeCruzan(e1.caja, e2.caja)) continue;
      const x = cruce(e1.a, e1.b, e2.a, e2.b);
      if (x !== null) {
        e1.cortes.push({ t: x.t, p: x.p });
        e2.cortes.push({ t: x.u, p: x.p });
        continue;
      }
      for (const p of [e2.a, e2.b]) {
        const t = posicionEnSegmento(p, e1.a, e1.b);
        if (t !== null) e1.cortes.push({ t, p });
      }
      for (const p of [e1.a, e1.b]) {
        const t = posicionEnSegmento(p, e2.a, e2.b);
        if (t !== null) e2.cortes.push({ t, p });
      }
    }
  }
}

// ¿Es el trozo borde de la unión de las zonas? Sí si, a un lado, hay zona y, al otro, no (así un
// borde compartido o tapado por otra zona no cuenta).
function bordeDeLaUnion(trozo, zonas) {
  const dx = trozo[1][0] - trozo[0][0];
  const dy = trozo[1][1] - trozo[0][1];
  const largo = Math.hypot(dx, dy);
  const m = [(trozo[0][0] + trozo[1][0]) / 2, (trozo[0][1] + trozo[1][1]) / 2];
  const n = [(-dy / largo) * LADO, (dx / largo) * LADO];
  return enZonas([m[0] + n[0], m[1] + n[1]], zonas) !== enZonas([m[0] - n[0], m[1] - n[1]], zonas);
}

// Aristas de un anillo (sin las de largo cero), cada una con la lista de cortes que se le añadirán.
function aristasDe(anillo, dueno) {
  const aristas = [];
  for (let i = 0; i < anillo.length; i += 1) {
    const a = anillo[i];
    const b = anillo[(i + 1) % anillo.length];
    if (a[0] === b[0] && a[1] === b[1]) continue;
    aristas.push({
      a,
      b,
      cortes: [],
      dueno,
      caja: [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])],
    });
  }
  return aristas;
}

// Trozos de una arista partida por sus cortes, ordenados a lo largo de ella.
function trozosDe(arista) {
  const puntos = [arista.a, ...arista.cortes.sort((x, y) => x.t - y.t).map((c) => c.p), arista.b];
  const trozos = [];
  for (let i = 1; i < puntos.length; i += 1) trozos.push([puntos[i - 1], puntos[i]]);
  return trozos;
}

const clave = (p) => `${p[0]},${p[1]}`;

// Une aristas sueltas en anillos cerrados. Con el relleno par-impar el resultado no depende de cómo
// se enlacen las aristas, solo de que cada anillo se cierre.
function encadenar(aristas) {
  const porPunto = new Map();
  aristas.forEach((arista, i) => {
    for (const p of arista) {
      const k = clave(p);
      if (!porPunto.has(k)) porPunto.set(k, []);
      porPunto.get(k).push(i);
    }
  });
  const usadas = new Array(aristas.length).fill(false);
  const anillos = [];
  for (let i = 0; i < aristas.length; i += 1) {
    if (usadas[i]) continue;
    usadas[i] = true;
    const anillo = [aristas[i][0], aristas[i][1]];
    const inicio = clave(aristas[i][0]);
    let fin = aristas[i][1];
    while (clave(fin) !== inicio) {
      const siguiente = (porPunto.get(clave(fin)) ?? []).find((j) => !usadas[j]);
      if (siguiente === undefined) break;
      usadas[siguiente] = true;
      const [p, q] = aristas[siguiente];
      fin = clave(p) === clave(fin) ? q : p;
      anillo.push(fin);
    }
    if (clave(fin) !== inicio) anillo.push(aristas[i][0]); // cierre de lo que quedó abierto
    if (anillo.length >= 4) anillos.push(anillo);
  }
  return anillos;
}

// Lo que queda de un polígono (lista de anillos) al quitarle las zonas. Devuelve una lista plana de
// anillos para pintar con relleno par-impar (puede estar vacía: todo cae en zona excluida).
function recortarPoligono(anillos, zonas) {
  const aristasA = anillos.flatMap((anillo) => aristasDe(anillo, null));
  const aristasZ = zonas.flatMap((zona) => zona.anillos.flatMap((anillo) => aristasDe(anillo, zona)));
  for (const ea of aristasA) {
    for (const ez of aristasZ) {
      if (!cajasSeCruzan(ea.caja, ez.caja)) continue;
      const x = cruce(ea.a, ea.b, ez.a, ez.b);
      if (x === null) continue;
      ea.cortes.push({ t: x.t, p: x.p });
      ez.cortes.push({ t: x.u, p: x.p });
    }
  }
  partirEntreZonas(aristasZ);
  const conservadas = [];
  for (const ea of aristasA) {
    for (const trozo of trozosDe(ea)) {
      const medio = [(trozo[0][0] + trozo[1][0]) / 2, (trozo[0][1] + trozo[1][1]) / 2];
      if (!enZonas(medio, zonas)) conservadas.push(trozo); // el borde de la franja fuera de zona
    }
  }
  for (const ez of aristasZ) {
    for (const trozo of trozosDe(ez)) {
      const medio = [(trozo[0][0] + trozo[1][0]) / 2, (trozo[0][1] + trozo[1][1]) / 2];
      if (dentroDeAnillos(medio, anillos) && bordeDeLaUnion(trozo, zonas)) conservadas.push(trozo);
    }
  }
  return encadenar(conservadas);
}

// Recorta una geometría Polygon o MultiPolygon: quita las partes que caen en zonas excluidas y
// devuelve un MultiPolygon (vacío si todo cae). Devuelve `null` si no hay nada que recortar (otro tipo
// de geometría, geometría no utilizable o ninguna zona la toca): quien llama conserva la original. Pura.
export function recortarGeometria(geometria, zonas) {
  const poligonos = poligonosDe(geometria);
  if (poligonos === null || !Array.isArray(zonas) || zonas.length === 0) return null;
  let cambio = false;
  const salida = [];
  for (const poligono of poligonos) {
    if (!poligonoUtil(poligono)) {
      salida.push(poligono);
      continue;
    }
    const caja = cajaDe(poligono[0]);
    const cercanas = zonas.filter((zona) => cajasSeCruzan(caja, zona.caja));
    if (cercanas.length === 0) {
      salida.push(poligono);
      continue;
    }
    cambio = true;
    const anillos = recortarPoligono(poligono, cercanas);
    if (anillos.length > 0) salida.push(anillos);
  }
  return cambio ? { type: "MultiPolygon", coordinates: salida } : null;
}
