# Fixtures de los avisos con foto (historia #369)

Sintéticas. No hay ninguna foto real, persona, matrícula ni lugar identificable.

| Fichero | Qué es | Procedencia |
| --- | --- | --- |
| `camara.jpg` | JPEG baseline (SOF0) de 320 × 240 px, un degradado, con los metadatos de una cámara: APP1 EXIF (`Make`, `Model`, `DateTimeOriginal`, `Orientation = 6`, IFD GPS con 40° N, 20° W —un punto del océano Atlántico— e IFD1 con miniatura JPEG), APP1 XMP, APP2 ICC_PROFILE, APP13 IPTC y COM | `generar.py` con Pillow 13.0.0, 2026-11-29 |
| `camara-progresiva.jpg` | Lo mismo en JPEG progresivo (SOF2) | `generar.py` con Pillow 13.0.0, 2026-11-29 |
| `navegadores/` | Fotos que el Worker de pruebas guardó en R2 al enviar desde un navegador real (CA13). Vacía hasta la prueba manual del fundador | `docs/runbook-avisos.md`, «Prueba del formulario del visor» |

Regenerar: `uv run python -I tests/fixtures/avisos/generar.py tests/fixtures/avisos`. Con la misma
versión de Pillow da los mismos bytes.

Para qué sirven: los tests de `tests/acceptance/test_historia_369.py` (CA2, CA12) pasan estas
fotos por el filtro de segmentos del visor (`site/avisos.js`, `limpiarJpeg`) y por
`inspeccionarJpeg` del Worker, y comprueban que no queda ningún segmento EXIF, XMP, ICC, IPTC ni
comentario y que la imagen decodificada no cambia.

En `navegadores/` solo se graban fotos de una pared o del suelo, sin personas, matrículas ni
carteles (criterio CA13).
