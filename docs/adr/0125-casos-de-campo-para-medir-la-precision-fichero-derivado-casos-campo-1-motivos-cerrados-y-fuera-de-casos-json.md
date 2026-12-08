# ADR 0125 — Casos de campo para medir la precisión: fichero derivado `casos_campo@1`, motivos cerrados y fuera de `casos.json`

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-08
- Historias: #547 (feature #539, épica #5). Consumidores: #548 (precisión) y #549 (congelación v2).
- Desarrolla el ADR 0123 (§8 y consecuencias: «#547 usa resultado y mes de las vigentes»); aplica los ADR 0038, 0047, 0048, 0068 y el de #513 (0107).
- Numeración: 0125 (0124 lo reserva el diseño de #403). En otras issues, «el ADR de #547».

## Contexto
Las revisoras registran si pudieron comprobar en el terreno un tramo de indicio o un candidato a corte (ADR 0123). El fundador decidió en #539 (2026-12-02) usar esas comprobaciones para medir la precisión del piloto. Son circulares: solo existen en tramos que señaló el propio sistema, así que miden la precisión y nunca la cobertura. `docs/validacion/casos.json` está congelado (`validacion-v1`) y es el conjunto independiente de cobertura.

## Decisión
1. **Fichero derivado y reproducible** `curated/validacion/campo/<ine>.json`, formato `casos_campo@1`, uno por municipio con comprobaciones de campo. Lo genera `casos-campo` desde `curated/campo/`, las revisiones de `curated/indicios/` y `curated/candidatos/`, el publicado (`site/datos/discrepancias/`) y el informe interno de candidatos. Fija la foto (huella y geometría) sobre la que mide #548 y la que congela #549. Se versiona bajo la guardia de `curated/**` (lo fusiona el fundador). Sin comprobaciones en un municipio no hay fichero. El comando se niega en CI.
2. **No se funden con `casos.json`** ni entran en su `fuente_tipo`: distinto origen (el propio sistema), distinto uso (precisión) y distinto ciclo (cambian con cada revisión). El fichero lleva `uso: "precision"` y toda salida que lo use declara la circularidad.
3. **Etiquetas**: `positivo` = estado efectivo `approved` (tabla `resolve_reviews`) con al menos una comprobación vigente `comprobado_en_campo`; `negativo` = `rejected` con lo mismo. `comprobado_en_campo` y `no_comprobable` vigentes a la vez: manda `comprobado_en_campo` (ADR 0123 §8).
4. **Motivos cerrados por elemento**, en este orden de prioridad: `en_disputa`, `revision_caducada`, `pendiente_segunda_revision`, `sin_revision`, `sin_geometria_lineal`, `geometria_no_publicable`, `no_comprobable`, `sin_campo` (solo comprobaciones caducadas), `sin_comprobar` (ninguna). Los dos de geometría se miran en todo aprobado o rechazado, tenga o no campo: un elemento que nunca podrá ser caso lo dice antes de pedir una visita. **Por comprobación**: `campo_caducado`, `campo_huerfano`. Al fichero solo van recuentos; los ids de los excluidos solo salen en consola. Un elemento sin revisión decisiva y sin comprobaciones no se cuenta.
5. **Contenido de un caso** (lista blanca): colección, id, geometría `MultiLineString` en EPSG:25830 a 0,1 m, `etiqueta`, `resultado`, `mes` (último mes vigente `comprobado_en_campo`), `rol` y `huella_sha256`. Nunca alias, nota, foto, día, `registrado_en`, `registro_id`, referencia catastral, titularidad ni polígono de parcela. Esquema propio con claves cerradas a todos los niveles, sin claves duplicadas, barrera de `archive_text_problem` y sin `@` en toda cadena salvo el valor de `formato`, tope de 2.000.000 bytes, casos ordenados por (colección, id) y `resumen` que cuadra.
6. **`rol`**: `revisora` si el estado lo fija una revisión simple o doble, `desempate` si lo fija el desempate. Nunca el alias.
7. **Geometría publicable**: indicio = la feature publicada (ya pública), proyectada a EPSG:25830; solo polígonos → `sin_geometria_lineal`. Candidato = su tramo solo si el trazado A está en `REDISTRIBUTABLE_SOURCES` y el municipio en `CANDIDATE_PUBLISHABLE_MUNICIPALITIES` (ADR 0048 §6 y §7); si no, `geometria_no_publicable`.
8. **Caducidad**: un caso cuyo elemento ya no existe o cuya huella cambió es `caso_caducado` y no se usa (`stale_field_cases`).
9. **Mínimo** para dar una cifra de precisión por municipio: `FIELD_CASE_MIN_EVALUABLE` = 10 casos (positivos + negativos); por debajo, «no calculable» con el recuento (lo aplica #548).
10. **Frase de positivos** en la salida: «Revisado a mano y comprobado sobre el terreno. No dice que el camino sea público.» (`FIELD_CASE_POSITIVE_TEXT`), con marca `FIELD_CASE_TEXT_VALIDATION`; sin marca vigente solo el valor cerrado. No entra en el fichero ni acompaña a los negativos.
11. **Hexagonal**: dominio `field_case.py`, `field_case_texts.py`; ports `FieldCaseSource`, `FieldCaseSink`, `MetricProjection`; adapters `validation_cases/casos_campo_schema.py`, `validation_cases/casos_campo_json.py`, `published_layers/projection.py` (`PyprojMetricProjection`); caso de uso `derive_field_cases.py`; composición en `cli/main.py`. Sin dependencias nuevas.

## Consecuencias
- Coste 0 €: un fichero JSON pequeño por municipio en git.
- Cada importación de campo o de revisiones exige regenerar con `casos-campo`; `--comprobar` lo detecta.
- Republicar indicios o regenerar candidatos con cambios sustantivos caduca casos (§8) y comprobaciones (ADR 0123).
- Los negativos de candidatos rechazados con geometría publicable dejan en git público el tramo de un candidato que no se publica en el visor; solo en municipios que ya publican candidatos y con trazados redistribuibles (§7).
- #548 lee `FieldCaseSource` y aplica §9; #549 congela estos ficheros junto a `casos.json` sin fundirlos.

## Alternativas descartadas
- Añadir los casos a `casos.json`: rompe la congelación `validacion-v1` y mezcla cobertura con precisión.
- Leer `curated/campo/` directamente en #548 sin fichero derivado: no hay foto que congelar ni revisar en una PR.
- Contar `no_comprobable` como «no evaluable» dentro de los casos: lo excluye el fundador (#539).
- Publicar el alias o el modo exacto con alias: la revisión es pública por id, no por persona.
- Copiar la geometría de cualquier candidato: publicaría trazados de Catastro sin transformar (ADR 0041).
- La frase propuesta en el diseño, «Confirmado sobre el terreno: el paso no se puede usar hoy. No dice que el camino sea público.»: con un indicio aprobado decía más de lo que se comprobó.

## Valores decididos por el fundador (2026-12-08, [#547](https://github.com/murcialito/paso-comun/issues/547#issuecomment-7514110524))
Cambiarlos es tocar una constante y anotarlo aquí.
- `FIELD_CASE_MIN_EVALUABLE` = 10.
- `no_comprobable` fuera de los casos, con su motivo.
- La frase de los positivos (§10), común a indicios y candidatos, con su marca de esa fecha.
- Los valores de `rol` (`revisora` | `desempate`).
- §7 para candidatos: solo geometría de trazados redistribuibles en municipios publicables. Ampliarlo a candidatos rechazados o aprobados de municipios aún no publicables queda para cuando haya casos reales y lo decida el fundador.
- Si `sin_campo` y `sin_comprobar` resultan indistinguibles en la práctica, se funden en `sin_comprobar` y se anota aquí.
