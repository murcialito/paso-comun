# 0141. BOCM histórico 1983–2008: descarga de los boletines completos con un limitador único, enlaces de la página, `pypdf` en el adapter y hallazgos como metadatos en `curated/`

- Estado: aceptado
- Fecha: 2026-12-14
- Historia: #807

## Contexto

Entre el 2026-12-11 y el 2026-12-14 un script de sesión leyó unos 10.700 boletines completos del BOCM de 1983–2008 (PDF del boletín entero, capa de OCR) en busca de actos sobre vías pecuarias de los 7 municipios del piloto. `adapters/bocm/` (ADR 0009) solo cubre desde 2009. La caché quedó en `data/raw/bocm_historico/`; los PDF, en el archivo del fundador. El BOCM no publica condiciones de reutilización (ADR 0060; el ADR 0137 solo admite el texto de disposiciones generales).

`robots.txt` de `www.bocm.es`, leído el 2026-12-14 (sha256 `c56f161d4a30b056c518e637c73c239c5d4651ec57830f2f5e47d27ddf58948e`): un único grupo `User-agent: *` con `Crawl-delay: 10` y `Disallow: /boletin/CM_Boletin_BOCM/`, el directorio de esos PDF. No prohíbe el índice `search-number-year` ni las páginas de boletín. El script respetó el `Crawl-delay`, no el `Disallow`.

## Decisión

