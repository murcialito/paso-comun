# Runbook del receptor de avisos (Cloudflare Worker + R2 UE + Turnstile)

Historia #368, ADR 0077. Código en [`infra/avisos-worker/`](../infra/avisos-worker/README.md).
**Solo lo ejecuta el fundador, a mano, desde su equipo.** Ningún workflow despliega, no hay token
de Cloudflare en los secretos de GitHub y ningún agente lanza estas órdenes. Desplegar el Worker
**no abre los avisos al público**: el interruptor del visor (#369) sigue apagado hasta que exista
la asociación responsable del tratamiento (ADR 0058).

Versión de Wrangler fijada: `npx wrangler@4.169.1` (todas las órdenes, desde `infra/avisos-worker/`).
Ningún plan de pago se activa sin decisión del fundador.

## 1. Cuenta y suscripción a R2

1. Iniciar sesión: `npx wrangler@4.169.1 login`.
2. En el panel, **Storage & databases > R2 > Overview**, completar el *checkout* de la suscripción
   a R2 (se factura el uso que pase de la capa gratuita; el diseño lo acota, ADR 0077 §11).
3. Anotar si el *checkout* pidió forma de pago y si hay alertas de uso de R2 (punto «No
   verificado» del ADR).

## 2. Buckets con jurisdicción UE y ciclo de vida

La jurisdicción no se puede cambiar después de crear el bucket.

```bash
npx wrangler@4.169.1 r2 bucket create paso-comun-avisos-pendientes --jurisdiction eu
npx wrangler@4.169.1 r2 bucket create paso-comun-avisos-pruebas --jurisdiction eu
```

Reglas de ciclo de vida (los días son `PLAZOS_DIAS` de `src/plazos.js`; un test lo comprueba):

```bash
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pendientes pendientes-88d pendientes/ --expire-days 88 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pendientes contacto-119d contacto/ --expire-days 119 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pendientes limite-1d limite/ --expire-days 1 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pruebas pendientes-88d pendientes/ --expire-days 88 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pruebas contacto-119d contacto/ --expire-days 119 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle add paso-comun-avisos-pruebas limite-1d limite/ --expire-days 1 --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle list paso-comun-avisos-pendientes --jurisdiction eu
npx wrangler@4.169.1 r2 bucket lifecycle list paso-comun-avisos-pruebas --jurisdiction eu
```

## 3. Widget de Turnstile

En el panel, **Turnstile > Add widget**: nombre «Paso Común avisos», nombre de host
`pasocomun.org`, modo gestionado. Guardar la *sitekey* (pública, la usa el visor en #369) y el
secreto (solo para el paso 4). La acción del formulario es `aviso`.

## 4. Secretos y despliegue

Los secretos nunca van en `wrangler.toml`. `LIMITE_SECRETO` es una cadena aleatoria larga (por
ejemplo, `python3 -c "import secrets; print(secrets.token_hex(32))"`).

```bash
npx wrangler@4.169.1 secret put TURNSTILE_SECRETO
npx wrangler@4.169.1 secret put LIMITE_SECRETO
npx wrangler@4.169.1 deploy
```

## 5. Comprobar que no quedan registros

Tras un envío, en el panel del Worker (**Observability** y **Logs**) no debe haber ningún evento
ni registro de invocación. Anotarlo en el registro de abajo. **Prohibido `wrangler tail` en
producción**: muestra las cabeceras en vivo, incluida la IP.

## 6. Prueba de integración contra `[env.pruebas]`

Criterio CA8 de #368. Se usa el bucket `paso-comun-avisos-pruebas` y un **widget real** de
Turnstile solo para pruebas. Las claves de prueba de Turnstile no sirven para el envío válido: con
un secreto de prueba, `siteverify` devuelve siempre `hostname = example.com` y no trae `action`
(https://developers.cloudflare.com/turnstile/troubleshooting/testing/, leída el 2026-11-29), y el
Worker exige el host (`localhost` en `[env.pruebas]`) y la acción (`aviso`) configurados, igual que
en producción. No se relaja esa comprobación en ningún entorno.

1. En el panel, **Turnstile > Add widget**: nombre «Paso Común avisos (pruebas)», nombre de host
   `localhost` (la página de pruebas de Turnstile admite añadir dominios locales a un widget; no
   añadir `localhost` al widget de producción), modo gestionado. Guardar su *sitekey* y su secreto.
2. Desplegar el entorno de pruebas (`--env pruebas`) con el secreto de ese widget:

```bash
npx wrangler@4.169.1 secret put TURNSTILE_SECRETO --env pruebas    # secreto del widget de pruebas
npx wrangler@4.169.1 secret put LIMITE_SECRETO --env pruebas
npx wrangler@4.169.1 deploy --env pruebas
```

3. Servir la página local que saca un token real, desde `infra/avisos-worker/pruebas/`:
   `python3 -m http.server 8000 --bind 127.0.0.1`, y abrir
   `http://localhost:8000/token.html?sitekey=<sitekey del widget de pruebas>` (con `localhost`, no
   `127.0.0.1`: el host del token es el de la página). Cada token vale 300 s y **un solo envío**: el
   botón «Sacar otro token» da uno nuevo.

Preparar dos fotos: `limpia.jpg`, de como mucho 1600 px de lado y 1.000.000 bytes y sin metadatos
(por ejemplo, `magick foto.jpg -resize 1600x1600 -strip -quality 85 limpia.jpg`), y `exif.jpg`, una
foto de móvil sin tocar. Con `URL` la dirección `workers.dev` del entorno de pruebas y `TOKEN` un
token recién sacado de la página:

```bash
aviso() { printf '{"contrato":"aviso@1","municipio":"28043","capa":"candidatos","trail_public_id":"0123456789abcdef","sentido":"confirma","mes_visita":"2026-11","mayor_14":true,"turnstile":"%s"}' "$1"; }
# un envío válido (token nuevo): 201 {"codigo": "XXXX-XXXX-XXXX"}
curl -sS -i -X POST "$URL/avisos" -H "Origin: http://localhost:8000" --form-string "aviso=$(aviso "$TOKEN")" -F "foto=@limpia.jpg;type=image/jpeg"
# uno con EXIF: 400 {"error": "foto_no_valida"} (las fotos se comprueban antes que Turnstile: no gasta el token)
curl -sS -i -X POST "$URL/avisos" -H "Origin: http://localhost:8000" --form-string "aviso=$(aviso "$TOKEN")" -F "foto=@exif.jpg;type=image/jpeg"
# uno sin token válido: 403 {"error": "verificacion_fallida"}
curl -sS -i -X POST "$URL/avisos" -H "Origin: http://localhost:8000" --form-string "aviso=$(aviso token-falso)" -F "foto=@limpia.jpg;type=image/jpeg"
```

Repetir el envío válido con el mismo `TOKEN` ya usado también debe dar `403` (token de un solo uso;
la detección es «eventually consistent», así que puede tardar unos segundos).

Después:

1. Comprobar en el panel de R2 que el bucket de pruebas tiene `pendientes/<código>/aviso.json` y
   `foto-1.jpg` del envío válido y nada de los otros dos (salvo `limite/`).
2. Anotar la salida de `lifecycle list` del bucket de pruebas.
3. Anotar la CPU del envío válido en las métricas del Worker (panel, **Metrics**: CPU time; no
   son registros). Mirar la mediana (p50) y el máximo del panel tras varios envíos válidos, no una
   sola invocación: el p99 local de `manejar` entero (22,7 ms en Node) es lo más parecido. Si el
   máximo pasa de 10 ms, seguir el plan de «Medida de CPU» del ADR 0077.
4. Si el envío válido da `403`, comprobar que la página se abrió en `localhost:8000`, que el
   widget de pruebas tiene el host `localhost`, que el secreto del entorno es el de ese widget y
   que el token no se había usado ni tenía más de 300 s. No se cambian `HOSTNAME_TURNSTILE` ni
   `ACCION_TURNSTILE` para que pase.
5. Rellenar la fila del registro, quitar la etiqueta `pendiente-local` de la PR y pasar
   `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_368.py`.

## 7. Apagar el Worker

- Rápido: poner `workers_dev = false` en `wrangler.toml` y `npx wrangler@4.169.1 deploy` (deja de
  responder en `workers.dev`). Ese cambio es solo local y del Worker de producción: no se sube a
  git (un test exige `workers_dev = true`), y hay que volver a ponerlo a `true` antes del siguiente
  despliegue. El de pruebas tiene su propio `workers_dev` en `[env.pruebas]` y se apaga aparte.
- Del todo: `npx wrangler@4.169.1 delete` (y `--env pruebas` para el de pruebas). Los buckets no se
  borran solos: sus objetos caducan por el ciclo de vida.

## 8. Prueba del formulario del visor

Criterio CA13 de #369 (ADR 0081). Se hace contra el Worker de pruebas (`[env.pruebas]`, apartado
6, con el widget de pruebas de host `localhost`) y **no** abre los avisos: el interruptor solo se
enciende en la copia local y ese cambio **nunca se sube** (CA10 de #369 lo haría fallar en CI).

**Aplazada y obligatoria antes de abrir los avisos.** El fundador decidió el 2026-11-30 fusionar la PR de
#369 sin esta prueba, porque con el interruptor apagado no cambia nada público. Queda en
[#440](https://github.com/murcialito/paso-comun/issues/440): ninguna PR enciende `AVISOS_ABIERTOS`
hasta que esa issue esté cerrada con las cuatro filas de la tabla de abajo en verde.
Tampoco se enciende hasta que esté cerrada [#541](https://github.com/murcialito/paso-comun/issues/541) (formulario resistente a un receptor inalcanzable, ADR 0109).

1. Servir el sitio desde la raíz del repo: `cd site && python3 -m http.server 8000`, y abrir
   `http://localhost:8000/` (con `localhost`: el Worker de pruebas solo admite ese origen).
2. Solo en local y sin commit, en `site/config.js`: `AVISOS_ABIERTOS = true`, `receptor` con la URL
   `workers.dev` del entorno de pruebas terminada en `/avisos`, `sitekey` la del widget de pruebas y
   un `responsable` cualquiera. Comprobar con `git diff` que no se queda nada sin deshacer al terminar.
3. Desde cada navegador (Chrome y Firefox de escritorio, Safari de iOS y Chrome de Android; en los
   móviles no vale abrir la IP del portátil, porque el origen debe ser `http://localhost:8000`: se
   usa el reenvío de puertos de la depuración remota, `adb reverse tcp:8000 tcp:8000` en Android o
   la del Safari de escritorio con iOS): elegir un municipio, abrir un
   indicio o tramo, «Enviar un aviso», una foto de cámara **vertical y con GPS** (de una pared o del
   suelo, sin personas, matrículas ni carteles), marcar un punto sobre el tramo y enviar.
   Debe salir el código de aviso.
4. Bajar la foto guardada y comprobarla (desde `infra/avisos-worker/`):

```bash
npx wrangler@4.169.1 r2 object get paso-comun-avisos-pruebas/pendientes/<código>/foto-1.jpg --file ../../tests/fixtures/avisos/navegadores/<navegador>.jpg --jurisdiction eu --remote
uv run pytest tests/acceptance/test_historia_369.py -k ca13
```

   El test exige que cada foto de `tests/fixtures/avisos/navegadores/` pase el filtro del visor sin
   perder nada (ya llega limpia) y `inspeccionarJpeg` del Worker, y que mida como mucho 1600 px.
   Mirar además a ojo que sale **derecha** (la orientación aplicada). Si una foto no es de una
   pared o del suelo sin personas, se comprueba igual pero **no** se sube: se borra al terminar.
5. Deshacer el cambio de `site/config.js`, anotar la fila de cada navegador abajo, subir las fotos
   que valgan en una PR y cerrar #440.

| Navegador | Versión | Fecha | Resultado |
|---|---|---|---|
| Chrome de escritorio | pendiente | pendiente | pendiente |
| Firefox de escritorio | pendiente | pendiente | pendiente |
| Safari de iOS | pendiente | pendiente | pendiente |
| Chrome de Android | pendiente | pendiente | pendiente |

**Borrador en el dispositivo (historia #541, ADR 0109 y 0111).** En la misma sesión y en los cuatro
navegadores (CA9 de #541):

1. Con el formulario abierto, cortar la red (modo avión o, en escritorio, «Offline» en las herramientas
   de desarrollo) o parar el Worker de pruebas. Debe salir arriba «Ahora mismo no hay conexión con el
   servicio que recibe los avisos…» y, al enviar, «Ahora no se puede enviar el aviso…» con el botón
   «Guardar en este dispositivo».
2. Preparar una foto, elegir lo demás, pulsar «Guardar en este dispositivo», **cerrar la pestaña**,
   volver a abrir `http://localhost:8000/` con la red de vuelta, pulsar «Avisos guardados sin enviar (1)»
   en la cabecera y «Enviar». Debe salir el código y desaparecer el control. Comprobar en las
   herramientas de desarrollo (Application → IndexedDB → `paso-comun-borradores`) que el registro
   guardado no llevaba el correo y que tras el envío ya no está.
3. Borrador caducado: guardar uno, cerrar, adelantar la fecha del sistema 8 días y volver a abrir el
   visor. Debe salir «Se han borrado 1 avisos guardados…» y no quedar nada en la base. Devolver la fecha.
4. Safari de iOS: anotar además si el borrador sigue tras unos días sin abrir el sitio. Su borrado de
   almacenamiento tras 7 días sin visita **no está verificado**; coincide con la caducidad del borrador.

| Navegador | Versión | Fecha | Guardar, cerrar, volver y enviar | Borrador caducado |
|---|---|---|---|---|
| Chrome de escritorio | pendiente | pendiente | pendiente | pendiente |
| Firefox de escritorio | pendiente | pendiente | pendiente | pendiente |
| Safari de iOS | pendiente | pendiente | pendiente | pendiente |
| Chrome de Android | pendiente | pendiente | pendiente | pendiente |

## 9. Medida de CPU en caliente (historia #383)

Pendiente y obligatoria antes de abrir los avisos (#369). Con el Worker de pruebas desplegado con la
versión de #383:

1. Hacer **al menos 30 envíos válidos** con una foto real (un token de Turnstile nuevo por envío),
   separados de las peticiones rechazadas (EXIF, sin token, token repetido): hacerlos en otra tanda.
2. En el panel del Worker, **Metrics → CPU time**, filtrar el intervalo de la tanda de envíos válidos
   y anotar mediana (p50), p99 y p999 **en caliente**. El arranque en frío se anota aparte: se ve en
   la primera petición tras un periodo sin tráfico (o tras un despliegue nuevo).
3. Rellenar la fila de la tabla (fecha, versión del Worker, tamaño de las fotos). El objetivo es un
   p99 en caliente **< 10 ms**. Si no se cumple, no se cierra #383: se comenta en la issue con la
   medida para preguntar por Workers Paid (5 $/mes) y no se activa nada sin decisión del fundador.

| Fecha | Versión del Worker | Fotos | Envíos válidos | p50 | p99 | p999 | Arranque en frío |
|---|---|---|---|---|---|---|---|
| 2026-11-29 (antes de #383) | #368 | 247 KB | ~16 mezclados | 7,43 ms | pendiente | 18,44 ms | no separado |
| 2026-12-02 | #383 | 247 KB (1200×900, sin metadatos) | 30 seguidos, todos `201` | 9,47 ms | 11,4 ms (p90 también 11,4 ms) | 11,4 ms | no destaca sobre los envíos en caliente; un envío suelto de 17,05 ms que no fue el primero |

## 10. Moderación local: bucket público, token y prueba del almacén (historias #370 y #426, ADR 0099)

La herramienta de moderación lee y escribe R2 por la API S3 con firma propia. Esta sección
prepara los buckets y el token, y pasa la prueba real del almacén. La lanza el fundador (o la
moderadora) desde su equipo; ningún workflow ni agente la ejecuta.

1. **Buckets públicos de publicadas, jurisdicción `eu`** (no se puede cambiar después):

   ```bash
   npx wrangler@4.169.1 r2 bucket create paso-comun-avisos-publicadas --jurisdiction eu
   npx wrangler@4.169.1 r2 bucket create paso-comun-avisos-publicadas-pruebas --jurisdiction eu
   ```

   Cómo se sirve al público (`r2.dev` o dominio propio) lo decide #371 con el fundador; no se
   activa acceso público en este paso. Sin regla de ciclo de vida en `decisiones/`
   (registro permanente, sin datos personales).
2. **Token de API de R2** (panel: *R2 > Manage API tokens*): permiso **Object Read & Write**,
   limitado a los buckets `paso-comun-avisos-pendientes`, `paso-comun-avisos-publicadas`
   y, para la prueba, `paso-comun-avisos-pruebas` y `paso-comun-avisos-publicadas-pruebas`.
   Guardar el *Access Key ID* y el *Secret Access Key* (solo se muestran una vez) y el *Account
   ID* (32 hexadecimales).
3. **Variables de entorno** (solo en la terminal de quien modera; nunca en un fichero del repo):
   `PASO_COMUN_R2_ACCOUNT_ID`, `PASO_COMUN_R2_ACCESS_KEY_ID`, `PASO_COMUN_R2_SECRET_ACCESS_KEY`.
   Opcionales: `PASO_COMUN_AVISOS_BUCKET_PENDIENTES`, `PASO_COMUN_AVISOS_BUCKET_PUBLICADAS`,
   `PASO_COMUN_AVISOS_URL_PUBLICA` (`https://…` sin `/` final).
4. **Prueba real del almacén** (crea, lee, lista con `max-keys=2`, segundo `create` = 412 y borra
   dos veces, bajo `pruebas-370/` de los buckets de pruebas):

   ```bash
   PASO_COMUN_AVISOS_R2_PRUEBAS=1 uv run pytest -m "integration" tests/adapters/notice_store_r2/test_store_integration.py
   ```

   Anotar el resultado en la tabla de abajo.

| Fecha | Quién | Resultado |
|---|---|---|
| 2026-12-02 | Fundador (token de usuario de R2, Object Read & Write limitado a los cuatro buckets) | `1 passed` en 4,28 s: crea, lee, lista con `max-keys=2`, segundo `create` = 412 y borra dos veces bajo `pruebas-370/`. Buckets `paso-comun-avisos-publicadas` y `-publicadas-pruebas` creados en `eu`, sin acceso público |

## 11. Moderación de extremo a extremo (historia #428)

Prueba a mano de `avisos listar|revisar|tapar|aprobar|rechazar` contra los **buckets de pruebas**
(`paso-comun-avisos-pruebas` y `paso-comun-avisos-publicadas-pruebas`). La pasa la moderadora desde
su equipo; ningún workflow ni agente la ejecuta (ni una sesión de Claude Code: los comandos se
niegan con `CLAUDECODE` definida). La guía de uso real está en
[`moderacion-avisos.md`](moderacion-avisos.md).

1. En la terminal, además de las variables de la sección 10, apunta a los buckets de pruebas:

   ```bash
   export PASO_COMUN_AVISOS_BUCKET_PENDIENTES=paso-comun-avisos-pruebas
   export PASO_COMUN_AVISOS_BUCKET_PUBLICADAS=paso-comun-avisos-publicadas-pruebas
   export PASO_COMUN_AVISOS_URL_PUBLICA=https://pruebas.example.org   # solo para aprobar
   ```

2. **Envía dos avisos** al Worker de pruebas (sección 6), con foto, uno con correo y otro sin él,
   sobre un tramo que figure en `site/datos/discrepancias/<ine>.geojson`. Anota los dos códigos.
3. `avisos listar`: salen los dos, con `contacto=sí` y `contacto=no`, y la línea de
   almacenamiento. Ni la salida ni el terminal muestran correo, punto ni fotos.
4. `avisos revisar <código-1>`: aparece `data/avisos/<código-1>/` con las fotos, la cuadrícula, la
   lista y el fichero de zonas; la salida dice `punto marcado: sí|no` y `tramo publicado: sí`.
5. Marca los siete puntos de `comprobacion.txt`, escribe una zona en `foto-1.zonas.txt` con ayuda de
   la cuadrícula y ejecuta `avisos tapar <código-1>`. Abre `foto-1.publicar.jpg`: la zona es un
   rectángulo negro y la foto mide 1024 px de lado largo (o menos si era menor).
6. `avisos aprobar <código-1> --moderador <usuario>`: imprime la ruta de la propuesta
   `data/avisos/propuestas/<ine>/av-….json` (sin el código) y, si hay correo,
   `comunicar.txt`. Repite el mismo comando: tiene que decir `reanudado`
   sin subir nada nuevo (no cambia el recuento de objetos del bucket de publicadas).
7. `avisos rechazar <código-2> --moderador <usuario> --motivo caras_o_matriculas`: imprime la fecha
   `decidido_en + 7` y escribe la propuesta con `estado: rechazado`.
8. **En el panel de Cloudflare** (bucket de pruebas privado): no quedan
   `pendientes/<código-1>/aviso.json` ni `foto-*.jpg` del aprobado; sí quedan
   `decisiones/<código-1>.json`, `decisiones/<código-2>.json`, las fotos del rechazado (hasta
   `decidido_en + 7`) y `contacto/…`. En el bucket público de pruebas hay una sola foto
   `fotos/<32 hex>.jpg` por foto aprobada.
9. Borra `comunicar.txt` y los objetos de la prueba, y anota una fila abajo.

| Fecha | Quién | Resultado |
|---|---|---|
| _pendiente_ | _la moderadora_ | `pendiente-local`: sin pasar contra los buckets de pruebas. Anotar el recuento de objetos antes y después de aprobar, y si el panel confirma el paso 8 |

## 12. Caducidad, borrado a petición y verificación (historia #373)

Los tres comandos los lanza una moderadora desde su equipo, con las mismas variables de R2 que la
moderación (no hace falta la URL pública) y nunca desde Actions ni una sesión de Claude Code.

1. **Cada semana, o antes de abrir los avisos a más gente:** `avisos caducidad` (simulación) y revisa
   la lista; después `avisos caducidad --aplicar`. Pasa `--sitio` si `site/datos` no es el de tu copia
   actual del repositorio: un tramo que no figura allí se da por retirado.
2. **Una petición de borrado** (la persona manda su código de aviso): `avisos borrar <código>`.
   Después abre una PR que retire `curated/avisos/<ine>/<id>.json` si el aviso estaba publicado; la
   copia sale del sitio en la siguiente publicación.
3. **Comprobación periódica:** `avisos verificar` debe salir con 0. Con 1, ejecuta `caducidad`.

Plazos (ADR 0058): foto sin moderar, 3 meses; foto rechazada, 7 días tras la decisión; contacto, 30
días tras la decisión y como máximo 120 desde la recepción; punto marcado, al decidir. Las reglas de
ciclo de vida de R2 (sección 2) son la red de seguridad. Los objetos de un código sin `aviso.json` ni
decisión (salvo el contacto) no se evalúan: caducan por esas reglas.

## 13. El receptor no responde durante un partido (posible bloqueo de IPs)

Historia #533, ADR 0109. Observado el 2026-12-02 en el backoffice, que está en la misma red de
Cloudflare (`workers.dev`); que fuera un bloqueo **no está confirmado**.

**Síntoma.** El envío tarda y acaba en «no hay conexión con el servicio» (o `ERR_CONNECTION_TIMED_OUT`
/ `curl` con `000`) en `paso-comun-avisos.<subdominio>.workers.dev`, normalmente durante un partido,
mientras otras webs (`pasocomun.org`) responden.

**Cómo comprobarlo**, desde la red afectada:

1. ```bash
   curl -sS -o /dev/null -w '%{http_code}\n' --connect-timeout 10 https://paso-comun-avisos.<subdominio>.workers.dev/avisos
   curl -sS -o /dev/null -w '%{http_code}\n' --connect-timeout 10 https://pasocomun.org/
   ```
   Un bloqueo da `000` por tiempo agotado; un Worker que responde da un código HTTP (p. ej. `405`).
   `pasocomun.org` debe dar `200`.
2. Las IPs del Worker: `dig +short paso-comun-avisos.<subdominio>.workers.dev`, y si están en la lista
   del monitor: `dig +short blocked.dns.hayahora.futbol` y buscarlas, o abrir `https://hayahora.futbol/`
   (lista por operadora). Es una observación del monitor, no una lista oficial.
3. Comparar con otra IP de Cloudflare que responda (p. ej. `curl -sI https://challenges.cloudflare.com/`).
4. Probar desde otra red (datos móviles de otra operadora) o con una VPN: si ahí responde, el fallo
   es de la red, no del Worker.

**Qué hacer.** Esperar a que termine (suele durar lo que la retransmisión), cambiar a otra red o usar
una VPN. **No** se toca el Worker, ni `workers_dev`, ni se redespliega: no lo arreglaría. Los avisos que
la gente guarde en su dispositivo (#541) se enviarán cuando ella pulse «Enviar». Si se quiere, anotar
fecha, hora, operadora y resultado en el registro de abajo (opcional).

No se opina sobre la legalidad de los bloqueos.

## Registro de pruebas manuales

| Fecha | Envío válido | Con EXIF | Sin token | `lifecycle list` | CPU del panel | Sin registros en el panel |
|---|---|---|---|---|---|---|
| 2026-11-29 | `201` con código, cuatro veces (cada uno con `aviso.json` y `foto-1.jpg` en `pendientes/`); el mismo token repetido, `403 verificacion_fallida` | `400 foto_no_valida` | `403 verificacion_fallida` | bucket de pruebas: `pendientes-88d` (`pendientes/`, 88 días), `contacto-119d` (`contacto/`, 119 días), `limite-1d` (`limite/`, 1 día) y la regla por defecto de Cloudflare de subidas multiparte (7 días) | p50 7,43 ms; p999 18,44 ms (unas 16 peticiones, foto de 247 KB): pasa de 10 ms, lo resuelve [#383](https://github.com/murcialito/paso-comun/issues/383) antes de abrir los avisos | sí: el panel muestra «Workers Observability is Disabled» |
