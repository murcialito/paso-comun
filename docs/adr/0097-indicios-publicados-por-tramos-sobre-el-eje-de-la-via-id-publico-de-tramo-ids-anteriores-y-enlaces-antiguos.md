# ADR 0097 — Indicios publicados por tramos sobre el eje de la vía: feature por tramo, id público de tramo, `ids_anteriores` y enlaces antiguos

- Estado: aceptada
- Enmendado por el ADR 0102 (§5): `ids_anteriores` también lleva el id del mismo indicio con el criterio anterior.
- Fecha: 2026-12-02 (diseño del arquitecto del 2026-12-01)
- Historia: #459 (feature #400, épica #335). Enmienda el ADR 0044 (§2 y §3) y precisa el ADR 0091 (Consecuencias). Aplica los ADR 0057, 0088 y 0092. Consumidor: #460.

Numeración: el diseño lo proponía como 0094. `main` llega a 0095 y la PR abierta #496 usa 0096, así que pasa al 0097,
el siguiente al mayor de `main` y de las PR abiertas (lección de #354 y #480).

## Contexto

`publicar-discrepancias` publicaba una feature por indicio cuya geometría eran los trozos de su zona: sin orden, sin km y,
en las franjas, repetidos por borde (la Vereda de la Mesa de Colmenar, 27 trozos). #458 (ADR 0091) calcula, en un fichero
interno, los tramos continuos de cada indicio sobre el eje de su vía, con km, id `ti-…` y una tabla trozo → tramo. Hay que
publicarlos sin romper los enlaces `?municipio=&tramo=` (#185), sin publicar ids internos y sin recalcular nada.

## Decisión

1. **Una feature por tramo.** Un indicio con eje se publica como una feature por tramo de #458; geometría = la línea del
   tramo (trozo del eje de la IDEM). Un indicio sin eje (cualquier motivo de ADR 0091 §8) se publica como hasta ahora
   (id = su id público, geometría = su zona).
2. **Propiedades nuevas** (lista cerrada): `indicio` (id público del indicio, ADR 0044 §3), `ids_anteriores` (ids públicos
   antiguos que resuelven a esta feature) y `tramo`: `{"estado": "con_eje", via, km_inicio, km_fin, longitud_m, muy_corto,
   rotulo, aviso}` o `{"estado": "sin_eje", via, motivo, detalle}`. `km_*` en kilómetros con 3 decimales (metros enteros por
   `floor(x + 0,5)`); `via` es `vp-<CD_VP>` (ADR 0083), null si el sujeto no es vía pecuaria. La colección lleva
   `formato: "indicios_por_tramo@1"`.
3. **Herencia por tramo.** La ficha de #16, la tabla de convergencia (ADR 0057) y el estado jurídico (ADR 0088) se calculan
   una vez por indicio y se copian, con los mismos bytes, a cada tramo. Las imágenes (ADR 0092) se eligen por tramo del mismo
   manifiesto del indicio: la ventana con mayor longitud **del tramo** (`ventana_antes_ahora@2`, mismas preferencias: las dos
   épocas primero, empate a la primera del manifiesto); sin ninguna, «Imagen no disponible». Un indicio
   `tramo_demasiado_largo` deja todos sus tramos sin ventana. El manifiesto y `imagenes-comparacion-indicios` no cambian.
4. **Id público de tramo**: 16 hexadecimales del sha256 de `tramo_publico@1|<id público del indicio>|<vp-…>|<km inicio en
   m>|<km fin en m>`. Solo datos públicos. **El id `ti-…` de ADR 0091 no se publica**: contiene el `record_id`, invertible
   por fuerza bruta (ADR 0044 §3). Esto precisa la consecuencia del ADR 0091 («#459 publica … id»): se publican geometría y
   km, no el id interno.
5. **`ids_anteriores`** = `[id público del indicio]` en cada tramo, `[]` sin eje. Se calcula desde la entrada (no se lee lo
   publicado), así que el resultado es reproducible; los trozos nunca tuvieron id público. Ningún id de feature está en los
   `ids_anteriores` de otra y los ids de feature son únicos en el fichero (el dominio lo comprueba y, si no, falla el
   municipio).
6. **Orden**: tramos por (vía, km inicio, km fin, id); después los indicios sin eje en el orden canónico de ADR 0057 §1. Un
   id antiguo resuelve al primer tramo del fichero que lo lleva, el de menor km.
7. **Enlaces y transición**: el visor busca primero el id exacto y, si no está, el primer `ids_anteriores` que lo contiene
   (solo en `discrepancias`), y reescribe el enlace con el id nuevo. El enlace admite el sufijo `-N` de ADR 0044. Un fichero
   sin `ids_anteriores` (formato anterior) se lee igual.
8. **Entrada y coherencia**: port `IndicioStretchSource` + `JsonIndicioStretchReader` sobre
   `data/derived/tramos_indicio/interno/`. Antes de la tabla, `check_stretch_file` exige mismo método, método de eje y
   umbrales de #458 (el método esperado es `tramos_indicio@2` desde #729: un `@1` sin `intervalos_km` se rechaza); mismo municipio, criterio y secuencia de `record_id`; por indicio, tipo, contraparte y número de trozos;
   y los invariantes de los tramos (km crecientes, ids `ti-` válidos y únicos, trozos que apuntan a tramos existentes, `intervalos_km` ordenados y dentro de algún tramo (vacíos si hay motivo), motivo
   o tramos pero no los dos). Si no, falla el municipio con un motivo fijo que manda a `tramos-indicio` y no lleva ids.
   Orden de fallos: #94 → informe interno → tramos → tabla → imágenes → estado jurídico. Un municipio sin indicios
   publicables no lee el fichero de tramos.
9. **Textos nuevos** (rótulo `km {inicio}–{fin} · {tipo} · {municipio}`, con la etiqueta de #16 tal cual, y aviso de km)
   con visto bueno del fundador (https://github.com/murcialito/paso-comun/issues/459#issuecomment-7325074415) y huella
   `STRETCH_TEXT_VALIDATION`; sin ella no se publica ningún tramo. Los km del rótulo van con 1 decimal y solo pasan a 2 o 3
   si con 1 inicio y fin saldrían iguales (redondeo half-up sobre metros enteros).
10. **Procedencia**: bloque `tramos` en el `.procedencia.json` (formato, métodos, regla de ids, fuente del eje, umbrales de
    #458 con su nota y recuentos; sin ids). Kit de campo, QField y `gpx.js` admiten las tres claves sin exportarlas; la
    lista blanca de Python y la de `gpx.js` siguen siendo iguales.

### Decisiones de producto aprobadas por el fundador

En el mismo comentario de la issue («Ok a tus recomendaciones»):
- heredar ficha, tabla y estado jurídico del indicio entero en cada tramo (explicarlo en pantalla queda para #460);
- publicar los tramos `muy_corto` (< 50 m), marcados (#460 puede atenuarlos);
- km del rótulo con 1 decimal (más solo si coinciden);
- indicios sin eje con el motivo como código cerrado, sin texto hasta #460.

## Consecuencias

- El fichero de indicios pasa de una feature por indicio a una por tramo (28043: de 32 a unas 132); se estima ≈ 1,5 MB,
  por debajo de 3.000.000 bytes. Si un municipio real pasa del tope, el comando falla sin escribir y se consulta.
- Los enlaces antiguos siguen funcionando; los ids de tramo cambian si cambia la zona del indicio, la IDEM o las
  constantes de #458.
- Orden de comandos: `vias-pecuarias-municipios` → `discrepancias` → `tramos-indicio` → `imagenes-comparacion-indicios` →
  `publicar-discrepancias`. `publicar-discrepancias` gana `--tramos`.
- Los ficheros ya publicados en `site/datos/discrepancias/` siguen en el formato anterior hasta la pasada real (CA10,
  pendiente en local); el visor lee los dos.
- Sin dependencias, fuentes, red ni coste nuevos.

### Pasada real (CA10)

Ejecutada en local por Claude Code el 2026-12-02, a petición del fundador (`tramos-indicio --ambito` → `imagenes-comparacion-indicios --ambito` →
`uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_459.py -k ca10 -s`, que pasa). La tabla por municipio está en
REGISTRY.md («Indicios por tramos»). En resumen: 28043 da 132 features (121 tramos, 44 `muy_corto`, 11 indicios sin eje) y 941.363 bytes, por
debajo de la estimación de diseño (≈ 1,5 MB). 106 de sus 121 tramos salen sin ventana de imagen propia; en el ámbito, 208 de 236.

## Alternativas descartadas

- Publicar el id `ti-…`: invertible (ADR 0044 §3).
- Leer lo ya publicado para rellenar `ids_anteriores`: el resultado dependería de una ejecución anterior (rompe la
  reproducibilidad) y no añade nada, porque el único id antiguo es el del indicio.
- Bloques compartidos del indicio en la colección: el visor descarta las propiedades de la colección y el kit y el GPX
  leen por feature; cambiaría tres consumidores.
- Recalcular la tabla por tramo: exigiría un manifiesto de imágenes por tramo y cambiar `imagenes-comparacion-indicios`.
- Un prefijo nuevo en el id de tramo: obligaría a cambiar el contrato de enlaces y el de avisos (#368).