1. **Canal interno nuevo**, documentado en `REGISTRY.md`: índice por año, página de cada boletín, PDF del boletín completo. Texto y PDF son `INTERNAL_ONLY`; nada se redistribuye.
2. **Robots (decisión del fundador, 2026-12-14, opción C en la issue #807).** Se descarga del directorio con `Disallow`, respetando `Crawl-delay: 10`, una sola petición a la vez y con un User-Agent identificable (`paso-comun/0.1 (+https://pasocomun.org/)`). Si el BOCM pide que se pare, se para y se enmienda este ADR.
3. **Un único limitador por proceso**, dentro del adapter (`BocmHistoricSite`): 10 s entre el fin de una petición y el inicio de la siguiente (la marca se pone también si falla), reintentos (3 intentos, 60 s de pausa, salvo 404) que pasan por el mismo limitador, sin hilos ni procesos. Reloj, `sleep` y getter inyectados.
4. **Enlaces de la página como método principal.** La URL de cada PDF y el número de partes salen de la página del boletín (la parte J es el enlace J, `<slug>-pJ`); los nombres adivinados (número con y sin ceros, `.pdf`/`.PDF`) solo si la página no trae enlaces. Índice y páginas se cachean crudos con su procedencia.
5. **Reanudación sobre la disposición heredada**, sin migrarla: una parte está leída si tiene `.procedencia.json`; un boletín está hecho si está en `recorrido/hechos.txt`, que solo se escribe cuando están todas sus partes; los fallos se leen de `recorrido/fallos*.txt` y se escriben en `fallos.txt`; un fallo es vigente si su boletín no está hecho y su parte no tiene procedencia. Nunca se sobrescribe un fichero. `coincidencias.jsonl` (lleva texto) no se usa. El slug del boletín se conserva tal cual: el BOCM usa también `supl-0`.
6. **`pypdf` como lector de texto**, solo en `adapters/bocm_historico/` (contrato de `import-linter`), `>=7.3,<8`. BSD-3-Clause, Python puro, sin dependencias en Python ≥ 3.11, lee CMaps, flujos de objetos y xref comprimidos, y es el que produjo la caché existente. Descartados: PyMuPDF (AGPL), poppler/`pdftotext` (binario GPL fuera de Python), `pdfminer.six` (más pesado, sin ventaja para una capa de OCR) y extender el lector propio de `cartografia_historica`, que solo saca imágenes. No se cambian los límites de `pypdf`: un PDF que los rebasa queda ilegible. La procedencia anota `extractor` (`pypdf <versión>`) en lo nuevo; no se reextrae lo heredado.
7. **Criba local y sin texto**: `candidatas.jsonl` en `data/derived/` con referencias y etiquetas de listas cerradas, no texto.
8. **Hallazgos como metadatos** en `curated/bocm_historico/hallazgos.json` (`bocm_hallazgos@1`, decisión del fundador del 2026-12-14): parte, página, URL, INE, acto y organismo de listas cerradas, nombre de la vía (nulo solo en `informe_sin_vias_clasificadas`). Sin texto, sin fecha duplicada (sale del slug), sin particulares; lo edita una persona y lo fusiona el fundador. CI valida su formato (`--solo-formato`) si el fichero existe.
9. **«No localizado» no es «no existe»**: «no localizado en el BOCM 1983–2008 (N boletines leídos, M no legibles)».
10. **Sin efecto en lo publicado**: nada entra en `estado_juridico.json`, `site/` ni las fichas. Los amojonamientos y la referencia a la orden de clasificación se evalúan en una historia hija tras la revisión del fundador.

### Enmienda (historia #810, 2026-12-14): hallazgos revisados en las fichas

Decisiones del fundador: la revisión se marca en `curated/bocm_historico/revisados.json` (`bocm_revisados@1`: id y huella sha256 de los campos del hallazgo en el momento de revisarlo; lo escribe una sesión solo cuando el fundador lo pide en el chat y lo fusiona él); en las fichas entran solo los de acto `amojonamiento` y `referencia_clasificacion`.

- Un hallazgo cambiado deja de casar con su huella: la revisión caduca y `bocm-historico-validar` falla (también con `--solo-formato`).
- `estado_juridico.json` puede citar un hallazgo como disposición `{"id": "bh-NNN", "origen": "bocm_historico", "fecha_descarga", "licencia"}`; boletín, fecha (la del slug), página y URL salen del hallazgo. Lo citan `amojonamiento` y `referencia_clasificacion` (consta una referencia a la orden, sin haberla leído), sin `fecha`. Solo se acepta si está revisado, con huella vigente, de acto admitido y del INE del fichero; si no, el municipio falla entero (ADR 0088 §5). El estado lo calcula el mecanismo de siempre: el amojonamiento no lo cambia; la referencia a la orden NO es una clasificación (decisión del fundador, 2026-12-14): si la vía no tiene otra evidencia más fuerte, su estado es `referencia_clasificacion_bocm` («Consta en el BOCM una referencia a una orden de clasificación; la orden no se ha leído», el más débil antes de `sin_datos`, con su marca de aprobación propia, puesta con el visto bueno del fundador del 2026-12-14); si ya tiene un estado más fuerte, la referencia solo añade la cita.
- La ficha publica solo la cita (tipo, fecha, página, URL) con una plantilla propia que aclara que el boletín solo anuncia el acto; lleva su marca de aprobación (`LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION`, aprobada por el fundador en la sesión local del 2026-12-14: sin ella no se publica nada del BOCM histórico). El `.procedencia.json` lista el boletín con URL, fecha de descarga y licencia literal, y el bloque gana `textos_bocm_historico` solo si hay alguna cita.
- Ocupaciones temporales, planeamiento e informes «sin vías clasificadas» no entran en ninguna ficha, ni se muestra «no localizado» como dato de la vía.

## Consecuencias

- Coste cero; una dependencia nueva sin coste (`pypdf`), confinada al adapter.
- Un recorrido entero de un año cuesta horas (10 s por petición, dos o más por boletín); se reanuda sin repetir.
- El proyecto descarga de una ruta que `robots.txt` prohíbe, por decisión expresa del fundador; queda documentado aquí y en `REGISTRY.md`.
- Las partes adicionales de los boletines leídos en el recorrido de 2026-12 sin reintento no se buscaron; con este comando solo se buscan en los boletines que aún no están hechos.
- Un fichero a medio escribir por un corte (PDF o texto sin procedencia) no se sobrescribe: la parte queda con fallo `otro` y `bocm-historico-estado` señala el texto sin procedencia; se resuelve a mano.
