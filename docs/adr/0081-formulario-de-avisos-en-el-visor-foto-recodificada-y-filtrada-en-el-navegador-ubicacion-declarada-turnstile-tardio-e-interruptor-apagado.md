# ADR 0081 — Formulario de avisos en el visor: foto recodificada y filtrada en el navegador, ubicación declarada, Turnstile tardío e interruptor apagado

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-11-29
- Historias: #369 (feature #108, épica #7). Cumple el ADR 0058 (R1, R2, R5, R6, R8) y usa el contrato `aviso@1` del ADR 0077. Modifica la regla de hosts externos del ADR 0037 / CA1 de #85.
- Numeración: «el ADR de #369» en las issues = este ADR. Al crearlo, `main` llegaba al 0078 y las PR abiertas traían el 0079 (#384) y el 0080 (#393), así que es el 0081 (lección de #391).

## Contexto

El visor es estático (ADR 0037) y hasta ahora solo pedía teselas del IGN. Los avisos con foto (ADR 0058) exigen recodificar la foto en el navegador, que la ubicación la declare la persona y que el formulario lleve la información por capas. El receptor es un Worker de Cloudflare con Turnstile (ADR 0077), cuyo script tiene que cargarse desde `challenges.cloudflare.com` sin proxy ni caché («Proxying or caching this file will cause Turnstile to fail», documentación de Turnstile leída por el arquitecto el 2026-11-29). El ADR 0077 dejó sin verificar qué segmentos escribe el canvas de cada navegador al codificar JPEG. Los avisos no se abren hasta que exista la asociación responsable del tratamiento.

## Decisión

1. Dos módulos nuevos del visor: `site/avisos.js` (puro: contrato, validación, construcción del aviso, medidas, filtro de segmentos, distancia al tramo, lectura de la respuesta) y `site/vista-avisos.js` (DOM inyectado). `app.js` sigue siendo el único con `fetch`, `document` global, canvas y Turnstile; `mapa.js`, el único con Leaflet. El controlador sigue sin imports: recibe `avisos` (`abiertos`, `avisable`) por inyección.
2. La foto se decodifica con un `HTMLImageElement` (aplica la orientación), se dibuja en un canvas a ≤ 1600 px de lado largo sin ampliar y se codifica en JPEG con calidad 0,85, 0,75 o 0,6 hasta caber en 1.000.000 bytes. Los bytes del canvas pasan por un filtro con la lista blanca de segmentos del Worker; todo lo demás (EXIF, XMP, ICC, IPTC, comentarios, APPn, lo que siga al EOI) se quita. Si no cabe o no es admisible (otro SOF, un marcador desconocido), se rechaza en el navegador. Nada lee bytes del fichero original: solo entra al decodificador por un `URL.createObjectURL` que se revoca al decodificar.
3. La ubicación es el id público de la feature abierta y un punto opcional marcado en el mapa a ≤ 50 m del tramo (aproximación equirectangular; dentro de un polígono cuenta 0 m; valor inicial no validado), con 6 decimales. Ni el GPS del dispositivo ni el de la foto.
4. El envío es `multipart/form-data` `aviso@1`; las fotos van con nombre genérico (`foto-1.jpg`, `foto-2.jpg`); ni nombre, tamaño, fecha ni tipo originales salen. `credentials: "omit"`, `referrerPolicy: "no-referrer"`, `cache: "no-store"`, 30 s de espera. Nada se guarda en el navegador; el código de aviso solo vive en la pantalla de éxito.
5. Turnstile: primer y único script de terceros del sitio, insertado solo al abrir el formulario con el interruptor encendido; render explícito, `action = "aviso"`, `execution = "execute"`, `appearance = "interaction-only"`, reinicio tras cada intento. CA1 de #85 admite esa URL, la del receptor (`https://paso-comun-avisos.<subdominio>.workers.dev/avisos`) y la del comentario de validación de los textos, solo en `config.js`.
6. Interruptor `AVISOS_ABIERTOS = false` en `config.js`. Encenderlo exige una PR con receptor, sitekey, responsable, página de información completa en `site/` y la marca de validación del fundador de los textos del formulario (`AVISOS_TEXTOS_VALIDACION`: fecha, enlace al comentario y sha256 del JSON de `CONFIG.avisos.textos` con claves ordenadas, sin espacios y sin escapar lo no ASCII); un test lo comprueba (CA10 de #369).
7. Cualquier fallo del envío (respuesta que no sea `201` con un código válido, red, tiempo de espera, Turnstile que no carga o falla) muestra el mismo mensaje «no disponible» sin ofrecer otro canal y conserva el formulario, fotos preparadas incluidas.

## Consecuencias

- El ADR 0077 ya no depende de qué escriba el canvas de cada navegador: el filtro deja la salida dentro de su lista blanca, y el perfil ICC sigue rechazado en el Worker.
- Abrir el formulario envía la IP de la persona a Cloudflare (Turnstile); se dice en la información por capas. Cargar el visor no envía nada a Cloudflare.
- Las pruebas en navegador real (Chrome, Firefox, Safari de iOS, Chrome de Android) son manuales del fundador contra `[env.pruebas]` y se anotan en `docs/runbook-avisos.md` (apartado 8). Sin ellas la orientación y el multipart reales no están verificados.
- La página de información completa y el nombre del responsable llegan con la asociación; hasta entonces son `null` y el interruptor no puede encenderse. Los textos del formulario son un borrador pendiente de validación.
- #372 (mostrar avisos aprobados) y #410 (enganche del modo recorrer) reutilizan `avisable` y el formulario.
- Coste: 0 €; no añade servicios.

## Enmienda (ADR 0111, #541)

El texto de arriba no se reescribe; estas dos reglas cambian así (ADR 0109 y ADR 0111):

- §4: «Nada se guarda en el navegador» pasa a «Nada se guarda en el navegador salvo el borrador que la persona pide guardar (ADR 0109 y ADR 0111); el código de aviso y el correo nunca».
- §7: el fallo se clasifica (`red`, `reintentable`, `definitivo`) con su texto (`noDisponibleRed` para `red`, `noDisponible` para el resto), y en los dos primeros se ofrece «Guardar en este dispositivo». Sigue sin ofrecerse otro canal.
