# ADR 0095 — Medición de visitas del visor con GoatCounter: petición propia sin script de terceros, eventos por estado del enlace e interruptor apagado

- Estado: aceptado
- Fecha: 2026-12-01
- Historia: #480

> Número: el diseño de #480 proponía 0094, pero la PR abierta de #418 ya usa ese número; este es el siguiente libre.

## Contexto

pasocomun.org se sirve desde GitHub Pages (ADR 0053), que no da estadísticas, y el DNS está en OVH sin proxy. El fundador necesita saber si el visor llega a alguien y qué se consulta, sin cookies, sin almacenamiento en el navegador, sin huella y sin datos personales, con coste cero. El visor es una sola página y guarda su estado en la consulta de la URL (`?municipio=&tramo=`, escrito con `history.replaceState`).

Opciones estudiadas (documentación leída el 2026-12-01):

- Cloudflare Web Analytics: gratis y sin cookies, pero su FAQ dice «do not log query strings» y no admite eventos propios («Not yet»). Con un dominio solo DNS exige su script desde `static.cloudflareinsights.com`, y su seguimiento de SPA parchea `pushState`, no `replaceState`. Solo contaría visitas a `/`: no se sabría qué municipios, indicios o vías se consultan.
- Proxy de Cloudflare delante del dominio: analítica en servidor sin script, pero obliga a mover el DNS y los certificados de un sitio en producción (riesgo de cortarlo) y tampoco da qué se consulta.
- GoatCounter (goatcounter.com): código abierto (EUPL), gratis para un uso público razonable. Datos en Hetzner (Finlandia y Alemania). No guarda IP, User-Agent completo ni identificador, y no escribe nada en el navegador. La sesión (sitio, IP y User-Agent → UUID aleatorio) vive solo en memoria durante 8 h. El endpoint `/count` es estable («is guaranteed to remain compatible») y acepta un GET con `p` (ruta o nombre de evento) y `e` (evento).

No consultado: un contrato de encargo de tratamiento (DPA) de GoatCounter; se anota en el runbook para cuando exista la asociación (docs/asociacion.md).

## Decisión

1. Proveedor: GoatCounter alojado, cuenta del fundador hasta que exista la asociación (docs/asociacion.md).
2. No se carga `count.js` ni ningún script de terceros. `site/medicion.js` (puro) decide si se mide (`puedeMedir`), nombra el evento (`eventoDeEstado`), recorta el referente (`hostReferente`), construye la URL con una lista blanca de parámetros (`p`, `e`, `r`; `urlDeMedicion`) y lleva la cuenta por carga (`crearRegistroEventos`, `crearMedidor`, con el entorno y la petición inyectados). `site/app.js` hace `fetch` GET con `credentials: "omit"`, `mode: "no-cors"`, `cache: "no-store"`, `referrerPolicy: "strict-origin"` y `keepalive: true`, ignora el resultado y no reintenta.
3. Qué se envía: una visita por carga (`p=/`, y `r` = host del referente externo si lo hay) y, en cada cambio del enlace, un evento `municipio-<ine>`, `ficha-<id>` o `via-<CD_VP>` (una vez por nombre y como mucho 30 por carga). Nunca la consulta, la URL completa, el título, el tamaño de pantalla, una posición ni un dato de avisos.
4. Cuándo no se envía nada: interruptor `MEDICION_ACTIVA` apagado, `hostname` distinto de `pasocomun.org`, `navigator.webdriver`, Global Privacy Control o «Do Not Track», o modo recorrer activo (se mira en cada envío).
5. Nota de privacidad en el pie del visor (`<details id="privacidad">`) con `CONFIG.medicion.textos`, aprobados por el fundador con la marca `MEDICION_TEXTOS_VALIDACION` (huella sha256 de la forma canónica, como los avisos). Encender exige endpoint `https://<código>.goatcounter.com/count`, dominio y marca vigente; un test lo hace cumplir (CA8 de #480).
6. Sin CSP: el sitio no declara ninguna. Si se añade, la medición solo necesita `connect-src` con el origen del endpoint.

## Consecuencias

- Coste: cero (plan gratuito). Si GoatCounter pidiera pago o cerrara, se apaga el interruptor. Seguir midiendo pediría un ADR nuevo con coste (alojar GoatCounter, EUPL, con el mismo `/count`, o cambiar de proveedor).
- Datos en el proveedor: totales por día u hora de visitas, eventos, referentes (host), navegador, sistema, idioma y ubicación aproximada, en Finlandia y Alemania. La IP y el User-Agent completo solo están en memoria y nunca se guardan. Se exportan desde el panel y se borran con la cuenta (copias hasta 30 días).
- Lo que sale del navegador: la IP y el `User-Agent` (inevitables en cualquier petición), `Accept-Language`, el `Referer` recortado a origen por `strict-origin` y los parámetros `p`, `e` y, solo en la visita, `r` con un host. No se envían `s`, `t` ni `q`.
- Las cifras son un mínimo: los bloqueadores, GPC/DNT y el modo recorrer no cuentan, y una petición bloqueada puede dejar en la consola una línea de red del navegador que no es un error de JS ni se puede suprimir. El visor no la espera ni falla por ella.
- Ningún script ajeno se ejecuta en pasocomun.org. El único origen externo nuevo es el endpoint, solo en `config.js` (#85 CA1).
- Cargar el visor sigue sin enviar nada a Cloudflare (ADR 0081). Con la medición encendida, sí envía una petición a GoatCounter, y la nota lo dice.
- Cómo quitarlo: `MEDICION_ACTIVA = false` (deja de medir en el siguiente despliegue). Para borrarlo del todo, quitar `site/medicion.js`, `montarMedicion` y `enviarMedicion` de `app.js`, el bloque `medicion` de `config.js` y el `<details id="privacidad">`, y borrar la cuenta.
- Ninguna parte de la medición se aplica al backoffice ni al receptor de avisos.
