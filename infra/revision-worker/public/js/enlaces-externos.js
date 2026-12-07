// Enlaces de consulta a servicios externos con imagen más reciente (historia #682). Módulo puro:
// sin DOM ni red. Del tramo solo salen dos números, la latitud y la longitud de su punto medio;
// ningún id, municipio ni huella entra en una URL. No son una fuente de datos (REGISTRY.md).

const DECIMALES = 5;

export const PREFIJOS_ENLACES = Object.freeze([
  "https://www.google.com/maps/@?api=1&",
  "https://www.bing.com/maps/default.aspx?",
  "https://browser.dataspace.copernicus.eu/?",
]);

const esNumero = (x) => typeof x === "number" && Number.isFinite(x);
const esPunto = (c) => Array.isArray(c) && c.length >= 2 && esNumero(c[0]) && esNumero(c[1]);
const redondear = (x) => Number(x.toFixed(DECIMALES));

// Longitud aproximada de una línea en grados escalados por cos(lat): basta para elegir el punto
// medio; no es una medida.
function longitudDe(linea) {
  let total = 0;
  for (let i = 1; i < linea.length; i += 1) {
    const k = Math.cos((((linea[i - 1][1] + linea[i][1]) / 2) * Math.PI) / 180);
    total += Math.hypot((linea[i][0] - linea[i - 1][0]) * k, linea[i][1] - linea[i - 1][1]);
  }
  return total;
}

function puntoMedioDeLinea(linea) {
  const total = longitudDe(linea);
  if (total === 0) return linea[0];
  let falta = total / 2;
  for (let i = 1; i < linea.length; i += 1) {
    const largo = longitudDe([linea[i - 1], linea[i]]);
    if (largo >= falta && largo > 0) {
      const t = falta / largo;
      return [
        linea[i - 1][0] + (linea[i][0] - linea[i - 1][0]) * t,
        linea[i - 1][1] + (linea[i][1] - linea[i - 1][1]) * t,
      ];
    }
    falta -= largo;
  }
  return linea[linea.length - 1];
}

function centroDeCoordenadas(coordenadas) {
  let oeste = Infinity;
  let sur = Infinity;
  let este = -Infinity;
  let norte = -Infinity;
  const recorrer = (c) => {
    if (esPunto(c)) {
      oeste = Math.min(oeste, c[0]);
      este = Math.max(este, c[0]);
      sur = Math.min(sur, c[1]);
      norte = Math.max(norte, c[1]);
    } else if (Array.isArray(c)) {
      for (const x of c) recorrer(x);
    }
  };
  recorrer(coordenadas);
  return Number.isFinite(oeste) ? [(oeste + este) / 2, (sur + norte) / 2] : null;
}

// Punto medio por longitud de la línea más larga (LineString, MultiLineString); el centro de los
// límites en Polygon y MultiPolygon. `{ lat, lng }` a 5 decimales, o `null` sin coordenadas válidas.
export function puntoMedio(geometria) {
  const tipo = geometria?.type;
  const c = geometria?.coordinates;
  if (!Array.isArray(c)) return null;
  let punto = null;
  if (tipo === "LineString") {
    const linea = c.filter(esPunto);
    if (linea.length > 0) punto = puntoMedioDeLinea(linea);
  } else if (tipo === "MultiLineString") {
    const lineas = c.map((l) => (Array.isArray(l) ? l.filter(esPunto) : [])).filter((l) => l.length > 0);
    if (lineas.length > 0) {
      punto = puntoMedioDeLinea(lineas.reduce((a, b) => (longitudDe(b) > longitudDe(a) ? b : a)));
    }
  } else if (tipo === "Polygon" || tipo === "MultiPolygon") {
    punto = centroDeCoordenadas(c);
  }
  if (punto === null || Math.abs(punto[1]) > 90 || Math.abs(punto[0]) > 180) return null;
  return { lat: redondear(punto[1]), lng: redondear(punto[0]) };
}

// Los cuatro enlaces, en este orden; `[]` sin punto. Números con punto decimal.
export function enlacesExternos(geometria) {
  const punto = puntoMedio(geometria);
  if (punto === null) return [];
  const { lat, lng } = punto;
  return [
    {
      id: "google",
      url: `https://www.google.com/maps/@?api=1&map_action=map&center=${lat}%2C${lng}&zoom=18&basemap=satellite`,
    },
    {
      id: "streetview",
      url: `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${lat}%2C${lng}`,
    },
    { id: "bing", url: `https://www.bing.com/maps/default.aspx?cp=${lat}~${lng}&lvl=18&style=a` },
    {
      id: "copernicus",
      url: `https://browser.dataspace.copernicus.eu/?zoom=15&lat=${lat}&lng=${lng}&datasetId=S2_L2A_CDAS&layerId=1_TRUE_COLOR&date=latest&cloudCoverage=30`,
    },
  ];
}

export const esUrlEnlaceAdmitida = (url) =>
  typeof url === "string" && PREFIJOS_ENLACES.some((p) => url.startsWith(p));
