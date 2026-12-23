# ADR 0162: Informe por destinatario como vista sobre el dossier: cuerpo HTML con carta, resumen y fichas, y anexos que son los dossiers de cada tramo

Fecha: 2026-12-22 · Estado: aceptado (decisiones P1–P3 del fundador del 2026-12-22, issue #571) · Historia #571 (feature #509; ADR 0061, 0070, 0105)

## Contexto
La feature #509 reúne los tramos aprobados vigentes de un municipio que van a un mismo destinatario
(ADR 0105) en un informe con carta (#569), índice y resumen (#570). El fundador decidió HTML
autocontenido como el dossier (ADR 0061) y las mismas comprobaciones de texto (#191). El dossier
de un tramo ya pesa hasta 8 MB por su serie de imágenes: en los manifiestos del piloto la serie
media de un tramo ocupa 1–2 MB en base64, así que un informe con la serie de cada tramo dentro pasa
del tope en cuanto tiene más de 4 o 5 tramos. `check_dossier` exige el aviso y la línea fija una sola
vez y un único `href` (el del sitio). La sede electrónica de la Comunidad de Madrid admite, con
carácter general, 10 ficheros de hasta 200 MB por solicitud y, en algunos trámites, 4 MB por
fichero y 15 MB en total (página «Necesito empezar» de sede.comunidad.madrid, leída el 2026-12-22).

El fundador contestó el 2026-12-22 a las tres preguntas del diseño, aceptando la recomendación en
cada una: **P1**, el informe va sin fotos y cada tramo lleva como anexo su dossier completo; **P2**,
los textos fijos del informe llevan marca con huella, como la carta, y la marca queda vacía hasta su
visto bueno; **P3**, la comprobación de campo no se conecta todavía y su etiqueta dice «no consta».

## Decisión
1. **El informe es una vista sobre el dossier, no un documento nuevo.** No se redefine la ficha de
   un tramo: el cuerpo reutiliza las secciones de `dossier_render` (cabecera, identificación con
   mapa, ficha de evidencia, ficha de inventario y fuente de la procedencia), hechas públicas con un
   prefijo de id y un nivel de título, sin cambiar la salida de `render_dossier` (huellas de `main`).
   La ficha de inventario del cuerpo dice que las imágenes están en el anexo, no «en este documento».
   Coordenadas: lo que el informe excluye son las de las entradas internas (revisión, trazados); las coordenadas EPSG:25830 de inicio y fin de la ficha de inventario se mantienen, heredadas del dossier (ADR 0070), por decisión del fundador del 2026-12-23.
2. **Un cuerpo por (destinatario, municipio)**, `<destinatario>/<ine>.html`: cabecera, portada,
   carta aprobada, índice de tramos, resumen, una sección por tramo en orden de revisión, el aviso
   general una sola vez (los añadidos de Catastro de cada ficha van en su tramo) y la procedencia
   sin repetir fuentes. Un índice `indice.html` por destinatario cuando se piden varios
   municipios, solo si se escribieron todos sus informes.
3. **Anexos (P1)**: el cuerpo va sin fotos. La serie de imágenes de cada tramo va en su anexo,
   `<ine>-anexos/NN-<candidate_id>.html`, que es su dossier completo
   (`GenerateDossierUseCase.prepare`, que prepara sin escribir). El cuerpo lo cita como texto, sin
   enlace. Cada fichero (cuerpo, anexo e índice) respeta el tope de 8.000.000 bytes y pasa
   `check_dossier` entero; el caso de uso vuelve a comprobar los anexos aunque ya vengan
   comprobados.
4. **Todo o nada por informe**: carta, cuerpo y anexos se generan y comprueban en memoria. Un fallo
   no escribe nada de ese informe y se nombra la regla o el tramo, nunca el texto. El sink escribe
   el cuerpo y los anexos de forma atómica: directorio y fichero temporales en `<destinatario>/`,
   el directorio de anexos anterior se aparta y se restaura si algo falla.
5. **Textos (P2)**: los del informe (`REPORT_TEXTS` en `domain/report_document.py`) llevan marca
   con huella (`REPORT_TEXT_VALIDATION`), como la carta. Las etiquetas del estado jurídico que ya
   tienen plantilla aprobada (#399, #810) y los rótulos de las fuentes históricas se importan, no
   se copian, y entran también en la huella. Sin las dos marcas vigentes (carta y textos) el comando
   se niega antes de leer nada. Hoy las dos son `None`.
6. **Comprobación de campo (P3)**: no se conecta con `curated/campo/` en esta historia. El valor
   `sin_comprobar` se pinta «No consta en este informe», para no afirmar que nadie lo comprobó.
7. **Capas**: entidad `ReportDocument` y render en el dominio (puros, sin reloj); caso de uso
   `GenerateMunicipalReportUseCase`, que compone `BuildMunicipalReportUseCase.execute` y
   `GenerateDossierUseCase.prepare` como funciones; port `ReportSink` y adapter
   `adapters/files/report_sink.py`; composition root en `cli/main.py` (comando `informe`). Sin red,
   sin LLM, sin base de datos ni dependencias nuevas.
8. **Un tramo con revisión provisional** hace fallar su municipio, con el mismo motivo que el
   dossier (la agregación de #570 lo comprueba).

## Alternativas descartadas
- **Serie de imágenes dentro del cuerpo con el tope de 8 MB**: casi todo informe real fallaría.
- **Subir el tope del cuerpo (p. ej. a 200 MB)**: un solo fichero, pero no cabe en los trámites
  de 4 MB por fichero, es pesado de imprimir y se aparta del tope que fija el ADR 0061.
- **Enlaces relativos del cuerpo a los anexos**: `check_dossier` los trata como recurso externo, y
  un enlace roto al mover los ficheros confundiría a quien lo recibe. El cuerpo cita el nombre.
- **Un `Report` con la ficha ya pintada**: mezclaría la agregación (#570) con el formato e
  impediría que #572 lo reutilice para otros formatos.
- **Textos estructurales sin marca, como el dossier (ADR 0061)**: el fundador prefirió la marca
  (P2), porque el informe va dirigido a una administración.

## Consecuencias
- Un informe de n tramos son 1 + n ficheros (más el índice). Para la sede de la Comunidad, más de
  10 ficheros se agrupan en un ZIP, cosa que hace quien presenta. El sistema no envía nada.
- #572 parte de `ReportDocument`, no del HTML.
- Cambiar un texto del informe o de la carta exige un nuevo visto bueno del fundador. Hasta que dé
  el primero, el comando no produce ningún informe.
- La comprobación de campo de cada tramo sale «No consta en este informe» hasta que una historia la
  conecte con `curated/campo/`.
- El nombre del anexo lleva el `candidate_id` (público en `revision.json`), no el id público del
  visor, que va en el índice del cuerpo.
