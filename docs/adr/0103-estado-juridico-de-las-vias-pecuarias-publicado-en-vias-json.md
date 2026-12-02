# ADR 0103 — Estado jurídico de las vías pecuarias publicado en `vias.json`

- Estado: propuesto
- Fecha: 2026-12-02 (diseño e implementación)
- Historias: #523 (hija de #521; consumidor: #524)
- Extiende: ADR 0082 (estado jurídico curado), ADR 0088 (estado jurídico en la ficha de los indicios), ADR 0093 (anchura legal en `vias.json`)
- Numeración: el diseño decía «el siguiente libre» (entonces 0096); al crear el fichero las PR abiertas #496, #505 y #507 traían el 0096, el 0097 y el 0098 (y `main` ya tenía otro 0097), así que se creó como 0099; al fusionar `main` el 0099 ya era el de la moderación de avisos (#426) y el 0100 el de #522, y las PR abiertas #550, #554 y #557 traían el 0100, el 0101 y el 0102, así que es el 0103.

## Contexto

El estado jurídico curado de las vías pecuarias (ADR 0082) solo se publica en la ficha de los indicios
(ADR 0088), con textos aprobados por el fundador. La ficha de la vía del visor (#405, #524) necesita el de
cada vía, también de las que no tienen indicio. `vias.json` ya lleva otro dato curado por tramo de la IDEM,
la anchura legal (ADR 0093), con la misma clave de asociación.

## Decisión

1. **Dónde**: campo `estado_juridico` en cada vía de `site/datos/vias.json`, que escribe `publicar-vias`.
   Misma razón que ADR 0093 §1: la unidad del dato curado es el tramo de la IDEM (`CD_VP` + `CD_MUNI`), que
   es la vía de `vias.json`. `metodo` sigue en `via_por_cd_vp@1` (clave aditiva).
2. **Forma**: la de ADR 0088 §1, una lista de `{via, estado, texto, actos: [{tipo, fecha, cita, url}]}`.
   Una vía de `vias.json` tiene siempre exactamente un elemento (un tramo, un estado); se publica como
   lista para que el visor use un único renderizador en la ficha de la vía y en la de los indicios.
3. **Asociación**: la de ADR 0082 §5 por el `CD_MUNI` del tramo (`idem_municipality_code`), reutilizando
   `legal_status_unit` (`route_legal_statuses` en `domain/published_legal_status.py`). Fuera del ámbito
   o dentro sin `estado_juridico.json`, `sin_datos` sin clasificar el tipo (como la anchura sin orden,
   ADR 0093 §2, y la divulgación del tipo, ADR 0100: un `DS_TIPO` desconocido solo falla en un municipio
   con fichero). Sin pareja exacta, `sin_datos`. **Un anejo sale
   `sin_datos`** (en los indicios no aporta elemento; aquí la vía está en la ficha y debe decir algo).
   Método `estado_juridico_por_tramo_idem@1`.
4. **Textos**: los de ADR 0088 §4, sin cambios (`LEGAL_STATUS_TEXT_VALIDATION`, misma huella
   `37a59147…`). `publicar-vias` comprueba la huella antes de leer nada (`check_published_legal_status_texts`).
5. **Todo o nada**: se leen los `estado_juridico.json` de los 7 municipios del ámbito; uno no válido, un
   estado sin texto aprobado, un conflicto de tramo, un `DS_TIPO` desconocido en un tramo del ámbito con
   `estado_juridico.json` o una
   huella de textos distinta hacen fallar `publicar-vias` entero (`ERROR <ine>: estado jurídico: <motivo>;
   no se ha publicado nada`, o `ERROR: estado jurídico: …` si fallan los textos), sin repetir el valor. La
   anchura se comprueba antes: un fallo de anchura se informa antes que uno de estado.
6. **Procedencia**: el `.procedencia.json` gana el bloque `estado_juridico` (`metodo`, `textos`, `uso`,
   `municipios_con_fichero`, `disposiciones`), con las disposiciones citadas como en ADR 0088 §6 (boletín,
   cita, origen, URL, fecha de descarga, licencia literal). Solo datos de cita. Con todas las vías
   `sin_datos`, `disposiciones` es `[]` y el bloque sale igual.
7. **Última barrera** en el sink: `check_published_legal_status` por elemento, listas blancas cerradas del
   elemento, del acto, del bloque de procedencia y de cada disposición, y ninguna referencia, localizador,
   término de titularidad ni palabra vetada (`_check_public_text`, compartido con la anchura y etiquetado
   por bloque). Sin LLM y sin red.

## Alternativas descartadas

- **Un objeto en vez de una lista**: más simple hoy, pero obliga al visor a dos formas del mismo dato.
- **Leer la capa derivada de piezas (como ADR 0088 §2)**: `vias.json` ya tiene el `CD_MUNI` de la caché
  cruda (ADR 0093 §2); una tercera lectura no aporta nada.
- **Omitir el anejo (como en los indicios)**: la ficha de la vía quedaría sin estado y el visor tendría
  que inventar el «sin datos».
- **Leer solo los municipios con alguna vía**: un fichero curado roto pasaría inadvertido hasta que una
  vía lo usara (mismo criterio que ADR 0093 §5).

## Consecuencias

- La ficha de la vía puede decir «Vía deslindada (resolución de …)» o «Sin datos de estado jurídico»
  sin recalcular nada; lo pinta #524. Hasta entonces el visor no cambia (`validarVias` ignora la clave).
- Recuentos con el dato curado del 2026-12-02 y la caché de las fixtures de #36 (67 vías): `deslindada` 2
  («Vereda del Cañuelo» y «Vereda de San José», 28180), `deslinde_sin_tramo_asignado` 2 (los dos tramos
  de «Vereda de las Asperillas», 28180), `antecedente_sin_deslinde_aprobado` 1 («Vereda de la Mesa», 28043),
  `deslinde_en_tramitacion` 0, `clasificada_sin_deslinde_localizado` 0, `sin_datos` 62. Municipios con
  fichero: 28043 y 28180. Disposiciones citadas: 8 (5 del BOCM, 2 del BOE y 1 del BOPM).
- Curar un estado nuevo cambia `vias.json` al volver a publicar; un `estado_juridico.json` roto de
  cualquier municipio del ámbito bloquea la publicación de todas las vías.
- Un texto nuevo (p. ej. un deslinde sin tramo sin resolución) exige el visto bueno del fundador y renovar
  la marca, ahora con dos consumidores (indicios y `vias.json`).
- `test_historia_404` y `test_historia_469` quitan `estado_juridico` antes de comparar claves y fechas.
