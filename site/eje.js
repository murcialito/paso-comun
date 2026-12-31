// Historia #1150: km en que estás y extremos de una vía pecuaria sobre su eje aproximado
// (`datos/ejes.json`, ADR 0184). Módulo puro: sin DOM, sin imports, sin peticiones y sin globales.
// El eje nunca se dibuja: solo sirve para estas dos cosas. `km` y `huecos` van en metros.

const METROS_POR_GRADO = 111_320;
const RAD = Math.PI / 180;
// Junto a un empalme, el principal gana a un ramal que esté casi a la misma distancia.
const PREFERENCIA_PRINCIPAL_M = 5;
// Con los dos extremos más cerca que esto no tiene sentido nombrarlos por orientación.
const RUMBO_MINIMO_M = 100;
const RUMBOS = ["n", "ne", "e", "se", "s", "so", "o", "no"];

const esNumero = (n) => typeof n === "number" && Number.isFinite(n);
const esPar = (p) => Array.isArray(p) && esNumero(p[0]) && esNumero(p[1]);

// `ejes.json` -> Map id de vía -> [{n, tipo, largoM, puntos, kmM, huecos}], o null si no vale.
export function validarEjes(json) {
  if (json === null || typeof json !== "object" || json.formato !== "ejes@1" || !Array.isArray(json.features)) return null;
  const porVia = new Map();
  for (const f of json.features) {
    const p = f?.properties;
    const puntos = f?.geometry?.coordinates;
    if (typeof p?.via !== "string" || !Number.isInteger(p.n) || !["principal", "ramal", "parte"].includes(p.tipo)) continue;
    if (!esNumero(p.longitud_eje_m) || p.longitud_eje_m <= 0 || !Array.isArray(puntos) || !Array.isArray(p.km)) continue;
    if (puntos.length < 2 || puntos.length !== p.km.length || !puntos.every(esPar) || !p.km.every(esNumero)) continue;
    const huecos = (Array.isArray(p.huecos) ? p.huecos : []).filter(esPar);
    if (!porVia.has(p.via)) porVia.set(p.via, []);
    porVia.get(p.via).push({ n: p.n, tipo: p.tipo, largoM: p.longitud_eje_m, puntos, kmM: p.km, huecos });
  }
  for (const ejes of porVia.values()) ejes.sort((a, b) => a.n - b.n);
  return porVia;
}

// Desplazamiento en metros de `desde` a `hasta` (este, norte), en un plano local.
function metros(desde, hasta) {
  return [(hasta[0] - desde[0]) * Math.cos(desde[1] * RAD) * METROS_POR_GRADO, (hasta[1] - desde[1]) * METROS_POR_GRADO];
}

// Orientación de un extremo respecto del otro (una de `RUMBOS`), o null si casi coinciden.
function rumbo(otro, este) {
  const [x, y] = metros(otro, este);
  if (Math.hypot(x, y) < RUMBO_MINIMO_M) return null;
  return RUMBOS[((Math.round(Math.atan2(x, y) / (RAD * 45)) % 8) + 8) % 8];
}

function extremosDeEje(eje) {
  const a = eje.puntos[0];
  const b = eje.puntos.at(-1);
  return [
    { rumbo: rumbo(b, a), kmM: 0, lonlat: a },
    { rumbo: rumbo(a, b), kmM: eje.largoM, lonlat: b },
  ];
}

// Los dos extremos del eje principal de una vía (km 0 y km final), o `[]` si no tiene eje.
export function extremosDeVia(ejes) {
  const principal = Array.isArray(ejes) ? ejes.find((e) => e.n === 0) : undefined;
  return principal === undefined ? [] : extremosDeEje(principal);
}

