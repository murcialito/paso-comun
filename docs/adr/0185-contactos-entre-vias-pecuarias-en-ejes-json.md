# ADR 0185 — Contactos entre vías pecuarias en `ejes.json`

- Estado: aceptado
- Fecha: 2027-01-01
- Historia: #1151 (épica #1136). Enmienda el ADR 0184 (§3 formato de `ejes.json`, §6 lo que hace el visor con el eje).

## Contexto

Recorre ya da el km y los extremos de una vía sobre su eje aproximado (#1150). Quien la recorre quiere saber con qué otras vías pecuarias se cruza o se junta, y en qué km. Medido sobre `main`: entre las franjas de las vías con eje, 76 parejas quedan a 0,5 m o menos, 1 más hasta 5 m y el resto a más de 5 m; entre los ejes, solo 9 parejas se cortan, porque el eje de una vía que empalma termina en el borde de la franja ancha de la otra. La fuente es la IDEM (CC BY 4.0), cuyas franjas completas ya están en la caché de `publicar-vias`. El navegador no tiene las franjas enteras.

## Decisión

1. **Criterio sobre franjas.** Dos vías con eje (no anejo) están en contacto donde sus franjas completas de la IDEM se solapan o quedan a 5 m o menos (`CONTACT_TOLERANCE_M`, EPSG:25830). Puntos de contacto: los de los bordes de las dos franjas (vértices y densificado a 2 m) dentro de la otra o a 5 m o menos de su borde. La unión de los dos lados hace el criterio simétrico. Rejilla de aristas de 20 m (distancia) y bandas de y (punto en polígono, lección de #793); una celda sin aristas cerca se clasifica una vez por su centro.
2. **km sobre cada eje.** Cada punto se proyecta sobre las líneas publicadas de cada vía (km interpolado, como `site/eje.js`): la más cercana, salvo que el principal quede a 5 m o menos más (misma preferencia que el visor); empate, el menor `n`. A más de 100 m de todo eje de su vía, el punto se descarta y se cuenta.
3. **Agrupado.** Por pareja de vías, enlace simple: dos puntos van juntos si quedan a 200 m de eje o menos en las dos vías a la vez (Chebyshev). Si van en líneas distintas de la misma vía, la distancia se mide por los empalmes (un ramal empieza en su empalme, km 0, sobre `sale_de` en `km_empalme_m`); entre una parte separada y otra línea no hay distancia. Cada grupo es un contacto; en cada lado, su km va en la línea común más profunda de las del grupo (cada punto llevado por los empalmes, a 200 m o menos de donde está) y es intervalo si ocupa más de 200 m de eje, o el km central si no. 0,1 m, sin pasar de la longitud de su eje.
4. **Formato.** `ejes.json` sigue siendo `ejes@1` y gana la clave raíz `contactos` (siempre, `[]` si no hay): una entrada por contacto con sus dos lados (`a` y `b`, `a.via < b.via`), cada uno con `via`, `n` y `km` = `[desde, hasta]` en metros. Sin punto: el visor lo sitúa en ese km de su eje. Las `features` no cambian. La procedencia gana el bloque `contactos` (método `contacto_franjas@1`, umbrales y recuentos: parejas comprobadas, parejas en contacto, contactos y puntos descartados). El sink comprueba antes de escribir que cada lado apunta a un eje del fichero, el orden, los km y que no haya repetidos.
5. **Cálculo en Python puro** en `domain/trail_contacts.py`, llamado por `publicar-vias` tras el eje; sin port ni GEOS. Solo entran vías del ámbito con eje.
6. **Presentación.** Recorre muestra, para la vía elegida, un desplegable «Se cruza o se junta con (N)» ordenado por km, con centrar el mapa (la marca puntual de los extremos) y elegir la otra vía por el flujo de siempre. No se dibuja el eje ni nada entre vías. Un texto con marca de validación (`RECORRE_CONTACTOS_TEXTOS`) dice que sale de la cartografía informativa, que tocarse en el mapa no dice que en el terreno se pueda ir de una a otra y que solo salen vías pecuarias de este mapa. Un contacto con su km central fuera de la zona analizada (`fuera_ambito_km_m` de ese eje en `vias.json`) lo dice. Sin la clave, sin eje o sin la marca, no sale el bloque. Una otra vía que no se puede elegir en Recorre (sin municipio con datos: vías de municipios vecinos que solo tienen astillas en el ámbito, ADR 0083, pero con eje del elemento completo, ADR 0184) sale con su nombre y «Ver en el mapa», sin «Elegir» (6 vías en el ámbito). El aviso va al principio de la lista y, a 375 px, el título se ve sin desplazar la tarjeta. En escritorio el dock de Recorre se desplaza (como el de Cuida) para que la lista abierta no salga del panel.

## Medido (2027-01-01, caché real del ámbito, equipo del fundador)

- 111 parejas comprobadas (bbox a 5 m o menos), 83 en contacto, 90 contactos (3 con intervalo), 0 puntos descartados.
- Cálculo de los contactos: 1,4 s con `nice -n 19` (`publicar-vias` entero, 93 s, casi todo el Voronoi del eje).
- `ejes.json`: 115 945 bytes (+9 259 sobre los 106 686 de #1148), 35 248 con gzip. Sigue el tope de 300 KB.
- Con el agrupado solo por pareja de líneas (sin pasar por los empalmes) salían 95: cuatro ramales cortos (40-50 m) del mismo empalme daban cuatro entradas a menos de 120 m en la otra vía.

## Consecuencias

- Las parejas en contacto no dependen de GEOS y salen igual en cualquier equipo; los km sí dependen del eje, que ya se genera en el equipo de `tramos-indicio` (ADR 0184).
- El visor viejo ignora `contactos`; el nuevo sin ella no saca el bloque.
- Cambiar un umbral cambia los contactos pero no el eje, los km de los tramos ni `vias.json`: es un cambio de `contacto_franjas@N` con su ADR.
- Al ampliar el ámbito (#961), una vía del borde puede tocar otra que aún no está en el mapa: no sale hasta que entre.

## Alternativas descartadas

- **Umbral sobre ejes**: dependería de la anchura de cada vía.
- **Cálculo en el navegador**: no tiene las franjas enteras y no queda con procedencia ni test.
- **En `vias.json`**: se carga al arrancar.
- **Un contacto por cada lado**: duplica el peso y obliga a comprobar la reciprocidad.
- **Publicar el punto**: el km sobre su eje basta para situarlo y no puede descuadrar.
- **`ejes@2`**: con caché, un JS viejo rechazaría el fichero nuevo y perdería el km.
- **Port GEOS**: no hace falta por coste y haría depender del equipo qué parejas se tocan.
- **Agrupar solo dentro de cada pareja de líneas**: repite el mismo contacto en ramales cortos de un empalme (medido arriba).
