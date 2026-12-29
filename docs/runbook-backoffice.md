# Runbook del backoffice de revisión (Cloudflare Worker + Access)

Historia #417, ADR 0078. Código en [`infra/revision-worker/`](../infra/revision-worker/README.md).
Es la fase 1: el esqueleto con acceso restringido; la ficha y la cola llegan con #394 y #396.

Versión de Wrangler fijada: `npx wrangler@4.169.1` (todas las órdenes, desde
`infra/revision-worker/`; la misma que el receptor de avisos). Los marcadores `<equipo>`,
`<subdominio>` y `<correo>` se sustituyen al lanzar cada orden; en este fichero no se escribe
ningún valor real (ni correos, ni el AUD, ni claves).

## 1. Quién

- **Lo despliega** el workflow `desplegar-backoffice` del repo privado (ADR 0122), o el fundador desde su
  equipo en una emergencia (§11). Dar de alta y de baja es solo del fundador, a mano.
- Ningún workflow del repo público despliega el backoffice y en los secretos de GitHub del repo público no
  hay ningún token de Cloudflare (el token vive solo en los secretos del repo privado).
- Ningún agente figura en la política de Access ni en `REVISORAS`: ningún agente tiene acceso.
- Claude Code en local solo ayuda con estas órdenes si el fundador se lo pide en esa sesión
  (ADR 0078 §8).

## 2. Una vez (fase 1)

1. En el panel de Cloudflare, activar **Zero Trust Free** y elegir el nombre de equipo
   (`<equipo>`; da la URL `https://<equipo>.cloudflareaccess.com`). Pide datos de pago, pero el
   plan Free no cobra.
2. Añadir el **OTP por correo** (código de un solo uso). En las organizaciones nuevas **no viene
   activado**: **Zero Trust → Integrations → Identity providers → Add new identity provider →
   One-time PIN**. Disponible en Free (comprobado el 2026-12-02, §10).
   - El código caduca a los 10 minutos.
   - Cloudflare solo lo envía a correos que permite la política de Access.
   - El remitente es `notify.cloudflare.com`.
3. Iniciar sesión: `npx wrangler@4.169.1 login`.
4. Crear el bucket de decisiones con jurisdicción UE (no se puede cambiar después):

   ```bash
   npx wrangler@4.169.1 r2 bucket create paso-comun-revision --jurisdiction eu
   ```

## 3. Primer despliegue y prueba de `run_worker_first`

Antes de crear la aplicación de Access y **sin secretos**, para probar la verificación del Worker
por separado:

```bash
npx wrangler@4.169.1 deploy
curl -sI https://paso-comun-revision.<subdominio>.workers.dev/
curl -sI https://paso-comun-revision.<subdominio>.workers.dev/index.html
curl -sI https://paso-comun-revision.<subdominio>.workers.dev/robots.txt
```

Las tres deben dar `403` con `Cache-Control: private, no-store`. Si alguna da `200`,
`run_worker_first` no se aplica a los activos: **no seguir** (ni Access ni secretos), apagar el
Worker y abrir una issue. Anotar fecha, versión de Wrangler y resultado en el §10 y en el
ADR 0078.

## 4. Aplicación de Access

Un dominio `workers.dev` no aparece en el desplegable *Domain* de una aplicación *self-hosted*,
porque ese desplegable solo lista las zonas de la cuenta. Por eso la aplicación se crea desde el
propio Worker y después se ajusta en Zero Trust (comprobado el 2026-12-02).

1. **Workers & Pages → paso-comun-revision → Access → Protect this Worker behind Access**:
   - alcance **All traffic**, nunca *Previews only*;
   - política *Cloudflare account*, solo de momento;
   - **Apply Access**.

   Si se aplicó *Previews only*, el alcance no se puede cambiar: hay que desactivar la regla en
   esa misma pestaña y volver a crearla.
2. Comprobar que, sin sesión, la URL lleva al login de Access. Anotarlo en el §10:

   ```bash
   curl -sI https://paso-comun-revision.<subdominio>.workers.dev/ | grep -i -E '^HTTP|^location'
   ```

   Debe dar `302` a `https://<equipo>.cloudflareaccess.com/...`. Si sigue dando `403` sin
   `location`, Access no protege todo el tráfico: repetir el paso 1.
3. **Zero Trust → Access controls → Applications → Edit** sobre la aplicación del Worker:
   - **Política:** *Allow* con **correos concretos** (*Include → Emails*): ni dominios, ni
     *everyone*, ni grupos. La de *Cloudflare account* se desvincula de esta aplicación, sin
     borrarla, porque puede protegerse con ella la vista previa.
   - **Método de entrada:** solo **OTP por correo** (ni GitHub, ni Google, salvo que una
     persona lo pida).
   - **Sesión:** **24 h**.
   - **AUD:** en **Additional settings → Application Audience (AUD) Tag**. Se usa en el §5 y no se
     escribe en ningún fichero. Es el mismo valor que lleva el parámetro `kid` de la redirección
     del paso 2.

### Service token de solo exportar (historia #710, ADR 0127)

