# ADR 0104 — Publicación de los indicios de franja aprobados: capa `franjas`, pieza entera, puerta de licencia de SIGPAC y lectura transformada de Catastro

- Estado: aceptada (visto bueno del fundador en https://github.com/murcialito/paso-comun/issues/538#issuecomment-7357485513)
- Fecha: 2026-12-02 (diseño del arquitecto); 2026-12-03 (implementación, historia #538)
- Historias: hija de #245 (feature #200); revisión en #534 y su ADR (0101); #446 añade `parcela_en_franja`. Aplica los ADR 0041, 0044, 0048, 0069, 0071, 0083 y 0090.

## Contexto
El fundador decidió en #200 publicar solo el tramo a verificar de la franja, sin geometría ni uso del recinto, tras revisión humana, y SIGPAC solo si su licencia lo permite (hoy `sin resolver`, #546). Las señales miden la pieza entera de la vía en el municipio.

## Decisión
1. Capa propia `franjas` en el índice (`INDEXED_LAYER_IDS`, fuera de `PUBLISHED_LAYERS`), una feature por pieza con alguna señal aprobada y vigente; geometría = la pieza de la IDEM, serializada con `shape_to_geojson`, la misma función que escribe `vias_pecuarias` (los bytes coinciden).
2. Id público `sha256("franja_publica@1|<ine>|<pieza>")[:16]`, solo con datos públicos.
3. Ficha con textos aprobados (`STRIP_INDICIO_TEXT_VALIDATION`, en `domain/published_strip_texts.py`) y, por señal, confianza en palabras, evidencia como porcentaje de la franja (half-up; «menos del 1 %» si sale 0), cita y atribución de su fuente y modalidad de revisión. Aviso fijo de que la medida es media de la pieza. El texto canónico incluye también los textos ya aprobados que se reutilizan (aviso de #16, cita y atribución de Catastro, frases de modalidad de #244).
4. Contrato `StripSignalSpec` con puerta de publicación (`publication_gate`): lectura transformada (Catastro, ADR 0041) o confirmación de licencia (`SIGPAC_REDISTRIBUTION_CONFIRMATION`, hoy `None`) más procedencia `publicable`; y `evidence_template`/`citation`. Una señal es publicable con la puerta abierta **y** texto de evidencia aprobado (`parcela_en_franja` lo recibirá en #446). Con la puerta cerrada no se lee el fichero de esa señal y sus revisiones solo se cuentan.
5. Todo o nada por ejecución; un municipio sin aprobados retira su fichero anterior (y su procedencia) y el índice se reconstruye.
6. El kit de campo y QField no leen la capa.

### Decisiones de producto revisadas con el fundador
- Textos de la tabla del §3 del diseño: aprobados el 2026-12-02 (comentario citado arriba).
- Evidencia de Catastro como porcentaje de franja, sin anchuras en metros (#535).
- Retirar el fichero de un municipio que se queda sin aprobados.

## Notas de implementación
- `domain/published_strip_texts.py` (nuevo, no previsto en el diseño) guarda los textos y la marca para que `strip_signals` cite las plantillas sin un ciclo de imports; `published_strip` los reexporta.
- El port devuelve `(publicados, retirados)` en vez de solo los publicados: el CLI necesita saber qué municipios tenían fichero para decir `retirado`.
- La capa derivada de vías pecuarias se lee en modo estricto (`GeoJsonLivestockTrailPiecesReader(strict=True)`): lista blanca de propiedades y ninguna forma de referencia catastral o localizador (CA3). Los demás comandos siguen con el lector tolerante.
- El caso de uso reutiliza el listado de #534 (`ListStripReviewsUseCase`) con solo las señales publicables y un filtro de revisiones, así la correspondencia con la capa y la tabla de resolución son las mismas.
- Umbrales en la procedencia (`validados: false`): los de `width_signal` y las bandas de `confidence_level`.

## Consecuencias
- Encender SIGPAC es una PR del fundador que fija la confirmación, anota `redistribucion: publicable` y la URL en REGISTRY.md (un test lo exige) y cambia la marca que escriben #239/#241. Si la atribución que exija la confirmación (#546) difiere de `ATRIBUCION_SIGPAC`, cambia la huella y hace falta otro visto bueno.
- #446 solo añade su texto de evidencia, su lector y la sección de #467.
- El visor no pinta la capa hasta otra historia (valida el índice con ella, CA9).

## Alternativas descartadas
- Tramos sobre el eje (#458): atribuirían a un tramo lo medido en la pieza.
- Bloque dentro de `vias_pecuarias` o de `candidatos`: dos comandos escribiendo el mismo fichero, u otra revisión y otra huella.
- Anchuras en metros de #243: mal escaladas (#535) y más cerca de un atributo de parcela.
- Leer la licencia de SIGPAC de REGISTRY.md en tiempo de ejecución: un Markdown no es una entrada validada; la constante con test es explícita.
