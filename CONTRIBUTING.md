# Cómo participar en Paso Común

Gracias por querer ayudar. Paso Común es un proyecto sin ánimo de lucro, y se puede contribuir sin programar. El proyecto trabaja en español.

Quien participa acepta el [código de conducta](CODE_OF_CONDUCT.md).

## Sin programar

### Corregir un indicio

Si conoces un tramo marcado en el visor y crees que el indicio está mal, escribe a **contacto@pasocomun.org**. Por ejemplo: el camino existe y está abierto, la vía se desvió legalmente o el tramo está mal dibujado.

Incluye:
- el identificador del tramo (los 16 caracteres que aparecen en su ficha y en el enlace, como `871f6390ff108be1`);
- qué está mal y cómo lo sabes;
- si la tienes, la referencia de un documento público, como una resolución de deslinde o una modificación de trazado.

**No abras una issue pública** para esto: una issue es visible para todo el mundo y podría identificar a una persona o una finca. Cada corrección la revisa una persona.

### Avisar de un fallo en el visor

Abre una [issue de fallo](https://github.com/murcialito/paso-comun/issues/new/choose) y di:
- qué hacías;
- qué esperabas;
- qué pasó;
- con qué móvil o navegador.

Una captura ayuda, siempre que no muestre datos personales.

### Proponer una mejora o una fuente

Si conoces una fuente pública que el proyecto no usa, abre una [propuesta](https://github.com/murcialito/paso-comun/issues/new/choose). Por ejemplo, el inventario de caminos de un ayuntamiento, un proyecto de deslinde o un fondo de archivo. Di dónde está y bajo qué licencia se publica, si lo sabes.

### Comprobar indicios sobre el terreno

Las comprobaciones de campo son lo que más precisión da al proyecto. Si sales a mirar un tramo:
- mira desde el camino o la vía pública: no entres en fincas ni saltes vallas;
- no discutas con nadie;
- haz las fotos sin personas ni matrículas reconocibles;
- apunta el identificador del tramo y la hora de cada foto;
- manda lo que veas a contacto@pasocomun.org.

## Programando

### Cómo entra el trabajo

El backlog vive en las [issues](https://github.com/murcialito/paso-comun/issues). Agentes de Claude Code en GitHub Actions refinan cada historia, la desarrollan con sus tests y la revisan. La PR se fusiona sola cuando pasan la CI y la revisión. El proceso completo está en [`docs/proceso.md`](docs/proceso.md).

Si quieres programar algo, **abre antes una issue** para acordarlo. La revisión automática solo corre sobre las PRs del flujo de agentes, así que una PR externa la revisa una persona a mano y puede tardar más.

### Reglas del código

Antes de empezar, lee [`CLAUDE.md`](CLAUDE.md) y [`docs/lessons/LESSONS.md`](docs/lessons/LESSONS.md). Lo esencial:
- **Arquitectura hexagonal:**
  - `domain/` solo usa la biblioteca estándar;
  - `ports/` solo importa `domain`;
  - `application/` solo importa `ports` y `domain`;
  - los adaptadores concretos solo se instancian en `cli/` y `api/`.
  
  `uv run lint-imports` lo comprueba.
- **mypy estricto** y **ruff** sin errores.
- **Tests sin red:** las respuestas reales se graban como fixtures en `tests/fixtures/`, y los tests de integración van marcados aparte. Cada criterio de aceptación de una historia lleva su test en `tests/acceptance/`.
- **Una dependencia o un proveedor nuevo** (fuente de datos, servicio externo) requiere un ADR en `docs/adr/`.

```bash
uv sync --extra dev
uv run pytest
uv run mypy
uv run ruff check .
uv run lint-imports
```

### Reglas de los datos

- **Ningún dato de titularidad** entra en el sistema ni sale en ninguna vista. Tampoco referencias catastrales.
- **Todo dato lleva procedencia:** fuente, URL, fecha de descarga y licencia.
- **Una capa solo se publica si su licencia permite redistribuirla.** Catastro y SIGPAC son de uso interno: de Catastro solo se publica lo derivado, según el ADR 0041, y de SIGPAC, por ahora, nada.
- **Los textos públicos hablan de indicios a verificar**, nunca de ilegalidades, usurpaciones o invasiones.
- **Las operaciones métricas** se hacen en EPSG:25830.
- **Los datos crudos** van a `data/`, fuera de git, y son inmutables.

### Licencia de las contribuciones

Al contribuir aceptas que tu código se publique bajo la [Apache License 2.0](LICENSE), y los datos derivados bajo CC BY 4.0 con las atribuciones de [`NOTICE`](NOTICE).
