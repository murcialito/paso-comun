# Guía de la moderadora de avisos

Historia #428 (parte de #370, ADR 0058 y ADR 0099). Esta guía es para quien figura en
`curated/avisos/moderadoras.json`. Los comandos `avisos` los lanza **solo una moderadora desde su
equipo**: no se ejecutan en Actions ni en una sesión de Claude Code, tampoco en local (las fotos y
el correo no pueden llegar a un tercero distinto de Cloudflare). Con `CI`, `GITHUB_ACTIONS` o
`CLAUDECODE` definidas, los comandos se niegan y salen con 1.

Antes de empezar, el entorno (runbook de avisos, sección 10): `PASO_COMUN_R2_ACCOUNT_ID`,
`PASO_COMUN_R2_ACCESS_KEY_ID`, `PASO_COMUN_R2_SECRET_ACCESS_KEY` y, para aprobar,
`PASO_COMUN_AVISOS_URL_PUBLICA`. `--moderador` es declarativo: el control de acceso real es quién
tiene el token de R2; la lista deja trazabilidad y evita errores.

## 1. Qué hay pendiente

```bash
uv run python -m parcel_intel.cli.main avisos listar
```

Una línea por aviso sin decidir, del que antes caduca al que más tarda: código, municipio, capa,
tramo, sentido, mes, número de fotos, si hay contacto (sí/no, sin mostrarlo) y los días que le
quedan. Un aviso `caducado` se borra solo; un `aviso no válido` hace salir con 1 (se avisa al
fundador). La última línea es el almacenamiento frente a la capa gratuita de R2; desde el 80 %
sale un aviso.

## 2. Revisar

```bash
uv run python -m parcel_intel.cli.main avisos revisar ABCD-EFGH-JKMN
```

Descarga el aviso a `data/avisos/<código>/` (fuera de git) y comprueba que cada foto es la que
declara el aviso y que no lleva metadatos. No publica nada. Deja:

- `foto-N.jpg`: la foto recibida y `foto-N.cuadricula.png`, la misma foto con una cuadrícula cada
  100 px y las coordenadas escritas, para leer las zonas.
- `comprobacion.txt`: la lista de comprobación del ADR 0058 (siete puntos).
- `foto-N.zonas.txt`: un fichero de zonas vacío por foto.

Imprime `punto marcado: sí|no` (nunca sus coordenadas) y `tramo publicado: sí|no|capa no
publicada`. Si el tramo no está publicado en `site/datos`, no se podrá aprobar.

**Mira la foto y el texto con calma.** Si algo no se puede arreglar tapando (una persona
identificable de cuerpo entero, un interior, una referencia catastral, un menor), se rechaza.

## 3. Marcar zonas y la lista

En `foto-N.zonas.txt`, una zona por línea, en píxeles de la foto recibida:

```
x0,y0,x1,y1
```

`(x0,y0)` es la esquina superior izquierda y `(x1,y1)` la inferior derecha (no incluida). Se
lee con la cuadrícula. Una línea que empieza por `#` es un comentario. Un fichero vacío significa
«esta foto no necesita tapar nada». Tapa **con margen**: caras, matrículas, carteles con nombres
y cualquier cosa que identifique a una persona. Hasta 50 zonas por foto.

En `comprobacion.txt`, marca `[x]` cada punto que se cumple; para aprobar deben estar los siete.
No edites el texto de los puntos: debe coincidir con el de la lista.

## 4. Tapar

```bash
uv run python -m parcel_intel.cli.main avisos tapar ABCD-EFGH-JKMN
```

Pinta un rectángulo negro opaco sobre cada zona (nunca desenfoque), reduce a 1024 px de lado
largo, recodifica sin metadatos y comprueba el resultado: que no lleva EXIF/XMP/IPTC y que los
píxeles tapados son opacos. Escribe `foto-N.publicar.jpg` y `tapado.json`. Es todo o nada: una
zona demasiado pequeña (tras reducir queda en menos de 2 × 2 px) o una zona que no queda opaca sale
con 1 nombrando la foto y la zona, y no deja ninguna copia. **Abre `foto-N.publicar.jpg` y
compruébala a ojo**: es lo que se va a publicar. Si cambias las zonas, vuelve a tapar.

## 5. Aprobar o rechazar

```bash
uv run python -m parcel_intel.cli.main avisos aprobar ABCD-EFGH-JKMN --moderador <tu-usuario>
uv run python -m parcel_intel.cli.main avisos rechazar ABCD-EFGH-JKMN --moderador <tu-usuario> --motivo caras_o_matriculas
```

**Aprobar** exige: tu usuario en la lista, los siete puntos marcados, `tapado.json` coherente con
las fotos, las zonas y las copias, y el tramo publicado. Sube las copias al bucket público con
nombre aleatorio, escribe la decisión en el bucket privado, borra los originales y el punto
marcado, y escribe la **propuesta de registro** en `data/avisos/propuestas/<ine>/<id>.json`
(lleva el id público `av-…`, nunca el código de aviso, que es la credencial de borrado). **Llévala
a `curated/avisos/<ine>/` en una PR**; ningún agente la escribe.

**Rechazar** acepta solo los siete motivos de la lista cerrada (no hace falta haber revisado
antes). Escribe la decisión sin fotos, borra `aviso.json` (con el punto) y deja las fotos, que se
borran a los 7 días de la decisión; el comando imprime esa fecha. Escribe también la propuesta con
`estado: rechazado`.

Si dos moderadoras deciden el mismo aviso a la vez, solo gana una; la otra sale con 1 y no deja
fotos publicadas. Si un comando falla **después** de escribir la decisión (cortes de red), repítelo
tal cual: solo completa lo pendiente y dice `reanudado`.

## 6. `comunicar.txt`

Si la persona dejó un correo, el comando escribe `data/avisos/<código>/comunicar.txt` (permisos
0600) con el correo y el texto fijo a enviar (aprobado, o el punto de la lista que no se cumple).
**Envía el correo a mano desde tu cuenta y borra el fichero justo después.** El contacto sigue en
el bucket y lo borra el proceso de caducidad a los 30 días de la decisión. No reenvíes el correo
a nadie más ni lo pegues en una issue o PR.

## 7. Lo que nunca se hace

- No se pega en ninguna issue, PR o chat una foto, un correo, un punto marcado ni un código de
  aviso (el código es la credencial de borrado).
- No se usa ninguna herramienta que mande las fotos a un tercero (detectores de caras, IA,
  servicios de edición en línea): solo este flujo local.
- No se aprueba si hay duda: se rechaza con el motivo más cercano.
