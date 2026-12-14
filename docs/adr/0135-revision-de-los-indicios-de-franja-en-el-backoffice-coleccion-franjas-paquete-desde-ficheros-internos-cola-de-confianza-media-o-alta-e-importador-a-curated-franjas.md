# 0135. Revisión de los indicios de franja en el backoffice: colección franjas, paquete desde ficheros internos, cola de confianza media o alta e importador a curated/franjas

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-12
- Historia: #769 (madre #768), hija A #771. Desarrolla los ADR 0101 y 0104 para el backoffice; aplica los ADR 0078, 0089, 0107, 0122, 0127 y 0134.

## Contexto

`curated/franjas/` está vacío: la revisión de franjas (#534) solo se puede hacer a mano sobre un fichero, así que `publicar-franja` (#538) nunca tiene nada que publicar. El backoffice ya revisa candidatos e indicios con una API parametrizada por colección. El fundador decidió el 2026-12-12 que la cola admita confianza media o alta, sin SIGPAC.

## Decisión

1. **Elemento**: (municipio, señal, pieza), como en el ADR 0101. Id `franja_id = "<senal>/<pieza>"` y huella `strip_fingerprint`, sin cambios.
2. **Cola**: entran las señales con la puerta de licencia abierta (`StripSignalSpec.gate_open`; hoy estrechamiento y parcela en la franja), con resultado `indicio`, confianza `alta` o `media` y estado efectivo no resuelto en `curated/franjas/` (`proposed`, `stale` o `en_disputa`). Orden: confianza, fracción afectada de mayor a menor y `franja_id`. La fracción afectada es `1 − fracción` en estrechamiento (su fracción es lo cubierto por parcela de camino) y la fracción en el resto, redondeada a 3 decimales.
3. **Paquete**: `paquete_franja@1` e `indice_paquetes_franjas@1`, leídos de ficheros internos (no de lo publicado, a diferencia del ADR 0107). Llevan la geometría de la pieza en EPSG:4326, la fracción, la fracción afectada, la confianza en palabras, la evidencia con el texto aprobado de #538, el cuadro de imágenes de revisión (ADR 0134 §4), el centro del marcador (ADR 0134 §2) y la procedencia de la señal y de la capa. Sin parcelas, referencias, anchuras en metros ni personas. La última barrera es `strip_package_problems` sobre el documento serializado (lista blanca de claves y tipos; en toda cadena, referencia catastral, localizador de parcela, DNI/NIE/NIF, `@` salvo el sufijo de versión y términos de titularidad); rechaza el municipio entero sin escribir nada y sus mensajes nombran la ruta de claves, nunca el valor. Comando `paquete-franjas`, solo en local; salida en `data/derived/backoffice/paquetes_franjas/`, nunca bajo `site/` ni dentro de `infra/`.
4. **Worker**: cuarta colección `franjas` con prefijo `decisiones-franjas/`, rutas `/api/franjas/…` y las mismas reglas que `indicios` (dos decisiones, sin `dudoso`, nota en los rechazos, sin calificativos). Las tres colecciones existentes responden igual byte a byte (hija B). Implementado el Worker en #773. Cola y ficha en #774. Los trozos retirados por #416 son un elemento más de la colección (ADR 0138, #784).
5. **Despliegue**: `armar-backoffice --municipio-franjas` y `preparar-despliegue-backoffice --paquetes-franjas`. Los paquetes viajan al repo privado como los de candidatos (`datos-privados subir-paquetes --fuente franjas`, ADR 0122) (hijas C y D).
6. **Vuelta a curated**: `importar-decisiones-franja` escribe `curated/franjas/<ine>/revisiones/<alias>.json` en el formato del ADR 0101, con las guardas del ADR 0127. Las huellas se comprueban contra el índice de paquetes o contra los ficheros internos (hija E). Importador en #775.
7. **Textos**: propios del backoffice, con marca del fundador (`STRIP_REVIEW_TEXT_VALIDATION`); sin ella no se arma (hija C).

## Consecuencias

- Las franjas pasan a tener revisión real y `publicar-franja` puede publicar.
- Revisar confianza media suma más elementos a la cola; queda medido con el recuento por banda que imprime `paquete-franjas` (`<ine>: N paquetes (alta a, media m)`).
- El workflow de exportación del repo privado (ADR 0127) y su sincronización deben añadir la fuente `franjas`. Es un cambio en el repo privado, fuera de este repo.
- Sin red, sin LLM, sin coste recurrente y sin dependencias nuevas.

## Alternativas descartadas

- Meter las franjas en la colección `indicios`: el elemento no es un tramo publicado ni tiene `tramo_id`, y mezclarlos rompe la huella y la casación con lo publicado.
- Publicar primero las franjas y revisarlas desde lo publicado (como el ADR 0107): publicaría sin revisión, contra el ADR 0104.
- Solo confianza alta: descartado por el fundador el 2026-12-12.

Trozos retirados en el backoffice: ADR 0138.

Transporte en #776: los paquetes de franjas viajan al repo privado con `datos-privados subir-paquetes --fuente franjas` (catálogo `backoffice_franjas`, destino `derived/backoffice/paquetes_franjas/<ine>/`) y `preparar-despliegue-backoffice --paquetes-franjas` los arma sin depender de lo publicado.
