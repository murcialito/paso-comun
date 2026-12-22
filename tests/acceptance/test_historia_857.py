"""Historia #857 — `exportar-decisiones` (plantilla del repo privado) importa también las
decisiones de franjas. Comprobaciones estáticas sobre la plantilla, el runbook y `docs/comandos.md`;
la barrera de rutas se ejecuta con `bash`. Sin red ni credenciales. CA9 es `pendiente-local`."""

import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
PLANTILLAS = ROOT / "docs" / "plantillas" / "paso-comun-datos"
WORKFLOW = PLANTILLAS / "exportar-decisiones.yml"
RUTAS = PLANTILLAS / "comprobar-rutas-decisiones.sh"
RUNBOOK = ROOT / "docs" / "runbook-backoffice.md"
COMANDOS = ROOT / "docs" / "comandos.md"


def _doc() -> dict[Any, Any]:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
    return doc


def _paso(job: str, id_: str) -> dict[str, Any]:
    return next(p for p in _doc()["jobs"][job]["steps"] if p.get("id") == id_)


def _barrera(entradas: list[str], *args: str) -> int:
    datos = b"".join(e.encode() + b"\0" for e in entradas)
    return subprocess.run(
        ["bash", str(RUTAS), *args], input=datos, capture_output=True, check=False, timeout=30
    ).returncode


def test_ca1_exporta_franjas_por_municipio_de_campo_con_su_esquema() -> None:
    """CA1. Dado un `estado/backoffice.json` válido, cuando el job `exportar` descarga las
    exportaciones, entonces pide también `/api/franjas/exportar` por cada municipio de `campo`,
    guarda `exportacion_franjas_<ine>.json` y comprueba que su `esquema` es `exportacion_franjas@1`;
    un cuerpo que no lo es falla la fase `exportacion` sin imprimir el cuerpo."""
    run = _paso("exportar", "exportacion")["run"]
    assert "descargar /api/franjas/exportar exportacion_franjas@1 exportacion_franjas $CAMPO" in run
    assert "backoffice_franjas.json" in run
    assert "${prefijo}_${ine}.json" in run
    assert "no tiene el esquema esperado" in run
    assert 'cat "$fichero"' not in run
    assert _paso("exportar", "exportacion")["run"].count('echo "fase=exportacion"') == 1


def test_ca2_404_municipio_desconocido_se_salta_y_lo_demas_falla() -> None:
    """CA2. Dado un municipio sin franjas, cuando el Worker contesta `404` con
    `{"error":"municipio_desconocido"}`, entonces se borra el fichero, el municipio no entra en la
    salida `franjas` y la pasada sigue; cualquier otro código (incluido un 404 con otro cuerpo)
    falla la fase `exportacion`."""
    run = _paso("exportar", "exportacion")["run"]
    assert '[ "$prefijo" = exportacion_franjas ] && [ "$codigo" = 404 ]' in run
    assert """'. == {"error": "municipio_desconocido"}'""" in run
    assert 'rm -f "$fichero"' in run
    # El salto va antes de la comprobación del 200, y la salida solo lleva los que se guardaron.
    assert run.index("municipio_desconocido") < run.index('[ "$codigo" != 200 ]')
    assert 'franjas="${franjas:+$franjas }$ine"' in run
    assert 'echo "franjas=$franjas" >> "$GITHUB_OUTPUT"' in run
    assert _doc()["jobs"]["exportar"]["outputs"]["franjas"].endswith("outputs.franjas }}")


