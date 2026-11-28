# ADR 0061 — Dossier de un tramo: HTML autocontenido e imprimible, entidad `Dossier` y contrato de la serie de imágenes

Estado: aceptado
Fecha: 2026-11-28
Historias: #190 (feature #107; hermanas #191, #192, #193; normativa #105/#189)

> Numeración: el diseño de #190 dejaba el número «al crear el fichero». El siguiente libre el
> 2026-11-28 era el 0061.

## Contexto

La épica #8 pide un documento por tramo que una asociación (o el fundador) pueda entregar a un
ayuntamiento como material de apoyo. El fundador decidió el 2026-11-27 (#107): se genera solo a
petición, en local y para tramos aprobados a mano; nunca va a `site/`; lleva la cabecera «Paso Común»
+ enlace al sitio + fecha de generación, sin nombres, contacto ni firma, y la línea fija «Material de
apoyo generado por Paso Común; quien lo presente lo hace en su nombre». Las imágenes PNOA y AMS
(CC BY 4.0) pueden ir dentro, cada una con su atribución literal.

El documento junta textos ya validados (fichas de #16 y #169, aviso `WARNING`), imágenes de la caché
(#122) y, más adelante, normativa citada (#187/#189). Tiene que abrirse sin red años después, poder
imprimirse o guardarse como PDF, y no puede leerse como acusación ni identificar a nadie. Coste casi
cero y sin dependencias nuevas.

## Decisión

1. **Formato: un único fichero HTML5 autocontenido**, en UTF-8, con el CSS en un `<style>` y las
   imágenes como data URI base64. Sin JavaScript, sin `<link>`, sin `@import`, sin `url(`, sin
   fuentes web y sin `xmlns` en el SVG en línea: sin dependencias de red ni de librerías. El único
   enlace es el `<a href>` al sitio de la cabecera; las URL de las fuentes se muestran como texto. Es
   imprimible: `@page` A4 y `@media print` (las figuras y el aviso no se parten); el PDF lo obtiene
   quien lo entrega con «Guardar como PDF» del navegador.
2. **Capa: dominio puro, solo stdlib.** `domain/dossier.py` (entidades, textos, validación) y
   `domain/dossier_render.py` (`render_dossier(dossier) -> str`, `DOSSIER_CSS`,
   `DOSSIER_ALLOWED_ELEMENTS`, `DOSSIER_IMAGE_SRC_PREFIXES`). A diferencia del informe HTML de la
   historia 0004 (en `adapters/reports/`), aquí el HTML es la forma de un texto público regido por
   reglas de producto (aviso visible, escapado, nada externo) que deben probarse sin infraestructura,
   igual que `build_card`. Es una función pura y determinista: la fecha entra como dato, no hay reloj.
   Lectura de caché, reloj y escritura son de los casos de uso y adapters de #192 y #193.
3. **Entidad `Dossier`** = `DossierIdentification` (código y nombre del municipio, id público de
   ADR 0044/0048 y mapa opcional) + ficha (`PublicCandidateCard | PublicCard`, solo construida para
   publicación) + `generated_on: date` + serie de imágenes opcional + bloque de normativa opcional. No
   tiene ningún campo de titularidad, referencia catastral, persona, contacto ni firma. Todo se valida
   al construir (`InvalidDossierError`, mensajes «dossier: <campo>: <motivo>» sin repetir el valor):
   no hay HTML parcial.
4. **Orden y contenido** fijos: cabecera; (1) identificación; (2) ficha de evidencia; (3) serie de
   imágenes, o el texto de que no la hay; (4) normativa, solo si se aporta; (5) aviso `card.warning`
   completo, una sola vez; (6) procedencia y atribuciones de cada fuente de la ficha y de cada imagen,
   con `OMISSION_NOTICE` si la ficha omitió una fuente. Ningún texto de las fichas se reescribe ni se
   copia en el código del dossier.
5. **Tope de tamaño**: `DOSSIER_MAX_BYTES = 8_000_000` bytes del HTML en UTF-8, aplicado por
   `render_dossier` (`DossierTooLargeError`; igual al tope, vale). Cota realista según ADR 0042: hasta
   4 vistas × 5 imágenes JPEG ≈ 5,2 MB en base64.
6. **Contrato con #193 (imágenes y mapa)**: #193 construye `DossierImageSeries` (vistas con tamaño en
   píxeles, trazo en píxeles de todas las partes, `DossierImage` con bytes, MIME `image/png` o
   `image/jpeg` con su firma comprobada, alt, periodo, año inicial, resolución, atribución literal y
   `Provenance` publicable; omisiones y notas ya redactadas con los textos de #172) y `DossierMap`
   (trazado en píxeles y barra de escala). La plantilla de aquí los dibuja; #193 no escribe HTML. Las
   imágenes de cada vista se ordenan de forma estable por `period_start`; las vistas, en el orden de
   entrada.
7. **Contrato con #189 (normativa)**: `DossierNormativeBlock(intro, citations)` con
   `DossierNormativeCitation(heading, literal, attribution)`, ya redactado por #189 a partir del
   catálogo de #187 (ADR 0060). El literal va en `<blockquote class="cita-literal">`, gancho para la
   excepción de palabras vetadas que añadirá #189 a #191. Sin bloque, la sección no existe.
8. **Cabecera validada con huella**: `DOSSIER_SITE_NAME`, `DOSSIER_SITE_URL` y `DOSSIER_SUPPORT_LINE`
   con la marca `DOSSIER_HEADER_VALIDATION` (comentario del fundador en #107), como `VALIDATION` de #16.
   Cambiar uno sin nueva validación rompe un test. La URL es `https://pasocomun.org/`: el fundador pidió
   «enlace al sitio» y el ADR 0053 sirve el sitio en el dominio propio y pide que los dossiers definan
   la URL absoluta una sola vez con ese valor (el diseño de #190 citaba la URL antigua de Pages, que
   redirige).
9. **Comprobación final aparte**: `render_dossier` garantiza la estructura; las palabras vetadas, las
   referencias catastrales y el contacto los comprueba #191 sobre el HTML devuelto, excluyendo el
   base64 de los `src` que empiezan por `DOSSIER_IMAGE_SRC_PREFIXES`. Las coordenadas de los SVG
   (también el `viewBox`) llevan siempre un decimal.

### Umbrales y textos de producto a revisar con el fundador

No bloquean (ningún dossier sale hasta rehacer la revisión de Colmenar). Cambiarlos solo toca este ADR,
`domain/dossier.py` y sus tests.

- Los textos estructurales (`DOSSIER_STRUCTURE_TEXTS`): títulos de sección, rótulos, «Este documento no
  incluye serie de imágenes del tramo.», «Vista n de total», «Imagen de comparación {periodo}». Los
  propuso el arquitecto con las palabras del alcance de #107; no tienen marca del fundador.
- El tope de 8.000.000 bytes.
- Que la identificación repita la fecha de generación de la cabecera y use la etiqueta de la ficha
  como «tipo de indicio».
- El color del trazo (`#d55e00`, el de los tramos a verificar del visor); #193 puede ajustarlo.

## Alternativas descartadas

- **PDF generado** (WeasyPrint, ReportLab): dependencia nueva con proveedor y fuentes, binarios difíciles
  de reproducir byte a byte y de inspeccionar con un test de texto; el navegador ya imprime a PDF.
- **Markdown**: no incrusta imágenes de forma portable ni controla la impresión, y quien lo recibe
  necesita un visor; habría que convertirlo a HTML igualmente.
- **Plantillas Jinja**: dependencia de terceros que no puede vivir en el dominio y movería el escapado
  a un adapter; `html.escape` y funciones pequeñas bastan para una plantilla fija.
- **HTML con recursos remotos** (teselas, WMS del IGN, fuentes web): el documento dependería de
  servidores ajenos y caducaría; el visor ya cubre la consulta en línea.
- **Publicar los dossiers en `site/`**: descartado por el fundador (#107).

## Consecuencias

- Un dossier es un fichero que se abre en cualquier navegador sin red y se imprime. Pesa hasta 8 MB.
- La plantilla y sus garantías se prueban en el dominio sin infraestructura. Cualquier elemento HTML
  nuevo exige ampliar `DOSSIER_ALLOWED_ELEMENTS` en el mismo cambio.
- #191, #192 y #193 dependen de este contrato y no lo redefinen; la normativa se engancha sin tocar la
  plantilla más que en su sección. La fixture sintética `tests/fixtures/dossier/sintetico.py`
  (`dossier_sintetico`, `ficha_candidato`, `ficha_discrepancia`, `serie_sintetica`, `PNG_MINIMO`,
  `JPEG_MINIMO`) es la base de sus tests.
- Una ficha construida con `for_publication=False` que conserve una fuente sin licencia no entra en un
  dossier: la validación de `Dossier.card` exige licencia en cada fuente.
