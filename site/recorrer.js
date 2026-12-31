// Modo recorrer (historia #408, hija de #395): posición de la persona y distancia a la vía pecuaria
// oficial más cercana. Todo ocurre en el navegador: este módulo solo importa `recorte.js` (puro), no
// toca el DOM, no hace peticiones, no guarda nada y no escribe en el enlace. El mapa, la vista y la geolocalización
// se inyectan (así se prueba con dobles). La ubicación no sale del teléfono.

import { enZonas, recortarGeometria, zonasExcluidas } from "./recorte.js";

const METROS_POR_GRADO = 111_320; // en el ecuador; la longitud se escala por cos(lat)
const RAD = Math.PI / 180;

const esNumero = (n) => typeof n === "number" && Number.isFinite(n);
const esPar = (p) => Array.isArray(p) && p.length >= 2 && esNumero(p[0]) && esNumero(p[1]);

// Proyección local plana (equirectangular) centrada en `origen` = [lon, lat], en metros.
function proyector(origen) {
  const k = Math.cos(origen[1] * RAD);
  return (p) => [(p[0] - origen[0]) * k * METROS_POR_GRADO, (p[1] - origen[1]) * METROS_POR_GRADO];
}

// Punto del segmento a-b más cercano al origen (0, 0), todo en metros planos.
function puntoMasCercanoSegmento(a, b) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const largo2 = dx * dx + dy * dy;
  let t = largo2 === 0 ? 0 : -(a[0] * dx + a[1] * dy) / largo2;
  t = Math.max(0, Math.min(1, t));
  return [a[0] + t * dx, a[1] + t * dy];
}

// Punto más cercano del origen a una polilínea (lista de puntos ya proyectados) y su distancia.
function masCercanoDeLinea(puntos) {
  if (puntos.length === 1) return { distancia: Math.hypot(puntos[0][0], puntos[0][1]), punto: puntos[0] };
  let mejor = { distancia: Infinity, punto: puntos[0] };
  for (let i = 1; i < puntos.length; i += 1) {
    const punto = puntoMasCercanoSegmento(puntos[i - 1], puntos[i]);
    const distancia = Math.hypot(punto[0], punto[1]);
    if (distancia < mejor.distancia) mejor = { distancia, punto };
  }
  return mejor;
}

const mejorDe = (medidas) => medidas.reduce((a, b) => (b.distancia < a.distancia ? b : a));

// Par-impar sobre todos los anillos de un polígono (exterior y huecos): un punto dentro de un hueco
// queda fuera. El punto es el origen (0, 0).
function origenDentroDeAnillos(anillos) {
  let dentro = false;
  for (const anillo of anillos) {
    for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i, i += 1) {
      const [xi, yi] = anillo[i];
      const [xj, yj] = anillo[j];
      if (yi > 0 !== yj > 0 && 0 < ((xj - xi) * (0 - yi)) / (yj - yi) + xi) dentro = !dentro;
    }
  }
  return dentro;
}

function poligonoDe(coordenadas, proyectar) {
  if (!Array.isArray(coordenadas)) return [];
  return coordenadas
    .filter((anillo) => Array.isArray(anillo) && anillo.every(esPar))
    .map((anillo) => anillo.map(proyectar));
}

// Distancia (m) del punto a una geometría GeoJSON y si está dentro (solo polígonos). `null` si la
// geometría no es utilizable. `lineas` y `poligonos` son los tipos que se miden.
function medirGeometria(geometria, proyectar) {
  if (geometria === null || typeof geometria !== "object") return null;
  const c = geometria.coordinates;
  const tipo = geometria.type;
  if (tipo === "LineString" || tipo === "MultiLineString") {
    const lineas = tipo === "LineString" ? [c] : c;
    if (!Array.isArray(lineas)) return null;
    const validas = lineas.filter((l) => Array.isArray(l) && l.length > 0 && l.every(esPar));
    if (validas.length === 0) return null;
    return { ...mejorDe(validas.map((l) => masCercanoDeLinea(l.map(proyectar)))), dentro: false };
  }
  if (tipo === "Polygon" || tipo === "MultiPolygon") {
    const poligonos = tipo === "Polygon" ? [c] : c;
    if (!Array.isArray(poligonos)) return null;
    let mejor = null;
    for (const poligono of poligonos) {
      const anillos = poligonoDe(poligono, proyectar).filter((a) => a.length > 0);
      if (anillos.length === 0) continue;
      const dentro = origenDentroDeAnillos(anillos);
      const medida = dentro ? { distancia: 0, punto: [0, 0] } : mejorDe(anillos.map(masCercanoDeLinea));
      if (mejor === null || medida.distancia < mejor.distancia) mejor = { ...medida, dentro };
    }
    return mejor;
  }
  return null;
}