def test_ca3_importar_baja_paquetes_de_franjas_solo_con_catalogo_y_los_importa() -> None:
    """CA3. Dada la salida `franjas`, cuando el job `importar` sincroniza los paquetes, entonces
    baja `backoffice_franjas` solo si existe `catalogo/backoffice_franjas.json`, y ejecuta
    `importar-decisiones-franja --municipio <ine> --entrada … --paquetes-franjas
    data/derived/backoffice/paquetes_franjas --caducadas informar --resumen …` por municipio con
    franjas, con la misma política que el resto: sin resumen falla la fase; con resumen y código
    distinto de 0 se marca `fallos=si` (aviso `importacion_parcial`) y se sigue."""
    sync = _paso("importar", "paquetes_franjas")["run"]
    assert "if [ -f ../privado/catalogo/backoffice_franjas.json ]" in sync
    assert "datos-privados sincronizar --fuente backoffice_franjas" in sync
    paso = _paso("importar", "importacion")
    assert paso["env"]["FRANJAS"] == "${{ needs.exportar.outputs.franjas }}"
    run = paso["run"]
    assert "for ine in $FRANJAS; do" in run
    assert 'importar importar-decisiones-franja exportacion_franjas "$ine" \\\n' in run
    assert "--paquetes-franjas data/derived/backoffice/paquetes_franjas\ndone" in run
    # La función común aporta --municipio, --entrada, --caducadas informar y --resumen.
    assert '--entrada "$entradas/${prefijo}_${ine}.json"' in run
    assert "--caducadas informar" in run and "--resumen" in run
    assert "no ha escrito resumen" in run and "fallos=si" in run
    assert "paquetes_franjas.outputs.fase" in _doc()["jobs"]["importar"]["outputs"]["fase"]


def test_ca4_la_clave_es_la_huella_de_todas_las_exportaciones() -> None:
    """CA4. Dado que la clave del intento es la huella de todos los `exportaciones/*.json`, cuando
    solo cambia una decisión de franjas, entonces la clave cambia y la pasada programada trabaja
    (y sin cambios, no)."""
    run = _paso("exportar", "clave")["run"]
    assert 'for f in "$RUNNER_TEMP"/exportaciones/*.json; do' in run
    assert "del(.exportado_en)" in run
    assert '[ "$clave" = "$previa" ]' in run
    # Las exportaciones de franjas se guardan en esa misma carpeta, así que entran en la huella.
    assert 'destino="$RUNNER_TEMP/exportaciones"' in _paso("exportar", "exportacion")["run"]


@pytest.mark.parametrize("marca", [" M ", "?? "])
@pytest.mark.parametrize(
    "ruta",
    [
        "curated/franjas/28043/revisiones/ana-1.json",
        "curated/franjas/28043/retirados/ana-1.json",
    ],
)
def test_ca5_barrera_admite_revisiones_y_retirados_de_franjas(ruta: str, marca: str) -> None:
    """CA5. Dados los ficheros que deja `importar-decisiones-franja`, cuando pasa la barrera,
    entonces `comprobar-rutas-decisiones.sh` admite `curated/franjas/<ine>/revisiones/<alias>.json`
    y `curated/franjas/<ine>/retirados/<alias>.json` (mismas formas de `<ine>` y `<alias>`)."""
    assert _barrera([marca + ruta]) == 0
    assert _barrera([ruta], "--rutas") == 0


@pytest.mark.parametrize(
    "entrada",
    [
        " M curated/franjas/28043/revision.json",
        " M curated/franjas/28043/otro/ana.json",
        " M curated/franjas/28043/revisiones/ana.json.bak",
        " M curated/franjas/2804/revisiones/ana.json",
        " M curated/franjas/28043/revisiones/a b.json",
        " M curated/franjas/revisoras.json",
        " M curated/franjas/28043/revisiones/sub/ana.json",
        " D curated/franjas/28043/revisiones/ana.json",
        "R  curated/franjas/28043/revisiones/b.json",
        "A  curated/franjas/28043/retirados/ana.json",
    ],
)
def test_ca5_barrera_sigue_rechazando_lo_demas_bajo_franjas(entrada: str) -> None:
    """CA5. ... y sigue rechazando cualquier otra ruta bajo `curated/franjas/`, borrados,
    renombrados y entradas de git que no sean ` M` o `??`."""
    assert _barrera([entrada]) == 1
    if entrada.startswith((" M ", "??")):
        assert _barrera([entrada[3:]], "--rutas") == 1


