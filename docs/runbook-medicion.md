# Runbook: medición de visitas del visor (GoatCounter)

Historia #480, ADR 0095. La medición se fusiona **apagada** (`MEDICION_ACTIVA = false` en `site/config.js`). Encenderla lo hace solo el fundador, con una PR. Ningún workflow ni agente crea la cuenta ni guarda credenciales de GoatCounter.

## 1. Crear la cuenta

1. Entra en `https://www.goatcounter.com/` y crea una cuenta con un código corto (por ejemplo, `pasocomun`). El endpoint será `https://<código>.goatcounter.com/count`.
2. En los ajustes del sitio (*Settings*):
   - desactiva lo que no se usa, como el tamaño de pantalla (el visor no envía `s`);
   - deja «Sessions» activado (no guarda nada en el navegador; ver ADR 0095);
   - no hace falta pegar ningún script: el visor no carga `count.js`.
3. Anota que GoatCounter no tiene, a fecha de 2026-12-01, un contrato de encargo de tratamiento consultado; revísalo cuando exista la asociación (docs/asociacion.md).

## 2. Validar los textos de la nota de privacidad

1. Lee `CONFIG.medicion.textos` en `site/config.js` (resumen «Privacidad» y cinco párrafos).
2. Si te valen, escribe un comentario en la issue #480 que lo diga. Si cambias alguno, cámbialo en la PR del paso 3: la huella cambia con cualquier texto.
3. Calcula la huella (sha256 de la forma canónica: JSON con claves ordenadas, sin espacios y sin escapar lo no ASCII). La forma más sencilla es encender con un `sha256` cualquiera y pasar `uv run pytest tests/acceptance/test_historia_480.py -k ca8`: el fallo dice `MEDICION_TEXTOS_VALIDACION.sha256`. Para obtener la huella:

   ```bash
   uv run python -c "from tests.site.nodo import dump_measurement_config; from tests.acceptance.test_historia_480 import huella_textos; from pathlib import Path; import tempfile; print(huella_textos(dump_measurement_config(Path(tempfile.mkdtemp()))['medicion']['textos']))"
   ```

## 3. Encender (PR del fundador)

En `site/config.js`:

- `MEDICION_ACTIVA = true`;
- `MEDICION_TEXTOS_VALIDACION = Object.freeze({ fecha: "AAAA-MM-DD", comentario: "<enlace al comentario de la issue>", sha256: "<huella>" })`;
- `CONFIG.medicion.endpoint`: el `/count` de tu cuenta (`https://<código>.goatcounter.com/count`);
- `CONFIG.medicion.dominio` sigue siendo `"pasocomun.org"`.

Si falta cualquiera, CI falla en `test_ca8` de `tests/acceptance/test_historia_480.py` y dice cuál.

## 4. Prueba real (CA7)

Tras desplegar la PR del paso 3:

1. Abre `https://pasocomun.org/` desde el móvil y desde el ordenador (sin Global Privacy Control ni «Do Not Track», o no contará nada).
2. En cada uno, abre un municipio, un indicio y una vía pecuaria.
3. En el panel de GoatCounter comprueba que aparecen la visita (`/`) y los eventos `municipio-…`, `ficha-…` y `via-…`.
4. En las herramientas del navegador (pestaña *Aplicación* o *Almacenamiento*), comprueba que no hay cookies ni almacenamiento de `pasocomun.org` (salvo el indicador «visto» del aviso del modo recorrer, si lo usaste) ni de `goatcounter.com`.
5. Anota el resultado en el registro de abajo (una fila por dispositivo, «sí» o «no» en cada columna) y pasa `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_480.py -k ca7`.

## 5. Exportar los datos y borrar la cuenta

- Exportar: en el panel, *Settings* → *Export* (CSV con todas las páginas vistas y eventos).
- Apagar: `MEDICION_ACTIVA = false` en una PR; deja de medir en el siguiente despliegue.
- Borrar: *Settings* → *Delete account*. GoatCounter guarda copias de seguridad hasta 30 días.
- Quitar del todo el código: ver «Cómo quitarlo» en el ADR 0095.

## Registro de pruebas

| Dispositivo | Navegador | Fecha | Visita | Eventos | Sin cookies ni almacenamiento |
|---|---|---|---|---|---|
