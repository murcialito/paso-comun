# Runbook del receptor de avisos (Cloudflare Worker + R2 UE + Turnstile)

Historia #368, ADR 0073. Código en [`infra/avisos-worker/`](../infra/avisos-worker/README.md).
**Solo lo ejecuta el fundador, a mano, desde su equipo.** Ningún workflow despliega, no hay token
de Cloudflare en los secretos de GitHub y ningún agente lanza estas órdenes. Desplegar el Worker
**no abre los avisos al público**: el interruptor del visor (#369) sigue apagado hasta que exista
la asociación responsable del tratamiento (ADR 0058).

Versión de Wrangler fijada: `npx wrangler@4.169.1` (todas las órdenes, desde `infra/avisos-worker/`).
Ningún plan de pago se activa sin decisión del fundador.

## 1. Cuenta y suscripción a R2

1. Iniciar sesión: `npx wrangler@4.169.1 login`.
2. En el panel, **Storage & databases > R2 > Overview**, completar el *checkout* de la suscripción
   a R2 (se factura el uso que pase de la capa gratuita; el diseño lo acota, ADR 0073 §11).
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

Criterio CA8 de #368. Se usa el bucket `paso-comun-avisos-pruebas` y las claves de prueba de
Turnstile (https://developers.cloudflare.com/turnstile/troubleshooting/testing/, comprobarlas en
la página al usarlas). Desplegar el entorno de pruebas (`--env pruebas`) con el secreto que siempre
pasa:

```bash
npx wrangler@4.169.1 secret put TURNSTILE_SECRETO --env pruebas    # 1x0000000000000000000000000000000AA
npx wrangler@4.169.1 secret put LIMITE_SECRETO --env pruebas
npx wrangler@4.169.1 deploy --env pruebas
```

Preparar dos fotos: `limpia.jpg`, de como mucho 1600 px de lado y 1.000.000 bytes y sin metadatos
(por ejemplo, `magick foto.jpg -resize 1600x1600 -strip -quality 85 limpia.jpg`), y `exif.jpg`, una
foto de móvil sin tocar. Con `URL` la dirección `workers.dev` del entorno de pruebas:

```bash
AVISO='{"contrato":"aviso@1","municipio":"28043","capa":"candidatos","trail_public_id":"0123456789abcdef","sentido":"confirma","mes_visita":"2026-11","mayor_14":true,"turnstile":"XXXX.DUMMY.TOKEN.XXXX"}'
# un envío válido: 201 {"codigo": "XXXX-XXXX-XXXX"}
curl -sS -i -X POST "$URL/avisos" -H "Origin: http://localhost:8000" --form-string "aviso=$AVISO" -F "foto=@limpia.jpg;type=image/jpeg"
# uno con EXIF: 400 {"error": "foto_no_valida"}
curl -sS -i -X POST "$URL/avisos" -H "Origin: http://localhost:8000" --form-string "aviso=$AVISO" -F "foto=@exif.jpg;type=image/jpeg"
```

Para uno sin token válido, cambiar el secreto por el que siempre falla
(`2x0000000000000000000000000000000AA`) con `secret put TURNSTILE_SECRETO --env pruebas` y repetir
el envío válido: `403 {"error": "verificacion_fallida"}`. Volver a poner el que pasa al acabar.

Después:

1. Comprobar en el panel de R2 que el bucket de pruebas tiene `pendientes/<código>/aviso.json` y
   `foto-1.jpg` del envío válido y nada de los otros dos (salvo `limite/`).
2. Anotar la salida de `lifecycle list` del bucket de pruebas.
3. Anotar la CPU del envío válido en las métricas del Worker (panel, **Metrics**: CPU time; no
   son registros). Si pasa de 10 ms, seguir el plan de «Medida de CPU» del ADR 0073.
4. Anotar el `hostname` y la `action` que devuelve `siteverify` con las claves de prueba si el
   envío válido da 403 (punto «No verificado» del ADR): ajustar `HOSTNAME_TURNSTILE` de
   `[env.pruebas]` si hace falta.
5. Rellenar la fila del registro, quitar la etiqueta `pendiente-local` de la PR y pasar
   `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_368.py`.

## 7. Apagar el Worker

- Rápido: poner `workers_dev = false` en `wrangler.toml` y `npx wrangler@4.169.1 deploy` (deja de
  responder en `workers.dev`).
- Del todo: `npx wrangler@4.169.1 delete` (y `--env pruebas` para el de pruebas). Los buckets no se
  borran solos: sus objetos caducan por el ciclo de vida.

## Registro de pruebas manuales

| Fecha | Envío válido | Con EXIF | Sin token | `lifecycle list` | CPU del panel | Sin registros en el panel |
|---|---|---|---|---|---|---|
| pendiente | pendiente | pendiente | pendiente | pendiente | pendiente | pendiente |
