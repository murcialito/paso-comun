# ADR 0109 — Bloqueos de IPs de Cloudflare: formulario de avisos resistente al fallo y riesgo documentado; sin dominio propio ni receptor de respaldo

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-02
- Historias: #533 (épica #7); el código sale en #541 (feature #108). Relacionado con ADR 0053 (dominio en OVH), 0058 (privacidad de los avisos), 0064 (alojamiento de los avisos), 0077 (receptor en Workers), 0078 (backoffice), 0081 (formulario del visor) y 0095 (medición).
- Numeración: «el ADR de #533» en las issues = este ADR.

## Contexto

El 2026-12-02 por la tarde, durante un partido de fútbol, el backoffice (`paso-comun-revision.<subdominio>.workers.dev`, ADR 0078) daba `ERR_CONNECTION_TIMED_OUT` desde la red del fundador. Sus dos IPs de Cloudflare (`188.114.96.5` y `188.114.97.5`) no aceptaban conexiones en el puerto 443, mientras otra IP de Cloudflare (`104.19.194.29`, la del login de Access) y `pasocomun.org` (GitHub Pages) sí respondían.

La explicación más probable es un bloqueo de IPs aplicado por las operadoras en España durante las retransmisiones de fútbol, que alcanza a direcciones compartidas de Cloudflare. **No está confirmado**: no se comprobó desde otra red en ese momento ni se sabe qué operadora ni qué orden lo aplicaría. Ese mismo día, horas después, la lista de IPs bloqueadas del monitor público hayahora.futbol incluía `188.114.96.5` y `188.114.97.5` (ver «Comprobaciones»); el propio monitor advierte que sus datos son observaciones suyas y no un listado oficial.

No se opina sobre la legalidad de los bloqueos.

Qué se ve afectado:

