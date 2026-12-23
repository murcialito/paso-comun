# 0163. Resto de una unión por casi igualdad: el trozo de un origen absorbido que sobresale se publica como tramo propio

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-23
- Historia: #930
- Enmienda: ADR 0140 §4 y §6; precisa ADR 0133 §6 y §9 y ADR 0102 §6

## Contexto

La unión por casi igualdad (ADR 0140) publica la geometría, los km y el id del origen cuya contraparte va primero (Catastro). El otro origen puede sobresalir hasta la cota de Hausdorff (100 m), y ese trozo no salía en ninguna feature. En Villaconejos deja un hueco de unos 80 m en el mapa, justo donde un camino de Catastro recorre la vía: allí solo la red del IGN marca el indicio. Alargar la feature unida haría decir a su ficha que el tramo no aparece en Catastro donde sí aparece. **Decisión del fundador (2026-12-23, opción B)**: la unión no cambia y el resto de cada origen se publica como tramo propio si mide 50 m o más y está a más de 10 m de lo publicado, sin cambiar ningún id ni ninguna huella publicados.

Medida sobre la regeneración @4 (sin red): todas las uniones por casi igualdad del piloto son tramos sobre el mismo eje. Solo una, en 28170, deja un resto publicable (82 m de km, 72 m a más de 10 m). En 28052 y 28043 ninguna deja nada a más de 10 m.

## Decisión

1. **Resto** (`resto_union@1`, `domain/indicio_union_rest.py`, solo stdlib). En un grupo unido por casi igualdad con tramos sobre eje, los dos orígenes son trozos del mismo eje. El resto de un origen absorbido es su intervalo de km menos el de la feature unida y el de los restos ya publicados del grupo: 0, 1 o 2 trozos. Su línea es la del origen cortada en la proyección del extremo de la unión, así que linda con ella. Un trozo es candidato si algún punto suyo está a más de 10 m (`NEAR_TOLERANCE_M`) de lo publicado. Si mide ≥ 50 m (`REST_MIN_LENGTH_M`, el tramo significativo), se publica; si no, se cuenta.
2. **Feature del resto.** Es la del origen absorbido, con sus km, su línea, su rótulo de tramo ya aprobado, y su ficha, confianza, convergencia y estado jurídico de una sola fuente. Las imágenes, el recorrido, la cita del callejero y el planeamiento se calculan sobre su línea. No hay texto público nuevo.
3. **Identidad.** Id = 16 hex del sha256 de `tramo_resto@1|<tramo del origen>|<km inicio>|<km fin>`: estable y distinto de todo id `tramo_publico@1`. `indicio` = el del origen. `ids_anteriores` = los del origen salvo los que ya lleva la unión (ADR 0102 §6). Si el indicio absorbido no conserva otro tramo, el resto sale sin ids anteriores y los enlaces antiguos siguen abriendo la unión. La unión no cambia: ni id, ni `ids_anteriores`, ni geometría, ni km, ni huella, ni bloque `union`.
4. **Bloque `resto_union`** = `{"metodo": "resto_union@1", "origen": {"tramo", "indicio", "huella_sha256"}}`, con la huella del origen de `union.origenes`. Como `union`, queda fuera de la huella (ADR 0107 §2), el paquete lo quita de `propiedades`, el índice lleva `origenes` = [el propio resto, el origen], y el visor, el GPX, el kit y QField lo admiten sin exportarlo.
5. **Decisiones** (ADR 0133 §6–§8, sin reglas nuevas). Un rechazo sobre el origen absorbido, que ya seguía a la unión, sigue también a su resto: Worker, importación, reconciliación, marca pública y retirada (ADR 0153) lo leen por `origenes`. Una aprobación nunca pasa. El conflicto se resuelve como en la unión. `trasladar-revisiones` no cambia: el resto no tiene elemento anterior.
6. **Sin eje.** Una zona sin eje no tiene km donde poner un resto. Si un origen absorbido deja ≥ 50 m a más de 10 m de lo publicado, el grupo no se une y se cuenta en `pares_casi_iguales_no_unidos`. Si deja menos, se une como hoy y se cuenta como resto no publicado. En el piloto no hay ninguno.
7. **Procedencia.** Con alguna unión por casi igualdad en el municipio, `union_fuentes_contraste` pasa a `metodo: union_contraste@3`, con la regla nueva y `recuento` = el de @2 más `restos_publicados` y `restos_no_publicados`, sin ids. Si no hay ninguna (aunque haya candidatos no unidos), no cambia ni un byte. Los agregados que cuentan features (`tramos`, `callejero`, `planeamiento`) incluyen los restos.

## Consecuencias

- En el piloto aparece una feature nueva (28170). 28052 y 28043 solo cambian su `.procedencia.json` (@3 con recuentos a cero). 28013 y 28180 no cambian. Ninguna aprobación caduca.
- El mismo tramo de origen está en dos features, la unión y su resto. Un rechazo sobre él retira las dos.
- Un resto de menos de 50 m sigue sin publicarse. Se cuenta, y el hueco que deja es menor que el tramo significativo.
- Los umbrales (10 m, 50 m) son los de ADR 0140 y ADR 0091. Cambiarlos sube `resto_union@1`.
- Sin dependencias, red, LLM ni coste.

## Implementación (#930)

- Dominio: `domain/indicio_union_rest.py` (`union_rests`, `rest_feature`, `rest_stretch_id`, `uncovered_m`); `merge_contrast_sources` recibe el contexto de cada resto (`rest_contexts`) y `planned_rests` dice cuáles calcular. Constantes en `domain/indicio_union_types.py` (`REST_METHOD`, `REST_ID_METHOD`, `REST_PROPERTY`, `REST_MIN_LENGTH_M`, `UNION_SIDECAR_METHOD_V3`).
- Caso de uso: `PublishDiscrepanciesUseCase` calcula imágenes, recorrido, callejero y planeamiento de los restos sobre su línea, en una sola llamada más a cada servicio y solo si hay restos; suma sus recuentos de planeamiento.
- Backoffice (CA6 de #930): la ficha del candidato pinta un texto fijo interno si la zona de algún registro de discrepancia del paquete sigue 10 m o más allá del tramo (`zonaSuperaTramo`, metros locales). El paquete y su huella no cambian.
- La republicación del piloto va en #933.

## Alternativas descartadas

- **Unir la geometría de los orígenes** (opción A): la ficha afirmaría ausencia en Catastro donde Catastro ve camino, y cambian huella y km de las 12 uniones, con lo que caducarían sus aprobaciones.
- **Recortar el resto por distancia a la unión**: deja un hueco de 10 m entre la unión y el resto. La resta de km sobre el mismo eje es exacta y linda.
- **Reutilizar `tramo_publico@1` para el id del resto**: podría coincidir con el id de un tramo de un criterio anterior con los mismos km.
- **Heredar del origen entero la cita del callejero, el planeamiento y las imágenes**: podrían afirmar algo que solo vale en la parte unida.
- **Trasladar el rechazo del origen al resto con `trasladar-revisiones`**: el origen no es un elemento anterior del resto, y además no cubriría las decisiones futuras sobre el id del origen.
