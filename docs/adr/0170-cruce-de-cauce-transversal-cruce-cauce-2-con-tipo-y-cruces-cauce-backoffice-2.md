# ADR 0170 — Cruce de cauce transversal: `cruce_cauce@2` con tipo y `cruces_cauce_backoffice@2`

- Estado: propuesta (la acepta el fundador al aprobar la PR de #1021)
- Fecha: 2026-12-25
- Historia: #1017 (madre). Hijas: #1021 (señal, esta PR), #1022 (Worker y textos), #1023 (documento).
- Enmienda el ADR 0169 §1, §3, §4 y §5. No cambia los ADR 0025, 0147 ni 0148.

## Contexto
`cruce_cauce@1` marca los tramos que van a lo largo de un cauce (>= 0,5 del eje y >= 50 m dentro de la zona de servidumbre). Revisando el lote 1, el fundador vio en Ciempozuelos dos tramos que cruzan el Jarama y que no marca: dentro caen unos 30 m, el 11-13 % del tramo. Un cruce de lado a lado es lo esperable donde no hay puente ni vado, y la revisora no debería gastar en él la misma atención que en un indicio de corte. El fundador decidió (2026-12-25) que vayan al final de la cola con el motivo visible, sin tocar confianza, `huella_indicio@1` ni lo publicado, con una banda de 150 m, una fracción >= 0,9 dentro de ella, una longitud mínima de 100 m y, añadida el mismo día, una longitud máxima de 1 km.

## Decisión
1. **Regla transversal.** Un tramo es `cruce_cauce` de tipo `transversal` si no cumple la regla de «a lo largo» y a la vez: (a) su eje tiene metros dentro de la unión de las zonas; (b) ningún extremo de ninguna de sus líneas toca la unión (ni dentro ni en el borde); (c) fuera de la unión quedan al menos dos trozos; (d) mide entre 100 m y 1000 m; (e) al menos el 90 % de su longitud cae dentro de la unión engordada 150 m. Umbrales inclusivos, validados por el fundador. El cauce es la zona con más metros dentro, con el desempate de ADR 0169 §1. Si cumple las dos reglas, el tipo es `a_lo_largo`.
2. **Geometría detrás de un port.** `LineAreaTraversalPort` (adapter shapely) devuelve por línea los metros dentro de la banda y si cruza. El dominio solo compara números; el engorde y la prueba de «entra y sale» no viven en el dominio. `LineAreaLengthPort` no cambia.
3. **Versión.** La señal y el fichero interno pasan a `cruce_cauce@2`, con `tipo` y `metros_banda` por registro y `banda_m`, `fraccion_banda_minima`, `longitud_minima_m` y `longitud_maxima_m` en `umbrales`.
4. **Documento.** `cruces_cauce_backoffice@2` añade `tipo` y `metros_banda` a cada tramo y los umbrales de la banda a `umbrales`. Un municipio con algún transversal escribe `@2` con todos sus cruces; uno sin transversales escribe el `@1` de siempre, byte a byte, con `metodo` `cruce_cauce@1`, porque la regla «a lo largo» de `@2` es la de `@1`. Las barreras de Python y del Worker aceptan los dos esquemas con listas blancas exactas. Hasta la hija #1023, `build_watercourse_crossings` solo toma los `a_lo_largo` y ningún `cauces.json` cambia.
5. **Worker.** El transversal va en el mismo grupo final que los cruces de cauce, con el rótulo «Cruce de cauce (transversal)» y en la ficha el motivo aprobado. Sus textos tienen dict y marca propios y un interruptor propio, que va a la par con la marca. Apagado, los transversales se descartan al cargar y cola y ficha no cambian.
6. **Orden de despliegue.** Primero la señal (sin cambiar ningún documento) y el Worker; después el documento `@2`.

## Alternativas descartadas
- **Una segunda regla suelta dentro de `cruce_cauce@1`**: el ADR 0169 §1 sube la versión con cada cambio de regla.
- **Marcar todo lo que toca la zona y cae en la banda, sin exigir el cruce**: marcaría también los tramos que acaban en la orilla o la bordean (lote 1: 28 frente a 11).
- **Sin longitud máxima**: dos tramos de 28040 de unos 2,8 y 3,3 km, con solo 45 m dentro de cauces sin nombre, salían transversales por correr a menos de 50 m de una red densa de arroyos; el fundador fijó 1 km.
- **Un método más en `LineAreaLengthPort`**: cambia un contrato que usa también el contexto de planeamiento.
- **Añadir los textos nuevos a los del cruce «a lo largo»**: cambiaría su huella y apagaría también ese cruce hasta una marca nueva.
- **Pasar siempre a `@2` en el documento**: cambiaría una vez la huella de todos los despliegues con cruces, sin necesidad.

## Consecuencias
- Medido sobre la caché (2026-12-25) con la longitud máxima de 1 km: lote 1 = 8 (28040), 0 (28091), 0 (28147); piloto = 4 (28013), 1 (28043), 3 (28052), 0 (28170), 0 (28180). Sin el tope serían 10, 1, 0 y 5, 1, 6, 0, 0.
- Los municipios sin transversales despliegan byte a byte lo de antes; con alguno, su `cauces.json` y la huella del despliegue cambian una vez.
- Riesgo residual: un roce de esquina de pocos metros en un tramo de 100 a 1000 m, o un tramo corto que corre cerca de una red de arroyos y la cruza, salen transversales y bajan al final de la cola. Se ven en la ficha y no se borra nada; el umbral se revisa con las primeras decisiones de la revisora.
- Coste 0 €: un `buffer` por municipio y una intersección por tramo, sin dependencias ni proveedor nuevos.