- **Receptor de avisos** (ADR 0077): está en `workers.dev`, en la misma red. El formulario (ADR 0081) carga además Turnstile desde `challenges.cloudflare.com`, también de Cloudflare. Hoy cualquier fallo muestra «El envío no está disponible ahora mismo», tras hasta 30 s de espera, y el formulario solo se conserva mientras la página siga abierta: nada se guarda en el navegador. Si la persona cierra la pestaña, el aviso se pierde. Los fines de semana, cuando más gente sale al campo, es cuando más partidos hay.
- **Backoffice** (ADR 0078): no carga. Una decisión cuyo envío falla no se registra y la página dice «No se pudo contactar con el servidor. No se sabe si se registró tu decisión: recarga la página y comprueba tu estado antes de repetirla.» Lo ya registrado está en R2 y no se pierde.
- **Fotos publicadas** (ADR 0064, bucket público de R2): el monitor también lista direcciones descritas como «Cloudflare R2»; si el visor las muestra (#372), pueden no cargar durante un partido.
- **Visor**: no, mientras siga en GitHub Pages.

Los avisos siguen cerrados (interruptor `AVISOS_ABIERTOS = false`) hasta que exista la asociación y se cierre #440.

## Comprobaciones

Hechas el 2026-12-02 por el arquitecto desde el entorno del agente en GitHub Actions (fuera de España, no una red de España), con DNS sobre HTTPS de `dns.google` y lectura de las páginas primarias. «sí» = leído entero; «en parte» = leído solo en parte; «no» = no hecho.

| Comprobación | Hecha | Fecha | Desde dónde | Resultado |
|---|---|---|---|---|
| Página del monitor `https://hayahora.futbol/` | sí | 2026-12-02 | entorno del agente en GitHub Actions | Publica las IPs que sus mediciones ven bloqueadas, por operadora y en conjunto (`/estado/blocked-any.txt`, `/estado/blocked-<operadora>.txt`, `/estado/data.json`, registros A de `blocked.dns.hayahora.futbol`). «Estos datos reflejan nuestras observaciones y no constituyen un listado oficial de órdenes de bloqueo». |
| `blocked.dns.hayahora.futbol` A | sí | 2026-12-02 | entorno del agente en GitHub Actions | Unos 281 registros, TTL 30. Contiene `188.114.96.5` y `188.114.97.5`; no `104.19.194.29`. Contiene muchas direcciones `104.21.x` y `172.67.x`. Es el estado en el momento de la consulta, no el de la hora del fallo ni el de una operadora concreta. |
| `https://hayahora.futbol/estado/data.json` | en parte | 2026-12-02 | entorno del agente en GitHub Actions | Leídos los primeros 100.000 de 5.295.409 caracteres: `ip`, `isp`, `description` («Cloudflare», «Cloudflare R2») y `stateChanges` con instantes UTC; hay entradas del 2026-12-02. Las IPs del caso no aparecen en lo leído, lo que no quiere decir que no estén. |
| `https://hayahora.futbol/blocked-any.txt` | no | 2026-12-02 | entorno del agente en GitHub Actions | `404` (la ruta buena es `/estado/blocked-any.txt`, que no se leyó). |
| `workers.dev` A | sí | 2026-12-02 | entorno del agente en GitHub Actions | `104.18.12.15`, `104.18.13.15`. |
| IPs de `paso-comun-revision` y `paso-comun-avisos` en `<subdominio>.workers.dev` | no | — | — | El subdominio no está en el repositorio; las IPs del caso son las observadas por el fundador. |
| `challenges.cloudflare.com` A (Turnstile) | sí | 2026-12-02 | entorno del agente en GitHub Actions | `104.18.94.41`, `104.18.95.41`; no estaban en la lista del monitor en ese momento. |
| `pasocomun.org` NS | sí | 2026-12-02 | entorno del agente en GitHub Actions | `ns17.ovh.net.`, `dns17.ovh.net.` (OVH). |
| Requisitos de un Custom Domain de Workers (`https://developers.cloudflare.com/workers/configuration/routing/custom-domains/`) | sí | 2026-12-02 | entorno del agente en GitHub Actions | Exige «an active Cloudflare zone»; «You cannot create a Custom Domain on a hostname with an existing CNAME DNS record or on a zone you do not own». No dice si vale la configuración parcial (CNAME). |
| Tipos de zona de Cloudflare (configuración parcial) | no | — | — | No leída. |
| IPs que tendría `avisos.pasocomun.org` en una zona Free (resolución DNS del dominio propio y si cae en los mismos rangos que `workers.dev`) | no | — | — | Solo se sabría tras activar la zona en Cloudflare. |
| Resolución y conexión desde una red de España | no | — | — | Sin red en España; no se puede confirmar el bloqueo. |
| Borrado del almacenamiento por Safari de iOS tras 7 días sin visita | no | — | — | Lo comprueba #541 en la prueba de #440. |

Un canal no leído no equivale a «no hay» (lección de #26).

## Opciones

### Opción 1 — Formulario resistente al fallo

El formulario distingue un fallo de conexión de un rechazo, lo dice con un texto claro, comprueba al abrirse si el receptor responde (antes de que la persona lo rellene) y le deja **guardar el aviso en su dispositivo** para enviarlo ella más tarde. No cambia el Worker ni el contrato `aviso@1`.

- Coste recurrente: 0 €. El almacenamiento es el del navegador de la persona; la comprobación previa es una petición más al Worker cuando se abre el formulario (dentro de las 100.000 diarias de Workers Free).
- Privacidad: el borrador queda solo en el dispositivo y el proyecto no recibe nada hasta que la persona pulsa «Enviar», así que no es un tratamiento nuevo del responsable; pero es una copia de la foto fuera del flujo de plazos del ADR 0058, así que necesita su propia política (abajo). La comprobación previa envía la IP a Cloudflare en el mismo momento en que ya lo hace Turnstile (ADR 0081, «Consecuencias»). Enmienda el ADR 0081 §4 («nada se guarda en el navegador») y §7.
- Limitación: no evita el fallo; lo hace visible y recuperable.

### Opción 2 — Dominio propio para el Worker (p. ej. `avisos.pasocomun.org`)

- Requisito: un Custom Domain de Workers exige una zona activa en Cloudflare. La zona de `pasocomun.org` está en OVH (ADR 0053): habría que trasladar los servidores de nombres a Cloudflare con todos los registros, el correo `contacto@pasocomun.org` incluido. La configuración parcial (CNAME) no está verificada (página no leída).
- Efecto sobre los rangos: no garantizado. Una zona Free de Cloudflare usa direcciones compartidas que asigna Cloudflare y que el proyecto no elige; el monitor lista muchas `104.21.x` y `172.67.x`. Y las direcciones bloqueadas cambian de un partido a otro. Aunque hoy cayera fuera, mañana podría no hacerlo. Turnstile seguiría en `challenges.cloudflare.com`.
- Coste recurrente: 0 € en el plan Free de la zona; el coste es de trabajo y riesgo (mover el DNS y el correo, cambiar el ADR 0053).
- Privacidad: sin cambios.

### Opción 3 — Receptor de respaldo en otro proveedor

- Un segundo receptor fuera de Cloudflare al que el formulario recurre si el primero no responde.
- Exige un proveedor nuevo con su ADR y estimación, cumplir otra vez R1–R10 del ADR 0058 (almacenamiento en la UE, borrado real, ciclo de vida, sin registros), un segundo almacén que la herramienta de moderación (#370) tendría que leer, y otra protección contra abusos: Turnstile es de Cloudflare y caería con el receptor. No se ha comprobado que otros proveedores queden fuera de estos bloqueos.
- Coste recurrente: sin estimar (no hay proveedor elegido); como mínimo, mantener dos receptores.
- Privacidad: los datos de los avisos en un segundo tercero (R6 del ADR 0058 nombra un solo proveedor).

### Opción 4 — Aceptar y documentar

- Los runbooks explican el síntoma, cómo comprobarlo y qué hacer.
- Coste recurrente: 0 €.
- Privacidad: sin cambios.
- Limitación: sola, no evita que un aviso se pierda si la persona cierra la página.

### Resumen de coste y privacidad

| Opción | Coste recurrente | Privacidad | Decisión |
|---|---|---|---|
| 1. Formulario resistente al fallo | 0 € | Borrador solo en el dispositivo, con su política (sin correo ni token, se borra tras el envío, a mano o a los 7 días); enmienda el ADR 0081 §4 | Adoptada (#541) |
| 2. Dominio propio | 0 € en Free; trabajo y riesgo de mover DNS y correo | Sin cambios | Descartada |
| 3. Receptor de respaldo | Sin estimar (proveedor sin elegir) | Un segundo tercero con los datos de los avisos | Descartada |
| 4. Aceptar y documentar | 0 € | Sin cambios | Adoptada (runbooks) |

## Decisión

1. **Se adoptan la opción 1 y la 4.** El riesgo se acepta y se documenta (runbooks, esta historia), y el formulario se hace resistente al fallo en la historia **#541**. Es lo único que el proyecto controla sin coste y sin proveedor nuevo: que la persona no pierda el aviso y sepa qué ha pasado.
2. **Los avisos no se abren hasta que esté cerrada #541**, igual que con #440: ninguna PR enciende `AVISOS_ABIERTOS` antes.
3. **El backoffice se queda como está** (solo opción 4): lo usa un equipo pequeño que puede esperar, una decisión que no llega no se registra y la página ya lo dice, y lo registrado no se pierde. No hay hija para el backoffice.
4. **Descartadas**:
   - Opción 2: obliga a mover la zona DNS y el correo de OVH (ADR 0053) para un efecto que no se puede garantizar (direcciones compartidas que el proyecto no elige y que el monitor también lista) y no salva Turnstile. No se prueba antes: la prueba es el propio traslado y su resultado no sería concluyente.
   - Opción 3: proveedor nuevo, segundo almacén y segunda protección contra abusos, con R1–R10 que cumplir otra vez y coste sin estimar, para un fallo de unas horas. Si se reconsidera, necesita su propio ADR con estimación.
5. Cualquier propuesta de llevar el visor u otra pieza pública a Cloudflare (p. ej. un proxy) tiene que tener en cuenta este ADR.

### Política del borrador (la aplica #541)

1. Se guarda **solo si la persona lo pide**, con el botón «Guardar en este dispositivo»; nunca solo.
2. Se guarda: las fotos **ya recodificadas y filtradas** (las mismas que se enviarían, sin metadatos, R1), `municipio`, `capa`, `trail_public_id`, `sentido`, `mes_visita`, `mayor_14`, `punto` si lo hay, y la fecha de guardado. **No se guardan** el correo (minimización: se vuelve a pedir, opcional, al enviar), ningún token de Turnstile (dura 300 s y es de un solo uso) ni ningún byte, nombre, tamaño o fecha del fichero original.
3. Se envía **solo cuando la persona pulsa «Enviar»** sobre ese borrador. No hay envíos en segundo plano ni automáticos al volver la conexión. Cada envío pide un token de Turnstile nuevo.
4. Se borra: tras un `201` con un código válido; cuando la persona lo borra; y, si tiene más de **7 días** desde que se guardó, en la siguiente apertura del visor, antes de mostrar nada. 7 días es un valor inicial no validado.
5. Como mucho **5 borradores** por dispositivo (valor inicial no validado).
6. El código de aviso sigue sin guardarse en el dispositivo (ADR 0081 §4).
7. La información por capas (`capasDetalle`) dice que el borrador se guarda solo en el dispositivo, sin el correo, y cuándo se borra.
8. Si un envío llega al Worker pero la respuesta se pierde, reenviar el borrador crea un segundo aviso con otro código; se acepta (lo descarta el moderador) y no se cambia el contrato para evitarlo: un identificador elegido por el cliente es lo que el ADR 0077 §6 descartó.

### Cuándo se ofrece guardar (lo aplica #541)

- Fallo de conexión (rechazo de `fetch`, tiempo agotado), Turnstile que no carga o falla al cargar: texto `noDisponibleRed` y «Guardar en este dispositivo».
- `503`, `limite_diario` u otro `5xx`: texto `noDisponible` y «Guardar en este dispositivo».
- `foto_no_valida`, `fuera_de_contrato` y el resto de `4xx`: texto `noDisponible`; no se ofrece guardar (reenviar no lo arreglaría).
- Comprobación previa al abrir el formulario: `GET` al receptor sin credenciales ni *referrer*, modo `no-cors`, tope de 10 s (valor inicial no validado); cualquier respuesta cuenta como alcanzable. Si falla, `receptorNoAlcanzable`, y el formulario sigue usable para preparar las fotos y guardar.

### Textos propuestos

Hablan de la disponibilidad del servicio y de lo que se guarda; no nombran el fútbol, a ninguna operadora ni el bloqueo (no está confirmado), ni fincas ni personas. Entran en `CONFIG.avisos.textos`, así que los cubre la marca `AVISOS_TEXTOS_VALIDACION` (ADR 0081 §6): **requieren el visto bueno del fundador** junto con el resto de textos del formulario, y sin él el interruptor no se puede encender.

- `noDisponibleRed`: «Ahora no se puede enviar el aviso: no hay conexión con el servicio que lo recibe. Puede ser un fallo de la red o un corte temporal del servicio. Tu aviso no se ha enviado.»
- `receptorNoAlcanzable`: «Ahora mismo no hay conexión con el servicio que recibe los avisos. Puedes preparar el aviso y guardarlo en este dispositivo para enviarlo más tarde.»
- `guardarOfrecer`: «Puedes guardarlo en este dispositivo y enviarlo tú más tarde. Se guardan las fotos ya preparadas (sin ubicación ni datos del dispositivo) y lo que has elegido, pero no tu correo. Se borra al enviarlo, si lo borras o a los 7 días.»
- `guardar`: «Guardar en este dispositivo»
- `guardado`: «Aviso guardado en este dispositivo. Todavía no se ha enviado: pulsa «Enviar» cuando haya conexión.»
- `borradoresTitulo`: «Avisos guardados sin enviar ({n})»
- `enviarBorrador`: «Enviar»
- `borrarBorrador`: «Borrar»
- `borradorBorrado`: «Aviso guardado borrado de este dispositivo.»
- `borradoresCaducados`: «Se han borrado {n} avisos guardados que tenían más de 7 días sin enviar.»
- `limiteBorradores`: «Ya hay 5 avisos guardados en este dispositivo. Envía o borra alguno para guardar otro.»
- `noSePuedeGuardar`: «Este navegador no permite guardar el aviso en el dispositivo. No cierres esta página si quieres volver a intentarlo.»
- `capasDetalle` (frase que se añade al final): «Si guardas un aviso para enviarlo más tarde, se guarda solo en este dispositivo, sin tu correo, y se borra al enviarlo, si lo borras o a los 7 días.»

### Runbooks

El texto de abajo está en `docs/runbook-avisos.md` §13 (el borrador del diseño decía §10, pero los §10–§12 ya estaban ocupados; va antes del «Registro de pruebas manuales») y en `docs/runbook-backoffice.md` §12.

**`docs/runbook-avisos.md`, §13 — El receptor no responde durante un partido (posible bloqueo de IPs).**

- Síntoma: el envío tarda y acaba en «no hay conexión con el servicio» (o `ERR_CONNECTION_TIMED_OUT` / `curl` con `000`) en `paso-comun-avisos.<subdominio>.workers.dev`, normalmente durante un partido, mientras otras webs (`pasocomun.org`) responden.
- Cómo comprobarlo, desde la red afectada:
  1. `curl -sS -o /dev/null -w '%{http_code}\n' --connect-timeout 10 https://paso-comun-avisos.<subdominio>.workers.dev/avisos` (un bloqueo da `000` por tiempo agotado; un Worker que responde da un código HTTP, p. ej. `405`) y lo mismo con `https://pasocomun.org/` (debe dar `200`).
  2. Las IPs del Worker: `dig +short paso-comun-avisos.<subdominio>.workers.dev`, y si están en la lista del monitor: `dig +short blocked.dns.hayahora.futbol` y buscarlas, o abrir `https://hayahora.futbol/` (lista por operadora). Es una observación del monitor, no una lista oficial.
  3. Comparar con otra IP de Cloudflare que responda (p. ej. `curl -sI https://challenges.cloudflare.com/`).
  4. Probar desde otra red (datos móviles de otra operadora) o con una VPN: si ahí responde, el fallo es de la red, no del Worker.
- Qué hacer: esperar a que termine (suele durar lo que la retransmisión), cambiar de red o usar una VPN. **No** se toca el Worker, ni `workers_dev`, ni se redespliega: no lo arreglaría. Los avisos que la gente guarde en su dispositivo (#541) se enviarán cuando ella pulse «Enviar». Si se quiere, anotar fecha, hora, operadora y resultado en el registro (opcional).
- No se opina sobre la legalidad de los bloqueos.

**`docs/runbook-backoffice.md`, §12 — El backoffice no carga durante un partido (posible bloqueo de IPs).**

- Síntoma: `ERR_CONNECTION_TIMED_OUT` en `paso-comun-revision.<subdominio>.workers.dev` mientras el login de Access (`<equipo>.cloudflareaccess.com`) y `pasocomun.org` responden. Observado el 2026-12-02 con `188.114.96.5` y `188.114.97.5` (no confirmado como bloqueo).
- Cómo comprobarlo: los mismos pasos 1 a 4 del runbook de avisos con la URL del backoffice (sin sesión, un Worker que responde da `302` al login de Access o `403`; un bloqueo, `000`).
- Qué hacer: esperar, cambiar de red o usar una VPN. **No se pierde ninguna decisión registrada**: las decisiones están en R2. Una decisión cuyo envío falló no se registró y la página lo dice; al volver, recargar y comprobar el estado antes de repetirla. No se toca la configuración de Access ni se redespliega.

## Consecuencias

- #541 (feature #108) implementa la opción 1 con esta política y estos textos, y enmienda el ADR 0081 §4 y §7. Añade sus filas a la prueba de #440.
- Ninguna PR enciende `AVISOS_ABIERTOS` hasta que estén cerradas #440 y #541.
- Los textos nuevos cambian la huella de `AVISOS_TEXTOS_VALIDACION`; el fundador los valida con el resto antes de abrir los avisos.
- Coste: 0 €; ningún proveedor nuevo.
- #372 (mostrar avisos aprobados) trata una foto de R2 que no carga como «imagen no disponible», igual que las ortofotos.
- Si los fallos se repiten fuera de los partidos o se confirman como bloqueo que dura más que una retransmisión, se revisa este ADR (las opciones 2 y 3 siguen descritas aquí).
