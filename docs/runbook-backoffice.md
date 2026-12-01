# Runbook del backoffice de revisión (Cloudflare Worker + Access)

Historia #417, ADR 0078. Código en [`infra/revision-worker/`](../infra/revision-worker/README.md).
Es la fase 1: el esqueleto con acceso restringido; la ficha y la cola llegan con #394 y #396.

Versión de Wrangler fijada: `npx wrangler@4.169.1` (todas las órdenes, desde
`infra/revision-worker/`; la misma que el receptor de avisos). Los marcadores `<equipo>`,
`<subdominio>` y `<correo>` se sustituyen al lanzar cada orden; en este fichero no se escribe
ningún valor real (ni correos, ni el AUD, ni claves).

## 1. Quién

- **Solo el fundador**, a mano, desde su equipo: despliega, da de alta y de baja.
- Ningún workflow despliega el backoffice y en los secretos de GitHub no hay ningún token de
  Cloudflare.
- Ningún agente figura en la política de Access ni en `REVISORAS`: ningún agente tiene acceso.
- Claude Code en local solo ayuda con estas órdenes si el fundador se lo pide en esa sesión
  (ADR 0078 §8).

## 2. Una vez (fase 1)

1. En el panel de Cloudflare, activar **Zero Trust Free** y elegir el nombre de equipo
   (`<equipo>`; da la URL `https://<equipo>.cloudflareaccess.com`). Pide datos de pago, pero el
   plan Free no cobra.
2. Comprobar que el **OTP por correo** (código de un solo uso) está disponible en Free y anotarlo
   en el §10 (punto «No verificado» del ADR 0078).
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

1. En Zero Trust, **Access > Applications > Add an application**, tipo *self-hosted*, sobre
   `paso-comun-revision.<subdominio>.workers.dev`.
2. Sesión de **24 h**.
3. Método de entrada: **OTP por correo** (ni GitHub, ni Google, salvo que una persona lo pida).
4. Política *Allow* con **correos concretos**: ni dominios, ni *everyone*, ni grupos.
5. Copiar el **AUD** de la aplicación (se usa en el §5; no se escribe en ningún fichero).
6. Comprobar que, sin sesión, la URL lleva al login de Access. Anotarlo en el §10.

## 5. Secretos

```bash
npx wrangler@4.169.1 secret put ACCESS_EQUIPO
npx wrangler@4.169.1 secret put ACCESS_AUD
npx wrangler@4.169.1 secret put REVISORAS
```

- `ACCESS_EQUIPO`: solo el nombre del equipo (`<equipo>`, minúsculas, cifras y guiones).
- `ACCESS_AUD`: el AUD copiado en el §4.
- `REVISORAS`: lista JSON, una entrada por persona, con exactamente
  `{"correo_sha256": "<huella>", "alias": "<alias>", "roles": ["revisora"]}` (roles posibles:
  `revisora`, `desempate`, `exportar`). El JSON se prepara en un fichero temporal **fuera del
  repo** y se borra después. Cualquier error de formato cierra el acceso a todo el mundo.
- Huella del correo (sha256 del correo en minúsculas, sin salto de línea; el Worker no recorta
  espacios):

  ```bash
  printf '%s' '<correo>' | tr '[:upper:]' '[:lower:]' | shasum -a 256
  ```

  (o `sha256sum` en lugar de `shasum -a 256`).
- `REVISION_DOBLE` (historia #463, ADR 0089): **no es un secreto**; es la variable de
  `infra/revision-worker/wrangler.toml` (`"0"` = transición, `"1"` = doble revisión). Se pone de
  acuerdo con `curated/candidatos/revisoras.json` (con dos o más revisoras, `"1"`), en una PR del
  fundador, y se despliega. Solo cambia qué candidatos entran en `/api/exportar`: con `"1"`, uno con una
  sola decisión no sale.
- La exportación la descarga el fundador, con su sesión de Access (rol `exportar`), en
  `/api/exportar?municipio=<ine>` y la guarda en `data/raw/backoffice/` para `importar-decisiones` (#418).
  No lleva notas; estas se quedan en el bucket.

## 6. Alta (una persona, ADR 0078 §3)

1. Añadir su correo a la política de Access (§4).
2. Añadir su entrada a `REVISORAS` con su alias (`pc-<n>` o su usuario de GitHub, si lo quiere;
   el fundador, `murcialito`) y sus roles.
3. `npx wrangler@4.169.1 secret put REVISORAS`.
4. Comprobar que entra.
5. Si cambia el régimen de revisión, PR de `curated/candidatos/revisoras.json`.

## 7. Baja (el mismo día)

1. Quitar su correo de la política de Access.
2. Revocar sus sesiones en Zero Trust (**My Team > Users**, *Revoke session*).
3. Quitar su entrada de `REVISORAS` y `npx wrangler@4.169.1 secret put REVISORAS`.
4. Comprobar que ya no entra.

## 8. Revocar todas las sesiones

Ante la sospecha de una fuga: desde la aplicación de Access, revocar todas las sesiones
(*Revoke existing tokens*). Si la sospecha alcanza a `REVISORAS` o al AUD, rehacer el §5.

## 9. Prohibiciones

- Nada de `wrangler tail`: muestra las cabeceras en vivo, incluido el JWT con el correo.
- No activar observabilidad, *logpush* ni *tail workers*.
- Ningún token de Cloudflare en GitHub; ningún workflow despliega.
- Nada del backoffice en `site/`.

## 10. Registro de pruebas

| Fecha | Versión de Wrangler | Comprobación | Resultado |
|---|---|---|---|
| | 4.169.1 | OTP por correo disponible en Zero Trust Free (§2) | pendiente |
| | 4.169.1 | `run_worker_first`: `/`, `/index.html` y `/robots.txt` dan 403 sin secretos (§3) | pendiente |
| | 4.169.1 | Sin sesión, la URL lleva al login de Access (§4) | pendiente |
| | 4.169.1 | R2: `put` con `etagDoesNotMatch: "*"` no sobrescribe y `list` con `customMetadata` devuelve los metadatos (ADR 0089, «No verificado») | pendiente |

## 11. Despliegue con datos (historia #436, ADR 0078 §6)

Solo el fundador, en su portátil. Los paquetes de evidencia nunca están en
`infra/revision-worker/public/` (repo público): se juntan en un directorio de despliegue fuera de git.

```bash
uv run python -m parcel_intel.cli.main paquete-evidencia --municipio 28043 [--municipio ...]
uv run python -m parcel_intel.cli.main armar-backoffice --municipio 28043 [--municipio ...]
cd data/derived/backoffice/despliegue
npx wrangler@4.169.1 deploy
```

- `armar-backoffice` valida cada paquete y el índice, casa el índice con sus paquetes y respeta los
  límites de Workers Free (20.000 ficheros por versión, 25 MiB por fichero) antes de sustituir el
  directorio entero; si algo falla, sale con 1 y el despliegue anterior queda intacto.
- Se niega si `--salida` está bajo `site/` o dentro de `infra/`, o si los activos del Worker ya
  traen `paquetes/`.
- Si regeneras un paquete (otra huella), vuelve a armar y a desplegar.
- Ningún workflow ejecuta `armar-backoffice` ni despliega.
