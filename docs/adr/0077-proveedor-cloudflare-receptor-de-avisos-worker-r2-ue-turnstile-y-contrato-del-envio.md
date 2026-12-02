# ADR 0077 — Proveedor Cloudflare para el receptor de avisos: Worker, R2 en la UE, Turnstile y contrato del envío

- Estado: propuesta
- Fecha: 2026-11-29
- Historias: #368 (feature #108, épica #7). Se apoya en el ADR 0064 (opción c1, aceptada el 2026-11-29) y cumple el ADR 0058 (R1–R10). Relacionado con ADR 0021 (coste casi cero), 0053 (dominio en OVH) y 0055 (nada de credenciales en Actions).
- Numeración: «el ADR de #368» o «el ADR de proveedor (Cloudflare)» en las issues de #108 = este ADR. El diseño de la issue decía «hoy sería el 0071»; al crearlo, el 0071 y el 0072 los ocupaban las PR abiertas de #241 y #283, así que se creó como 0073. Renumerado a **0076** al fusionar `main` (2026-11-29): en `main` ya estaban el 0073 (historia #283), el 0074 (historia #307) y el 0075 (historia #299), y la PR abierta #376 propone otro 0074. Renumerado de nuevo a **0077** al volver a fusionar `main` (2026-11-29): el 0076 lo ocupó antes la historia #292 (conexiones de la ficha de inventario).

## Contexto

El ADR 0064 eligió recibir los avisos con un Worker de Cloudflare, guardarlos en R2 con jurisdicción UE y frenar el abuso con Turnstile, y pidió un ADR propio del proveedor. Es el primer backend del proyecto y el primer tratamiento de datos de terceros. El receptor no es Python: es un Worker en JavaScript en `infra/avisos-worker/`, fuera de la arquitectura hexagonal de `src/parcel_intel/`. Nada llama a un LLM.

## Decisión

