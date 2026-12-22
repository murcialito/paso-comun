# Modo Ruta: la vía pecuaria como camino con nombre (historia #865)

Decisiones técnicas en el [ADR 0159](../adr/0159-modo-ruta-via-pecuaria-con-nombre-y-cinta-de-tramos.md). Capturas en [`capturas/ruta-865/`](capturas/ruta-865/).

## Problema

Quien defiende una vía pecuaria piensa en ella por su nombre («el Cordel de Titulcia»), no por municipios ni por indicios sueltos. Hoy el visor obliga a buscar un municipio, encontrar la vía en el mapa y abrir los indicios uno a uno, sin ver de un vistazo qué partes del camino conviene comprobar. Además, una vía que cruza la linde se parte en dos municipios y sus indicios quedan en dos ficheros.

## Principios

- **Una vía, una línea.** La cinta dibuja la vía completa de 0 a la longitud de su eje, con los indicios en su km. Es un esquema, no un mapa: no promete posición exacta (el aviso de km va siempre a mano).
- **Indicio, nunca veredicto.** Ámbar = «Indicio a verificar»; gris = «Sin indicios en las fuentes consultadas». Nada de verde, rojo, «libre», «transitable» ni «cortado». La nota fija dice qué no significa la cinta.
- **Lo que no se puede situar no se calla.** Si una vía tiene indicios sin km, la cinta no se dibuja hasta que el texto que lo avisa esté aprobado (marca nula).
- **Lo mismo de siempre detrás.** Un tramo ámbar abre la ficha de siempre, con el mismo enlace. La cinta no inventa datos: lee `tramo` de las discrepancias publicadas y `longitud_eje_m` de `vias.json`.

## Estructura

**Escritorio (≥ 900 px).** El panel lateral de siempre gana, bajo la leyenda, la tarjeta Ruta: etiqueta «Elige una vía pecuaria», un buscador (combobox) con las vías con eje, y al elegir una, la línea «tipo · municipios · km», la cinta, su leyenda (solo las claves que aparecen) y la nota plegable con el aviso de km (abierta en escritorio). El mapa encuadra la vía, la resalta y atenúa las demás vías y los indicios de otras vías.

**Móvil (390 px).** La tarjeta va en el dock inferior, encima de los ajustes. Con una vía elegida, la etiqueta se oculta visualmente (el nombre está en el propio campo) y la nota se pliega para que el mapa siga a la vista. La lista de vías se abre hacia arriba.

## Componentes

- **Buscador de vía** (`vista-cinta.js`): `input role="combobox"` + `listbox`; filtra por palabras sin tildes; flechas, Intro y Escape; cada opción lleva nombre y «tipo · municipios · km».
- **Cinta** (`ol role="list"`, `aria-label` = nombre de la vía): un `li` por tramo, colocado en píxeles. Los ámbar llevan un `button` (`aria-pressed` mientras su ficha está abierta) con el texto «km 2,1–2,8: indicio a verificar»; los grises solo texto oculto. Un tramo de menos de 4 px se dibuja de 8 px (tocable y visible) y, si es «muy corto», con un triángulo encima. Marcas de km (aria-hidden) en pasos redondos, con la longitud final en negrita.
- **Leyenda de la cinta** y **nota** (`details`), con el aviso de km aprobado en #459.
- **Bloque de sin situar** (apagado hasta la aprobación): aviso «N indicios de esta vía no se pueden situar en la cinta» y la lista de sus rótulos como enlaces a su ficha.

## Estados

| Estado | Qué se ve |
| --- | --- |
| Sin vía | Solo el buscador; el mapa como en Caminos con las vías pecuarias encendidas. |
| Cargando | «Cargando…» bajo el nombre mientras llegan los municipios de la vía. |
| Error | El texto de error de capa de siempre; la cinta no se dibuja. |
| Sin eje | «Esta vía no tiene eje calculado: no podemos dibujar su cinta». |
| Sin indicios | Cinta toda gris con su texto y solo la clave gris en la leyenda. |
| Indicios sin km | Cinta oculta mientras `RUTA_PENDIENTES_VALIDACION` sea `null`; con la marca, el aviso y la lista. |
| Sin cobertura | La vía no sale en el buscador (solo vías con eje y algún municipio con datos). |

## Qué resuelve de la issue

| CA | Dónde |
| --- | --- |
| 1 | Entrada `ruta` de `MODOS`; botón de la barra (44 px, `aria-pressed`); `?modo=ruta`. |
| 2 | Buscador con las vías con eje, por nombre, con municipio y tipo. |
| 3 | `elegirVia`: carga sus municipios (≤ 2 en el piloto), encuadra, atenúa, `?modo=ruta&via=vp-…`; clic en otra vía del mapa la elige. |
| 4 | `cinta.js` (`tramosDeCinta`, `cajaDeTramo`, `marcasKm`) y la cinta de `vista-cinta.js`. |
| 5 | Botón del tramo → `abrirIndicioDeRuta` → ficha de siempre; `marcar(id)`. |
| 6 | `role="list"`, textos por tramo, aviso de km, sin desborde a 375 px. |
| 7 | Paleta `hiloRoto`, ajustes «Indicios a verificar» y Mapa/Ortofoto, «+N», atribuciones. |
| 8 | Estados sin eje, sin situar (apagado) y sin indicios. |
| 9 | Solo `discrepancias`; los candidatos no entran ni se encienden. |
| 10 | `publicar-vias --tramos-indicio` → `longitud_eje_m`. |
| 11 | `comprobar_peso_sitio.py` en verde: dos módulos de ~20 KB y 32 números en `vias.json`. |
| 12 | Capturas, anuncio `aria-live`, `validarModos`, tests puros de `cinta.js`. |

## Ejes secundarios: una cinta por ramal o parte separada (historia #906)

Decisiones técnicas en el [ADR 0160 §12](../adr/0160-ejes-secundarios-de-una-via-pecuaria.md). Capturas (vía sintética con un ramal y una parte separada; las de escritorio, recortadas al panel) en [`capturas/ejes-906/`](capturas/ejes-906/).

- **Problema.** Una vía con ramales o partes separadas tiene varios ejes y una sola cinta no los puede situar: los km de cada tramo son los de su eje.
- **Estructura.** Bajo la cinta del tronco, una cinta por eje secundario en orden de número, con su rótulo aprobado («Ramal 1 · sale del km 2,1», «Parte 2 · separada del resto de la vía») precedido de una insignia con el número. El tronco marca cada empalme con la misma insignia sobre su posición; un ramal de otro ramal la marca en la cinta de su padre. Cada cinta usa el ancho completo y su propia escala de km (la longitud del eje, en negrita, al final).
- **Estados.** Sin los rótulos aprobados, o sin `ejes_secundarios` en `vias.json`, la vista es la de siempre y los tramos de ejes secundarios se avisan como «no se pueden situar». Un eje inválido se descarta y sus tramos pasan al mismo aviso. Nunca se pinta un tramo de eje secundario en la cinta del tronco.
- **Móvil.** El dock se limita al 36 % del alto y se desplaza; el mapa sigue a la vista.
- **Accesibilidad.** Cada cinta es una lista con su rótulo como `aria-label`; las insignias son decorativas (`aria-hidden`: el rótulo ya dice todo); en alto contraste usan los colores del sistema.