// Una medida por cada vía medible, de menor a mayor distancia: `{ distancia (m, sin redondear), dentro,
// id (el de la feature, o null), nombre, cercano ([lon, lat] del punto más próximo de la franja) }`.
// Pura: sin DOM ni red.
function medidasDeVias(punto, colecciones) {
  if (!esPar(punto)) return [];
  const lista = Array.isArray(colecciones) ? colecciones : [colecciones];
  const proyectar = proyector(punto);
  const k = Math.cos(punto[1] * RAD);
  const medidas = [];
  for (const coleccion of lista) {
    const rasgos = Array.isArray(coleccion?.features) ? coleccion.features : [];
    for (const rasgo of rasgos) {
      const medida = medirGeometria(rasgo?.geometry, proyectar);
      if (medida === null) continue;
      const nombre = rasgo.properties?.nombre;
      medidas.push({
        distancia: medida.distancia,
        dentro: medida.dentro,
        id: rasgo.id === undefined || rasgo.id === null ? null : String(rasgo.id),
        nombre: typeof nombre === "string" && nombre.trim() !== "" ? nombre.trim() : null,
        cercano: [punto[0] + medida.punto[0] / (k * METROS_POR_GRADO), punto[1] + medida.punto[1] / METROS_POR_GRADO],
      });
    }
  }
  return medidas.sort((x, y) => x.distancia - y.distancia); // estable: a igual distancia, la primera
}

// Vía más cercana al punto [lon, lat] entre las colecciones GeoJSON dadas (o una sola). Devuelve
// `{ distancia (m, sin redondear), dentro, nombre, id (el de la feature, o null) }` o `null` si no hay ninguna vía medible
// (colecciones vacías o ausentes). Un polígono con el punto dentro mide 0 y `dentro: true`; fuera,
// la distancia a su borde (también desde un hueco). Pura: sin DOM ni red.
export function distanciaAVias(punto, colecciones) {
  const mejor = medidasDeVias(punto, colecciones)[0];
  if (mejor === undefined) return null;
  const { cercano, ...medida } = mejor;
  return medida;
}

// ¿Está el punto dentro de la caja de algún municipio con datos, ampliada `margenM` metros?
// `municipios`: lista con `bbox` = [oeste, sur, este, norte]. Pura.
export function dentroDelAmbito(punto, municipios, margenM) {
  if (!esPar(punto) || !Array.isArray(municipios)) return false;
  const dLat = margenM / METROS_POR_GRADO;
  return municipios.some((m) => {
    const bbox = m?.bbox;
    if (!Array.isArray(bbox) || bbox.length !== 4 || !bbox.every(esNumero)) return false;
    const [oeste, sur, este, norte] = bbox;
    const centro = Math.min(89, Math.abs((sur + norte) / 2));
    const dLon = dLat / Math.cos(centro * RAD);
    return (
      punto[0] >= oeste - dLon && punto[0] <= este + dLon && punto[1] >= sur - dLat && punto[1] <= norte + dLat
    );
  });
}

// Metros enteros; por encima de 100 m, de 5 en 5. Fuera de un polígono nunca sale 0.
export function redondearMetros(metros) {
  if (metros > 100) return Math.round(metros / 5) * 5;
  return Math.max(1, Math.round(metros));
}

