# ADR 0105: Competencia por fuente del trazado y catálogo curado de destinatarios de los informes

Fecha: 2026-12-05 · Estado: aceptado · Historia #568 (feature #509)

## Contexto
La feature #509 reúne los tramos aprobados en informes por (destinatario, municipio) para
presentarlos a la administración competente (decisiones del fundador del 2026-12-03 y
2026-12-05: destinos municipales y otras entidades, comprobación de campo no obligatoria).
Hoy el dossier es por tramo (ADR 0061/0070) y no hay concepto de destinatario. La competencia
no puede salir de un juicio sobre el caso ni de un valor por defecto: el sistema solo señala
indicios y debe poder explicar por qué un tramo va a quien va.

## Decisión
1. **Área de competencia cerrada** (`CompetenceArea`): `vias_pecuarias`, `dominio_publico_hidraulico`,
   `montes_utilidad_publica`, `caminos_municipales`. Las dos intermedias quedan modeladas sin uso
   hasta que haya tramos de esas fuentes.
2. **Fuente → área, tabla cerrada** (`SOURCE_COMPETENCE`): vía pecuaria oficial → `vias_pecuarias`;
   Catastro VT, planimetrías, MTN50 y minutas → `caminos_municipales`; red del IGN → no decide
   (describe el estado actual). Una fuente que no está en la tabla hace fallar la resolución
   (`fuente_sin_competencia_definida`); añadir una exige enmendar este ADR.
3. **Fuentes de un tramo** = la del sujeto del candidato más las de trazado que «aparecen» en su
   tabla de convergencia (ADR 0054/0057). Nunca las ortofotos.
4. **Prioridad cerrada**: `vias_pecuarias` > `dominio_publico_hidraulico` > `montes_utilidad_publica`
   > `caminos_municipales`. Los regímenes demaniales especiales de competencia supramunicipal van
   antes que el general municipal. El resultado guarda la fuente que decidió (la menor, en orden
   `sorted()`, de las que dan el área ganadora) y las fuentes consideradas.
5. **Copia informativa**: cuando el área no es `caminos_municipales`, el ayuntamiento del municipio
   del tramo va en copia (decisión del fundador para vías pecuarias; extendida por coherencia a
   DPH y montes, revisable cuando existan esos tramos). El destinatario de la copia debe ser un
   `ayuntamiento` (`copia_no_es_ayuntamiento` si no).
6. **Catálogo curado** `curated/informes/destinatarios.json` (`destinatarios@1`, bajo la guardia de
   `curated/**`): cada destinatario con id, tipo (`ayuntamiento` | `entidad`), nombre institucional,
   órgano y unidad opcionales, áreas, municipios de su ámbito y procedencia (URL, fecha de consulta,
   licencia). Añadir una entidad o un municipio es editar el fichero, no el código. Lista blanca de
   claves; sin correos, teléfonos, direcciones, personas, titularidad ni referencias catastrales; el
   lector rechaza el fichero entero sin repetir valores.
7. **Resolución sin elección arbitraria**: cero destinatarios para (área, municipio) → `sin_destinatario`;
   más de uno → `destinatario_ambiguo`. Nunca el mismo destinatario como principal y copia.
8. Dominio puro (`domain/report_recipient.py`), port `RecipientCatalogSource`, adapter
   `adapters/curated_recipients/`; sin red, sin LLM, sin proveedor nuevo. El patrón de teléfono
   de `dossier_checks` pasa a público (`PHONE_RE`, mismo valor) para reutilizarlo sin copiarlo.

## Consecuencias
- Un informe siempre puede explicar su destinatario: área, fuente decisiva y fuentes consideradas.
- Un candidato cuyo sujeto es Catastro pero coincide con la vía pecuaria va a la Comunidad de Madrid,
  con copia al ayuntamiento.
- Una fuente nueva (p. ej. el «camino vecinal» del MTN de #491 si llega como `SourceKind` propia)
  no produce informes hasta que se decida su competencia aquí.
- El catálogo es público y lo aprueba el fundador en cada cambio; los datos de contacto que pida la
  carta (#569) no van en él mientras `check_dossier` vete correos y teléfonos.
- No se cambian `SourceKind`, `CutCandidate` ni la convergencia; #570 construye las fuentes del tramo
  y #571 instancia el adapter.
- Procedencia del catálogo real (consultado el 2026-12-05): ninguna de las páginas declara una
  licencia de reutilización, y se anota «sin licencia declarada en la página (dato institucional
  público)». Para Belmonte de Tajo y Villaconejos la web municipal no se pudo leer (certificado no
  válido y sin respuesta); se cita la ficha municipal de la Comunidad de Madrid (REGISTRY.md).