Para que el workflow del repo privado baje las cuatro exportaciones sin sesión de persona. El token
solo puede `GET /api/exportar`, `/api/indicios/exportar`, `/api/campo/exportar` y `/api/franjas/exportar` (#857); todo lo demás da `403`.

1. **Zero Trust → Access controls → Service credentials → Service Tokens → Create Service Token**:
   nombre `paso-comun-exportar`, duración **1 año**. Cloudflare enseña el *Client ID* y el *Client
   Secret* una sola vez: el Secret va directo a los secretos del repo privado, nunca a un fichero ni
   al chat.
2. En la **misma aplicación** de Access del backoffice, **añadir una política nueva** con acción
   **Service Auth** que incluye **solo** ese service token. El AUD no cambia y la política de las
   revisoras no se toca.
3. El Worker identifica al servicio por el secreto `SERVICIO_EXPORTAR` (§5).

## 5. Secretos

**Los secretos se suben siempre con `printf '%s' … |`, nunca pegándolos en el prompt
interactivo de `secret put`.** Al pegar se puede colar un salto de línea o un espacio. El Worker
no recorta nada, así que un `ACCESS_EQUIPO` con un salto de línea deja fuera a todo el mundo con
un `403` que no dice por qué (pasó el 2026-12-02).

- **`ACCESS_EQUIPO` y `ACCESS_AUD`**, sacados de la redirección de Access del §4.2. El equipo es
  el host antes de `.cloudflareaccess.com` y el AUD es el parámetro `kid`, así que no se copia
  nada a mano ni se coge el AUD de otra aplicación:

  ```bash
  L=$(curl -sI "https://paso-comun-revision.<subdominio>.workers.dev/" | grep -i '^location' | cut -d' ' -f2 | tr -d '\r')
  EQ=$(printf '%s' "$L" | python3 -c "import sys,urllib.parse as u;print(u.urlparse(sys.stdin.read()).netloc.split('.')[0])")
  AUD=$(printf '%s' "$L" | python3 -c "import sys,urllib.parse as u;print(u.parse_qs(u.urlparse(sys.stdin.read()).query).get('kid',[''])[0])")
  echo "equipo: $EQ"; echo "aud: ${#AUD} caracteres"
  printf '%s' "$EQ" | npx wrangler@4.169.1 secret put ACCESS_EQUIPO
  printf '%s' "$AUD" | npx wrangler@4.169.1 secret put ACCESS_AUD
  ```

  `ACCESS_EQUIPO` es solo el nombre del equipo (`<equipo>`: minúsculas, cifras y guiones). Si
  `kid` sale vacío, el AUD se toma de *Additional settings* (§4.3) y se sube igual, con `printf`.
- **`REVISORAS`**: lista JSON, una entrada por persona, con exactamente
  `{"correo_sha256": "<huella>", "alias": "<alias>", "roles": ["revisora"]}`. Los roles posibles
  son `revisora`, `desempate` y `exportar`. Cualquier error de formato cierra el acceso a todo el
  mundo.
  - **Huella:** sha256 del correo en minúsculas, sin salto de línea; el Worker no recorta
    espacios. Ojo: `shasum` imprime la huella seguida de `  -`, y eso hay que cortarlo (`cut`).
  - **Qué correo:** el que Access pone en el token. Se ve en
    `https://paso-comun-revision.<subdominio>.workers.dev/cdn-cgi/access/get-identity`, campo
    `email`, con la sesión abierta.
  - **Ejemplo con una persona.** El JSON va a un fichero temporal **fuera del repo** que se borra
    después:

    ```bash
    H=$(printf '%s' '<correo>' | tr '[:upper:]' '[:lower:]' | shasum -a 256 | cut -d' ' -f1)
    printf '[{"correo_sha256": "%s", "alias": "<alias>", "roles": ["revisora"]}]' "$H" > ~/revisoras.tmp.json
    npx wrangler@4.169.1 secret put REVISORAS < ~/revisoras.tmp.json && rm ~/revisoras.tmp.json
    ```

    En lugar de `shasum -a 256` vale `sha256sum`.
- **Si con sesión de Access el Worker sigue dando `403`.** El Worker no explica el motivo, a
  propósito, y `wrangler tail` está prohibido (§9). Se diagnostica en local:
  1. `npx wrangler@4.169.1 secret list` debe listar exactamente `ACCESS_AUD`, `ACCESS_EQUIPO` y
     `REVISORAS`.
  2. Copiar el valor de la cabecera `cookie` de la petición (Chrome: herramientas de
     desarrollador → Network → la petición del documento → *Request Headers* → *Copy value*) y
     ejecutar:

     ```bash
     pbpaste | EQUIPO="$EQ" AUD="$AUD" node herramientas/diagnostico-token.mjs
     ```

     Aplica al token de la sesión la misma verificación que el Worker (`src/acceso.js`). Dice si
     casan `iss`, `aud` y la firma, e imprime la huella del correo del token para compararla con
     la de `REVISORAS`. Nunca imprime el token ni el correo, y no envía nada: solo descarga las
     claves públicas del equipo.
  3. Si el token es válido y la huella casa, el valor de un secreto lleva algo de más. Se vuelven
     a subir los tres con `printf`, como arriba.
- `REVISION_DOBLE` (historia #463, ADR 0089): **no es un secreto**; es la variable de
  `infra/revision-worker/wrangler.toml` (`"0"` = transición, `"1"` = doble revisión). Se pone de
  acuerdo con `curated/candidatos/revisoras.json` (con dos o más revisoras, `"1"`), en una PR del
  fundador, y se despliega. Solo cambia qué candidatos entran en `/api/exportar`: con `"1"`, uno con una
  sola decisión no sale.
- **`SERVICIO_EXPORTAR`** (#710): el *Client ID* exacto del service token del §4 (no es una
  credencial, pero no se escribe en el repo). Sin él, o con un valor distinto (se compara sin
  recortar ni cambiar mayúsculas), todo JWT de servicio da `403`:

  ```bash
  printf '%s' '<client-id-del-service-token>' | npx wrangler@4.169.1 secret put SERVICIO_EXPORTAR
  ```

  **Rotación:** crear el service token nuevo (§4), cambiar `SERVICIO_EXPORTAR` y los secretos del
  repo privado, comprobar una exportación y borrar el viejo. **Baja:** borrar el service token en
  Zero Trust (la política queda sin efecto) y `npx wrangler@4.169.1 secret delete SERVICIO_EXPORTAR`.
- La exportación la descarga el fundador, con su sesión de Access (rol `exportar`), en
  `/api/exportar?municipio=<ine>` y la guarda en `data/raw/backoffice/` para `importar-decisiones` (#418).
  No lleva notas; estas se quedan en el bucket.

## 6. Alta (una persona, ADR 0078 §3)

1. Añadir su correo a la política de Access (§4).
2. Añadir su entrada a `REVISORAS` con su alias (`pc-<n>` o su usuario de GitHub, si lo quiere;
   el fundador, `murcialito`) y sus roles.
3. `npx wrangler@4.169.1 secret put REVISORAS`, con el fichero temporal y `printf` del §5.
4. Comprobar que entra.
5. Si cambia el régimen de revisión, PR de `curated/candidatos/revisoras.json`.

## 7. Baja (el mismo día)

1. Quitar su correo de la política de Access.
2. Revocar sus sesiones en Zero Trust (**My Team > Users**, *Revoke session*).
3. Quitar su entrada de `REVISORAS` y `npx wrangler@4.169.1 secret put REVISORAS`, como en el §5.
4. Comprobar que ya no entra.

## 8. Revocar todas las sesiones

Ante la sospecha de una fuga: desde la aplicación de Access, revocar todas las sesiones
(*Revoke existing tokens*). Si la sospecha alcanza a `REVISORAS` o al AUD, rehacer el §5.

## 9. Prohibiciones

- Nada de `wrangler tail`: muestra las cabeceras en vivo, incluido el JWT con el correo.
- No activar observabilidad, *logpush* ni *tail workers*.
- Ningún token de Cloudflare en los secretos del repo público; ningún workflow del repo público despliega.
- Nada del backoffice en `site/`.
- El *Client Secret* del service token, nunca en el repo público ni en un fichero; ni dar al
  service token ninguna política que no sea la de solo exportar (#710).

## 10. Registro de pruebas

| Fecha | Versión de Wrangler | Comprobación | Resultado |
|---|---|---|---|
| 2026-12-02 | 4.169.1 | OTP por correo disponible en Zero Trust Free (§2) | Sí, en Free; no viene activado y se añade a mano en *Integrations → Identity providers* |
| 2026-12-02 | 4.169.1 | `run_worker_first`: `/`, `/index.html` y `/robots.txt` dan 403 sin secretos (§3) | Sí: las tres, `403` con `Cache-Control: private, no-store` |
| 2026-12-02 | 4.169.1 | Sin sesión, la URL lleva al login de Access (§4) | Sí: `302` al login del equipo, tras aplicar Access al Worker con *All traffic*. Con *Previews only*, la URL `workers.dev` seguía llegando al Worker |
| 2026-12-02 | 4.169.1 | Con sesión y los tres secretos, el fundador entra (§5) | Sí, después de volver a subir `ACCESS_EQUIPO` con `printf`: pegado en el prompt llevaba un carácter de más y el Worker respondía `403` |
| | 4.169.1 | R2: `put` con `etagDoesNotMatch: "*"` no sobrescribe y `list` con `customMetadata` devuelve los metadatos (ADR 0089, «No verificado») | pendiente |
| 2026-12-08 | 4.169.1 | Pasada del workflow sin la variable `BACKOFFICE_URL` | Desplegó, la comprobación de cierre falló por URL vacía y `rollback --message` volvió a la versión anterior sin preguntar. Desde entonces la comprobación previa para antes de desplegar si falta la variable |
| 2026-12-08 | 4.169.1 | Pasada real del workflow `desplegar-backoffice` con `forzar` (§11, ADR 0122) | Sí. Sincronización: 7 paquetes de candidatos descargados, 0 fallidos. Desplegados: candidatos de 7 municipios (111 ficheros) e indicios de 5 (314 ficheros; 28019 y 28157 sin indicios publicados), 425 ficheros en total. Fase final `despliegue`, comprobación de cierre en verde (la URL sigue tras Access) y estado registrado en el privado. `deployments status --json` da `versions[].version_id` y `wrangler deploy` imprime el id de la versión nueva, que la plantilla lee |
| 2026-12-09 | — | Primera pasada del workflow `exportar-decisiones` con `forzar` (§11, ADR 0127, CA8 de #711) | Exportación correcta (19 ficheros, así que el service token, la política *Service Auth* y `SERVICIO_EXPORTAR` funcionan). Los candidatos de 28043 fallaron enteros: el `revision.json` heredado tenía una aprobación de prueba de la misma persona sobre el mismo candidato. No había nada más que importar, así que no se abrió PR, y el aviso `importacion_parcial` decía lo contrario (texto corregido en #719). Se retiraron las 40 aprobaciones de prueba (#718) |
| 2026-12-09 | — | Segunda pasada del workflow `exportar-decisiones` con `forzar`, tras #718 | Sí. Los cinco jobs en verde. Abrió la PR #720 desde `decisiones-backoffice` con 1 fichero en `curated/candidatos/28043/revisiones/` (1 decisión nueva). Autor del commit: `paso-comun-decisiones[bot]`, así que la comprobación de autor de la App funciona. La issue de aviso de la primera pasada se cerró sola |
| 2026-12-23 | — | Primera pasada del workflow `republicar-decisiones` con `forzar`, con las entradas subidas y `main` al día (§11, ADR 0146, CA8 de #832) | Sí. Run de `workflow_dispatch` con `forzar`: `sin cambios` en los 5 municipios publicados (28013, 28043, 28052, 28170 y 28180), así que Linux y macOS escriben los mismos bytes (paso local @4) |
| 2026-12-25 | — | Tanda `lote-1` en `revision` en el despliegue horario (`revision-tanda`, `subir-paquetes-revision`, plantillas de #989 copiadas al privado, `desplegar-backoffice` con `forzar`, historia #990) | Sí: run en verde; `estado/backoffice.json` con `municipios_revision` de los 3 INE del lote; armado local con 101, 12 y 55 paquetes de indicios. No servido con `wrangler dev`; la cola no se ha visto en vivo (Access) |

## 11. Despliegue con datos (historia #436, ADR 0078 §6; automático desde #649, ADR 0122)

Lo despliega el workflow `desplegar-backoffice` del repo privado `paso-comun-datos`, o el fundador desde su
equipo en emergencia (ver al final). No hay pasos manuales salvo la cadena de Catastro y la subida de los
paquetes de candidatos, que se hacen en local. Los
paquetes de evidencia nunca están en `infra/revision-worker/public/` (repo público): se juntan en un
directorio de despliegue fuera de git. Ningún workflow del repo público despliega ni tiene credenciales
de Cloudflare.

### Cómo funciona

- El workflow sondea `main` del repo público cada hora (`17 * * * *`) y también se lanza con cada `push`
  de `catalogo/backoffice_paquetes.json` del privado o a mano (`workflow_dispatch`, con `forzar`).
- Si la clave (commit público y versión del catálogo) es la del último intento, no hace nada: un fallo
  no se reintenta cada hora. `forzar` o un `push` del catálogo sí reintentan.
- El job `preparar` (sin credenciales de Cloudflare) pasa las pruebas del Worker, baja los paquetes de
  candidatos, genera los de indicios de lo publicado, arma el directorio y calcula la huella. Si la huella
  es la del último despliegue, no se despliega.
- El job `desplegar` (el único con el token) rechaza un `wrangler.toml` con `[build]` o `command`, anota la
  versión activa, despliega con `npx --yes wrangler@4.169.1` y comprueba que la URL sigue tras Access
  (redirección al login de Access, 401 o 403). Si no, vuelve a la versión anterior con
  `wrangler rollback`.
- Si algo falla, se abre una issue del repo privado con la etiqueta `despliegue-backoffice` y un texto fijo
  por fase (nunca salida de un comando). Se cierra sola en el siguiente despliegue correcto. GitHub manda
  además su correo de fallo del workflow.
- Los cambios de código del Worker fusionados en `main` también se despliegan solos, tras sus pruebas
  y con la comprobación de cierre. Las decisiones tomadas sobre una huella anterior caducan al
  redesplegar (`409 huella_caducada`), como con un despliegue a mano.

### Una vez (lo hace el fundador)

1. Copiar la plantilla al repo privado: la hace la sesión local de Claude Code cuando el fundador se lo
   pide en esa sesión (ver «Copiar la plantilla al repo privado (instrucción para la sesión local)»).
2. Crear en Cloudflare el token de API con el permiso «Edit Cloudflare Workers», limitado a la cuenta y con
   caducidad de un año.
3. Poner en el repo privado (Settings → Secrets and variables → Actions) los secretos
   `CLOUDFLARE_API_TOKEN` y `CLOUDFLARE_ACCOUNT_ID` y la variable `BACKOFFICE_URL` (la URL del Worker).
4. Crear la etiqueta `despliegue-backoffice`.
5. Dejar el presupuesto de Actions del privado a 0 USD, para que se pare en vez de cobrar (GitHub Free
   incluye 12 USD de cómputo al mes en repos privados; la estimación es ≈ 6,5 USD).
6. Subir antes los paquetes de candidatos con `datos-privados subir-paquetes` (ver «Qué hace el fundador
   en local»): sin `catalogo/backoffice_paquetes.json` en el privado, la fase de sincronización falla.
7. Lanzar el workflow a mano con `forzar` y anotar el resultado en el §10 (fecha, versión de Wrangler,
   recuentos de municipios y ficheros, fase y comprobación de cierre).

### Copiar la plantilla al repo privado (instrucción para la sesión local)

Cuando el fundador pide en la sesión local de Claude Code copiar o actualizar la plantilla del despliegue
(historia #748, ADR 0131 §4), la sesión local hace esto, con `gh` y git en el portátil. Nunca lo hace un
workflow ni un agente del repo público (ADR 0055 §5), y no lo hace sin que él lo pida en esa sesión:

1. Clonar el repo privado en un directorio temporal (`gh repo clone murcialito/paso-comun-datos`).
2. Copiar `docs/plantillas/paso-comun-datos/desplegar-backoffice.yml` a `.github/workflows/desplegar-backoffice.yml`
   y `docs/plantillas/paso-comun-datos/comprobar-cierre.sh` a `.github/scripts/comprobar-cierre.sh` del privado.
3. Hacer commit y `git push` a `main` del privado, y comprobar en el log del push que el workflow aparece.

### Camino normal de la pasada de publicación (historia #1096)

La sesión local de Claude Code lo lanza solo cuando el fundador pide publicar o republicar:

```bash
uv run python -m parcel_intel.cli.main pasada-publicacion   # todos los publicados; --municipio para acotar
```

1. Desde `main` al día y sin cambios en `src/`, `site/` ni `curated/`.
2. Publica tramos e indicios. Si `site/datos` cambia, sale con 3 sin subir nada: lleva esos ficheros en una PR, que fusiona el fundador, y vuelve a lanzar el mismo comando.
3. Comprueba en local (paquetes, armado y ensayo de la republicación), sube paquetes, cruces, entradas y caché histórica, y lanza `republicar-decisiones`. La PR de republicación, si la hay, la fusiona el fundador.
4. Si sale `queda por subir: …`, arregla la causa y repite el comando.

No regenera la tubería de detección (`candidatos-corte`, `tramos-indicio`, imágenes…): se pasa antes, según qué haya cambiado. Las tandas en `revision` siguen su propio apartado. Los apartados siguientes describen los pasos sueltos, para cuando haya que repetir uno.

### Subir los cruces con infraestructura (paso de la pasada de publicación)

`datos-privados subir-cruces` (historia #748, ADR 0131 §4) es un paso obligatorio de la pasada de
publicación, que ejecuta la sesión local de Claude Code cuando el fundador le pide publicar o republicar,
justo después de `publicar-discrepancias` de un municipio con cruces; el fundador no lo lanza aparte.
Sin esa subida el backoffice sigue sin cruces (o con los de antes, descartados por desfasados):

```bash
uv run python -m parcel_intel.cli.main publicar-discrepancias --municipio 28043 ...
# a continuación, en la misma pasada de la sesión local:
uv run python -m parcel_intel.cli.main datos-privados subir-cruces --municipio 28043 [--municipio ...]
```

- Sube `data/derived/cruces_infraestructura/interno/<ine>.json` como adjunto de release del repo privado
  (catálogo `backoffice_cruces`, destino `derived/backoffice/cruces_infraestructura/<ine>.json`); el
  `push` del catálogo dispara el despliegue, que lo sincroniza si el catálogo existe y lo pasa con `--cruces`.
- Con el mismo contenido sale `<ine>: sin cambios` y no escribe nada. Sin fichero o con uno no válido,
  `FALLO <ine>: …` y sale con 1; los demás municipios siguen.
- Se niega con `CI` o `GITHUB_ACTIONS` definidas: ningún workflow lo lanza.

### Subir los paquetes de franjas (historia #776, ADR 0135)

Los paquetes de franjas (`paquete-franjas`, #771) derivan de Catastro y viajan como los de
candidatos: sin esta subida, el primer despliegue automático arma sin la cola de franjas.

```bash
uv run python -m parcel_intel.cli.main datos-privados subir-paquetes --fuente franjas --municipio 28043 [--municipio ...] [--paquetes-franjas data/derived/backoffice/paquetes_franjas]
```

- Valida con la barrera de #774 (`strip_package_problems`, casación índice ↔ paquetes y tope) y sube
  `backoffice-franjas-<ine>-<AAAAMMDD>-<sha8>.tar.gz` (catálogo `backoffice_franjas`, destino
  `derived/backoffice/paquetes_franjas/<ine>/`). Mismo contenido: `<ine>: sin cambios`. Mismas guardas
  que `subir-paquetes` de candidatos (se niega con `CI` o `GITHUB_ACTIONS`).
- **En el repo privado** (lo copió una sesión local a petición del fundador el 2026-12-13, ADR 0055 §5): el
  workflow `desplegar-backoffice` (plantilla en `docs/plantillas/paso-comun-datos/desplegar-backoffice.yml`)
  se dispara también con el catálogo `backoffice_franjas`, lo sincroniza y pasa `--paquetes-franjas
  data/derived/backoffice/paquetes_franjas` a `preparar-despliegue-backoffice`, ambas cosas solo si el
  catálogo existe (sin él, el despliegue es como antes). El catálogo entra en la clave del intento.

### Rotación del token

Cada año, o al momento ante cualquier sospecha: crear un token nuevo con el mismo permiso y límite,
sustituir el secreto `CLOUDFLARE_API_TOKEN` del repo privado y revocar el viejo en Cloudflare. Los
secretos del Worker (`ACCESS_*`, `REVISORAS`) no cambian y `deploy` los conserva (§5).

### Qué hace el fundador en local

Lo que pide Catastro, que rechaza las IP de Actions:

```bash
# la cadena de candidatos hasta el paquete (docs/runbook-piloto-candidatos.md)
uv run python -m parcel_intel.cli.main paquete-evidencia --municipio 28043 [--municipio ...]
# sube los paquetes al repo privado; su catálogo dispara el workflow
uv run python -m parcel_intel.cli.main datos-privados subir-paquetes --municipio 28043 [--municipio ...]
```

- Los paquetes de candidatos reflejan lo publicado cuando se generaron. Para actualizarlos hay que
  regenerar y volver a subir; una decisión sobre un paquete viejo no se cuela (`409 huella_caducada`).
- Lo publicado (los indicios) llega al backoffice en una hora como mucho, sin hacer nada.
- **Texto de nota propuesto (historia #840, ADR 0158).** Los paquetes generados antes de #840 no
  llevan `nota_propuesta` y la ficha no muestra los botones «Texto propuesto». Para que aparezcan hay
  que regenerar con `paquete-evidencia` y volver a subir con `datos-privados subir-paquetes`. Orden:
  primero se fusiona la PR de #840 en `main` (el front que admite la clave opcional) y después se
  regeneran y suben los paquetes, que disparan el despliegue. Al revés, un front anterior a #840
  rechazaría los paquetes nuevos por llevar una clave desconocida y la ficha daría error.

### Decisiones a `curated/` automáticas (historia #711, ADR 0127)

El workflow `exportar-decisiones` del repo privado lleva las decisiones del backoffice a `curated/` sin que
descargues ni importes nada: tú solo revisas y fusionas la PR. Ningún workflow del repo público exporta,
tiene el service token ni la clave de la App.

**Una vez (lo hace el fundador)**

1. Crear el service token de solo exportar (`#710`, §4) y guardar su Client ID y su Client Secret en los
   secretos del repo privado `BACKOFFICE_EXPORTAR_CLIENT_ID` y `BACKOFFICE_EXPORTAR_CLIENT_SECRET`.
2. Crear una GitHub App propia con permisos de repositorio Contents (lectura y escritura), Pull requests
   (lectura y escritura) y Metadata (lectura), sin webhook, e instalarla **solo** en `paso-comun`. Guardar
   su Client ID en el secreto `DECISIONES_APP_ID` y su clave privada (el `.pem` entero) en
   `DECISIONES_APP_PRIVATE_KEY`, ambos del repo privado.
3. Comprobar que existe la variable `BACKOFFICE_URL` (la misma del despliegue) y crear la etiqueta
   `exportar-decisiones`.
4. Copiar al repo privado `exportar-decisiones.yml` a `.github/workflows/` y `comprobar-rutas-decisiones.sh`
   a `.github/scripts/` (ambos de `docs/plantillas/paso-comun-datos/`).
5. Lanzarlo a mano con `forzar`, con una decisión de prueba en el backoffice, y anotar el resultado en el §10.

**Qué hace cada pasada** (cada 6 horas, `41 */6 * * *`, o a mano)

- `exportar` (el único con el service token): lee los municipios de `estado/backoffice.json`, descarga las
  cuatro exportaciones (candidatos, indicios, campo y, si el catálogo `backoffice_franjas` existe, franjas
  para todos los municipios de campo; un 404 `{"error":"municipio_desconocido"}` en franjas significa «sin
  franjas» y se salta, cualquier otro código falla la fase) sin imprimir nunca el cuerpo y calcula la clave del intento (commit de
  `main` del público más la huella de las exportaciones sin su instante). En una pasada programada con la
  misma clave que la anterior, no hace nada.
- `importar` (sin credenciales): baja los paquetes de candidatos (y los de franjas, si hay catálogo), ejecuta
  los cuatro importadores (el de franjas, `importar-decisiones-franja`, solo para los municipios con franjas)
  con `--caducadas informar` y `--resumen`, lanza `revision-indicios`, pasa la barrera de rutas (solo ficheros
  nuevos o modificados bajo `curated/{candidatos,indicios}/<ine>/revisiones/`,
  `curated/franjas/<ine>/{revisiones,retirados}/` o `curated/campo/`; fase `rutas` si hay otra) y compone el cuerpo de la PR. Una
  decisión caducada no frena a las demás: se ve en la PR.
- `abrir-pr` (el único con la App): repite la barrera, comprueba que cada fichero es JSON de 2 MB como
  mucho y que el cuerpo no lleva `@` ni referencias catastrales, y deja un commit en la rama
  `decisiones-backoffice` con la API de Git Data. Edita la PR abierta o crea una; nunca fusiona.
- Si algo falla, se abre una issue del repo privado con la etiqueta `exportar-decisiones` y un texto fijo por
  fase (`estado`, `exportacion`, `sincronizacion`, `importacion`, `importacion_parcial`, `comprobacion`,
  `rutas`, `rama_ajena`, `pr`). Se cierra sola en la siguiente pasada correcta.

**Forzar**: Actions → Exportar decisiones → Run workflow con `forzar` marcado (repite aunque la clave sea la
del último intento).

**Rama ajena**: si editas a mano `decisiones-backoffice`, el workflow no la toca y avisa con la fase
`rama_ajena`. Para retomarlo, cierra la PR, borra la rama y lanza el workflow a mano.

**Rotación**: el service token, como en §4. La clave de la App, cada año o ante cualquier sospecha: generar
una clave nueva en los ajustes de la App, sustituir `DECISIONES_APP_PRIVATE_KEY` y borrar la vieja. Rotación
no cambia nada en el repo público.

Las decisiones de franjas (#857) solo quedan registradas en `curated/franjas/`: `republicar-decisiones` no las
considera (su sondeo no mira `curated/franjas/`); `revision-franja`, `publicar-discrepancias` y `publicar-franja`
siguen siendo la tubería local.

Los apartados manuales de importar (candidatos, indicios, campo y franjas) siguen valiendo como emergencia.

### Republicación tras decisiones (historia #832, ADR 0146)

El workflow `republicar-decisiones` del repo privado lleva lo aprobado al mapa sin que lances nada: tras cada
«Exportar decisiones» (4 al día), con cada subida de un catálogo de entradas de publicación, a mano y con un
sondeo propio (historia #863, abajo), republica
con `republicar-decisiones` y abre **una** PR en la rama `republicacion-decisiones` con solo `site/datos/**`. La
fusionas tú. Ningún workflow del repo público lo nombra ni toca el privado.

**Sondeo (historia #863).** El privado no se entera de que fusionas la PR de decisiones (la exportación termina
antes y ningún workflow del público lo avisa), así que mira por su cuenta: `schedule` `41 3,9,15,21 * * *`,
4 al día, desfasado 3 h de «Exportar decisiones» (`41 */6 * * *`; latencia máxima ≈ 3 h tras fusionar). En un
sondeo la clave se reduce a las entradas (hashes de `curated/{candidatos,indicios,campo}` y sha256 de los dos
catálogos, posiciones 2-4 y 8-9): un cambio solo del commit de `main` o de `site/datos` (una PR de código, la
propia de republicación) da `trabajo=no`. Con trabajo, sigue todo igual y registra la clave completa. Un sondeo
sin trabajo es solo el job `clave` (sin `uv`, sin credenciales, lectura anónima): ≈ 1 min, ≈ 120 min/mes. Cada
fusión real de decisiones suma una republicación completa. `concurrency: republicar-decisiones` con
`cancel-in-progress: false` evita que un sondeo y un `workflow_run` se pisen (la exportación tiene su grupo
propio); una PR de decisiones sin fusionar no cambia `main`, así que no dispara nada. Si el consumo mensual se
acerca a 2.000 min, bajar a 2 al día o proponer el webhook (ADR propio).

**Una vez (cuando el fundador lo pida, lo hace la sesión local)**

1. Copiar al repo privado `republicar-decisiones.yml` a `.github/workflows/` y `comprobar-rutas-republicacion.sh`
   a `.github/scripts/` (ambos de `docs/plantillas/paso-comun-datos/`).
2. Crear la etiqueta `republicar-decisiones`. Los secretos `DECISIONES_APP_ID` y `DECISIONES_APP_PRIVATE_KEY` ya
   son los de `exportar-decisiones` (ninguna credencial nueva).
3. Con las entradas subidas (`datos-privados subir-entrada-publicacion`, paso obligatorio de la pasada de
   publicación) y `main` al día, lanzarlo a mano con `forzar`: debe decir `sin cambios` en todos los municipios
   (CA8 de #832, anotarlo en el §10).

**Qué hace cada pasada**

- `clave` (sin credenciales): lee `main` del público con `git ls-remote`, un clon parcial sin blobs y los hashes de
  `curated/{candidatos,indicios,campo}` y de `site/datos/{candidatos,discrepancias,indice.json}`, más el sha256 de
  los dos catálogos. Con la misma clave que el último intento (`estado/ultimo-intento-republicacion.txt`), no hace
  nada salvo `forzar`. Los municipios son los de las entradas vigentes de `catalogo/publicacion_entradas.json`.
- `republicar` (sin credenciales salvo `github.token`): baja las entradas, ejecuta `republicar-decisiones`, pasa la
  barrera de rutas (solo `site/datos/(candidatos|discrepancias)/<ine>.geojson[.procedencia.json]` e
  `indice.json[.procedencia.json]`; borrados solo de `candidatos/`) y compone el cuerpo.
- `abrir-pr` (el único con la App): repite la barrera, comprueba JSON y 3.000.000 bytes por fichero y deja un commit
  en `republicacion-decisiones` (borrados con `sha: null`). Edita la PR abierta o crea una; nunca fusiona.
- Si algo falla, se abre una issue del repo privado con la etiqueta `republicar-decisiones`, texto fijo por fase. Se
  cierra sola en la siguiente pasada correcta.

**Qué hacer con cada aviso**

| Fase | Qué hacer |
|---|---|
| `clave` | Comprobar que `catalogo/publicacion_entradas.json` tiene códigos de cinco dígitos y que el público responde. |
| `sincronizacion` | En local, `datos-privados sincronizar --fuente publicacion_entradas --fuente publicacion_historico`. |
| `republicacion` | En local, `republicar-decisiones` con los municipios de las entradas y ver el motivo. |
| `republicacion_parcial` | El aviso lista los INE que no se publicaron. Subir la entrada con `datos-privados subir-entrada-publicacion` o fusionar la PR de publicación pendiente, y lanzarlo a mano. |
| `rutas` | Cambios fuera de lo permitido, fichero que no es JSON o demasiado grande: reproducir en local con `git status`. |
| `rama_ajena` | Alguien editó `republicacion-decisiones` a mano: cerrar la PR, borrar la rama y lanzar el workflow a mano. |
| `pr` | Comprobar que la App sigue instalada solo en `paso-comun` con Contents y Pull requests de escritura. |

**Forzar**: Actions → Republicar decisiones → Run workflow con `forzar`. **Coste**: unos 420 min al mes de Actions
del privado (ADR 0146 §7); no hay sondeo propio, así que la latencia es de 6 horas como mucho tras fusionar las
decisiones.

### Emergencia y vuelta atrás

- **Volver a la versión anterior**: desde `infra/revision-worker/`, `npx wrangler@4.169.1 rollback`, o desde
  el panel de Cloudflare (Deployments → Rollback; guarda las 100 últimas versiones, hasta 30 días).
- **Despliegue local de emergencia** (también Claude Code en tu equipo si se lo pides en esa sesión):

```bash
uv run python -m parcel_intel.cli.main paquete-evidencia --municipio 28043 [--municipio ...]
uv run python -m parcel_intel.cli.main preparar-despliegue-backoffice --municipio 28043 --indicios-ambito
cd data/derived/backoffice/despliegue
npx wrangler@4.169.1 deploy
```

- `armar-backoffice` hace lo mismo que `preparar-despliegue-backoffice` sin calcular la huella; valida cada
  paquete y el índice, casa el índice con sus paquetes y respeta los límites de Workers Free (20.000
  ficheros por versión, 25 MiB por fichero) antes de sustituir el directorio entero; si algo falla, sale
  con 1 y el despliegue anterior queda intacto. Se niega si `--salida` está bajo `site/` o dentro de
  `infra/`, o si los activos del Worker ya traen `paquetes/`.
- Si regeneras un paquete (otra huella), vuelve a armar y a desplegar.
- Si el workflow no despliega, abre la issue de aviso: su texto dice la fase y el comando local que da el
  detalle.

### Paquetes de indicios (historia #563, ADR 0107)

Los indicios publicados se revisan con sus propios paquetes (`paquete_indicio@1`), que salen solo de
`site/datos/` (lo publicado). Antes de generarlos, `site/datos/discrepancias/<ine>.geojson` debe estar
en el formato `indicios_por_tramo@1` y ser el mismo que el de git (publica y sube antes de armar):

```bash
uv run python -m parcel_intel.cli.main paquete-indicios --municipio 28043 [--municipio ...]
uv run python -m parcel_intel.cli.main armar-backoffice --municipio-indicios 28043 [--municipio-indicios ...]
# o los dos tipos de paquete a la vez:
uv run python -m parcel_intel.cli.main armar-backoffice --municipio 28043 --municipio-indicios 28043
cd data/derived/backoffice/despliegue
npx wrangler@4.169.1 deploy
```

- `paquete-indicios` escribe en `data/derived/backoffice/paquetes_indicios/<ine>/` (fuera de git, nunca
  bajo `site/`); `armar-backoffice` los copia a `public/paquetes-indicios/<ine>/` con la misma
  validación (barrera, tope de 2.000.000 bytes por paquete y casación índice ↔ paquetes). Basta
  uno de `--municipio` o `--municipio-indicios`.
- Un fichero publicado en el formato anterior o ilegible hace fallar el municipio: «vuelve a publicar
  con publicar-discrepancias». Si cambia lo publicado (otra geometría, otros km u otras fuentes), la
  huella cambia: vuelve a generar, armar y desplegar.
- El ámbito llega como dato (historia #987, ADR 0168): `armar-backoffice` y `preparar-despliegue-backoffice`
  escriben `public/ambito.json` (`ambito@1`) con las tandas publicadas de `domain/scope.py` y sus
  municipios (INE, nombre, provincia, comunidad y colecciones copiadas). El Worker lo lee en cada
  página; sin él (o si no vale) la página dice que no se pudo leer el ámbito y no pide paquetes. Añadir
  un municipio a la tabla del ámbito no toca el Worker. Un municipio con paquetes fuera de las tandas
  publicadas rechaza el armado («fuera del ámbito del despliegue»).
- Sin coste nuevo: ficheros estáticos en el mismo Worker (unos cientos por municipio, muy por debajo
  de 20.000 ficheros). Ningún workflow del repo público ejecuta `paquete-indicios` ni despliega.
- Cola y ficha de los indicios (historia #567): `/indicios` (la cola, en el orden del índice, con un
  municipio sin paquetes desplegados como «Sin paquetes desplegados») y `/ficha-indicio?municipio=<ine>&tramo=<tramo_id>`.
  `armar-backoffice --municipio-indicios` se niega (sale con 1 sin escribir nada) mientras
  `INDICIO_REVIEW_TEXT_VALIDATION` de `domain/indicio_review_texts.py` no lleve la marca del
  fundador con la huella de los textos vigentes; cambiar un texto exige un visto bueno nuevo.

### Armar en local una tanda en revisión (historia #988, ADR 0168)

Una tanda que el fundador ha pasado a `revision` en `domain/scope.py` (PR suya, con fecha y dónde
consta) puede llevar sus paquetes de indicios al despliegue **sin publicarse ni curarse**: sigue
fuera de `site/` y de `curated/`, y todos los comandos que publican o curan la rechazan con 2.

```bash
# 1. Con las capas y los informes internos del lote ya generados (resumen-tanda, docs/informes/):
uv run python -m parcel_intel.cli.main revision-tanda --tanda <id>
#    -> data/derived/revision/{datos,revisables,cruces,retirados,paquetes_indicios}/ (nada fuera)
# 2. Armar el despliegue local con los del piloto y los de la tanda:
uv run python -m parcel_intel.cli.main armar-backoffice --municipio-indicios 28043 --tanda <id>
```

- `--tanda` solo admite tandas en `revision`: una en `preparacion` o `publicada` sale con 2. Sin
  `--tanda`, la tanda no entra ni en `public/ambito.json` ni en los paquetes. Un `--municipio*` de
  una tanda sin publicar sigue saliendo con 2.
- Sus municipios entran en `ambito.json` con `estado: "revision"` y `colecciones: ["indicios"]`;
  sus paquetes, en `public/paquetes-indicios/<ine>/`, con la misma validación y la misma marca de
  textos que los del piloto. Solo indicios: ni candidatos ni franjas.
- `revision-tanda` falla por municipio con un motivo fijo si falta una entrada (una capa, el
  manifiesto de comparación o la serie v3): ejecuta antes el comando interno que falte
  (`imagenes-comparacion-indicios --tanda`, etc.).
- El despliegue horario del repo privado (§11) sustituye el directorio entero: un armado local de
  una tanda dura, como mucho, una hora. Para que persista, los paquetes viajan por el repo privado
  y el workflow arma con `preparar-despliegue-backoffice --tandas-revision` (los INE de
  `--paquetes-indicios-revision` que no son de una tanda en revisión se ignoran, y si falta el
  directorio de un municipio de una tanda en revisión sale con 4 y el despliegue anterior queda
  intacto). La subida y la plantilla están en «Tanda en revisión» (más abajo).
- Las decisiones sobre una tanda en revisión se quedan en el Worker hasta que la tanda pase a
  `publicada`: ningún importador las lleva a `curated/`.

### Tanda en revisión (historia #989, ADR 0168)

Cómo llega al despliegue horario una tanda en `revision`, sin credenciales nuevas y sin tocar
`site/` ni `curated/`. El orden es este:

1. **Rama con la tanda en `revision`.** El fundador cambia la fase en `domain/scope.py` (PR suya,
   con fecha y dónde consta). Hasta que no se fusiona, `--tanda` rechaza la tanda con 2.
2. **`revision-tanda`**, en local, deja los paquetes en `data/derived/revision/paquetes_indicios/`:
   `uv run python -m parcel_intel.cli.main revision-tanda --tanda <id>`.
3. **`subir-paquetes-revision`**, en una sesión local que el fundador pida (CLAUDE.md, ADR 0055):
   `uv run python -m parcel_intel.cli.main datos-privados subir-paquetes-revision --tanda <id>`
   (con `--paquetes-indicios-revision` si no están en la ruta del paso 2). Valida cada
   directorio con la barrera de `armar-backoffice` y sube un adjunto por municipio a la fuente
   `backoffice_paquetes_revision` (destino `derived/backoffice/paquetes_indicios_revision/<ine>`).
   Subirlos antes de fusionar la PR del paso 1 es inocuo: el despliegue ignora los INE que no
   son de una tanda en revisión.
4. **Fusiona el fundador** la PR del paso 1 (y la de cualquier cambio de código).
5. **Copia de las plantillas al privado**, en una sesión que él pida: `desplegar-backoffice.yml` y
   `exportar-decisiones.yml` de `docs/plantillas/paso-comun-datos/` a `.github/workflows/` del
   repo privado (§11, «Copiar la plantilla»). Desde entonces, el despliegue horario baja el
   catálogo `backoffice_paquetes_revision` si existe (entra en `paths` y en la clave del intento) y
   pasa `--tandas-revision --paquetes-indicios-revision
   data/derived/backoffice/paquetes_indicios_revision` a `preparar-despliegue-backoffice`;
   `estado/backoffice.json` gana `municipios_revision`.

- **Cruces de cauce (#1011, ADR 0169).** `revision-tanda` también publica `servidumbre_cauces` bajo
  `data/derived/revision/datos/` (si hay capa derivada) y deja `paquetes_indicios/<ine>/cauces.json` en los municipios con
  algún tramo marcado. `subir-paquetes-revision` y `armar-backoffice` lo validan con la misma barrera; no hace falta tocar
  las plantillas del privado: el despliegue horario genera su propio `cauces.json` desde `site/datos/servidumbre_cauces/`.
- **Grupos de tramos (#1024, ADR 0172).** `paquete-indicios`, `preparar-despliegue-backoffice` y `revision-tanda` dejan `grupos.json` junto a `indice.json` en los municipios con algún par de tramos contenidos (misma vía, otra fuente de contraste, el corto casi entero dentro del largo). `armar-backoffice` y `subir-paquetes-revision` lo validan con la misma barrera; no hace falta tocar las plantillas del privado. El Worker todavía no lo lee (hijas B, C y D de #1018): la huella del despliegue cambia una vez en los municipios con grupos.

#### Regenerar una tanda en revisión con un criterio nuevo (historia #1043, ADR 0175)

Cuando el criterio de discrepancia cambia (p. ej. `discrepancia_trazados@5`, #1033), los ids y las huellas de la tanda
cambian y las decisiones que las revisoras ya tomaron (solo están en R2) quedarían sobre ids que ya no se sirven.
`trasladar-tanda` calcula, sin leer decisiones, qué tramo nuevo corresponde a cada tramo desplegado. El orden es este:

- **a)** `datos-privados sincronizar`, **justo antes** y en una sesión local que el fundador pida (CLAUDE.md, ADR 0055): deja
  en `data/derived/backoffice/paquetes_indicios_revision/<ine>/` los paquetes desplegados, que son lo que sirve el Worker y la
  huella con la que se tomaron las decisiones. Con una sincronización vieja, las aprobaciones no viajarían (huella distinta).
- **b)** `revision-tanda --tanda <id>` con el criterio nuevo: deja los paquetes nuevos en `data/derived/revision/paquetes_indicios/`
  y los cruces en `data/derived/revision/cruces/`.
- **c)** `uv run python -m parcel_intel.cli.main trasladar-tanda --tanda <id> --ensayo`: no escribe nada; da por municipio los
  pares y los recuentos por motivo, sin ids. Un n→1 sale siempre `ambiguo_varios_origenes` (no se sabe qué origen tiene
  decisión): un recuento alto de ese motivo es lo que hay que mirar antes de seguir.
- **d)** Si cuadra, `uv run python -m parcel_intel.cli.main trasladar-tanda --tanda <id>`: escribe
  `data/derived/revision/paquetes_indicios/<ine>/traslados_tanda.json` junto a los paquetes nuevos.
- **e)** `datos-privados subir-paquetes-revision --tanda <id>`, en una sesión local que el fundador pida (paso 3 de arriba).
- **f)** El despliegue horario del privado (ADR 0122) los lleva al Worker.
- **g)** Comprobación en el backoffice con una revisora (historia #1045): el Worker construye las copias al leer, con el
  mapa `/traslados/tanda/<ine>.json` y las decisiones de R2 sobre el id viejo. Qué mirar: (1) una decisión tomada antes
  sobre un tramo con pareja aparece en el tramo nuevo, con su calificativo, su instante y su nota en la ficha; (2) la
  decisión sobre el id viejo ya no sale como propia; (3) una aprobación tomada con la huella anterior viaja solo si la
  huella del origen coincide, y un rechazo viaja siempre; un `dudoso` no; (4) un tramo con dos revisoras de acuerdo sale
  cerrado y una disputa aparece al desempate. El mapa nunca se sirve al navegador (`/traslados` es ruta reservada) y la
  exportación no emite copias. Si no aparece nada, el mapa no valía entero (otra huella o municipio, origen repetido, más de
  un origen por par o más de 2.000.000 bytes): el Worker lo ignora sin mensaje.

**Regenerar otra vez una tanda que ya lleva mapa (#1046).** Se repiten los mismos pasos (a) a (g): `datos-privados
sincronizar` baja los paquetes desplegados (con su `traslados_tanda.json`), `revision-tanda` genera los nuevos y
`trasladar-tanda` valida el mapa desplegado contra el índice desplegado y lo **compone** con la pasada nueva: cada
destino C lleva `origenes` = [B, A, …] del más reciente al más antiguo (hasta 8), así que una decisión tomada sobre A sigue
viéndose sobre C. Si la regeneración no cambia nada, los pares y `sin_traslado` anteriores se conservan en los paquetes
nuevos. Un B sin pareja lleva a `sin_traslado` también sus orígenes anteriores. Un mapa desplegado inválido o una cadena
de más de 8 hacen fallar ese municipio con un mensaje fijo, sin escribir. `datos-privados subir-paquetes-revision`
**se niega** (ese municipio, sin subir nada) si los paquetes desplegados (`--anterior`) llevan `traslados_tanda.json` y
los nuevos no: pasa `trasladar-tanda`. Sin directorio desplegado local avisa y sigue.

Si `trasladar-tanda` imprime `AVISO …: N referencias de origen con el mismo id y otra huella se han descartado`, un tramo
conservó su id en dos regeneraciones seguidas y solo cabe una referencia por id: **una aprobación hecha sobre la huella
anterior ya no viaja** (un traslado directo en un paso sí la habría llevado); los rechazos viajan. Hay que volver a aprobar ese tramo.

- Ni secretos, ni variables, ni permisos, ni jobs nuevos respecto a antes de #989.
- `exportar-decisiones` no lee `municipios_revision`: las decisiones de una tanda en revisión se
  quedan en el Worker hasta que pase a `publicada` (otra historia).
- Una versión nueva de los paquetes es un adjunto nuevo (el catálogo marca el anterior como
  sustituido); lo ya subido no se borra.

#### Cerrar una tanda en revisión (historia #1081, ADR 0179)

Antes de pasar una tanda a `publicada`, sus decisiones (que solo están en R2) llegan a `curated/` con `cerrar-tanda`. Orden:

- **a)** Si el código de la tubería cambió desde la última regeneración, regenerar la tanda (`revision-tanda`, `trasladar-tanda`, subida y despliegue) hasta que `trasladar-tanda --ensayo` no dé ningún tramo cambiado.
- **b)** `datos-privados sincronizar` (sesión local que el fundador pida, ADR 0055): `--fuente backoffice_paquetes_revision` para los paquetes desplegados y, con la misma fuente, `--sustituidas data/derived/backoffice/paquetes_indicios_revision_sustituidas` para los índices anteriores.
- **c)** Descargar, con el rol `exportar`, `GET /api/indicios/exportar?municipio=<ine>&raices_tanda=1` y `GET /api/campo/exportar?municipio=<ine>&raices_tanda=1` de cada municipio de la tanda a un directorio, como `exportacion_indicios_<ine>.json` y `exportacion_campo_<ine>.json` (#1078).
- **d)** `cerrar-tanda --tanda <id> --exportaciones <dir> --ensayo`: recuentos por municipio, sin ids. Con la cola abierta sale con 1 y dice cuántos elementos de cada motivo faltan; no se escribe nada hasta que se cierren.
- **e)** `cerrar-tanda --tanda <id> --exportaciones <dir>` (o el modo `cerrar_tanda` del workflow `exportar-decisiones` del privado cuando exista, #1082): escribe `curated/indicios/<ine>/{revisiones,traslados}/` y `curated/campo/<ine>/`. La PR la fusiona siempre el fundador.
- **f)** El cambio de fase y la publicación de `site/datos` van en una PR posterior del fundador (#1083). Entre (e) y esa PR no se fusiona ningún cambio de criterio: si `publicar-discrepancias` da otros ids o huellas, falla por ADR 0148 §7 y se vuelve al paso (a) en una historia nueva.

**Lanzarlo desde el workflow `exportar-decisiones` del repo privado (historia #1082, ADR 0179 §6).** El modo `cerrar_tanda` hace (b), (c) y (e) sin pasos a mano:

0. Antes de lanzarlo, el paso 0 del ADR 0179 §9: que `estado/backoffice.json` del privado liste en `municipios_revision` exactamente los municipios de la tanda y nada más, y haber hecho (a) y (d) en local.
1. Copiar la plantilla actualizada al privado (`docs/plantillas/paso-comun-datos/exportar-decisiones.yml` a `.github/workflows/exportar-decisiones.yml` y `comprobar-rutas-decisiones.sh` a `.github/scripts/comprobar-rutas-decisiones.sh`). Lo hace una sesión local de Claude Code solo si el fundador lo pide en esa sesión (ADR 0055 §5); ningún workflow ni agente del público toca el privado.
2. En el privado: Actions, «Exportar decisiones», `Run workflow` (`workflow_dispatch`) con `cerrar_tanda=<id>` (p. ej. `lote-1`). Vacía, el workflow es el de siempre.
3. Qué hace: `exportar` descarga por municipio `/api/indicios/exportar?raices_tanda=1` y `/api/campo/exportar?raices_tanda=1` y nada más; `importar` comprueba que `municipios_revision` es la tanda, baja `backoffice_paquetes_revision` (la vigente y las sustituidas) y ejecuta `cerrar-tanda`; `abrir-pr` abre la PR `decisiones-backoffice` con la App, con los recuentos por municipio y sin ids. La barrera de rutas admite además los traslados nuevos `curated/indicios/<ine>/traslados/<AAAA-MM-DD>-<criterio>.json` de esos municipios. No se escribe la clave del intento.
4. Si `cerrar-tanda` sale con error (cola abierta, tanda que no está en revisión, exportación o paquete no válidos, aprobación caducada) no hay PR ni ficheros y se abre la issue de aviso con la fase `cierre`; el detalle, en local con `--ensayo`. La PR la fusiona siempre el fundador.

Mientras la tanda siga en `revision`, nada de lo escrito se publica: el armado no calcula `traslados_backoffice@1` para los municipios en revisión y `revision-indicios --municipio <ine>` sigue saliendo con 2. El cierre se hace una vez por tanda.

### Exportar e importar las decisiones de indicios (historia #566, ADR de #513 §9)

Las decisiones de indicios (prefijo propio `decisiones-indicios/` del bucket, rutas `/api/indicios/…`,
historia #564) llegan a `curated/indicios/` con un comando propio. Los candidatos no se tocan.

1. Descarga, con tu sesión de Access (rol `exportar`), `GET /api/indicios/exportar?municipio=<ine>` y
   guárdalo en `data/raw/backoffice/` (fuera de git), p. ej. `exportacion_indicios_28043.json`. El
   fichero es `exportacion_indicios@1`: solo trae las decisiones que la puerta de doble revisión
   deja cerradas, sin notas.
2. Comprueba que `site/datos/discrepancias/<ine>.geojson` es el mismo que el de git y que es el que usaste
   para armar (`indicios_por_tramo@1`). Las huellas exportadas se comparan con ese fichero de tu máquina.
3. Importa (solo tú, en local; se niega con `CI` o `GITHUB_ACTIONS` definidas):

```bash
uv run python -m parcel_intel.cli.main importar-decisiones-indicios --municipio 28043 --entrada data/raw/backoffice/exportacion_indicios_28043.json
uv run python -m parcel_intel.cli.main revision-indicios --municipio 28043
```

4. Abre una PR con lo que haya cambiado bajo `curated/indicios/<ine>/revisiones/`.

- Escribe solo `curated/indicios/<ine>/revisiones/<alias>.json`; se niega si `--curated` es un directorio
  `candidatos` o está dentro de uno. Un `exportacion@1` (candidatos) se rechaza por su esquema y a la
  inversa `importar-decisiones` rechaza un `exportacion_indicios@1`.
- Todo o nada por municipio: valida el fichero entero (sin `@`, sin notas, sin referencias catastrales),
  exige que cada `tramo_sha256` sea la huella de hoy del tramo publicado y, si no, falla nombrando los
  `tramo_id` afectados («vuelve a armar el backoffice, decidir y exportar»). Reimportar el mismo fichero
  da los mismos bytes y no reescribe; una entrada de `revisiones/` más reciente que la exportada se
  conserva con un aviso.
- Si queda un `.revisiones-anterior/` sin `revisiones/` (un corte entre los dos renombrados), el comando se
  niega: devuélvelo a mano a `revisiones/`.
- Ningún workflow ni agente autónomo lo ejecuta. Una sesión de Claude Code en tu equipo solo lo lanza si
  se lo pides en esa sesión.

### Comprobaciones de campo (historia #656, ADR 0123 §4)

Una revisora registra desde el backoffice el resultado de ir a mirar un candidato o un tramo de indicio
(`comprobado_en_campo` o `no_comprobable`). Es un dato aparte de las decisiones: no cambia ninguna ruta
de decisiones ni el prefijo `decisiones/` ni `decisiones-indicios/`.

- `POST /api/campo/registros` (rol `revisora` o `desempate`): cuerpo cerrado `{municipio, coleccion, id,
  huella, resultado, comprobado_en, nota?, fotos?}`; la huella debe ser la del índice desplegado de la
  colección. Guarda un `registro_campo@1` en `campo/<ine>/<coleccion>/<id>/<alias>/<AAAAMMDDTHHMMSSZ>-<registro_id>.json`
  del bucket `paso-comun-revision` y responde `201 {registro_id, registrado_en}`. Códigos: los de
  `POST /api/decisiones` y, además, `422 fecha_no_valida`, `422 nota_no_valida` y `422 fotos_no_validas`.
- `GET /api/campo/mis-registros?municipio=<ine>`: lo de quien llama, el último por elemento, sin nota,
  fotos ni fecha exacta.
- `GET /api/campo/exportar?municipio=<ine>` (rol `exportar`): `exportacion_campo@1` con el último registro de
  cada revisora por elemento y huella vigente (resultado y mes), y `resumen.con_fotos`. Nunca nota, fotos
  ni `comprobado_en`.
- **Qué queda en R2 y solo lo ve el fundador**: la nota (hasta 1000 caracteres), los **nombres** de foto
  (hasta 10) y el instante exacto con zona. Las fotos (binarios) no llegan al Worker ni se guardan en
  ningún sitio del sistema (ADR 0123 §7). En `curated/` solo irá el mes.
- Sin credenciales ni variables nuevas. El despliegue del Worker sigue siendo solo manual del fundador
  (ningún agente ni workflow del repo público lo despliega); estas rutas no funcionan en producción hasta que lo haga.

### Importar las comprobaciones de campo (historia #658, ADR 0123 §6)

Solo tú, en tu equipo (también Claude Code en esa sesión si se lo pides). Ningún workflow ni agente autónomo lo ejecuta; con `CI` o `GITHUB_ACTIONS` definidas el comando se niega.

1. Descarga `GET /api/campo/exportar?municipio=28043` a `data/raw/backoffice/exportacion_campo_28043.json` (fuera de git).
2. Ten al día lo que se compara: `site/datos/discrepancias/28043.geojson` publicado (huellas de los indicios) y `data/derived/candidatos/interno/28043.geojson` (huellas de los candidatos).
3. `uv run python -m parcel_intel.cli.main importar-campo --municipio 28043 --entrada data/raw/backoffice/exportacion_campo_28043.json`.
4. El comando escribe solo `curated/campo/28043/<alias>.json` (sin nota, fotos ni el día; solo resultado, mes, huella, alias, instante de registro y `registro_id`). Abre una PR tuya con ese directorio.
5. Si dice «vuelve a armar el backoffice, registrar y exportar», alguna huella ya no es la actual: vuelve a armar y desplegar el backoffice, repite el registro y exporta de nuevo.
6. Si imprime `REVISAR el almacenamiento de las fotos`, hay 50 o más registros con foto en el registro privado: revisa el ADR 0123 §7.
7. Si queda un `.campo-anterior/` sin su `<ine>/` (un corte entre los dos renombrados), el comando se niega: devuélvelo a mano.

### Capas de planeamiento y Catastro en la ficha (historia #1004)

Las fichas de candidato y de indicio tienen dos casillas, «Planeamiento» y «Catastro», apagadas por defecto. Marcarlas pide teselas WMS oficiales (`idem.comunidad.madrid`, `ovc.catastro.meh.es`, ya en `img-src`) por la caja visible del mapa; sin marcarlas no se pide ninguna. Funcionan igual en el piloto y en una tanda en `revision`. Catastro llega a ver rótulos de parcela desde el zoom 15 (REGISTRY, «Capas WMS de la ficha del backoffice»).

Comprobación en un navegador (pendiente de quien sirva el Worker con `wrangler dev` y la tanda `lote-1`): abrir una ficha de Ciempozuelos, activar cada casilla, acercar a zoom 15 o más y mirar la consola: no debe haber errores de CSP. Anota aquí la fecha, sin ids ni referencias.

| Fecha | Comprobación | Resultado |
|---|---|---|
| 2026-12-25 | Teselas pedidas con `curl` con los parámetros de Leaflet (REGISTRY) | Ambos servicios responden `image/png`; Catastro vacío hasta el zoom 14. No se sirvió con `wrangler dev` (no instalado en la sesión que lo desarrolló): la comprobación de CSP en el navegador queda pendiente |

### Enlaces a mapas externos en las fichas (historia #682)

Bajo el mapa de la ficha del candidato y de la del tramo de indicio hay cuatro botones que abren, en otra
pestaña, el punto medio del tramo en servicios con imagen más reciente que la ortofoto PNOA: Google Maps
(satélite), Street View, Bing Maps (aérea) y Copernicus Browser (Sentinel-2 L2A, imagen más reciente con
un máximo de nubes del 30 %).

- **Qué se abre**: un enlace normal (`target="_blank"`, `rel="noopener noreferrer"`,
  `referrerpolicy="no-referrer"`). Nada se incrusta ni se descarga; no hay API ni clave.
- **Qué ve el servicio externo**: solo las dos coordenadas (latitud y longitud a 5 decimales) del punto
  medio del tramo, y que alguien las mira. No se envía el id del tramo ni del candidato, ni el municipio,
  ni la huella, ni ningún dato de titularidad.
- **Las imágenes son de terceros**: de fecha y calidad distintas; sirven para contrastar, no son prueba, y
  no se redistribuyen: ni se descargan ni se publican (nada de esto va a `site/`).
- **Hasta el visto bueno del fundador** de los textos (`EXTERNAL_MAP_LINK_TEXT_VALIDATION` en
  `domain/external_map_link_texts.py`), las fichas no pintan la sección y el armado no falla. Para activarla:
  poner la marca (`TextValidation` con la huella de `compute_external_map_link_text_hash()`) y
  `ENLACES_EXTERNOS_VALIDADOS = true` en `infra/revision-worker/public/js/config.js`; un test exige que las
  dos vayan a la par.

### Decisiones trasladadas (historia #943, ADR 0164)

Cuando `curated/` lleva una decisión de un elemento viejo al actual (ADR 0148), el armado deja las copias resueltas en `public/traslados/<indicios|candidatos>/<ine>.json` (`traslados_backoffice@1`, solo si hay alguna, tope de 2.000.000 bytes). El Worker las lee con `env.ASSETS.fetch` (la ruta está reservada: el navegador recibe 404).

- **Qué ve la revisora.** La cola, la ficha y la comprobación de campo muestran vigente la decisión trasladada al elemento actual, con sus calificativos; `mi-nota` da la nota de la decisión raíz, que sigue en R2 sobre el id de origen. La raíz no aparece como huérfana. Por persona cuenta la más reciente entre su decisión directa y la copia (en empate, la directa si es vigente). Las copias vigentes cuentan en el cierre y el desempate como decisiones de otra persona.
- **De dónde sale.** De `curated/` en el armado, con las mismas funciones que usa `curated/` para trasladar: el Worker no reimplementa el encadenado ni la regla de qué viaja.
- **Qué no se traslada.** Lo que `curated/` no lleva al elemento actual: una decisión de R2 sobre un id viejo posterior a la exportación, o una huérfana de `sin_traslado`, sigue saliendo como propia no vigente sobre su id. Tampoco hay notas en el fichero.
- **Fichero que no vale.** Si no valida (esquema, municipio, colección, claves, formas o tamaño), el Worker lo ignora entero y responde como sin traslados, sin repetir ningún valor. Sin error visible: si una revisora no ve una decisión trasladada, comprueba el fichero desplegado.
- **Si el armado falla por traslados** (fase `armado`, «destino no presente»): los paquetes de candidatos son más viejos que los traslados. Regenera con `paquete-evidencia` y sube con `datos-privados subir-paquetes`; luego vuelve a armar.
- **Exportar tras un traslado (historia #944).** `exportar`, `indicios/exportar` y `campo/exportar` resuelven con las efectivas (directas y copias) pero **solo emiten las directas**: una copia no se reexporta, porque ya está en `curated/` por el traslado. Un elemento cuyas efectivas son todas copias no sale y no cuenta en `no_exportados`; la raíz sobre el id de origen sigue contando como `fuera_del_indice`. Una segunda revisión o un desempate sobre una copia salen con la `modalidad` de las efectivas (`doble`, `desempate`), y `importar-decisiones*` completa ese grupo con las copias que `curated/` ya traslada a ese elemento (por persona gana la exportada). Si ese traslado falta (p. ej. `curated/` sin el traslado de la exportación), el municipio se rechaza con `doble sin exactamente dos decisiones` y no se escribe nada: ejecuta antes `trasladar-revisiones`.

### Decisión de grupo de dos tramos (historia #1025, hija B de #1018)

Un grupo es un par de tramos de la misma vía en el que el corto queda casi entero dentro del largo (`grupos.json`, `grupos_tramos_backoffice@1`, junto a `indice.json`; lo produce la hija A de #1018). La API del Worker admite una decisión sobre el par:

- **`POST /api/indicios/decisiones-grupo`** con `{municipio, decision, nota?, calificativos?, tramos: [{tramo_id, tramo_sha256} ×2]}`. Comprueba antes de escribir: el par es un grupo del `grupos.json` desplegado (si no, 409 `grupo_desconocido`), las dos huellas vigentes (409 `huella_caducada`) y la puerta de cada tramo. Un tramo cerrado para quien decide se salta y sale en `saltados`; con los dos cerrados, 409 `revision_completa`. Con un tramo en desempate, la nota es obligatoria. Guarda **dos `decision_indicio@1` ordinarias** (una por tramo, con su id, su huella y un `decision_id` propio) con el mismo `decidido_en`; responde 201 `{decidido_en, tramos, saltados}`.
- **Si el segundo `put` falla** (503 `no_disponible`), el primero queda: la cola enseñará el grupo «en 1 de 2» y basta con repetir la decisión. No hay vuelta atrás automática.
- **`GET /api/indicios/mis-decisiones`** gana `conflictos_grupo` solo para quien desempata y solo con un `grupos.json` válido: los grupos cuyos dos tramos tienen decisiones decisivas vigentes (directas o copias trasladadas) y entre ellas hay `aprobado` y `rechazado`. Para el resto de personas, y sin `grupos.json`, la respuesta no cambia.
- **`grupos.json` que no vale** (claves de más, otro municipio, id fuera del índice, un tramo en dos grupos, más de 200.000 bytes) se ignora entero, como los traslados: el Worker responde como sin grupos. Si una revisora no puede decidir un grupo (409 `grupo_desconocido`), comprueba el fichero desplegado.
- **Exportación e importación no cambian**: `indicios/exportar` saca dos entradas ordinarias y `importar-decisiones-indicios` las importa como siempre; `curated/indicios` no sabe nada de grupos. Las rutas por tramo siguen funcionando.

### Reconvertir un rechazo provisional con calificativo (historia #839, ADR 0156)

Antes de #839, un tramo que no era un corte pero sí «trazado desplazado, transitable» se rechazaba
con esa nota. La nota solo está en R2 (a `curated/` llega un texto fijo), así que se buscan desde el
backoffice:

1. En la pestaña «Tramos a verificar» del municipio, pulsa «Buscar mis rechazos provisionales». El
   front lee tus notas con `GET /api/mi-nota` (solo las tuyas), cuenta las que dicen «desplazado» y
   «transitable» y activa el filtro «Solo rechazos provisionales». No se pinta ni se guarda ninguna nota.
2. Abre la ficha de cada uno y vuelve a rechazar marcando el calificativo que corresponda en
   «Calificativo del rechazo» (la nota sigue siendo obligatoria). Es una decisión nueva y posterior:
   nada de `curated/` se reescribe a mano.
3. Exporta e importa como siempre (`exportar-decisiones` del privado o a mano con `importar-decisiones`):
   la entrada de `revisiones/<alias>.json` lleva `calificativos` como última clave y la salida dice
   «N con calificativo X». `revision-candidatos --calificativo <id>` lista lo reconvertido.

Un tramo rechazado con calificativo no se publica en ninguna capa (tampoco en la informativa del ADR 0145).


### Orden de despliegue de #851 (retirada por la red del IGN, ADR 0150)

`retirada_trozos@3` y `cruces_infraestructura@2` rompen la entrada de publicación vieja. Orden: (1) fusionar la PR; (2) pasada conjunta en local, con `red-ign-trozos` después de `planeamiento-trozos` y luego `publicar-discrepancias`; (3) `subir-entrada-publicacion` de cada municipio (la entrada gana `red_ign_trozos/interno/<ine>.json`); (4) `republicar-decisiones`. Sin el paso 3, `republicar-decisiones` sale `entrada_incompleta`.

### Orden de despliegue de #1007 (mínimo de 10 m en la retirada, enmienda al ADR 0149)

`retirada_trozos@4` rechaza los ficheros de trozos retirados `@3` (`fichero de trozos retirados de otro método`). Las entradas de publicación no cambian de formato, solo hay que regenerarlas. Orden: (1) fusionar la PR; (2) en local, `tramos-indicio` → `planeamiento-trozos` → `red-ign-trozos` → `publicar-discrepancias` (reescribe trozos retirados y cruces en `@4`) → `paquete-indicios` de los municipios del piloto y del lote 1; (3) llevar a `main` en una PR los `site/datos/discrepancias` regenerados en el paso (2) y fusionarla **antes** de subir las entradas: `republicar-decisiones` compara la huella de `site/datos` de `main` con la de la entrada y, si no coinciden, rechaza el municipio (`entrada_desactualizada`) aunque el workflow acabe en verde; (4) `subir-entrada-publicacion` y `republicar-decisiones` como en #851. Ids y huellas de los tramos que quedan no cambian, así que los traslados casan igual; los tramos con decisión que desaparecen salen en `trasladar-revisiones` como `tramo_no_significativo`.

### Orden de despliegue de #1020 (`discrepancia_trazados@5`)

`@5` (ADR 0176, con la regla del ángulo de #1039 y #1074) cambia el id y la huella de **todos** los indicios: el criterio entra en el id público (ADR 0044 §3) y en `huella_indicio@1`. El id `@4` queda en `ids_anteriores` y las decisiones viajan con `trasladar-revisiones` (ADR 0148). Los candidatos conservan el id, pero cambia su huella: se trasladan con origen igual a destino. Todo es local y lo pide el fundador; ningún workflow del repo público lo ejecuta. Orden (historia #1034):

1. **Fusionar el código** (#1033, #1039 y #1074).
2. **Decisiones al día.** Exportar e importar las decisiones pendientes del backoffice del piloto (`exportar-decisiones` del privado; la PR la fusiona el fundador). Copiar `data/derived/candidatos/interno/` aparte para `--anterior-candidatos`.
3. **Regenerar en local** (`--ambito`, nunca `--tanda lote-1`). Primero `discrepancias` → `tramos-indicio` → `zona-edificada` → `planeamiento-trozos` → `red-ign-trozos` → `imagenes-comparacion-indicios` → `imagenes-serie-indicios`. Después `candidatos-corte` → `prioridad-red` → `medir-candidatos`. Por último, `publicar-discrepancias --salida <tmp> --revisables <tmp>/revisables` de los municipios publicados.
   - **Publicación a tmp con una copia de `curated/` sin `traslados/`.** Con los traslados `@4` en `curated/`, la publicación a tmp falla en todos los municipios: «un traslado tiene un destino no publicado». Los destinos `@4` ya no se publican y aún no hay traslado `@5` que los encadene. Copia `curated/` a un directorio temporal, borra en la copia todos los `traslados/` y publica con `--revisiones-indicios <copia>/indicios --campo <copia>/campo`. El traslado casa sobre lo publicado más lo revisable, así que da igual que en tmp un tramo rechazado salga publicado en vez de revisable.
   - **Catastro con 500 en `zona-edificada`.** El WFS de edificios puede devolver 500 en alguna tesela. El trozo queda `sin_datos` (nunca `no`), se avisa y no falla. Repite el comando una vez; si persiste, sigue y anótalo en la PR. En el piloto de #1034 quedaron 5 trozos así en un municipio.
4. **`trasladar-revisiones`.** Primero el ensayo, con `--curated` sobre una copia de `curated/`. Después la pasada real: `--nuevo-indicios <tmp> --nuevo-revisables <tmp>/revisables --anterior-candidatos <copia>`, con `--discrepancias` y `--cruces` por defecto. Los DESPLAZAMIENTO de menos de 50 m que desaparecen salen como `sin_pareja`. Los tramos que cambian de forma por la regla del ángulo pueden salir como `solape_insuficiente`, `ambiguo_varios_origenes` o `retirado_por_cruce`. Si alguno tiene una decisión vigente, **para y pregunta al fundador**. En el piloto aceptó 24 como huérfanas listadas: vuelven a la cola y se revisan de nuevo.
5. **Publicar sobre `site/datos`.** Antes de `publicar-candidatos`, `imagenes-comparacion` e `imagenes-serie` de los candidatos (`--tramos data/derived/candidatos/interno/<ine>.geojson`); sin ellas falla con «no está en el manifiesto de imágenes de comparación». Luego `publicar-discrepancias` y `publicar-candidatos` (con la `medicion.json` de esta pasada), y después `paquete-indicios` y `revision-candidatos`. Desde #1034 un destino de un traslado anterior que el siguiente lista en `sin_traslado` no rompe la cadena, y un candidato trasladado dos veces con el mismo id no cuenta como destino repetido. `revision-indicios`, `revision-candidatos` y `revision-campo` no deben dar huérfanas bloqueantes ni aprobaciones caducadas. Las listadas en `sin_traslado` salen aparte y no hacen salir con 1 (#935).
6. **PR a `main`** con `site/datos/` y los `traslados/` nuevos de `curated/`. La fusiona el fundador **antes** del paso 7.
7. **`subir-entrada-publicacion`** de cada municipio del piloto y **`republicar-decisiones`**, como en #851 y #1007. Si la PR del paso 6 no está fusionada, sale `entrada_desactualizada`.
8. **Lote 1** (tanda en revisión): `revision-tanda`, `trasladar-tanda` (ADR 0175) y `datos-privados subir-paquetes-revision --tanda lote-1`. Hecho el 2026-12-26; ver el comentario de la issue #1034.

### Pasar una tanda cerrada a `publicada` (historia #1083)

Con la PR de cierre fusionada y sin cambios de criterio desde entonces, en local y a petición del fundador: (1) `publicada` en `domain/scope.py` con fecha y dónde consta; (2) `candidatos-corte` → `prioridad-red` → `medir-candidatos` de la tanda, e `imagenes-comparacion` / `imagenes-serie` de sus candidatos; (3) `publicar-capas`, `publicar-discrepancias`, `publicar-candidatos` (no escribe si no hay aprobados) y `publicar-cobertura --ambito`; (4) `revision-indicios` y `revision-campo` de cada municipio con 0; (5) textos con la lista de municipios y sus marcas de validación; (6) PR, que fusiona el fundador; (7) después, `subir-entrada-publicacion` de cada municipio y `republicar-decisiones`.

## 12. El backoffice no carga durante un partido (posible bloqueo de IPs)

Historia #533, ADR 0109.

**Síntoma.** `ERR_CONNECTION_TIMED_OUT` en `paso-comun-revision.<subdominio>.workers.dev` mientras el
login de Access (`<equipo>.cloudflareaccess.com`) y `pasocomun.org` responden. Observado el 2026-12-02
con `188.114.96.5` y `188.114.97.5` (no confirmado como bloqueo).

**Cómo comprobarlo**, desde la red afectada: los mismos pasos 1 a 4 del runbook de avisos
(`docs/runbook-avisos.md` §13) con la URL del backoffice:

1. `curl -sS -o /dev/null -w '%{http_code}\n' --connect-timeout 10 https://paso-comun-revision.<subdominio>.workers.dev/`
   (sin sesión, un Worker que responde da `302` al login de Access o `403`; un bloqueo, `000`) y lo
   mismo con `https://pasocomun.org/` (debe dar `200`).
2. `dig +short paso-comun-revision.<subdominio>.workers.dev` y buscar esas IPs en
   `dig +short blocked.dns.hayahora.futbol` o en `https://hayahora.futbol/` (observación del monitor,
   no una lista oficial).
3. Comparar con otra IP de Cloudflare que responda (p. ej. el login de Access).
4. Probar desde otra red (datos móviles de otra operadora) o con una VPN.

**Qué hacer.** Esperar, cambiar a otra red o usar una VPN. El equipo puede esperar: **no se pierde
ninguna decisión registrada**, porque las decisiones están en R2. Una decisión cuyo envío falló no se
registró y la página lo dice; al volver, recargar y comprobar el estado antes de repetirla. No se toca
la configuración de Access ni se redespliega. Si el fundador anota una prueba en un partido, va como
fila en el §10.

### Motivo de rechazo de un indicio (historia #1047, patrón del ADR 0156)

Al rechazar un indicio la revisora elige un motivo de una lista cerrada (cruce de río o arroyo; va por carretera o vial; camino desplazado; tramos solapados o duplicados; trozo corto o artefacto del método; zona edificada o urbana; el trazado real no coincide con la vía y no sé por qué; otro). Nunca texto libre. El motivo viaja con la decisión: R2 (`decision_indicio@1`, clave `motivo`), `exportacion_indicios@1` y `curated/indicios/<ine>/revisiones/<alias>.json` con `importar-decisiones-indicios`.

- **Interruptor.** Encendido desde la marca del fundador (2026-12-25, comentario de #1047): `INDICIO_REJECTION_REASON_TEXT_VALIDATION` lleva la huella de los textos de hoy y `CONFIG.motivoRechazo.activo` (`config.js`) y `EXIGIR_MOTIVO_RECHAZO_INDICIOS` (`colecciones.js`) están en `true`: la ficha pinta la lista y el Worker exige motivo al rechazar (422 `motivo_obligatorio`). Un cambio de texto caduca la marca y exige apagar las dos constantes hasta un visto bueno nuevo; un test exige que vayan a la par.
- **Rechazos anteriores.** No se reescriben: quedan sin motivo y cuentan aparte. Para etiquetarlos, la revisora los vuelve a rechazar desde la ficha (decisión nueva, ADR 0156 §4); nada se toca a mano en `curated/`.
- **Alcance.** Solo indicios. Los tramos a verificar mantienen sus calificativos informativos (ADR 0156) y las franjas no se rechazan con motivo.