// Clasifica una posición y devuelve el resultado que `mensajeRecorrer` convierte en texto:
// `{ estado: "fuera" | "dentro" | "cerca" | "lejos" | "excluida", metros?, nombre?, id?, precision }`. Pura.
// `id` es la vía más cercana (solo «dentro» y «cerca»): es la que el mapa destaca (#409).
// `zonas` (#411): zonas de planeamiento excluidas (`zonasExcluidas`) o `null` si no hay dato. Una vía
// cuyo punto más próximo cae en una zona excluida no se devuelve (se elige la siguiente que no);
// si solo quedaban vías así a su alcance, el estado es «excluida».
export function evaluarPosicion({ punto, precision }, colecciones, municipios, umbrales, zonas = null) {
  const base = { precision: esNumero(precision) ? precision : null };
  if (!dentroDelAmbito(punto, municipios, umbrales.margenAmbitoM)) return { ...base, estado: "fuera" };
  let excluida = false;
  for (const via of medidasDeVias(punto, colecciones)) {
    if (!via.dentro && via.distancia > umbrales.cercaM) break; // las siguientes están aún más lejos
    if (enZonas(via.cercano, zonas)) {
      excluida = true;
      continue;
    }
    if (via.dentro) return { ...base, estado: "dentro", nombre: via.nombre, id: via.id };
    return { ...base, estado: "cerca", nombre: via.nombre, id: via.id, metros: redondearMetros(via.distancia) };
  }
  return { ...base, estado: excluida ? "excluida" : "lejos" };
}

// Texto del mensaje para un resultado: `{ estado: "buscando" | ... }` y, para los de posición,
// `precision`. `textos` es `CONFIG.recorrer.textos`. Pura.
export function mensajeRecorrer(resultado, textos) {
  const nombre = resultado.nombre ?? textos.viaSinNombre;
  let texto;
  switch (resultado.estado) {
    case "buscando":
      return textos.buscando;
    case "fuera":
      texto = textos.fuera;
      break;
    case "dentro":
      texto = textos.dentro.replaceAll("{nombre}", nombre);
      break;
    case "cerca":
      texto = textos.cerca.replaceAll("{n}", String(resultado.metros)).replaceAll("{nombre}", nombre);
      break;
    case "lejos":
      // Historia #1147: con una vía elegida, «lejos» es de esa vía, no de cualquiera.
      texto = resultado.deVia ? textos.lejosVia.replaceAll("{nombre}", nombre) : textos.lejos;
      break;
    case "excluida":
      texto = textos.excluida;
      break;
    default:
      return "";
  }
  if (esNumero(resultado.precision) && resultado.precision > textos.precisionBajaM) {
    texto = `${texto} ${textos.precisionBaja.replaceAll("{n}", String(Math.round(resultado.precision)))}`;
  }
  return texto;
}

// Mensaje de un error de `watchPosition` (`PositionError.code`: 1 permiso, 2 no disponible, 3 tiempo).
function errorDe(error, textos) {
  const codigo = error?.code;
  if (codigo === 1) return { mensaje: textos.permiso, seguir: false };
  if (codigo === 3) return { mensaje: textos.tiempoAgotado, seguir: true };
  return { mensaje: textos.noDisponible, seguir: true };
}