// Proyección de `punto` ([lon, lat]) sobre un eje: distancia, km (m) y punto del eje más cercano.
function proyectar(punto, eje) {
  let mejor = null;
  let a = metros(punto, eje.puntos[0]);
  for (let i = 1; i < eje.puntos.length; i += 1) {
    const b = metros(punto, eje.puntos[i]);
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    const largo2 = dx * dx + dy * dy;
    const t = largo2 === 0 ? 0 : Math.max(0, Math.min(1, -(a[0] * dx + a[1] * dy) / largo2));
    const distancia = Math.hypot(a[0] + t * dx, a[1] + t * dy);
    if (mejor === null || distancia < mejor.distancia) {
      const p = eje.puntos[i - 1];
      const q = eje.puntos[i];
      mejor = {
        distancia,
        kmM: eje.kmM[i - 1] + t * (eje.kmM[i] - eje.kmM[i - 1]),
        cercano: [p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])],
      };
    }
    a = b;
  }
  return mejor;
}

// Dónde cae `punto` en los ejes de una vía: `{eje, distancia, kmM, cercano, enHueco}` o null.
export function situarEnEje(punto, ejes) {
  if (!esPar(punto) || !Array.isArray(ejes) || ejes.length === 0) return null;
  const medidas = ejes.map((eje) => ({ eje, ...proyectar(punto, eje) }));
  let mejor = medidas.reduce((a, b) => (b.distancia < a.distancia ? b : a));
  const principal = medidas.find((m) => m.eje.n === 0);
  if (principal !== undefined && principal.distancia <= mejor.distancia + PREFERENCIA_PRINCIPAL_M) mejor = principal;
  return { ...mejor, enHueco: mejor.eje.huecos.some(([a, b]) => mejor.kmM > a && mejor.kmM < b) };
}

const kmUno = (metrosDeEje) => Math.round(metrosDeEje / 100) / 10;
const legible = (km) => km.toFixed(1).replace(".", ",");
// «0» para el principio; el resto con un decimal y coma.
const kmDeExtremo = (kmM) => (kmM === 0 ? "0" : legible(kmUno(kmM)));
const rellenar = (plantilla, valores) => plantilla.replace(/\{(\w+)\}/g, (todo, clave) => valores[clave] ?? todo);

// Rótulo de un extremo («Oeste · km 0», bajo «Extremos del trazado…») y el de su marca en el mapa («km 0»).
export function rotuloDeExtremo(extremo, textos) {
  const km = kmDeExtremo(extremo.kmM);
  const orientacion = extremo.rumbo === null ? null : textos.rumbos[extremo.rumbo];
  return {
    boton:
      orientacion === null
        ? rellenar(textos.extremoSinRumbo, { km })
        : rellenar(textos.extremo, { orientacion: orientacion.charAt(0).toUpperCase() + orientacion.slice(1), km }),
    marca: rellenar(textos.marca, { km }),
  };
}

// Lo que se dice del km de una posición, o null si no se puede dar: fuera de `maxM` del eje, en un
// hueco, o en un punto excluido. `{titulo, falta, aviso}`. Los km se redondean a 0,1 y lo que falta
// sale de los ya redondeados, para que sumen.
export function kmDePosicion(punto, ejes, { maxM, textos, excluido = () => false }) {
  const s = situarEnEje(punto, ejes);
  if (s === null || s.distancia > maxM || s.enHueco || excluido(s.cercano)) return null;
  const x = kmUno(s.kmM);
  const y = kmUno(s.eje.largoM);
  const valores = { x: legible(x), y: legible(y), a: legible(x), b: legible(Math.round((y - x) * 10) / 10) };
  const [inicio, fin] = extremosDeEje(s.eje);
  let titulo = textos.km;
  let falta = textos.falta;
  if (s.eje.tipo === "ramal") {
    titulo = textos.kmRamal;
    falta = textos.faltaRamal;
  } else {
    if (s.eje.tipo === "parte") titulo = textos.kmParte;
    if (inicio.rumbo === null) falta = textos.faltaSinRumbo;
    else {
      valores.inicio = textos.rumbos[inicio.rumbo];
      valores.fin = textos.rumbos[fin.rumbo];
    }
  }
  return { titulo: rellenar(titulo, valores), falta: rellenar(falta, valores), aviso: textos.orientativo };
}
