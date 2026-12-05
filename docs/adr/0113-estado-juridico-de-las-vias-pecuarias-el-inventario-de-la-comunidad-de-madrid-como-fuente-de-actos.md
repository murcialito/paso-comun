# ADR 0113 — Estado jurídico de las vías pecuarias: el inventario de la Comunidad de Madrid como fuente de actos

- Estado: aceptado
- Fecha: 2026-12-05
- Historias: #618 (hija: #630)
- Enmienda: ADR 0082 §1–§2 (y §4 en la redacción); extiende ADR 0088 §4 y §6 y ADR 0103 §4 y §6

El diseño de #618 lo proponía como ADR 0112; al implementar, el 0112 ya estaba ocupado en
`main` (catálogo de citas de PARES) y se renumeró a 0113.

## Contexto

El ADR 0082 solo admite actos de disposiciones de boletín (BOE, BOCM, BOPM) con URL canónica. La hoja
«Datos a mayo de 2026» del inventario de vías pecuarias del Portal de Transparencia de la Comunidad de
Madrid (#585, REGISTRY.md) da por vía clasificación, deslinde y amojonamiento con los mismos `COD_VP`
que la IDEM (con el sufijo `,n` de tramo), y se puede reutilizar citando la fuente y la fecha de
extracción, sin alterar el contenido y sin dar a entender patrocinio (aviso legal, literal). Para
Aranjuez da la clasificación de 1935 y el deslinde de 1944 sin boletín, y hasta hoy esas vías salen
«Sin datos de estado jurídico». El fundador decidió (comentario del 2026-12-05 en #618) admitir la hoja
como fuente de tipo nuevo, citada como inventario y nunca como boletín, con textos propios aprobados
por huella.

## Decisión

1. **Disposición de origen `inventario_comunidad`** en `estado_juridico.json`, hermana de las de boletín:
   `{"id": "INVENTARIO-VP-CM-AAAA-MM", "origen": "inventario_comunidad", "url", "fecha_extraccion",
   "licencia"}`. Sin boletín, fecha de publicación ni página. URL bajo la ruta de descargas del Portal de
   Transparencia (`INVENTORY_URL_PREFIX`, `.xlsx`); licencia = literal del aviso legal
   (`INVENTORY_LICENSE`, igual a `licencia_literal` de la fixture de #604). Las disposiciones de boletín
   no cambian (sin `origen`). Entidad `InventoryDisposition`; `Bulletin` no se estira. La procedencia es
   de uso interno (ADR 0082 §7): solo salen datos de cita.
2. **Actos**: una disposición de inventario solo la citan `clasificacion`, `deslinde_aprobado` y
   `amojonamiento` (`INVENTORY_ACT_KINDS`, lo que recoge la hoja), con fecha de día obligatoria (también
   la clasificación, que aquí no sale de `anchuras.json`), no posterior a la extracción. `LegalAct.origin`
   (y `PublishedLegalAct.origin`) distingue `boletin` de `inventario_comunidad` en todo el modelo; un
   acto de inventario lleva `bulletin`, `published_on` y `page` a `None`. `anchuras.json` solo se lee si
   alguna clasificación cita una orden del BOE (`needs_width_orders`).
3. **Estado**: la prioridad del ADR 0082 §4 no cambia; un acto de inventario pesa como uno de boletín del
   mismo tipo. En la CLI interna se cita «inventario de la Comunidad de Madrid, datos a mayo de 2026».
4. **Textos públicos**: plantillas propias (`LEGAL_STATUS_INVENTORY_TEXTS`: clasificada, deslindada,
   deslinde de una parte, la cita de cada acto, la mención y el aviso del `.procedencia.json`) con marca
   propia (`LEGAL_STATUS_INVENTORY_TEXT_VALIDATION`, `None` hasta el visto bueno del fundador), que
   nombran siempre «según el inventario de la Comunidad de Madrid». La marca de #399 no cambia. Si una
   unidad tiene un acto de boletín del tipo que decide su estado, manda el de boletín y su texto de #399
   (con solo las resoluciones de boletín); el inventario solo redacta cuando es la única fuente, con la
   fecha del acto más reciente. La marca se exige en `publish_legal_statuses` solo cuando hay un acto de
   inventario que publicar; sin ella, la publicación falla entera (todo o nada) en `publicar-vias` y en
   `publicar-discrepancias`.
5. **Procedencia**: en el bloque `estado_juridico`, cada disposición de inventario lleva `origen:
   inventario_comunidad`, cita, fuente, URL, fecha de extracción, licencia literal, la mención que exige
   el aviso legal y un aviso de que no es una disposición oficial; el bloque gana `textos_inventario`.
   Sin inventario, el bloque es el de antes byte a byte (en una de boletín, `origen` sigue siendo su
   fuente, como en ADR 0088 §6). La forma pública de cada acto (`tipo`, `fecha`, `cita`, `url`) no cambia:
   visor, kit, QField, `gpx.js` y `paquete-indicios` no se tocan.
6. **Última barrera**: un texto de inventario solo pasa con un acto de inventario del mismo tipo y fecha;
   un texto de #399 que cita resoluciones solo cita actos de boletín; «Vía clasificada; …» de #399 exige
   una clasificación de boletín; un acto de inventario lleva la cita de inventario y la URL de la hoja, y
   uno de boletín nunca.
7. **Entrada**: la hoja entra solo por transcripción humana a `curated/**` y por un test de contraste
   con la fixture de #604, sin red (`tests/inventario_vp_support.py`, reglas en su cabecera). Ningún
   comando la descarga ni la lee en producción.

## Alternativas descartadas

- **Solo como pista para localizar el boletín**: dejaba Aranjuez sin estado hasta localizar órdenes
  de 1935 y 1944 que quizá no estén en línea (#531).
- **Estirar `Bulletin` con un valor `INVENTARIO`**: el inventario no es un boletín y cada consumidor
  que hoy supone fecha de publicación o identificador de boletín lo trataría como tal.
- **Reutilizar los textos de #399**: «Vía deslindada (resolución de …)» haría pasar un dato del
  inventario por una resolución citada.

## Consecuencias

- Aranjuez (#630) puede publicar su clasificación y su deslinde citando el inventario, una vez el
  fundador apruebe la huella de los textos.
- Chinchón y Villaconejos se curan con la orden del BOE de `anchuras.json`, sin inventario: en
  `vias.json` (cadena de fixtures) `clasificada_sin_deslinde_localizado` pasa de 0 a 11 y `sin_datos`
  de 62 a 51; disposiciones citadas, 10; `municipios_con_fichero` = 28043, 28052, 28170, 28180. Los
  recuentos del ADR 0103 quedan como estaban en su fecha (este ADR no lo reescribe).
  «Cañada Galiana» y «Vereda de Molincaldo» no casan por nombre con la IDEM y siguen sin datos
  (ADR 0082 §5).
- Si se localiza el boletín de un acto que hoy viene del inventario, se cura el acto de boletín y su
  texto manda; el de inventario puede quedarse o retirarse.
- Una edición nueva de la hoja es una disposición nueva (otro id) y obliga a revisar el contraste.
- La huella de revisión de los indicios (ADR 0107) cambia en los municipios cuyo estado cambia: los
  indicios de 28052 y 28170 se regeneran en local (necesitan los ficheros internos). Hoy no hay
  `curated/indicios/` de esos municipios, así que nada caduca.
- Contraste de los datos de hoy: lo curado de 28043, 28052, 28170 y 28180 coincide con la hoja. En
  Villarejo la hoja da la clasificación de 1969 publicada en el BOP (no en el BOE) y la de la Vereda de
  las Asperillas (tramo 2) como modificación por la orden de 1974: el contraste acepta la fecha de la
  columna de modificaciones y solo compara el BOE cuando la hoja lo da.