def test_ca5_abrir_pr_aplica_la_misma_barrera_sobre_lo_descargado() -> None:
    """CA5. `abrir-pr` aplica la misma barrera sobre lo descargado."""
    run = _paso("abrir-pr", "barrera")["run"]
    assert "comprobar-rutas-decisiones.sh --rutas" in run
    assert "find curated -type f -print0" in run


def test_ca6_el_cuerpo_recibe_los_resumenes_de_franjas_y_las_barreras_no_cambian() -> None:
    """CA6. Dados los resúmenes de franjas, cuando se compone el cuerpo de la PR, entonces
    `cuerpo-pr-decisiones` los recibe junto a los demás y los trozos retirados salen como «registro
    interno, no publica nada»; las barreras de `abrir-pr` (sin `@`, sin forma de referencia
    catastral, JSON de 2 MB como mucho) no cambian."""
    run = _paso("importar", "cuerpo")["run"]
    assert 'for resumen in "$RUNNER_TEMP"/resumenes/*.json; do' in run
    assert "cuerpo-pr-decisiones" in run
    # Los resúmenes de franjas se escriben en la misma carpeta que los demás.
    assert 'resumenes="$RUNNER_TEMP/resumenes"' in _paso("importar", "importacion")["run"]
    texto = (ROOT / "src" / "parcel_intel" / "domain").rglob("*.py")
    assert any("registro interno, no publica nada" in f.read_text("utf-8") for f in texto)
    barrera = _paso("abrir-pr", "barrera")["run"]
    assert "grep -q '@'" in barrera
    assert "-gt 2000000" in barrera
    assert "[0-9]{5}[A-Z][0-9]{8}" in barrera


def test_ca7_misma_pr_y_avisos_nombran_las_franjas() -> None:
    """CA7. Dado que el workflow solo escribe en `decisiones-backoffice`, cuando hay decisiones de
    franjas, entonces la misma PR las lleva con las de candidatos, indicios y campo; el texto fijo
    de los avisos de las fases `exportacion`, `importacion`, `importacion_parcial` y `rutas` nombra
    también las franjas (`importar-decisiones-franja`)."""
    texto = WORKFLOW.read_text(encoding="utf-8")
    assert texto.count("RAMA: decisiones-backoffice") == 1
    assert "curated/franjas" not in texto.split("abrir-pr:", 1)[1].split("registrar:", 1)[0]
    lineas = {
        f: next(ln for ln in texto.splitlines() if ln.strip().startswith(f"{f}) texto="))
        for f in ("exportacion", "importacion", "importacion_parcial", "rutas")
    }
    assert "franjas" in lineas["exportacion"]
    assert "importar-decisiones-franja" in lineas["importacion"]
    assert "importar-decisiones-franja" in lineas["importacion_parcial"]
    assert "importar-decisiones-franja" in lineas["rutas"]


def test_ca8_runbook_y_comandos_al_dia() -> None:
    """CA8. El runbook (§ «Exportar decisiones automáticas»: tres exportaciones pasan a cuatro,
    rutas permitidas, fase `rutas`) y `docs/comandos.md` (nota de `importar-decisiones-franja`: lo
    llama también el workflow) quedan al día."""
    runbook = RUNBOOK.read_text(encoding="utf-8")
    assert "cuatro exportaciones" in runbook
    assert "curated/franjas/<ine>/{revisiones,retirados}/" in runbook
    assert "republicar-decisiones` no las\nconsidera" in runbook
    comandos = COMANDOS.read_text(encoding="utf-8")
    assert "`exportar-decisiones` lo llama también" in comandos


def test_no_se_toca_republicar_ni_su_sondeo() -> None:
    """Fuera de alcance: `republicar-decisiones` y su barrera no mencionan `curated/franjas/`."""
    for nombre in ("republicar-decisiones.yml", "comprobar-rutas-republicacion.sh"):
        assert "franjas" not in (PLANTILLAS / nombre).read_text(encoding="utf-8")
