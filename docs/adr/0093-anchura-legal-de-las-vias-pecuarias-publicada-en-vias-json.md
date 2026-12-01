# ADR 0093 — Anchura legal de las vías pecuarias publicada en `vias.json`

- Estado: propuesto
- Fecha: 2026-12-01 (diseño e implementación)
- Historias: #469 (surge de #409; consumidores #405 y #409)
- Extiende: ADR 0073 (anchura legal curada), ADR 0083 (vía como objeto), ADR 0085 (anchura oficial en el dossier), ADR 0088 (patrón de publicación de un dato curado)
- Numeración: el diseño decía «el siguiente libre» (entonces 0091); al crear el fichero `main` llegaba al 0092 y la PR abierta #466 traía el 0091, así que es el 0093.

## Contexto

La anchura de las órdenes de clasificación del BOE está curada por municipio (ADR 0073) y solo se usa en el
dossier (ADR 0085). La ficha de la vía (#405) y el modo recorrer (#409) dicen «Anchura legal: sin dato». El
fundador decidió en #469 publicarla con textos aprobados, «sin dato» cuando no hay orden o no casa, sin el
máximo del art. 4 en el visor y sin la fórmula aproximada de otra fuente que no se publica, y dejó al arquitecto
elegir dónde: fichero propio o campo en `vias_pecuarias/<ine>.geojson`, aunque cambien ficheros ya publicados.

## Decisión

1. **Dónde**: campo `anchura_legal` en cada vía de `site/datos/vias.json`, que escribe `publicar-vias`. La
   anchura de una orden se asocia a un tramo de la IDEM, que es un `CD_VP` con un `CD_MUNI`: la vía de
   `vias.json` es esa unidad. En el GeoJSON por municipio se copiaría en cada trozo (11 códigos tienen trozos en
   varios municipios) y obligaría a tocar `publicar-capas`, el kit y QField; un fichero propio añadiría otra
   clave de unión y otra carga a un visor que ya carga `vias.json`. `metodo` sigue en `via_por_cd_vp@1`: el
   criterio de unión no cambia y la clave es aditiva.
2. **Asociación**: la de ADR 0073 (`match_idem_section`), con el `CD_MUNI` del tramo leído de la caché cruda
   (como ADR 0082 §5 y 0088 §3; `LivestockTrailRoute.idem_municipality_code`, que no se publica y que
   `build_routes` exige igual en todos los trozos de un `CD_VP`). `CD_MUNI` fuera del ámbito: «sin dato», sin
   clasificar el tipo. Sin orden, sin casar o anejo: «sin dato». Nunca el art. 4 ni una cifra inferida.
3. **Resultados cerrados** (método `anchura_legal_por_tramo_idem@1`): `con_cifra` (`fijada_en_orden`,
   `pendiente_de_deslinde`), `variable_con_minimo`, `sin_anchura_en_orden`, `ambigua` (todas las candidatas, sin
   elegir, como mucho 6) y `sin_dato`. Cada valor lleva tramo de la orden (`null` si la vía curada tiene una sola
   anchura), estado, cifra o mínimo y la cita de su orden (identificador, tipo, fecha, boletín, URL de la ficha y
   del PDF, fecha de descarga, licencia y atribución del BOE literales).
4. **Textos**: `domain/published_legal_width.py`, una sola función de redacción
   (`render_published_legal_width`) y marca `PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION` (2026-12-01,
   https://github.com/murcialito/paso-comun/issues/469#issuecomment-7321275154; los cuatro textos base, el mismo
   día en https://github.com/murcialito/paso-comun/issues/469#issuecomment-7306821640) con la huella de todas
   las plantillas; el caso de uso falla si no casa. Fecha pública `20-05-1974` (`domain/public_dates.py`,
   compartida con ADR 0088) y coma decimal (`33,43`). El visor copia `texto`; no redacta.

   | Caso | Texto |
   | --- | --- |
   | Con cifra | `Anchura legal: {n} m ({cita}). Es la anchura que fija la orden; la franja dibujada es la de la IDEM y no es un deslinde.` |
   | `pendiente_de_deslinde` | lo anterior y ` La orden remite el deslinde; la anchura efectiva puede variar.` |
   | `variable_con_minimo` | `Anchura legal: variable, con un mínimo de {n} m ({cita}). La determina el deslinde; la franja dibujada es la de la IDEM y no es un deslinde.` |
   | `sin_anchura_en_orden` | `Anchura legal: la orden no da anchura para este tramo ({cita}).` |
   | Ambigua | `La orden da más de una anchura que puede corresponder a esta vía; se citan todas, sin elegir ninguna.` y las candidatas (`{n} m ({cita})`, `mínimo {n} m ({cita})` o `sin anchura ({cita})`) unidas con `; ` y `.` final |
   | Sin dato | `Anchura legal: sin dato.` |
   | `{cita}` | `Tramo {k} de la {orden}` si la vía curada tiene varias anchuras; si no, `{orden}` |
   | `{orden}` | `orden de clasificación de {fecha}, BOE` o `orden de modificación de la clasificación de {fecha}, BOE` |

5. **Todo o nada**: se leen los ficheros curados de los 7 municipios del ámbito; uno no válido, un `DS_TIPO`
   desconocido en un tramo del ámbito con orden o un texto sin aprobar hacen fallar `publicar-vias` entero
   (`ERROR <ine>: anchura legal: <campo y motivo>; no se ha publicado nada`, o `ERROR: anchura legal: …` si son
   los textos), sin repetir el valor y sin escribir nada.
6. **Procedencia**: el `.procedencia.json` gana el bloque `anchura_legal` (`metodo`, `textos` con la marca,
   `municipios_con_orden` y las `ordenes` citadas, ordenadas por identificador). Se publica la cita y la cifra,
   no el documento: la procedencia del PDF sigue siendo de uso interno.
7. **Última barrera** en el sink: listas blancas cerradas de `anchura_legal` (`resultado`, `texto`,
   `anchuras`), de cada valor (`tramo_orden`, `estado`, `metros`, `minimo_m`, `orden`) y de cada cita; sin
   referencias catastrales, localizadores, términos de titularidad, palabras vetadas ni la fórmula excluida.
   Una vía sin `anchura_legal` no se escribe.
8. **Sin LLM**, sin red nueva, sin port ni proveedor nuevos (`LegalWidthCatalogPort` y
   `CuratedLegalWidthCatalog` sin cambios; `publicar-vias` gana `--curated-vias`).

## Alternativas descartadas

- **Campo en `vias_pecuarias/<ine>.geojson`**: duplica el dato en cada trozo (también astillas), y el
  publicador por municipio, el kit de campo y QField tendrían que leer `curated/` o ampliar listas blancas.
- **Fichero propio `anchuras_vias.json`**: tercera clave de unión y tercera carga para la misma vía.
- **`metodo` `via_por_cd_vp@2`**: el visor de #405 dejaría de ofrecer la ficha sin cambiar nada de la unión.
- **Leer el `CD_MUNI` de `CD_VP[:5]`**: patrón observado (ADR 0085); aquí la caché da el dato.
- **Mostrar el máximo del art. 4**: el fundador lo descartó para el visor.

## Consecuencias

- **Migración de consumidores**: #405 (ficha de la vía) y #409 (modo recorrer) pasan a mostrar
  `via.anchura_legal.texto` en historias hijas del diseñador; si falta la clave o el `resultado` no es uno de
  los cerrados, siguen con «Anchura legal: sin dato.» de `config.js`. Hasta entonces el visor no cambia
  (`validarVias` y `fichaVia` siguen igual; lo comprueba el CA10 de #469).
- Con las fixtures y con la descarga del 2026-12-01 salen 14 vías `con_cifra`, 1 `sin_anchura_en_orden`
  (Vereda de las Asperillas, tramo 2) y 52 `sin_dato`: las 15 casadas de Chinchón (9), Villaconejos (2) y
  Villarejo de Salvanés (4). Colmenar de Oreja y el resto, «sin dato». Nombres que la orden escribe distinto de
  la IDEM siguen sin casar (ADR 0073).
- Curar una orden nueva cambia `vias.json` al volver a publicar; un `anchuras.json` roto bloquea la
  publicación de todas las vías.
- Un texto nuevo o cambiado exige el visto bueno del fundador y renovar la marca.
- `test_historia_404` amplía su lista de claves de vía con `anchura_legal` (CA5) y quita la anchura antes de
  comprobar que las únicas fechas del fichero son las de descarga (CA8): las fechas de las órdenes son citas.