// Controla el modo. Dependencias (todas inyectadas):
//   geolocalizacion  `navigator.geolocation` o undefined
//   vias()           colección GeoJSON de vías pecuarias ya cargada en el visor, o null si aún no
//   planeamiento()   colección GeoJSON de planeamiento ya cargada, o null si no hay dato (#411, opcional)
//   municipios()     municipios del índice, con `bbox`
//   mapa             { ponerPosicion(lonlat, precisionM, primera), quitarPosicion(),
//                      ponerEstiloRecorrer(capaId | null), destacarViaRecorrer(id | null),
//                      ponerZonasRecorrer(zonas | null, recortar) } (los tres últimos son opcionales)
//   vista            { ponerRecorrer({ activo, disponible }), mostrarRecorrer(texto) }
//   config           CONFIG.recorrer
//   viaElegida()     (#1147, opcional) `{ ids, nombre }` de la vía elegida (ids de sus trozos en la
//                    colección) o null: con ella solo se miden esos trozos
//   describirKm()    (#1150, opcional) `(punto, ejes, excluido)` -> `{titulo, falta, aviso}` o null;
//                    la vista lo pinta con `vista.mostrarKm`. `viaElegida()` trae entonces `ejes`
//   alCambiar()      (#1147, opcional) `{ activo, disponible, cercana }`, con `cercana` = id del trozo
//                    de la vía cercana no excluida (solo sin vía elegida) o null
export function crearRecorrido({ geolocalizacion, vias, planeamiento, municipios, mapa, vista, config, viaElegida, alCambiar, describirKm }) {
  const { textos } = config;
  const umbrales = { cercaM: config.cercaM, margenAmbitoM: config.margenAmbitoM };
  const textosMensaje = { ...textos, excluida: config.exclusion?.texto ?? "", precisionBajaM: config.precisionBajaM };
  // Zonas excluidas del planeamiento (#411): se recalculan solo si cambia la colección. Sin dato
  // (capa sin cargar, sin fichero o geometría no utilizable) no se excluye nada.
  let coleccionZonas = null;
  let zonas = null;
  let ultimoExcluido = false;

  function sincronizarZonas() {
    let coleccion = null;
    try {
      coleccion = typeof planeamiento === "function" ? (planeamiento() ?? null) : null;
    } catch {
      coleccion = null;
    }
    if (coleccion === coleccionZonas) return;
    coleccionZonas = coleccion;
    zonas = coleccion === null ? null : zonasExcluidas(coleccion, config.exclusion?.categorias ?? []);
    mapa.ponerZonasRecorrer?.(zonas !== null && zonas.length > 0 ? zonas : null, recortarGeometria);
  }
  const disponible = Boolean(geolocalizacion && typeof geolocalizacion.watchPosition === "function");
  let activo = false;
  let id = null;
  let primera = true;
  // #1147: última posición recibida, solo en memoria, para volver a medir al cambiar de vía.
  let ultima = null;
  let notificado = "";

  function notificar(cercana = null) {
    const estado = { activo, disponible, cercana };
    const firma = JSON.stringify(estado);
    if (firma === notificado) return;
    notificado = firma;
    alCambiar?.(estado);
  }

  if (!disponible) {
    vista.ponerRecorrer({ activo: false, disponible: false });
    vista.mostrarRecorrer(textos.sinGeolocalizacion);
  } else {
    vista.ponerRecorrer({ activo: false, disponible: true });
  }
  notificar();

  function detener() {
    const estabaActivo = activo;
    activo = false;
    if (id !== null) {
      try {
        geolocalizacion.clearWatch(id);
      } catch {
        // Un navegador que no deja parar el seguimiento no debe romper el visor.
      }
      id = null;
    }
    if (estabaActivo) {
      mapa.quitarPosicion();
      mapa.ponerEstiloRecorrer?.(null); // todo vuelve al estilo normal, sin recorte
    }
    coleccionZonas = null;
    zonas = null;
    ultimoExcluido = false;
    ultima = null;
    vista.mostrarKm?.(null);
    vista.ponerRecorrer({ activo: false, disponible });
    notificar();
  }

  function alPosicion(posicion) {
    if (!activo) return;
    const c = posicion?.coords;
    if (!esNumero(c?.longitude) || !esNumero(c?.latitude)) return;
    const punto = [c.longitude, c.latitude];
    const precision = esNumero(c.accuracy) && c.accuracy >= 0 ? c.accuracy : null;
    mapa.ponerPosicion(punto, precision, primera);
    primera = false;
    ultima = { punto, precision };
    medir();
  }

  function medir() {
    const { punto, precision } = ultima;
    sincronizarZonas();
    let coleccion = vias();
    // #1147: con una vía elegida, el mensaje y la destacada son de esa vía aunque otra esté más cerca.
    const elegida = viaElegida?.() ?? null;
    if (elegida !== null && coleccion) {
      const ids = new Set(elegida.ids);
      const trozos = (coleccion.features ?? []).filter((f) => ids.has(String(f?.id)));
      coleccion = trozos.length > 0 ? { ...coleccion, features: trozos } : null;
    }
    if (coleccion === null || coleccion === undefined) {
      mapa.destacarViaRecorrer?.(null);
      vista.mostrarRecorrer(textos.viasSinCargar);
      vista.mostrarKm?.(null);
      notificar();
      return;
    }
    const medido = evaluarPosicion({ punto, precision }, [coleccion], municipios(), umbrales, zonas);
    const resultado = elegida === null ? medido : { ...medido, deVia: true, nombre: medido.nombre ?? elegida.nombre };
    mapa.destacarViaRecorrer?.(resultado.id ?? null); // sin posición cercana, ninguna destacada
    notificar(elegida === null ? (resultado.id ?? null) : null);
    const excluido = resultado.estado === "excluida";
    // El texto de exclusión no se repite mientras siga igual: la región `aria-live` no insiste.
    if (!(excluido && ultimoExcluido)) vista.mostrarRecorrer(mensajeRecorrer(resultado, textosMensaje));
    ultimoExcluido = excluido;
    vista.mostrarKm?.(kmDe(resultado, elegida, punto, precision));
  }

  // #1150: km solo con vía elegida con eje, dentro o cerca de ella y con precisión suficiente.
  function kmDe(resultado, elegida, punto, precision) {
    if (describirKm === undefined || !elegida?.ejes) return null;
    if (resultado.estado !== "dentro" && resultado.estado !== "cerca") return null;
    if (precision === null || precision > config.precisionBajaM) return null;
    return describirKm(punto, elegida.ejes, (p) => enZonas(p, zonas));
  }

  function alError(error) {
    if (!activo) return;
    const { mensaje, seguir } = errorDe(error, textos);
    ultimoExcluido = false;
    ultima = null; // sin posición fiable no se ofrece ni se vuelve a medir
    vista.mostrarKm?.(null);
    if (activo) notificar();
    if (!seguir) {
      detener();
      vista.mostrarRecorrer(mensaje); // el mensaje se queda tras desactivar el modo
      return;
    }
    vista.mostrarRecorrer(mensaje);
  }

  function iniciar() {
    if (activo) return;
    if (!disponible) {
      vista.mostrarRecorrer(textos.sinGeolocalizacion);
      return;
    }
    activo = true;
    primera = true;
    vista.ponerRecorrer({ activo: true, disponible: true });
    notificar();
    mapa.ponerEstiloRecorrer?.(config.capaViasId);
    sincronizarZonas();
    vista.mostrarRecorrer(mensajeRecorrer({ estado: "buscando" }, textosMensaje));
    let nuevo;
    try {
      nuevo = geolocalizacion.watchPosition(alPosicion, alError, {
        enableHighAccuracy: true,
        maximumAge: config.maximumAgeMs,
        timeout: config.timeoutMs,
      });
    } catch {
      activo = false;
      mapa.ponerEstiloRecorrer?.(null);
      coleccionZonas = null;
      zonas = null;
      vista.ponerRecorrer({ activo: false, disponible });
      notificar();
      vista.mostrarRecorrer(textos.noDisponible);
      return;
    }
    // Un error síncrono (permiso ya denegado) apaga el modo antes de conocer el id.
    if (!activo) {
      try {
        geolocalizacion.clearWatch(nuevo);
      } catch {
        // nada que parar
      }
      return;
    }
    id = nuevo;
  }

  function parar() {
    if (!activo) return;
    detener();
    vista.mostrarRecorrer("");
  }

  return {
    alternar: () => (activo ? parar() : iniciar()),
    iniciar,
    parar,
    estaActivo: () => activo,
    // #1147: la vía elegida ha cambiado; se vuelve a medir la última posición.
    reevaluar: () => {
      if (!activo || ultima === null) return;
      ultimoExcluido = false;
      medir();
    },
  };
}
