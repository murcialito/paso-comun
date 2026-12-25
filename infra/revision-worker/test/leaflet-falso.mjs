// Leaflet falso de los tests de la ficha (historia #394), basado en el de
// tests/site/visor.test.mjs y ampliado con lo que usa la ficha: tooltips (bindTooltip con una
// función que devuelve un nodo), grupos de capas y control de atribución. Registra las llamadas.

export function crearLFalso() {
  const reg = { mapas: [], tiles: [], geojsons: [], grupos: [], controles: [], marcadores: [], iconos: [] };
  class Capa {
    constructor(tipo, datos, opciones) {
      Object.assign(this, { tipo, datos, opciones, eventos: {}, subcapas: [] });
    }
    on(evento, fn) {
      this.eventos[evento] = fn;
      return this;
    }
    disparar(evento) {
      this.eventos[evento]?.({});
    }
    addTo(mapa) {
      mapa.addLayer(this);
      return this;
    }
  }
  const L = {
    map(contenedor, opciones) {
      const presentes = new Set();
      const m = {
        contenedor,
        opciones,
        presentes,
        encuadres: [],
        addLayer(capa) {
          presentes.add(capa);
          return m;
        },
        removeLayer(capa) {
          presentes.delete(capa);
          return m;
        },
        hasLayer: (capa) => presentes.has(capa),
        fitBounds(limites, opcionesEncuadre) {
          m.encuadres.push({ limites, opciones: opcionesEncuadre });
          return m;
        },
        // Historia #760: vista, eventos y retirada del mapa del municipio.
        eventos: {},
        vista: null,
        retirado: false,
        on(evento, fn) {
          m.eventos[evento] = fn;
          return m;
        },
        disparar(evento) {
          m.eventos[evento]?.({});
        },
        setView(centro, zoom) {
          m.vista = { centro, zoom };
          return m;
        },
        getCenter: () => ({ lat: m.vista?.centro[0] ?? 40.1, lng: m.vista?.centro[1] ?? -3.38 }),
        getZoom: () => m.vista?.zoom ?? 13,
        remove() {
          m.retirado = true;
          return m;
        },
      };
      reg.mapas.push(m);
      return m;
    },
    control: {
      attribution(opciones) {
        const c = {
          opciones,
          textos: [],
          addTo(mapa) {
            c.mapa = mapa;
            return c;
          },
          addAttribution(t) {
            c.textos.push(t);
            return c;
          },
          removeAttribution(t) {
            const i = c.textos.indexOf(t);
            if (i >= 0) c.textos.splice(i, 1);
            return c;
          },
        };
        reg.controles.push(c);
        return c;
      },
    },
    divIcon(opciones) {
      const icono = { opciones };
      reg.iconos.push(icono);
      return icono;
    },
    marker(posicion, opciones) {
      const marcador = new Capa("marcador", posicion, opciones);
      marcador.icono = opciones.icon;
      marcador.setIcon = (icono) => {
        marcador.icono = icono;
        return marcador;
      };
      reg.marcadores.push(marcador);
      return marcador;
    },
    tileLayer(url, opciones) {
      const capa = new Capa("tile", url, opciones);
      reg.tiles.push(capa);
      return capa;
    },
    layerGroup(capas) {
      const grupo = new Capa("grupo", null, {});
      grupo.capas = capas;
      reg.grupos.push(grupo);
      return grupo;
    },
    geoJSON(geojson, opciones) {
      const capa = new Capa("geojson", geojson, opciones);
      for (const feature of geojson.features) {
        const sub = {
          feature,
          tooltips: [],
          estilo: opciones.style ? opciones.style(feature) : null,
          bindTooltip(contenido, opcionesTooltip) {
            sub.tooltips.push({ contenido, opciones: opcionesTooltip });
            return sub;
          },
          bindPopup() {
            throw new Error("la ficha no usa popups");
          },
        };
        opciones.onEachFeature?.(feature, sub);
        capa.subcapas.push(sub);
      }
      reg.geojsons.push(capa);
      return capa;
    },
  };
  // Historia #1004: `L.tileLayer.wms` (capas superpuestas); registra url y parámetros WMS.
  L.tileLayer.wms = (url, opciones) => {
    const capa = new Capa("wms", url, opciones);
    reg.tiles.push(capa);
    return capa;
  };
  return { L, reg };
}
