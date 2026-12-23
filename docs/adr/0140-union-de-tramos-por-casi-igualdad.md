# 0140. Unión de tramos por casi igualdad: solape mutuo ≥ 0,8 a 10 m y Hausdorff ≤ 100 m, geometría del primer origen y procedencia @2

- Estado: aceptado
- Fecha: 2026-12-13
- Historia: #804
- Enmienda: ADR 0133 §2, §5 y §9 (precisión de §3)

## Contexto

La unión de la #759 (ADR 0133) solo junta dos tramos que solo difieren en la fuente de contraste si su geometría y su tramo (vía y km) son idénticos. Cada comparación recorta el tramo algo distinto, así que el mismo tramo frente al Catastro y frente al IGN sale dos veces por unos metros. Sobre lo publicado (cinco municipios, EPSG:25830), 23 pares con la misma clave y contrapartes distintas tienen un solape mutuo ≥ 0,8 con 10 m de tolerancia; 21 tienen Hausdorff ≤ 62 m y 2 tienen 161 y 224 m, con un recorte que sobresale un 16–20 %. Por debajo de 0,5 de solape hay 306 pares: son tramos distintos de una vía larga.

## Decisión

1. **Candidatos.** Dos features con la clave de ADR 0133 §2 sin geometría ni km (tipo, criterio, sujeto, procedencia, vía; sin eje, además motivo y detalle), contrapartes distintas de `CONTRAST_ORDER`, las dos zonas de línea y vía conocida, son candidatas si su solape mutuo (el menor de los dos) con 10 m de tolerancia es ≥ 0,8. Las zonas poligonales y las de vía desconocida solo se unen por igualdad exacta. Solo `AUSENTE_EN_FUENTE` y `SOLAPE` son candidatos: `DESPLAZAMIENTO` sigue sin unirse (ADR 0133 §2) y su casi igualdad no se cuenta. Dos tramos de la misma contraparte nunca son candidatos entre sí.
2. **Unión.** Un grupo (componente conexa de candidatos e iguales exactos) se une si cada par es exacto o tiene además Hausdorff ≤ 100 m, no hay dos miembros con la misma contraparte y coinciden los campos de ADR 0133 §2. Si no, no se une ninguno y se cuenta.
3. **Medida.** En EPSG:25830, en el dominio con la biblioteca estándar: muestreo a 1 m con la regla de ADR 0038 para el solape y Hausdorff discreto simétrico sobre vértices densificados a 1 m.
4. **Geometría, km e identidad.** Los del origen cuya contraparte va primero en `CONTRAST_ORDER` (ADR 0133 §3). No se calcula la unión geométrica de los recortes: movería el id y los km. Imágenes «antes y ahora» y filas `ortofoto:*` de la convergencia: también las de ese origen si tiene ventana; solo si no la tiene, las del siguiente con ventana en `CONTRAST_ORDER` (como en ADR 0133 §2). En ese caso la ventana se calculó sobre el recorte de la otra fuente, que puede diferir de la geometría publicada hasta la cota de Hausdorff.
5. **Bloque `union`.** Mismas claves; `metodo` = `union_casi_igual@1` si el grupo no es exacto, `union_contraste@1` si lo es.
6. **Procedencia.** Si en el municipio hubo algún candidato, `union_fuentes_contraste` pasa a `metodo: union_contraste@2`, con la regla nueva y `recuento` = {`tramos_unidos`, `tramos_unidos_casi_iguales`, `tramos_absorbidos`, `pares_no_unidos`, `pares_casi_iguales_no_unidos`}, sin ids. Si no, sigue igual byte a byte.
7. Traslado de decisiones, conflicto y marca pública: ADR 0133 §6–§8 sin cambios.

## Consecuencias

- Se unen unos 12 pares más en lo publicado antes de #793 (medido con shapely en el diseño); dos pares de ~0,8 con puntas de 160–220 m siguen separados y se cuentan. Con la implementación stdlib, sobre la regeneración local con #793: 11 unidos por casi igualdad (28043: 3, 28052: 7, 28170: 1) y 11 grupos candidatos no unidos (28013: 4, 28043: 5, 28052: 2); 28180 no cambia ni un byte y 28013 solo cambia su `.procedencia.json` (pasa a @2 por sus candidatos no unidos).
- La feature unida muestra el recorte del primer origen: puede diferir del de la otra fuente hasta 100 m en un extremo. Es un indicio a verificar, no una medida de la segunda fuente.
- Las aprobaciones de los tramos unidos caducan una vez; los rechazos se trasladan.
- Los umbrales son valores técnicos medidos sobre cinco municipios: si al ampliar aparecen pares en el hueco 62–161 m, se revisan con una historia nueva.

## Alternativas descartadas

- Solo solape (0,8 o 0,7): une los pares de puntas divergentes.
- Solape 0,9: deja fuera pares con recortes de pocos metros.
- Solape por km sobre el eje: no sirve para los tramos sin eje (el caso del fundador) y falla en tramos de pocos metros.
- Unión geométrica de los recortes: recalcula km, id y huella.
- Shapely en un adapter tras un port: la unión es dominio puro y el cálculo cabe en la biblioteca estándar.

## Enmienda (historia #930, 2026-12-23): el resto de cada origen se publica

§4 sigue igual (la feature unida conserva geometría, km e id del primer origen), pero lo que un origen absorbido deja fuera ya no se pierde: con tramos sobre eje, el trozo de km que sobresale a más de 10 m de lo publicado se publica como tramo propio si mide 50 m o más, con la ficha de su origen y un id `tramo_resto@1`; si mide menos, se cuenta. Sin eje, un grupo cuyo origen absorbido deja 50 m o más fuera no se une. §6 pasa a `union_contraste@3` (con `restos_publicados` y `restos_no_publicados`) cuando el municipio tiene alguna unión casi igual; con candidatos y ninguna unión sigue `@2`. Ver ADR 0163.
