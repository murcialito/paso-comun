# ADR 0159 — Modo Ruta: la vía pecuaria con nombre y la cinta de tramos

- Estado: propuesta (la acepta el fundador al aprobar la PR de #865, junto con sus textos)
- Fecha: 2026-12-22
- Historia: #865. Amplía los ADR 0154 (tabla `MODOS`, campo nuevo `cinta`), 0051 §8 (estado en el enlace: `via=`), 0083 (`vias.json`: `longitud_eje_m`) y 0091/0097 (eje y km de los tramos de indicio). Diseño: [`docs/diseno/modo-ruta.md`](../diseno/modo-ruta.md).
- Número: 0159. El 0158 lo usa #840 (PR #900); este no lo usa ninguna PR abierta (lección de #313).

## Contexto
Los indicios publicados ya llevan su tramo sobre el eje de la vía (`properties.tramo`: `via`, `km_inicio`, `km_fin`, `estado` `con_eje|sin_eje`, `muy_corto`; ADR 0097), y `vias.json` une los trozos municipales de cada vía (ADR 0083). Falta una vista que muestre la vía entera como un camino con nombre y diga de un vistazo qué partes conviene comprobar. La longitud del eje existe en el fichero interno de `tramos-indicio`, pero no se publica.

## Decisión
1. **Modo `ruta` en `MODOS`** (tercera entrada): «Ruta», capas `vias_pecuarias`, `camino_actual` y `discrepancias` (los candidatos no: no tienen tramo sobre el eje), ajustes «Indicios a verificar» y fondo, fondo «Mapa», paleta `hiloRoto`, rótulos en `discrepancias`. Campo nuevo `cinta: true` (booleano); `validarModos` exige que un modo con cinta incluya `vias_pecuarias` y `discrepancias`.
2. **Módulos (ADR 0037).** `site/cinta.js`, puro y sin imports (`tramosDeCinta`, `cajaDeTramo`, `marcasKm`, `textoDeTramo`…); `site/vista-cinta.js`, sin imports, con el DOM inyectado (`crearVistaRuta`). `controlador.js` sigue sin imports: recibe `ruta = { tramosDeCinta, longitudKm, vista, textos }` y expone `elegirVia` y `abrirIndicioDeRuta`. Solo `app.js` los importa. `mapa.resaltarVia` gana `{ encuadrar }`.
3. **La cinta.** Va de 0 a `longitud_eje_m / 1000`. Se dibujan solo los indicios `con_eje` de la vía, sin repetir el mismo id de dos municipios (la linde), ordenados y con los solapes fundidos; los huecos de más de 10 m son tramos grises «sin indicios en las fuentes consultadas»; los de menos se absorben (los km son orientativos). Un tramo con indicio de menos de 4 px se dibuja de 8 px centrado en su posición; `muy_corto` lleva una marca. Lo `sin_eje`, fuera de rango o mal formado va a `sinSituar`.
4. **Indicios sin situar.** El texto que los avisa no está en la propuesta de la issue: va en `RUTA_PENDIENTES` con `RUTA_PENDIENTES_VALIDACION = null`, y mientras sea `null` la cinta de una vía con indicios sin situar **no se dibuja** (no diría «sin indicios» callándolos). Lo mismo con «Ninguna vía pecuaria con ese nombre» del buscador (sin ella, la lista vacía no dice nada).
5. **Enlace.** `?modo=ruta&via=vp-…` (patrón `^vp-[0-9A-Z]{7}(?:-\d{1,2})?$`, como los ids publicados `vp-280430C` y `vp-2805201-1`); solo se lee y escribe con `modo=ruta`. Con un tramo abierto, el enlace lleva también `municipio` y `tramo` (y `historia=1` si el reproductor está abierto, ADR 0157). Una vía desconocida, sin eje ni municipios con datos se ignora.
6. **Zona.** Elegir una vía elige su primer municipio con datos y pide también los demás municipios de la vía (como mucho 2 en el piloto; el tope de zona, 4, no cambia). Los indicios y vías de otras vías se atenúan; los de la elegida no.
7. **Dato publicado.** `publicar-vias --tramos-indicio <dir>` añade a cada vía `longitud_eje_m` (2 decimales o `null`) leída del bloque `ejes` del fichero interno de cada municipio, sin recalcular; una vía con dos longitudes distintas o un `metodo_eje` distinto de `eje_franja_voronoi@1` es error y no se escribe nada. La procedencia gana `longitud_eje` {metodo, origen}. `vias.json` sube ~1 KB.
8. **Textos.** Los de la propuesta de la issue, tal cual (`CONFIG.textos.ruta`); el aviso de km es copia literal de `STRETCH_KM_WARNING` (aprobado el 2026-12-01, #459), comprobada por un test.

9. **Ejes secundarios (#906, enmienda).** La cinta de una vía con ramales o partes separadas deja de ser una sola: el principal marca cada empalme y cada eje secundario lleva su cinta debajo (ADR 0160 §12). `vias.json` gana `ejes_secundarios` solo en esas vías; `longitud_eje_m` sigue siendo la del principal. Sin la marca de sus rótulos, nada de esto se dibuja.

## Consecuencias
- Hoy solo 32 vías tienen eje: `tramos-indicio` calcula el eje solo de las vías con algún indicio (la issue suponía 59 de 67). Las demás no salen en el buscador. Calcular el eje de todas es una historia aparte.
- Sin red, backend ni capas nuevas; coste 0 €. Peso del sitio en verde.
- Los tests de #862, #866 y #878 que exigían «sin cambios en `site/datos/`» excluyen `vias.json` y su procedencia (cambio de esta historia, a propósito).

## Alternativas descartadas
- **Calcular la longitud en el navegador** sumando los trozos de la vía: no coincide con el eje de los km publicados y obligaría a cargar todos los municipios.
- **Dibujar la cinta con los indicios sin situar al final** o en una franja aparte: parecería que tienen posición.
- **Un panel propio para la cinta**: rompe el patrón de modos (la tarjeta vive en el dock, como los ajustes) y tapa el mapa en el móvil.

## Enmienda (historia #1148, 2026-12-31)

El eje de cada vía se publica en `site/datos/ejes.json` y `publicar-vias` lo calcula desde la caché de la IDEM con el mismo cálculo que `tramos-indicio`, cuyo fichero interno pasa a ser solo una comprobación: ver el [ADR 0184](0184-eje-aproximado-de-cada-via-pecuaria-publicado-en-ejes-json.md).
