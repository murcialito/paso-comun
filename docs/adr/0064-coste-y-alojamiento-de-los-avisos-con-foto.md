# ADR 0064 — Coste y alojamiento de los avisos con foto: opciones y estimación

- Estado: aceptada el 2026-11-29 con la decisión del fundador (https://github.com/murcialito/paso-comun/issues/104#issuecomment-7253140256): opción c1
- Fecha: 2026-11-29
- Historia: #104 (feature #98, épica #7). Relacionado con ADR 0021 (coste casi cero), 0035 (licencia de datos), 0037 (visor en GitHub Pages), 0040 (purga del historial), 0047 (revisión humana en `curated/`), 0053 (dominio propio) y 0058 (privacidad y moderación de los avisos, historia #102).
- Numeración: el diseño de la issue #104 decía «el siguiente libre»; al crearlo (2026-11-29) es el 0064.
- Decisión del fundador: elige **c1** (Cloudflare Worker + R2 en jurisdicción UE + Turnstile), con las fotos publicadas en un bucket de R2 y nunca en git, y da por buenos los supuestos de volumen ([comentario](https://github.com/murcialito/paso-comun/issues/104#issuecomment-7253140256), 2026-11-29). Antes había respondido a la pregunta del buzón ([comentario](https://github.com/murcialito/paso-comun/issues/104#issuecomment-7224132464), 2026-11-27).

## Contexto

Un aviso ciudadano confirma o desmiente un indicio publicado con una o varias fotos tomadas sobre el terreno.
Es la primera funcionalidad que recibe y guarda datos de terceros y la primera que puede tener coste recurrente.
El ADR 0021 y CLAUDE.md exigen un ADR con estimación de coste antes de diseñarla. El fundador prefiere coste cero o
casi cero y se reserva la decisión de backend y coste. El visor es estático en GitHub Pages (ADR 0037), con el
dominio `pasocomun.org` (ADR 0053).

La política de privacidad y moderación es el ADR 0058 (`0058-privacidad-y-moderacion-de-avisos-con-foto.md`, historia
#102, cerrada), aceptado el 2026-11-29; este ADR contrasta con sus restricciones R1–R10 tal como quedaron al
aceptarlo. Las respuestas del fundador a ese ADR que tocan a este: las fotos sin moderar se borran a los 3 meses, la
copia publicada no caduca (se retira con el tramo o a petición), el contacto dura como máximo 120 días y las fotos
publicadas se ceden en CC0. Este ADR compara cómo recibir, guardar y moderar, y cuánto cuesta. No implementa nada.

Nada de lo que sigue llama a un LLM: ni en la recepción, ni en la moderación, ni en la publicación.

### Supuestos

Son umbrales de producto, no decisiones de arquitectura. Confirmados por el fundador tal cual (pregunta 3 del
arquitecto, [respuesta](https://github.com/murcialito/paso-comun/issues/104#issuecomment-7253140256)).

| Supuesto | pocos | base | muchos |
|---|---|---|---|
| Avisos al mes | 5 | 30 | 300 |
| Fotos por aviso | 2 | 2 | 2 |
| Foto original del móvil | 3,5 MB | 3,5 MB | 3,5 MB |
| Foto reducida en el navegador (1600 px lado largo, JPEG) | 0,35 MB | 0,35 MB | 0,35 MB |
| Foto publicada (1024 px) | 0,15 MB | 0,15 MB | 0,15 MB |
| Avisos aprobados | 70 % | 70 % | 70 % |
| Visitas al visor al mes | 500 | 5.000 | 50.000 |
| Fotos vistas por visita | 3 | 3 | 3 |

Volúmenes derivados:

| Volumen | pocos | base | muchos |
|---|---|---|---|
| Entrada al mes, originales | 35 MB | 210 MB | 2,1 GB |
| Entrada al mes, reducidas | 3,5 MB | 21 MB | 210 MB |
| Publicadas acumuladas al año | 13 MB | 76 MB | 756 MB |
| Tráfico de fotos publicadas al mes | 0,2 GB | 2,3 GB | 22,5 GB |

Cálculo: entrada = avisos × 2 × tamaño; publicadas al año = avisos × 12 × 0,7 × 2 × 0,15 MB; tráfico = visitas × 3 × 0,15 MB.

## Opciones de recepción

### Opciones de recepción

| Id | Opción | Cómo llega el aviso | Datos de terceros | Proveedor nuevo |
|---|---|---|---|---|
| a1 | Issue de GitHub con formulario de issue | El visor enlaza a un formulario de issue con el id público del tramo prellenado; las fotos se adjuntan en el editor | Cuenta de GitHub del autor, fotos con EXIF tal cual, texto; todo público al instante | No |
| a2 | Correo | El visor abre un `mailto:` al buzón del proyecto (`contacto@pasocomun.org`, #227) con el id público del tramo en el asunto | Dirección de correo del autor (siempre: no se puede enviar sin ella), fotos originales con EXIF, texto; quedan en el buzón | No: es el buzón del proyecto (Zimbra de OVH, #227), con MX, SPF y DKIM configurados y DMARC pendiente |
| a3 | Canal público (grupo de mensajería o foro) | El visor enlaza al canal; se publica allí | Cuenta y teléfono o alias del autor, fotos, texto; públicos al instante | Sí |
| b1 | Formulario de terceros con subida de ficheros (Tally) | Formulario incrustado con el id del tramo como campo oculto | Fotos originales con EXIF, texto y lo que pida el formulario; guardados por el tercero (UE) | Sí |
| b2 | Formulario de terceros sin subida en la capa gratuita (Formspree) | Formulario propio del visor que envía a Formspree | Texto y, si se da, correo; las fotos no caben en la capa gratuita | Sí |
| b3 | Netlify Forms | Formulario del visor, que tendría que alojarse en Netlify | Fotos y texto guardados por Netlify | Sí, y mueve el alojamiento fuera de Pages |
| c1 | Backend mínimo sin servidor (Cloudflare Worker + R2 en jurisdicción UE + Turnstile) | Formulario propio del visor; el navegador reescala la foto y la vuelve a codificar (sin EXIF) antes de enviarla; el Worker comprueba tipo, tamaño y ausencia de metadatos y guarda en un bucket privado de pendientes | Foto reducida sin EXIF, texto y, si se da, un correo; en R2 (UE) | Sí |
| c2 | Servidor propio (VPS) | Igual que c1, con un servidor que hay que mantener | Igual que c1, en el VPS | Sí |

Google Forms: no evaluado (ver «No verificado»).

### Capas gratuitas consultadas

Todas las cifras se han vuelto a leer en la página primaria el 2026-11-29 (el arquitecto las leyó el 2026-11-27; no
ha cambiado ninguna).

| Proveedor | Límite de la capa gratuita | Precio al salir de ella | Fuente primaria | Consultada |
|---|---|---|---|---|
| GitHub (adjuntos) | Imágenes hasta 10 MB; «For public repositories, uploaded files can be accessed without authentication» | — | https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/attaching-files | 2026-11-29 |
| GitHub (repo) | «ideally less than 1 GB, and less than 5 GB is strongly recommended»; bloquea ficheros > 100 MiB | — | https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github | 2026-11-29 |
| GitHub Pages | Sitio publicado ≤ 1 GB; ancho de banda, límite blando de 100 GB/mes | — | https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits | 2026-11-29 |
| Correo (OVH Zimbra, `contacto@pasocomun.org`) | 15 GB de buzón (Zimbra Starter) | La página lista Starter a 0,30 €/mes/cuenta + IVA (0,36 € con IVA); el fundador dice que va incluido con el dominio (#227) | https://www.ovhcloud.com/es-es/emails/zimbra-emails/ | 2026-11-29 |
| Tally | Envíos ilimitados; 10 MB por fichero en el bloque de subida; datos en Europa | Pro, 24 $/mes | https://tally.so/pricing | 2026-11-29 |
| Formspree | 50 envíos/mes; 0 GB de subida | Personal, 15 $/mes (120 $/año): 200 envíos y 1 GB | https://formspree.io/plans | 2026-11-29 |
| Netlify | Formularios ilimitados, sin consumir créditos; 300 créditos/mes con límite duro; ancho de banda, 20 créditos por GB | Personal, 9 $/mes | https://www.netlify.com/pricing/ y https://docs.netlify.com/manage/accounts-and-billing/billing/billing-for-credit-based-plans/credit-based-pricing-plans/ | 2026-11-29 |
| Cloudflare Workers | 100.000 peticiones/día; 10 ms de CPU por invocación | Mínimo 5 $/mes por cuenta | https://developers.cloudflare.com/workers/platform/pricing/ | 2026-11-29 |
| Cloudflare R2 | 10 GB-mes; 1 M operaciones A/mes; 10 M operaciones B/mes; salida gratis | 0,015 $/GB-mes; 4,50 $/M A; 0,36 $/M B | https://developers.cloudflare.com/r2/pricing/ | 2026-11-29 |
| Cloudflare R2 (jurisdicción) | Bucket con jurisdicción UE; «Once an R2 bucket is created, the jurisdiction cannot be changed» | La página no dice que cueste más | https://developers.cloudflare.com/r2/reference/data-location/ | 2026-11-29 |
| Cloudflare R2 (ciclo de vida) | Reglas que borran objetos tras N días; «An object is no longer billable once it has been deleted» | — | https://developers.cloudflare.com/r2/buckets/object-lifecycles/ | 2026-11-29 |
| Cloudflare Turnstile | Hasta 20 widgets; desafíos ilimitados; gratis | — | https://developers.cloudflare.com/turnstile/plans/ | 2026-11-29 |
| Hetzner Cloud | Sin capa gratuita; desde 5,49 €/mes sin IVA | — | https://www.hetzner.com/cloud/ | 2026-11-29 |

### No verificado

- Si GitHub quita el EXIF de las imágenes adjuntas: la documentación no lo dice. Se supone que no.
- Cómo borra el autor un adjunto de GitHub ya enlazado: la página oficial no lo dice; un hilo de la comunidad remite a Soporte.
- Que el buzón de OVH sea gratis: la página primaria lo lista a 0,30 €/mes + IVA y no menciona que vaya incluido con el dominio; el «incluido» es la palabra del fundador (#227), no una página del proveedor. El coste de a2 se da como 0 € con esa salvedad.
- Precio mensual de Formspree Personal: la página dice 15 $/mes en la descripción del plan y 10 $/mes en la rejilla con el selector «mensual». Se toma 15 $ (el mayor).
- Qué hace Netlify al llegar al límite duro de créditos del plan gratuito (¿pausa el sitio?): ni la página de precios ni la de planes por créditos lo dicen, y la página de proyectos pausados respondió 404 el 2026-11-29.
- Recursos (vCPU, RAM, tráfico) del plan más barato de Hetzner: la página no da la tabla.
- Si 10 ms de CPU bastan para que el Worker compruebe la ausencia de metadatos en una foto de 0,35 MB: se mide en la historia de implementación.
- Si Tally, Formspree o Netlify permiten borrar envíos por lotes desde una API: no consultado.
- Google Forms: no evaluado (subir ficheros exige cuenta de Google según conocimiento previo, sin verificar).

### Coste mensual por escenario

Con los supuestos de arriba. Coste en la capa gratuita salvo que se indique.

| Id | pocos | base | muchos | Qué se rompe primero |
|---|---|---|---|---|
| a1 | 0 € | 0 € | 0 € | Nada de coste; los adjuntos viven fuera de git (no cuentan para el tamaño del repo) |
| a2 | 0 € | 0 € | 0 € | Cuota del buzón (15 GB): 2,1 GB/mes de originales en «muchos» lo llena en unos 7 meses si no se borran en plazo |
| a3 | 0 € | 0 € | 0 € | Nada de coste; la moderación llega tarde porque ya es público |
| b1 | 0 € | 0 € | 0 € | Uso razonable de Tally; Pro, 24 $/mes |
| b2 | 0 € sin fotos; 15 $ con fotos | 0 € sin fotos; 15 $ con fotos | > 15 $ (300 envíos superan los 50 gratis y los 200 de Personal) | 50 envíos/mes; sin subida de ficheros gratis |
| b3 | 0 € | 0 € | 9 $ o sitio limitado: 22,5 GB de fotos ≈ 450 créditos > 300 | Créditos de ancho de banda |
| c1 | 0 € | 0 € | 0 € (≈ 1 GB en R2 tras un año, < 10 GB) | Peticiones > 100.000/día (5 $/mes) o > 10 GB en R2 (0,015 $/GB-mes) |
| c2 | ≈ 6,64 € con IVA | ≈ 6,64 € | ≈ 6,64 € o plan mayor | Mantenimiento del servidor |

En c1, las operaciones están muy lejos de los límites: «muchos» son unas 600 escrituras (A) y unas 150.000 lecturas
(B) al mes si las fotos publicadas se sirven desde R2, frente a 1 M y 10 M gratis. Como la copia publicada no caduca
(ADR 0058, «Conservación y borrado»), las publicadas se acumulan: en «muchos», unos 756 MB al año, así que los 10 GB
gratis de R2 dan para unos 13 años; los pendientes (como máximo 3 meses, unos 0,6 GB en «muchos») apenas cuentan.
c2 = 5,49 € × 1,21 de IVA.

## Almacenamiento

### Almacenamiento

Dónde vive la copia publicada (reducida y tapada) y, si se guarda algo más, lo pendiente. La columna R4 contrasta con
el ADR 0058 (sección «Restricciones para las historias del flujo de avisos», R4: ni fotos, tampoco la copia publicada,
ni contacto en git).

| Dónde | Coste | Licencia | Historial de git | Borrado | R4 (ADR 0058) |
|---|---|---|---|---|---|
| repo | 0 €; el repo y Pages tienen 1 GB recomendado y máximo publicado: «muchos» lo alcanza en poco más de un año | La foto entra en el repo; quien la envía la cede en CC0 (respuesta a la pregunta 2 del ADR 0058), compatible con la licencia de datos del proyecto (ADR 0035) | Cada foto queda en el historial para siempre | Borrar a petición exige reescribir el historial (ADR 0040) y no alcanza a los clones ni a las cachés | incumple |
| repo aparte de fotos publicadas, con historial aplanado | 0 € | Igual que repo | Un solo commit; se reescribe con `push --force` en cada publicación o borrado | Borrar es un commit nuevo aplanado; no alcanza a clones previos ni a cachés | incumple |
| objetos (R2, bucket privado de pendientes y público de publicadas) | 0 € hasta 10 GB-mes | Igual; la licencia va en la procedencia de cada foto | Fuera de git: en git solo va la referencia (id, sha256, licencia, fecha) | Borrado real por objeto, inmediato; los pendientes caducan solos con una regla de ciclo de vida | cumple |
| no se guardan | 0 € | Igual | Nada en git salvo la reducida publicada, si se publica | El original y lo rechazado se borran al moderar; solo existe la reducida publicada | incumple si la reducida se publica desde Pages (es git); cumple solo combinada con objetos |

En todas, los originales y las fotos sin moderar nunca entran en git. Por R4, la única forma de publicar la copia
que no exige purgar historiales es un almacenamiento de objetos: el sitio de Pages, como sale de git, solo puede
llevar la referencia a la foto, nunca la foto.

## Moderación

### Moderación

Sin LLM: ninguna herramienta de moderación llama a un LLM ni a reconocimiento automático de caras o matrículas
(ADR 0058, «Personas y matrículas» §3 y R6). La moderación es humana, con la lista de comprobación del ADR 0058
(sección «Moderación» §2), y la publicación pasa por una PR en `curated/` (guardia de `fusionar.yml`, ADR 0047).

Pasos por aviso: abrir, leer la lista de comprobación, comprobar caras, matrículas, carteles con nombres, referencia
catastral y lenguaje, **tapar a mano con un rectángulo opaco** lo identificable (ADR 0058, «Personas y matrículas»
§1–2), quitar metadatos y reducir (script local sin red, si la opción no lo hace ya), asociar al tramo, anotar en
`curated/` y abrir la PR. Los minutos incluyen el tapado cuando hace falta.

| Id | Minutos por aviso (estimación) | pocos (h/mes) | base (h/mes) | muchos (h/mes) |
|---|---|---|---|---|
| a1 | 6–12 (y retirar a mano lo que no pasa, que ya era público) | 0,5–1 | 3–6 | 30–60 |
| a2 | 8–12 (descargar, quitar metadatos, reducir, tapar) | 0,7–1 | 4–6 | 40–60 |
| a3 | 6–12 (moderación a posteriori) | 0,5–1 | 3–6 | 30–60 |
| b1 | 7–10 | 0,6–0,8 | 3,5–5 | 35–50 |
| b2 | 2–4 (solo texto: no hay fotos) | 0,2–0,3 | 1–2 | 10–20 |
| b3 | 7–10 | 0,6–0,8 | 3,5–5 | 35–50 |
| c1 | 5–8 (metadatos y tamaño ya resueltos; queda el tapado) | 0,4–0,7 | 2,5–4 | 25–40 |
| c2 | 5–8 | 0,4–0,7 | 2,5–4 | 25–40 |

Cálculo: horas = avisos al mes × minutos / 60. Escala lineal: no hay economía de escala porque cada foto se mira y
se tapa a mano. Con una persona, «base» es asumible (unas 4 h al mes) y «muchos» no (25–60 h al mes): necesita
moderadores designados por el fundador (lista en el repositorio, respuesta a la pregunta 3 del ADR 0058) con permiso solo sobre `curated/avisos/`, o un tope
de avisos al mes por municipio.

## Riesgos

### Riesgos

- **Abuso y spam**: a1 y a3 publican antes de moderar; a2 recibe spam de correo en el buzón del proyecto; b1 depende del antispam del tercero; c1 usa Turnstile y un límite por IP y día en el Worker. En todas, nada se publica sin moderación salvo en a1 y a3. El spam cuesta tiempo de moderación, no dinero, salvo en b2 (cada envío cuenta para los 50 gratis).
- **Caída del servicio gratuito**: si cae el receptor, el visor no recibe avisos nuevos pero sigue sirviendo lo publicado (es estático). El botón de aviso muestra que el envío no está disponible; no ofrece el correo como alternativa, porque a2 incumple R1 y R5 del ADR 0058.
- **Dependencia de un proveedor**: b1, b3 y c1 atan la recepción a un tercero; los datos pendientes se exportan y las fotos publicadas viven en un bucket con API S3, que se puede migrar. La jurisdicción UE de R2 no se puede cambiar después de crear el bucket: migrar es copiar a otro.
- **Se supera la capa gratuita**: c1 pasa a 5 $/mes (Workers) o céntimos (R2); b1 a 24 $/mes; b2 a 15 $/mes; b3 limitado por créditos (sin verificar qué hace Netlify al límite). El ADR 0021 exige pedir decisión al fundador antes de pagar: la implementación avisa al acercarse al 80 % y nunca activa un plan de pago sola.
- **Datos de terceros en un tercero**: b1 y a2 guardan originales con EXIF fuera del control del proyecto hasta que se borran.
- **Cifra caducada**: las capas gratuitas cambian; ver «Consecuencias».

## Cumplimiento de privacidad

### Cumplimiento de privacidad

Restricciones del ADR 0058 (`0058-privacidad-y-moderacion-de-avisos-con-foto.md`), sección «Restricciones para las
historias del flujo de avisos», con la sección de ese ADR que las desarrolla:

- R1, el original con metadatos no se guarda y se recodifica en origen y al recibir («Metadatos de la foto» §1–3);
- R2, la ubicación es un tramo publicado declarado, nunca el GPS de la foto («Metadatos de la foto» §4);
- R3, nada se publica sin aprobación humana («Moderación» §1);
- R4, ni fotos ni contacto en git y almacenamiento con borrado efectivo («Conservación y borrado»);
- R5, contacto opcional, solo correo, solo para moderadores y nunca publicado («Contacto» §1–4);
- R6, ninguna foto ni contacto a un LLM ni a un tercero distinto del proveedor elegido («Personas y matrículas» §3);
- R7, plazos con un proceso por lotes verificable y borrado a petición con el código de aviso («Conservación y borrado» y «Contacto» §5);
- R8, el texto público es una de las tres plantillas («Lenguaje del aviso»);
- R9, un aviso no cambia el estado de un indicio ni de un candidato («Moderación» §4);
- R10, ningún dato de quién posee la finca ni referencia catastral entra ni sale con el aviso («Moderación» §2).

R4 se juzga aquí sobre lo que guarda la recepción; dónde se publica la copia está en «Almacenamiento» (solo `objetos`
cumple). Ningún veredicto del borrador del arquitecto se ha mantenido sin contrastar: con las restricciones escritas
del ADR 0058, a2 pasa a incumplir R1 (el original con EXIF queda en el buzón), R5 (no se puede enviar un correo sin
dar una dirección) y R7 (sin código de aviso ni borrado por lotes), y b1 pasa a incumplir R1 y R7.

| Id | R1 | R2 | R3 | R4 | R5 | R6 | R7 | R8 | R9 | R10 |
|---|---|---|---|---|---|---|---|---|---|---|
| a1 | incumple: los adjuntos conservan EXIF y son públicos | cumple | incumple: público al instante | incumple: el autor no puede borrar el adjunto | incumple: la cuenta de GitHub es pública y obligatoria | cumple | incumple: sin borrado por lotes ni a petición | incumple: el texto libre se publica tal cual | cumple | incumple: el texto se publica sin revisar |
| a2 | incumple: el original con EXIF queda en el buzón y nada lo recodifica al recibir | cumple | cumple | cumple | incumple: la dirección del remitente es obligatoria | cumple | incumple: borrado manual en el buzón, sin proceso por lotes ni código de aviso | cumple | cumple | cumple |
| a3 | incumple: el canal guarda y publica el original | incumple: la ubicación queda en texto libre o la comparte el canal | incumple: público al instante | incumple: el proyecto no puede borrar en el canal | incumple: la cuenta es pública | incumple: lo ve cualquiera en el canal | incumple: el proyecto no controla los plazos | incumple: el texto libre se publica tal cual | cumple | incumple: el texto se publica sin revisar |
| b1 | incumple: Tally guarda el original con EXIF | cumple | cumple | cumple | cumple | cumple | incumple: borrado manual en el panel; sin verificar si hay API de borrado | cumple | cumple | cumple |
| b2 | cumple | cumple | cumple | cumple | cumple | cumple | incumple: borrado manual en el panel; sin verificar si hay API de borrado | cumple | cumple | cumple |
| b3 | incumple: el visor puede recodificar antes de enviar, pero nada propio lo comprueba al recibir | cumple | cumple | cumple | cumple | cumple | incumple: borrado manual; sin verificar si hay API de borrado | cumple | cumple | cumple |
| c1 | cumple | cumple | cumple | cumple | cumple | cumple | cumple | cumple | cumple | cumple |
| c2 | cumple | cumple | cumple | cumple | cumple | cumple | cumple | cumple | cumple | cumple |

Notas:

- b2 cumple R1 porque no recibe fotos: no sirve para avisos con foto.
- c1 cumple R1 porque el navegador recodifica antes de enviar y, al recibir, el Worker rechaza cualquier fichero con metadatos; la recodificación «al recibir» que pide el ADR 0058 §3 la hace la herramienta de moderación antes de publicar. Si el fundador exige recodificar en el propio Worker, depende de la medida de CPU de «No verificado».
- c1 cumple R7 con reglas de ciclo de vida de R2 (pendientes a los 3 meses, rechazadas a los 7 días; ADR 0058, «Conservación y borrado») y el borrado por objeto a petición con el código de aviso, que genera el visor.
- c2 cumple todo, pero con coste fijo y un servidor que mantener.

## Decisión

### Recomendación

La recomendación se dejó **pendiente del fundador** y él la ha aceptado: el ADR está `aceptada`. El arquitecto
recomendaba empezar con a2 (correo); al contrastarla con el ADR 0058, a2 incumple R1, R5 y R7, así que la
recomendación pasó a c1, y es la que el fundador elige:

1. **c1 (Cloudflare Worker + R2 en jurisdicción UE + Turnstile)**: coste 0 € en los tres escenarios, la única opción
   gratuita que cumple R1–R10, la foto sale del móvil ya sin EXIF y reducida, los pendientes caducan solos y el
   borrado es real. Exige su propio ADR de proveedor (Cloudflare) y unas tres historias en la feature #108
   (formulario del visor, Worker, herramienta de moderación).
2. **Fotos publicadas en un bucket público de R2, nunca en git** (R4): en git y en Pages solo la referencia (id,
   sha256, licencia, fecha).
3. **a2 (correo) queda como alternativa descrita, no como paso inicial**: incumple R1, R5 y R7 del ADR 0058. El buzón
   `contacto@pasocomun.org` sirve para pedir el borrado sin código y para consultas, no para recibir fotos.
4. Descartadas: a1 y a3 (publican antes de moderar), b1 (guarda originales con EXIF en un tercero), b2 (sin fotos
   gratis), b3 (obliga a dejar Pages, no comprueba nada al recibir y su capa gratuita no aguanta «muchos»), c2 (coste
   fijo y mantenimiento sin ventaja sobre c1).

Decisión del fundador: aceptada, opción c1, el 2026-11-29 ([comentario en la issue #104](https://github.com/murcialito/paso-comun/issues/104#issuecomment-7253140256)).
Los supuestos de volumen quedan confirmados tal cual.

## Consecuencias

- La implementación de c1 (formulario del visor, Worker, herramienta de moderación por CLI) sale en la feature #108, con su ADR de proveedor (Cloudflare) en esa historia.
- Antes de abrir los avisos tiene que existir la asociación responsable del tratamiento (ADR 0058, «Preguntas al fundador»).
- Las cifras de capa gratuita caducan: cualquier historia que implemente la opción vuelve a comprobarlas en la página primaria y actualiza esta tabla.
- Ningún plan de pago se activa sin decisión del fundador.
- Si cambia alguna restricción del ADR 0058, se revisa la tabla de «Cumplimiento de privacidad» y la decisión.
