# ADR 0086 — Ficha del candidato en el backoffice: página estática en infra/revision-worker/public, paquete@1 como única fuente, copias fieles del visor y hosts de imagen atados a la CSP

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-11-30
- Historia: #394 (feature #319). Desarrolla el §10 del ADR 0078 para la ficha. En otras issues, «el ADR de #394».
- Relacionados: ADR 0046 y 0051 (sistema de diseño y visor), 0049 y 0052 (imágenes de comparación), 0054 y 0057 (convergencia), 0065 (prioridad), 0078 (backoffice), 0080 (paquete de evidencia).

## Contexto

El backoffice (ADR 0078) sirve activos estáticos detrás de Cloudflare Access y un Worker que vuelve a verificar el JWT en cada petición (#417). El paquete `paquete@1` (ADR 0080) reúne por candidato toda la evidencia ya calculada. Falta la pantalla que lo enseña a quien revisa: mapa, ortofotos por año una junto a otra, señales, medición, convergencia, prioridad, intervalo, conexiones y lo que falta. La CSP de #417 solo admite scripts y estilos propios e imágenes de `www.ign.es`, `idem.comunidad.madrid` y `ovc.catastro.meh.es`. Nada del backoffice va a `site/`.

## Decisión

1. **Dónde**: `infra/revision-worker/public/`.
   - `/` lista los candidatos de cada municipio de `MUNICIPIOS` en el orden de `indice.json`.
   - `/ficha?municipio=<ine>&candidato=<candidate_id>` es la ficha (`ficha.html`, servida en `/ficha` por `html_handling = "auto-trailing-slash"`).
   - Los paquetes se sirven en `/paquetes/<ine>/indice.json` y `/paquetes/<ine>/<candidate_id>.json`. No están en el repo: los junta el armado del despliegue (#436).
   - El Worker de #417 no cambia.
2. **Única fuente: el paquete y su índice.**
   - La ficha no calcula nada métrico ni reproyecta: la longitud es la `longitud_m` del índice y la geometría llega en EPSG:4326.
   - Valida los parámetros antes de pedir nada, y el esquema, los identificadores, los bloques y la huella (contra el índice) al cargar. Un fallo da un mensaje fijo, sin repetir ningún valor.
   - Pinta todas las claves de primer nivel de `paquete@1` (`SECCIONES` + `CABECERA` de `js/paquete.js`), con un test que lo cruza con `PACKAGE_KEYS`. Un paquete con una clave de primer nivel desconocida no se pinta.
   - Todo bloque `sin_datos` sale como «Sin datos: <motivo>».
   - Un `paquete@2` exige actualizar la ficha en la misma PR (consecuencia ya escrita en el ADR 0080).
3. **Módulos ES sin compilación ni dependencias npm**, con el DOM y Leaflet inyectados:
   - `config.js` (datos), `paquete.js` (validación y modelo, puro), `vista-ficha.js` y `vista-cola.js` (DOM), `mapa-ficha.js` (Leaflet), `pagina-ficha.js` y `pagina-cola.js` (flujo, con `pedir` inyectado);
   - `ficha.js` e `inicio.js` son los composition roots: los únicos que tocan `fetch`, `location`, `window` y `document` reales.
   - Sin `innerHTML` ni estilos en línea: compatible con `style-src 'self'`. Los tooltips de Leaflet son nodos construidos y cada atribución se escapa (lección de #85). El control de capas y de fondo es HTML nativo (casillas y botones de opción), no el de Leaflet.
4. **Reutilización del visor por copia fiel.** Leaflet (`leaflet.js`, `leaflet.css`, `LICENSE`; sin `images/`, que la ficha no usa), las tres fuentes con `OFL.txt` y `PROCEDENCIA.md`, `tokens.css` y `estilos-capas.js` se copian byte a byte de `site/`, y los fondos del mapa se copian en `config.js`; un test los compara con el original. Se copia porque el Worker solo sirve su propio directorio de activos y `site/` no puede saber nada del backoffice. El camino asfaltado, sin clave en `estilos-capas.js`, se estiliza por `className` (`pc-ficha-asfaltado`) en `ficha.css` con tokens existentes: más grueso y discontinuo, no solo de otro color. Las zonas de discrepancia usan los cortes de confianza del dominio (`MEDIUM_CONFIDENCE_MIN`, `HIGH_CONFIDENCE_MIN`), copiados en `CORTES_CONFIANZA` y comparados por test.
5. **Imágenes solo de los servicios oficiales.**
   - `HOSTS_IMAGEN` es exactamente el `img-src` de la CSP, atado por test.
   - Una URL que no sea `https:` de esa lista (o con credenciales o puerto propio) no se carga: sale «enlace no admitido».
   - Las `<img>` llevan `referrerpolicy="no-referrer"` y `loading="lazy"`.
   - El parcelario de Catastro se ve como imágenes del WMS oficial junto a su cita y su aviso, no como capa del mapa (su bbox va en EPSG:25830).
6. **Capas del mapa encendidas al cargar**, a diferencia del visor público, donde los indicios nacen apagados: es un contexto interno y de revisión. Se pueden apagar desde el control de capas. El fondo inicial es la ortofoto.
7. **Capturas sin terreno real bajo datos sintéticos**: las que se versionan (`docs/diseno/capturas/ficha-backoffice/`, en su subdirectorio porque #185 limita las de `capturas/`) desvían los WMS a una imagen neutra local. Las saca en local `infra/revision-worker/test/capturar-ficha.mjs`.

### Valores iniciales a revisar con el fundador

No bloquean; cambiarlos es tocar una constante y anotarlo aquí.
- `MUNICIPIOS = ["28043"]` (fase 1).
- Capas encendidas al cargar y la ortofoto como fondo inicial (punto 6).
- Huella corta de 12 hexadecimales en la cabecera.
- Secciones 6 a 14 plegadas en móvil (por debajo de 48rem) y abiertas en escritorio.
- Los rótulos de la interfaz (`TEXTOS`) y de `ROTULOS_SENAL` son internos, sin validación por hash. Pasan `banned_words_in`, pero el fundador puede querer revisarlos.

## Consecuencias

- `/` ya no es provisional (#464): es la cola con el estado de cada tramo para quien mira, y la ficha gana «Tu decisión» (`cola.js`, `decision.js`, `vista-cola.js`, `vista-decision.js`, `pagina-cola.js`, `pagina-decision.js`; documento en `docs/diseno/cola-backoffice.md`). Los composition roots llaman a `fetch` con `pedir(ruta, init)`, que también envía el `POST /api/decisiones`.
- Mientras no exista el armado de #436, la ficha solo se ve en los tests y en las capturas locales.
- Cambiar Leaflet, las fuentes, los tokens, los estilos de capa o los fondos del visor obliga a actualizar la copia del backoffice en la misma PR (lo detecta el test de copias).
- Añadir un host de imagen exige tocar a la vez la CSP de `src/respuestas.js`, `HOSTS_IMAGEN` y `REGISTRY.md`.
- Dos tests de #417 se reescribieron con la misma invariante: la página ya no está vacía (ningún HTML con script en línea, estilos, manejadores ni URLs absolutas) y la regla «sin `console.`» se aplica a los ficheros de texto propios de `public/` (no a los binarios ni a la copia de Leaflet, que es de terceros).

## No verificado

- Que la CSP real de Cloudflare no bloquee nada de Leaflet en producción (solo comprobado por test estático y en capturas sin el Worker): lo comprueba el fundador en el primer despliegue con datos (#436).
- Si los WMS del IGN, la IDEM y Catastro sirven las imágenes con `Referer` vacío sin problemas en todos los navegadores.
- El aspecto en un navegador real: en las Actions del agente el navegador pide aprobación; las capturas quedan para el fundador en local (`pendiente-local`).

## Nota (historia #468)

Desde #468 la ficha lee `paquete@2` (ADR 0080, enmienda «paquete@2»): `ESQUEMA_PAQUETE` es `paquete@2`, `SECCIONES` incluye `parcelas_franja` justo después de `convergencia` y un `paquete@1` se rechaza con el mensaje fijo de esquema. Hay que volver a desplegar la ficha y regenerar los paquetes.

## Nota (historia #1004)

La ficha del candidato y la del indicio admiten **capas WMS superpuestas** (`CAPAS_TESELAS` en `config.js`): planeamiento de la IDEM y parcelario de Catastro, apagadas por defecto, cargadas por el navegador como imágenes. Sus hosts ya estaban en `HOSTS_IMAGEN` y en el `img-src`, así que la CSP no cambia y no hay backend ni coste. Catastro es solo del backoffice (su licencia prohíbe difundir el original sin transformar). Las referencias o rótulos que el servicio estampa en la imagen se ven en el backoffice por decisión del fundador (2026-12-25); no se copian al DOM, a la configuración ni a lo que guarda el Worker. La referencia completa de 20 caracteres (`GetFeatureInfo`) exigiría `connect-src` y un ADR propio.
