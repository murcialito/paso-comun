# ADR 0111 — Borrador del aviso en el dispositivo: IndexedDB con clave fuera de línea, gestor puro con almacén y reloj inyectados, clasificación del fallo y comprobación previa

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-05
- Historias: #541 (feature #108, épica #7). Desarrolla el ADR 0109 (política del borrador) y enmienda el ADR 0081 §4 y §7. Relacionado con ADR 0058, 0077 y 0095 (patrón de módulo puro con entorno inyectado).
- Numeración: el diseño de #541 decía «numerar justo antes de crearlo». Al crearlo, `main` llegaba al 0109 y las PR abiertas traían el 0108 (#605) y el 0110 (#612), así que es el 0111 (lecciones de #390 y #480).

## Contexto

El ADR 0109 decide que el formulario de avisos distinga el fallo de conexión, compruebe al abrirse si el receptor responde y deje guardar el aviso en el dispositivo, con una política cerrada (qué se guarda, cuándo se envía, cuándo se borra, tope de 5 y caducidad de 7 días). Falta decidir dónde se guarda, cómo se garantiza que el valor guardado tenga solo las claves de la política, cómo se prueba sin navegador y cómo se clasifican las respuestas. El ADR 0081 §4 decía «nada se guarda en el navegador» y §7 «cualquier fallo, el mismo mensaje».

## Decisión

1. **Almacén**: IndexedDB del navegador, base `paso-comun-borradores` v1, almacén `borradores` con `autoIncrement` y clave fuera de línea: el valor tiene exactamente `municipio`, `capa`, `trail_public_id`, `sentido`, `mes_visita`, `mayor_14`, `fotos` (1–2 `Uint8Array`, las mismas que se enviarían: idénticas a su salida del filtro y dentro del tope), `guardado_en` (ISO 8601 UTC) y `punto` solo si lo hay. Ni correo, ni token, ni código, ni nada del fichero original. Se descarta `localStorage` (no guarda binarios sin base64 y su cuota es de unos 5 MB) y la Cache API (es para respuestas HTTP). Las fotos van como `Uint8Array` y no como `Blob` (Safari ha tenido fallos con `Blob` en IndexedDB).
2. **Tope atómico**: contar y añadir en una sola transacción `readwrite`, para que dos pestañas no pasen de 5.
3. **Módulo puro** `site/borradores-avisos.js` con el almacén (`listar`, `anadirSiCabe`, `borrar`) y el reloj inyectados: forma, caducidad (más de 7 días), no válidos (forma rota, foto que no pasa el filtro o el tope, fecha no válida o más de 1 día en el futuro), tope y barrido. No recibe `fetch`: no puede enviar nada por su cuenta. `app.js` aporta IndexedDB (`globalThis.indexedDB`, único acceso del sitio), `fetch`, temporizadores y la fecha.
4. **Barrido** al abrir el visor, antes de pintar nada de los borradores: con el interruptor encendido, siempre; con él apagado, solo si `indexedDB.databases()` dice que la base existe (nunca se crea una base con los avisos cerrados) y sin pintar nada de los borradores. Los no válidos se borran sin contarse como caducados. Antes de enviar un borrador se vuelve a leer y a comprobar.
5. **Clasificación del fallo** en `site/avisos.js` (`interpretarEnvio`): `red` (rechazo de `fetch`, tiempo agotado, Turnstile que no carga o falla), `reintentable` (`429`, `5xx`, `201` sin código válido u otro estado no 4xx) y `definitivo` (resto de `4xx`, o un aviso que no se puede construir). Se ofrece guardar con `red` y `reintentable`. Textos: `noDisponibleRed` para `red`, `noDisponible` para el resto. El código de error del Worker no se lee.
6. **Comprobación previa** al abrir el formulario o la lista: `GET` al receptor en modo `no-cors`, sin credenciales ni *referrer*, sin caché, tope de 10 s (valor inicial no validado); cualquier respuesta, también opaca, cuenta como alcanzable. El Worker responde `metodo_no_permitido` antes de leer nada, así que no toca R2 ni los límites. Nunca al cargar el visor.
7. **Interfaz**: un diálogo propio `#borradores` (fuera de la ficha, sin tocar el controlador) abierto desde un control de la cabecera que solo aparece con borradores vigentes y el interruptor encendido; cada envío vuelve a pedir el correo (opcional) y un token nuevo. Una sola rutina de envío (`enviarAlReceptor`) sirve al formulario y a la lista. El aviso de uso (`aviso_uso@1`, #499) no tiene borrador.
8. **Éxito y borrado**: con un `201` y código válido se borra el borrador y se muestra el código como en #369; si ese borrado falla, el código se muestra igual y el borrador sigue hasta que la persona lo borre o caduque (un reenvío daría un segundo aviso, que el ADR 0109 §8 acepta).

## Enmienda del ADR 0081

- §4: «Nada se guarda en el navegador» pasa a «Nada se guarda en el navegador salvo el borrador que la persona pide guardar (ADR 0109 y este ADR); el código de aviso y el correo nunca».
- §7: el fallo se clasifica (`red`, `reintentable`, `definitivo`) con su texto, y en los dos primeros se ofrece guardar.

La nota está también al final del ADR 0081, sin reescribir su texto.

## Consecuencias

- Coste: 0 €; sin proveedor ni dependencia nuevos. Una petición más al Worker por apertura del formulario o de la lista.
- El test de #369 CA9 admite `globalThis.indexedDB` en `app.js` como único acceso a IndexedDB del sitio.
- Un reenvío tras perder la respuesta crea un segundo aviso (ADR 0109 §8).
- Limitación: un navegador sin `indexedDB.databases()` (Firefox anterior a 126) con el interruptor apagado no barre hasta que se vuelva a encender; el borrador sigue solo en su dispositivo.
- La fecha del resumen de la lista es la local del navegador; el barrido y la caducidad usan instantes UTC.
- No verificado: el comportamiento real de IndexedDB y de la expulsión de almacenamiento de Safari de iOS; se prueba en #440 (CA9 de #541, `docs/runbook-avisos.md` §8). `app.js` no se ejecuta en los tests de Node: el adaptador de IndexedDB solo se ha comprobado leyendo el fuente.
- Los textos nuevos, incluidos `borradoresCerrar` y `borradorResumen`, entran en la huella de `AVISOS_TEXTOS_VALIDACION`; el interruptor sigue sin poder encenderse sin el visto bueno del fundador.