1. **Proveedor**: Cloudflare, cuenta del fundador (pasará a la asociación responsable del tratamiento cuando exista). Productos: Workers (plan Free), R2 (suscripción de pago por uso, siempre dentro de la capa gratuita) y Turnstile (gratis). Solo despliega el fundador, con `npx wrangler@4.169.1` desde su equipo; ningún workflow despliega y no hay token de Cloudflare en los secretos de GitHub (un test lo comprueba en `.github/workflows/`).
2. **URL**: `paso-comun-avisos.<subdominio>.workers.dev` (`workers_dev = true`, `preview_urls = false`). El DNS de `pasocomun.org` sigue en OVH (ADR 0053); no se mueve la zona.
3. **Sin dependencias npm**: módulos ES propios, probados con `node --test` desde pytest (`tests/infra/nodo_worker.py`). Wrangler solo se usa para desplegar, con la versión fijada en el README (`4.169.1`, la última publicada en npm el 2026-11-29).
4. **Contrato `aviso@1`**: `multipart/form-data` con una parte `aviso` en JSON (`contrato`, `municipio`, `capa`, `trail_public_id`, `sentido`, `mes_visita`, `mayor_14`, `turnstile`; opcionales `correo` y `punto`; como mucho 4.096 bytes) y una o dos partes `foto` en JPEG. Cualquier otra clave o parte rechaza el envío entero. La fuente única es `infra/avisos-worker/src/contrato.js` (objeto congelado `CONTRATO`). Se elige multipart y no JSON con base64 para no gastar los 10 ms de CPU en decodificar.
5. **Lector multipart propio y estricto** (`src/multipart.js`), en vez de `Request.formData()` que proponía el diseño. Solo admite lo que emite un navegador con `FormData`: partes con `Content-Disposition: form-data; name="aviso"|"foto"` (y `filename` en las fotos), como mucho un `Content-Type`, sin preámbulo ni epílogo; las partes son vistas del cuerpo, sin copias. Motivos: en la medida de CPU el analizador de Node daba picos de unos 18 ms (p99) con dos fotos de 1 MB, su coste depende del entorno (Node no es workerd) y acepta formas que el contrato no necesita. El nombre de fichero de una foto no se lee: solo si la parte es un fichero.
6. **Código de aviso**: lo genera el Worker (12 caracteres Crockford base32, `XXXX-XXXX-XXXX`, 60 bits de `crypto.getRandomValues` con `byte & 31`, sin sesgo). Si `pendientes/<código>/aviso.json` ya existe se genera otro, con un máximo de 3 intentos (si no, `503`). Corrige al ADR 0064, que decía que lo generaba el visor: un código elegido por el cliente permitiría pisar el aviso de otra persona. Por eso `notice_code` en el envío está fuera de contrato.
7. **Fotos**: se comprueban sin decodificar, recorriendo los segmentos con una lista blanca (SOI, APP0 JFIF sin miniatura, DQT, DHT, DRI, SOF0–SOF2, SOS, RST, EOI y relleno `FF FF`), también entre barridos y tras el EOI; como mucho 1.000.000 bytes y 1600 px de lado largo. El navegador ya ha recodificado (ADR 0058 §3); la recodificación «al recibir» la hace la herramienta de moderación antes de publicar (ADR 0064, nota de c1). Un perfil ICC (APP2) se rechaza hasta que #369 grabe qué escribe cada navegador.
8. **Almacenamiento**: bucket privado `paso-comun-avisos-pendientes`, jurisdicción `eu`, con `pendientes/<código>/` (fotos con el `sha256` de R2 y `aviso.json`, que se escribe el último), `contacto/<código>.json` (solo si hay correo, aparte del aviso: R7) y `limite/<día>/…`. El ciclo de vida borra `pendientes/` a los 88 días, `contacto/` a los 119 y `limite/` a 1. R2 borra hasta 24 h después y tres meses de calendario son al menos 89 días, así que nunca se pasa del plazo del ADR 0058. Ninguna IP, agente de usuario, token ni nombre de fichero original se guarda. Si falla una escritura a mitad, se borra lo ya escrito de ese código; lo que no se pueda borrar caduca por el ciclo de vida.
9. **Abuso**: Turnstile comprobado en el servidor (`success`, `hostname` y `action`; sin enviar `remoteip`, con `idempotency_key`); límite de 10 avisos por IP y día y 30 en total por día (valores iniciales no validados, en `[vars]`). La IP solo entra como HMAC-SHA256 con secreto y fecha (32 hexadecimales) en la clave de un contador bajo `limite/`, y caduca en 1 día. Los contadores se leen antes y se incrementan después de guardar el aviso; no son atómicos: con envíos simultáneos se pueden pasar en uno o dos, y se acepta. Tampoco se deshace un contador ya incrementado: si falla la escritura del contador total después de la del contador por IP, el aviso se borra pero el contador por IP queda uno por encima; es un error a favor de la restricción, caduca en 1 día y se acepta. Ninguna operación de R2 antes de validar Turnstile. El error de límite es el mismo para los dos límites. El host y la acción son obligatorios en todos los entornos: la prueba manual (`[env.pruebas]`, `HOSTNAME_TURNSTILE = "localhost"`) usa un widget real de Turnstile con el host `localhost`, no las claves de prueba, porque con un secreto de prueba `siteverify` devuelve siempre `hostname = example.com` y no trae `action`; el token se saca con la página local `infra/avisos-worker/pruebas/token.html`.
10. **Registros**: observabilidad e `invocation_logs` apagados, sin `logpush` ni `tail_consumers`, y nada escrito en la consola. Los errores son de una lista cerrada (`no_encontrado`, `metodo_no_permitido`, `origen_no_permitido`, `tipo_no_permitido`, `falta_longitud`, `envio_demasiado_grande`, `fuera_de_contrato`, `foto_no_valida`, `verificacion_fallida`, `limite_diario`, `no_disponible`) y nunca repiten un valor recibido. `wrangler tail` queda prohibido en producción (muestra cabeceras en vivo).
11. **Coste**: 0 €. Workers Free no cobra (pasarse da el error 1027). El almacenamiento de pendientes está acotado por diseño: 30 × 2.004.096 B × 89 ≈ 5,35 GB, por debajo del 80 % de 10 GB con 2,5 GB reservados para las fotos publicadas (unos 3 años de «muchos» del ADR 0064). Los objetos de `limite/` y `contacto/` pesan bytes. La herramienta de moderación (#370) suma los dos buckets y avisa al 80 % del límite. Ningún plan de pago se activa sin decisión del fundador; subir un límite o un tope exige rehacer la cuenta (un test la calcula desde `wrangler.toml` y las constantes).
12. **Acceso de la herramienta de moderación (#370)**: API S3 de R2 en `https://<account_id>.eu.r2.cloudflarestorage.com`, con un token de API de R2 limitado a los dos buckets, en el entorno local de la moderadora. Sin SDK: firma SigV4 propia en el adapter (stdlib `hmac` y `hashlib`) sobre `requests`, que ya es dependencia, probada con los vectores de prueba publicados por AWS. No entra `boto3`.
13. **Ciclo de vida**: las reglas se crean a mano con `wrangler r2 bucket lifecycle add <BUCKET> [NAME] [PREFIX] --expire-days N --jurisdiction eu`. El diseño ponía el prefijo antes del nombre; la referencia de Wrangler los ordena al revés (nombre y luego prefijo) y se sigue la referencia. No se usa `lifecycle set --file`: la página no documenta el formato del JSON.

## Capas gratuitas releídas

Todas releídas en su página primaria el 2026-11-29 (el arquitecto las había leído el mismo día; ninguna ha cambiado).

| Producto | Límite | Precio al salir | Fuente primaria | Leída |
|---|---|---|---|---|
| Workers | 100.000 peticiones al día; 10 ms de CPU por petición HTTP; 50 subpeticiones por invocación; cuerpo de hasta 100 MB (según el plan del dominio) | Al pasar el límite diario, error 1027 (no cobra); Workers Paid desde 5 $/mes por cuenta | https://developers.cloudflare.com/workers/platform/limits/ y https://developers.cloudflare.com/workers/platform/pricing/ | 2026-11-29 |
| Workers Logs | Activado por defecto en los Workers nuevos; 200.000 eventos al día y 3 días de retención en Free; `invocation_logs = false` apaga los registros de invocación | — (no se usa) | https://developers.cloudflare.com/workers/observability/logs/workers-logs/ | 2026-11-29 |
| R2 | 10 GB-mes, 1 millón de operaciones de clase A y 10 millones de clase B al mes; salida gratis; se activa con un *checkout* de suscripción | 0,015 $/GB-mes; 4,50 $ por millón de clase A; 0,36 $ por millón de clase B; se factura el uso mensual | https://developers.cloudflare.com/r2/pricing/ y https://developers.cloudflare.com/r2/get-started/ | 2026-11-29 |
| Ciclo de vida de R2 | «typically removed from a bucket within 24 hours of the `x-amz-expiration` value»; máximo de 1.000 reglas | — | https://developers.cloudflare.com/r2/buckets/object-lifecycles/ y https://developers.cloudflare.com/workers/wrangler/commands/r2/ | 2026-11-29 |
| Jurisdicción de R2 | Campo `jurisdiction` en el binding; «Once an R2 bucket is created, the jurisdiction cannot be changed»; endpoint S3 `https://<account_id>.eu.r2.cloudflarestorage.com` | — | https://developers.cloudflare.com/r2/reference/data-location/ | 2026-11-29 |
| Turnstile | Gratis, hasta 20 widgets y 10 nombres de host por widget, desafíos ilimitados; el token vale 300 s, mide como mucho 2.048 caracteres y es de un solo uso (la detección de reutilización es «eventually consistent») | — | https://developers.cloudflare.com/turnstile/plans/ y https://developers.cloudflare.com/turnstile/get-started/server-side-validation/ | 2026-11-29 |
| Claves de prueba de Turnstile | Secreto que siempre pasa `1x0000000000000000000000000000000AA`, que siempre falla `2x0000000000000000000000000000000AA`; *sitekey* visible que pasa `1x00000000000000000000AA`. Con un secreto de prueba, `siteverify` devuelve siempre `hostname = example.com` y no trae `action` ni `cdata`; se admite añadir dominios locales (`localhost`) a un widget real | — | https://developers.cloudflare.com/turnstile/troubleshooting/testing/ | 2026-11-29 |

## Medida de CPU

`node infra/avisos-worker/medir-cpu.mjs`, 2026-11-29, node v24.22.3, runner de GitHub Actions (AMD EPYC 7763), peor caso: dos fotos de 1.000.000 bytes con la entropía entera en `FF 00`, 200 repeticiones. `process.cpuUsage()` mide la CPU de todo el proceso, incluidos los hilos de GC de Node, así que sobrestima.

| Qué se mide | Mediana | p99 |
|---|---|---|
| Pasos 4 a 6 (lector del cuerpo de Node, partes, contrato y fotos) | mediana 3,55 ms | p99 19,01 ms |
| Código propio de los pasos 5 y 6 (`leerMultipart`, `validarAviso` e `inspeccionarJpeg` de las dos fotos) | mediana 3,15 ms | p99 3,50 ms |
| `manejar` entero con dobles de R2 y de Turnstile (añade HMAC, sha256 y escrituras) | mediana 5,72 ms | p99 22,72 ms |

Lectura:

- La comprobación de CA2 cabe con holgura: el código propio no pasa de 3,5 ms en el p99, por debajo de los 5 ms (la mitad del presupuesto) que fijó el diseño. La primera versión de `inspeccionarJpeg`, con un `indexOf` por cada `FF`, gastaba unos 10 ms por foto en el peor caso; el bucle simple la dejó en menos de 1,3 ms.
- El p99 de los pasos 4 a 6 sí pasa de 5 ms, pero el exceso no viene del tamaño de la foto: con un tope de 500.000 bytes seguía en 13,8 ms, mientras el código propio bajaba a 1,0 ms. Son los picos del lector de cuerpos y del GC de Node, que el `cpuUsage` del proceso cuenta y que workerd no tiene igual. Por eso **no se baja el tope de foto**: no arreglaría lo que mide la prueba local.
- Lo que decide es la CPU del panel de Workers en la prueba manual (`docs/runbook-avisos.md`). Si el panel supera los 10 ms, se baja el tope de foto y se rehace la cuenta del almacenamiento; si ni así cabe, se pregunta al fundador (Workers Paid, 5 $/mes) y no se activa nada.
- CPU del panel en la prueba manual (2026-11-29, Worker de pruebas, unas 16 peticiones con una foto de 247 KB): p50 7,43 ms y p999 18,44 ms. Pasa de 10 ms, pero bajar el tope de foto no lo arreglaría, porque la foto ya era la cuarta parte del tope, y ningún envío falló. El fundador decidió fusionar así, ya que los avisos siguen cerrados al público, y resolverlo antes de abrirlos en [#383](https://github.com/murcialito/paso-comun/issues/383): medir separando el arranque en frío, bajar la CPU y, si no cabe, preguntarle por Workers Paid.

### Recorte de CPU (historia #383, 2026-11-30)

**Antes** (panel, 2026-11-29): p50 7,43 ms y p999 18,44 ms con unas 16 peticiones mezcladas (válidas, EXIF, sin token, token repetido), sin separar el arranque en frío. Local (tabla de arriba): `manejar` entero, mediana 5,72 ms y p99 22,72 ms.

**Qué se cambió** (mismas respuestas y garantías; un test por cambio en `test/cpu383.test.mjs`):

- La `CryptoKey` del HMAC de la IP se importa una vez por aislado y se reutiliza mientras el secreto no cambie (antes, en cada petición). La firma es idéntica.
- El hexadecimal de los hashes (sha256 de las fotos y huella de IP) sale de una tabla de 256 entradas, sin `toString(16).padStart` por byte; la huella solo formatea los 16 bytes que usa.
- Los sha256 de las fotos se piden a la vez (`Promise.all`) en vez de uno tras otro.
- El lector del cuerpo devuelve sin copiar el trozo cuando llega en uno solo; el tope de 2.100.000 bytes sigue igual.

**Después** (panel, 2026-12-02, medido por el fundador): 30 envíos válidos seguidos con la foto real de 247 KB, todos `201`. Resultado en caliente: p50 9,47 ms, p90 y p99 11,4 ms y p999 11,4 ms. Un envío suelto tardó 17,05 ms, y no fue el primero: el arranque en frío no destaca. **El p99 en caliente no baja de 10 ms.** La comparación con el «antes» no es directa, porque aquella medida mezclaba peticiones rechazadas, que son más baratas. Se aplica el CA6 de #383: #383 sigue abierta, se pregunta al fundador por Workers Paid (5 $/mes) con esta medida, sin activar nada hasta que él decida.

## No verificado

- Que `[observability] enabled = false` apague también lo que la página no detalla (la página de Workers Logs no muestra cómo apagar `enabled`, solo `invocation_logs`): se comprueba en el panel en la prueba manual.
- Si hay alertas de uso de R2 en el plan Free. El *checkout* de R2 sí pidió forma de pago: el fundador puso una tarjeta el 2026-11-29. Lo que pase de la capa gratuita se factura; el diseño acota el almacenamiento (punto 11).
- El acuerdo de encargado del tratamiento (DPA) de la suscripción de autoservicio. Cloudflare trata la IP en su red como encargado; la información por capas de #369 lo nombra.
- Qué segmentos escribe el canvas de cada navegador al codificar JPEG (lo graba #369).
- Que la URL pública `r2.dev` valga para servir las fotos publicadas (la historia de publicación lo decide con el fundador).
- Que el lector multipart propio acepte lo que envía cada navegador real (lo comprueba #369 con sus fixtures y la prueba manual).

## Consecuencias

- #369 envía `multipart/form-data` con el contrato `aviso@1` (la parte `aviso` sin nombre de fichero y las fotos como ficheros), muestra el código que devuelve el Worker (no lo genera), carga Turnstile con `action = "aviso"` y nombra a Cloudflare como encargado en la información por capas.
- #367 usa el mismo formato de código de aviso; #367 y #370 comprueban con un test que su dominio y `contrato.js` coinciden (`tests/infra/nodo_worker.py::dump_constants`).
- #370 accede por S3 como en el punto 12, borra los rechazados a los 7 días y los contactos a los 30 días de la decisión (el ciclo de vida solo cubre los plazos máximos), muestra «días hasta caducar» con el menor entre el plazo de dominio (#367) y el del ciclo de vida, y avisa al 80 % del almacenamiento.
- El Worker no comprueba que el `trail_public_id` esté publicado (costaría leer `site/datos`): lo comprueban el visor (#369) y el moderador.
- Los avisos no se abren al público hasta que exista la asociación (ADR 0058); desplegar el Worker no los abre: el interruptor del visor (#369) sigue apagado.
- Si cambian las cifras de capa gratuita, se actualizan la tabla de este ADR y la del ADR 0064.
