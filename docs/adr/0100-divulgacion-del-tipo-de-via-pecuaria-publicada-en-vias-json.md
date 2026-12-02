# ADR 0100 — Divulgación del tipo de vía pecuaria publicada en `vias.json`

- Estado: propuesto
- Fecha: 2026-12-02
- Historias: #522 (hija de #521; consumidor: #524)
- Extiende: ADR 0060 (catálogo de citas normativas), ADR 0083 (vía como objeto), ADR 0085 (frases del art. 4), ADR 0093 (dato público por vía en `vias.json`)

## Contexto

La ficha de la vía del visor (#524) quiere explicar qué significa el tipo de cada vía (cañada, cordel,
vereda, colada, lugares asociados) con fuente citada. `vias.json` ya lleva `tipo` (el `DS_TIPO` de la IDEM)
y la anchura legal por orden (ADR 0093). El art. 4 de la Ley 3/1995 está en el catálogo normativo
(`ley-3-1995-art-04`, ADR 0060) y el dossier ya cita sus líneas literales (ADR 0085, `LAW_PHRASES`).

## Decisión

1. **Dónde**: campo `divulgacion_tipo` = {`tipo`, `texto`, `fuente`: {`norma`, `articulo`, `url`}} en cada
   vía de `site/datos/vias.json`, que escribe `publicar-vias`. Misma razón que ADR 0093 §1. `metodo` sigue
   en `via_por_cd_vp@1` (clave aditiva). Método del bloque: `divulgacion_tipo_via@1`.
2. **Clases cerradas** por `DS_TIPO` (los 9 de ADR 0029): `canada`, `cordel`, `vereda`, `colada`,
   `colada_abrevadero`, `lugar_asociado` (los cuatro anejos) y `sin_dato` (ausente o desconocido: no se
   infiere y no falla; `tipo` y `fuente` van a `null`). La tabla `TYPE_CLASS_BY_DS_TIPO` cubre exactamente
   `LIVESTOCK_TRAIL_TYPE_ROLE` (un test lo exige: un `DS_TIPO` nuevo obliga a darle clase y texto).
3. **Textos**: `domain/published_type_text.py`, una sola función de redacción (`render_type_text`) y marca
   `PUBLISHED_TYPE_TEXT_VALIDATION` (aprobación del fundador del 2026-12-02 en
   https://github.com/murcialito/paso-comun/issues/522#issuecomment-7357413629, los siete textos tal cual)
   con la huella de todas las plantillas (`PUBLISHED_TYPE_TEXTS`); sin marca o con otra huella
   `publicar-vias` falla entero. Las cifras van fijas en el texto y se atan a la línea literal del art. 4
   del catálogo: cada línea de `LAW_PHRASES` (cañada, cordel, vereda) debe estar entera en el texto
   consolidado y su cifra en metros debe ser la única cifra del texto aprobado de su clase. El texto dice
   que es el máximo del tipo y no la anchura de la vía, que fija su orden. Sin «real» (la IDEM dice
   `Cañada`). **Varas castellanas: opción A del fundador** — no se publican; pasan a la página de
   divulgación (#520) cuando haya una cita primaria transcrita (las fuentes que lo dirían son PDF
   escaneados que no se han podido leer; lección 0021). Ningún texto publicado contiene «vara».
4. **Todo o nada**: catálogo ausente o no válido, cita ausente, línea literal que falta o cifra que no
   casa, o textos sin aprobar hacen fallar `publicar-vias` (`ERROR: divulgación del tipo: <motivo>; no se
   ha publicado nada`) sin escribir `vias.json` ni su procedencia.
5. **Procedencia**: el `.procedencia.json` gana el bloque `divulgacion_tipo` (`metodo`, `textos` con la
   marca y `cita` = `citation_payload` de la cita del catálogo: id, norma, identificador del BOE,
   artículo, fechas, texto literal, `texto_sha256`, URL, fecha de consulta, licencia, versión).
6. **Última barrera** en el sink: listas blancas cerradas (`TYPE_TEXT_KEYS`, `TYPE_SOURCE_KEYS`,
   `TYPE_TEXT_SIDECAR_KEYS`), texto igual al de su clase (también contra una entidad fabricada con
   `object.__new__`), clase coherente con el `tipo` de la vía, fuente igual a la cita del catálogo y
   ninguna referencia, localizador, término de titularidad ni palabra vetada.
7. Sin LLM, sin red, sin port ni proveedor nuevos (`NormativeCatalogSource` y
   `CuratedNormativeCatalogFile` sin cambios; `publicar-vias` gana `--curated-normativa`, por defecto
   `curated/normativa`).

## Alternativas descartadas

- **Un fichero de textos por tipo aparte** (`tipos.json`): el visor tendría otra carga y otra unión por
  `tipo`; con 67 vías la repetición en `vias.json` es despreciable y la vía queda autosuficiente.
- **Generar el texto desde el literal del catálogo en tiempo de publicación**: el texto público cambiaría
  si cambia el catálogo sin nuevo visto bueno; se prefiere texto fijo con huella y comprobación de
  coherencia con el literal.
- **«sin dato» que falla**: un tipo desconocido ya lo para ADR 0029 en la carga de la capa; aquí no hay
  asociación que dependa del tipo y CA2 pide publicar «sin dato».
- **Varas sin cita primaria**: lección 0021.

## Consecuencias

- La ficha de la vía puede explicar el tipo sin redactar nada; lo pinta #524. Hasta entonces el visor no
  cambia (`validarVias` ignora la clave).
- Recuentos con las fixtures del 2026-12-02 (los mismos en `site/datos/vias.json` del repo): canada=7,
  cordel=6, vereda=26, colada=12, colada_abrevadero=1, lugar_asociado=15, sin_dato=0 (67 vías).
- Un cambio en el catálogo que quite o reescriba una línea del art. 4 bloquea `publicar-vias` hasta revisar
  el texto; un texto nuevo exige visto bueno y marca nueva.
- La fecha de consulta del catálogo entra en la procedencia de `vias.json`; `test_historia_404` (CA5 claves,
  CA8 «únicas fechas») y `test_historia_469` (`_strip` de CA10) quitan `divulgacion_tipo` antes de comparar.
