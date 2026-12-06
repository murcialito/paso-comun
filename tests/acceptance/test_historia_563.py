"""Historia #563 — huella y paquete de evidencia de los indicios publicados, y armado en el
backoffice (ADR de #513).

Todo con la fixture SINTÉTICA de lo publicado (`tests/fixtures/backoffice_indicios`) en
`tmp_path`; el Worker es el real (`infra/revision-worker`, solo se lee).
"""

import argparse
import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.indicio_package import (
    ENTORNO_GRADOS,
    INDICIO_PACKAGE_MAX_BYTES,
    TRAMO_ID_RE,
    indicio_fingerprint,
    indicio_package_problems,
    reviewable_indicios,
)
from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES
from tests.fixtures.backoffice.ayudantes import REPO
from tests.fixtures.backoffice.ayudantes import run as run_candidate_packages
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INE,
    approved_mark,
    mutated,
    vias_document,
    write_published,
)

pytestmark = pytest.mark.acceptance

WORKER = REPO / "infra" / "revision-worker"
ORDER = [ID_A, ID_B, ID_C, ID_D]


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _packages(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    document: dict[str, object] | None = None,
    with_vias: bool = True,
    municipio: str = INE,
) -> tuple[int, str, str]:
    write_published(tmp_path / "pub", document, with_vias)
    return _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        municipio,
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / "out"),
    )


def _load(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_ca1_un_paquete_por_feature_e_indice_en_orden(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado el fichero publicado de indicios de un municipio (fixture sintética en
    `indicios_por_tramo@1`, con tramos con eje, un `muy_corto`, un indicio sin eje con id `-2`
    y uno con `estado_juridico`), cuando se ejecuta `paquete-indicios --municipio <ine>`,
    entonces se escribe un `paquete_indicio@1` por feature (`<tramo_id>.json`) y un
    `indice_paquetes_indicios@1` en el orden del fichero publicado, con `tramo_sha256` =
    `indicio_fingerprint`, geometría en EPSG:4326 tal como se publica y `propiedades` iguales a
    las publicadas."""
    code, out, err = _packages(capsys, tmp_path)
    assert code == 0, err
    assert f"{INE}: 4 paquetes" in out
    directory = tmp_path / "out" / INE
    assert sorted(p.name for p in directory.iterdir()) == sorted(
        ["indice.json", *(f"{i}.json" for i in ORDER)]
    )
    index = _load(directory / "indice.json")
    assert index["esquema"] == "indice_paquetes_indicios@1"
    entries = index["indicios"]
    assert isinstance(entries, list)
    assert [e["tramo_id"] for e in entries] == ORDER
    assert entries[1]["muy_corto"] is True and entries[2]["estado_tramo"] == "sin_eje"
    published = _load(tmp_path / "pub" / "discrepancias" / f"{INE}.geojson")
    features = published["features"]
    assert isinstance(features, list)
    from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader

    file = PublishedIndicioFileReader(tmp_path / "pub").read(INE)
    assert file is not None
    items = reviewable_indicios(file)
    for position, feature in enumerate(features):
        package = _load(directory / f"{feature['id']}.json")
        assert package["esquema"] == "paquete_indicio@1"
        assert package["tramo_sha256"] == indicio_fingerprint(items[position])
        assert package["tramo_sha256"] == entries[position]["tramo_sha256"]
        assert package["geometria"] == feature["geometry"]
        assert package["propiedades"] == feature["properties"]
        assert package["municipio"] == INE and package["nombre_municipio"] == "Colmenar de Oreja"
        assert indicio_package_problems(package, "paquete") == ()
    assert indicio_package_problems(index, "indice") == ()
    assert "estado_juridico" in _load(directory / f"{ID_A}.json")["propiedades"]  # type: ignore[operator]


def test_ca2_la_barrera_rechaza_y_no_escribe(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Dado un paquete, cuando se busca en su texto, entonces no hay `record_id`,
    `trail_id`, ids `ti-…`, referencias catastrales, localizadores, DNI/NIE/NIF, palabras
    vetadas ni claves fuera de la lista blanca; la barrera `indicio_package_problems` rechaza
    cada uno de esos casos (paquete sintético fabricado a mano) nombrando la ruta de la clave
    sin repetir el valor, y no se escribe nada del municipio."""
    code, _, err = _packages(capsys, tmp_path)
    assert code == 0, err
    for path in (tmp_path / "out" / INE).iterdir():
        text = path.read_text(encoding="utf-8")
        assert "record_id" not in text and "trail_id" not in text
        assert re.search(r"ti-[0-9a-f]{16}", text) is None
    package = _load(tmp_path / "out" / INE / f"{ID_A}.json")
    secret = "VALOR-SECRETO-NO-REPETIR"
    for key in ("record_id", "trail_id", "ids_internos"):
        bad = {**package, key: secret}
        problems = indicio_package_problems(bad, "paquete")
        assert problems == (f"{key}: clave fuera de la lista blanca",)
    for text in (
        "ti-0123456789abcdef",
        "28043A00100005",
        "https://x/y?parcela=3",
        "12345678Z",
        "esto es ilegal",
    ):
        bad = {**package, "nombre_municipio": text}
        problems = indicio_package_problems(bad, "paquete")
        assert problems and all(p.startswith("nombre_municipio:") for p in problems)
        assert all(text not in p for p in problems)
    # En el comando: una propiedad fuera de la lista no se escribe y el anterior queda intacto.
    before = _tree(tmp_path / "out")
    document = mutated(["features", 0, "properties", "record_id"], secret)
    code, _, err = _packages(capsys, tmp_path, document)
    assert code == 1
    assert "record_id" in err and secret not in err
    assert _tree(tmp_path / "out") == before


def _fingerprint(tmp_path: Path, document: dict[str, object]) -> str:
    from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader

    write_published(tmp_path, document, with_vias=False)
    file = PublishedIndicioFileReader(tmp_path).read(INE)
    assert file is not None
    return indicio_fingerprint(reviewable_indicios(file)[0])


def test_ca3_huella_por_lista_blanca(tmp_path: Path) -> None:
    """CA3. Dada la huella `huella_indicio@1`, cuando cambia solo un texto (`texto`, `rotulo`,
    un aviso), una URL, una atribución, una fecha de descarga, `ids_anteriores` o se añade una
    clave nueva a las propiedades (`revision`), entonces la huella no cambia; cuando cambia la
    geometría, un km, `tipo`, `confianza`, una fuente de la evidencia, un `valor` de la
    convergencia, el `estado` jurídico o la franja/periodo de una imagen, entonces cambia. Hay
    un valor de referencia fijado en el test para la fixture."""
    base = _fingerprint(tmp_path / "base", mutated(["type"], "FeatureCollection"))
    assert base == "6bd4fa8ef79b3e53a6f5e05996ed097ed3df74470f2431f36646f9b086db4720"
    p: list[str | int] = ["features", 0, "properties"]
    same: list[tuple[list[str | int], object]] = [
        (p + ["texto"], "otro texto"),
        (p + ["tramo", "rotulo"], "otro rótulo"),
        (p + ["aviso"], "otro aviso"),
        (p + ["evidencia", 0, "url"], "https://otra/url"),
        (p + ["evidencia", 0, "atribucion"], "otra atribución"),
        (p + ["evidencia", 0, "fecha_descarga"], "2031-01-01"),
        (p + ["ids_anteriores"], ["0123456789abcdef"]),
        (p + ["revision"], "doble"),
    ]
    for number, (path, value) in enumerate(same):
        assert _fingerprint(tmp_path / f"s{number}", mutated(path, value)) == base, path
    different: list[tuple[list[str | int], object]] = [
        (["features", 0, "geometry", "coordinates", 0, 0], -3.2),
        (p + ["tramo", "km_inicio"], 0.5),
        (p + ["tipo"], "aparece"),
        (p + ["confianza"], "alta"),
        (p + ["evidencia", 0, "origen"], "Otro origen"),
        (p + ["convergencia", "filas", 0, "valor"], "no_aparece"),
        (p + ["estado_juridico", 0, "estado"], "clasificada"),
        (p + ["imagenes_comparacion", "ventanas", 0, "imagenes", 1, "periodo"], "2021"),
    ]
    for number, (path, value) in enumerate(different):
        assert _fingerprint(tmp_path / f"d{number}", mutated(path, value)) != base, path


def test_ca4_sin_fichero_formato_anterior_o_ilegible(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Dado un municipio sin fichero publicado de discrepancias, cuando se ejecuta el
    comando, entonces informa «sin indicios publicados», no escribe y no sale con 1; dado uno
    en el formato anterior (sin `formato: indicios_por_tramo@1`) o ilegible, entonces `FALLO
    <ine>: …` con «vuelve a publicar con publicar-discrepancias», el directorio anterior queda
    intacto, el lote sigue y sale con 1."""
    (tmp_path / "pub").mkdir()
    code, out, _ = _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / "out"),
    )
    assert code == 0 and f"{INE}: sin indicios publicados" in out
    assert not (tmp_path / "out").exists()
    assert _packages(capsys, tmp_path)[0] == 0
    before = _tree(tmp_path / "out")
    # Formato anterior.
    old = mutated(["properties", "formato"], "indicios@0")
    write_published(tmp_path / "pub", old, with_vias=False)
    code, out, err = _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--municipio",
        "28001",
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / "out"),
    )
    assert code == 1
    assert f"FALLO {INE}:" in err and "vuelve a publicar con publicar-discrepancias" in err
    assert "28001: sin indicios publicados" in out  # el lote sigue
    assert _tree(tmp_path / "out") == before
    # Ilegible.
    (tmp_path / "pub" / "discrepancias" / f"{INE}.geojson").write_text("{no es json")
    code, _, err = _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / "out"),
    )
    assert code == 1 and "vuelve a publicar con publicar-discrepancias" in err
    assert _tree(tmp_path / "out") == before


def test_ca5_entorno_por_cajas(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA5. Dado `entorno`, cuando la capa publicada de vías pecuarias o de camino actual
    existe, entonces el paquete lleva sus features cuya caja toca la caja del tramo ampliada
    `ENTORNO_GRADOS` (0,003), enteras y con las propiedades de `ALLOWED_PROPERTIES` del kit; si
    no existe, `{"estado": "sin_datos", "motivo": <texto fijo>}`."""
    assert ENTORNO_GRADOS == 0.003
    write_published(tmp_path / "pub")
    vias = vias_document()
    features = vias["features"]
    assert isinstance(features, list)
    features[0]["properties"]["area_m2"] = 123.0  # fuera de ALLOWED_PROPERTIES
    (tmp_path / "pub" / "vias_pecuarias" / f"{INE}.geojson").write_text(json.dumps(vias))
    code, _, err = _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / "out"),
    )
    assert code == 0, err
    entorno = _load(tmp_path / "out" / INE / f"{ID_A}.json")["entorno"]
    assert isinstance(entorno, dict)
    block = entorno["vias_pecuarias"]
    assert block["estado"] == "con_datos"
    assert len(block["features"]) == 1  # la lejana no entra
    element = block["features"][0]
    assert set(element["propiedades"]) <= ALLOWED_PROPERTIES["vias_pecuarias"]
    assert element["geometria"]["type"] == "LineString"
    assert entorno["camino_actual"] == {
        "estado": "sin_datos",
        "motivo": "capa camino_actual no publicada para el municipio",
    }
    # El tramo D (más al este) no toca la vía cercana (> 0,003° de separación).
    far = _load(tmp_path / "out" / INE / f"{ID_D}.json")["entorno"]
    assert isinstance(far, dict) and far["vias_pecuarias"]["features"] == []


def test_ca6_salida_no_bajo_site_reproducible_y_tope(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA6. Dado `--salida` bajo `site/` (o dentro), cuando se ejecuta, entonces sale con 1
    sin leer ni escribir; dos ejecuciones sobre la misma entrada dan los mismos bytes; un
    paquete de más de 2.000.000 bytes hace fallar el municipio sin escribir."""
    write_published(tmp_path / "pub")
    forbidden = Path("site") / "_paquetes_indicios_prueba"
    code, _, err = _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "no_existe"),
        "--salida",
        str(forbidden),
    )
    assert code == 1 and "site/" in err
    assert not forbidden.exists()
    assert _packages(capsys, tmp_path)[0] == 0
    first = _tree(tmp_path / "out")
    assert _packages(capsys, tmp_path)[0] == 0
    assert _tree(tmp_path / "out") == first
    huge = mutated(
        ["features", 1, "properties", "descripcion_criterio"], "x" * (INDICIO_PACKAGE_MAX_BYTES + 1)
    )
    code, _, err = _packages(capsys, tmp_path, huge)
    assert code == 1 and "por encima del tope" in err
    assert _tree(tmp_path / "out") == first


def _arm(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    *extra: str,
    worker: Path = WORKER,
) -> tuple[int, str, str]:
    return _run(
        capsys,
        "armar-backoffice",
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--paquetes-indicios",
        str(tmp_path / "out"),
        "--worker",
        str(worker),
        "--salida",
        str(tmp_path / "despliegue"),
        *extra,
    )


def test_ca7_armado_con_paquetes_de_indicios(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA7. Dados paquetes de indicios generados, cuando se ejecuta `armar-backoffice
    --municipio-indicios <ine>` (con o sin `--municipio`), entonces el directorio armado trae
    `public/paquetes-indicios/<ine>/` con índice y paquetes, validados con la barrera, el tope
    y la casación índice ↔ paquetes (`tramo_id`, `municipio`, `tramo_sha256`); un fallo deja el
    armado anterior intacto; sin ninguno de los dos `--municipio*` sale con 1; activos de
    origen con `public/paquetes-indicios` salen con 1. Los tests de #436 siguen en verde sin
    tocar sus aserciones."""
    # Historia #567: el armado de indicios exige la marca vigente de los textos nuevos; aquí se
    # simula con la huella calculada (la real la pone el fundador).
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", approved_mark())
    assert _packages(capsys, tmp_path)[0] == 0
    # Sin ninguno de los dos --municipio*.
    assert _arm(capsys, tmp_path)[0] == 1
    # Solo indicios.
    code, out, err = _arm(capsys, tmp_path, "--municipio-indicios", INE)
    assert code == 0, err
    assert f"indicios {INE}: 5 ficheros" in out
    deployed = _tree(tmp_path / "despliegue")
    for name, data in _tree(tmp_path / "out" / INE).items():
        assert deployed[f"public/paquetes-indicios/{INE}/{name}"] == data
    assert not any(n.startswith("public/paquetes/") for n in deployed)
    for name, data in _tree(WORKER / "src").items():
        assert deployed[f"src/{name}"] == data
    # Con --municipio de candidatos también.
    code, _, err = run_candidate_packages(capsys, tmp_path)
    assert code == 0, err
    code, _, err = _arm(capsys, tmp_path, "--municipio", INE, "--municipio-indicios", INE)
    assert code == 0, err
    both = _tree(tmp_path / "despliegue")
    assert any(n.startswith(f"public/paquetes/{INE}/") for n in both)
    assert any(n.startswith(f"public/paquetes-indicios/{INE}/") for n in both)
    # Un fallo deja el armado anterior intacto: sha que no casa, y una clave fuera de la lista.
    package = tmp_path / "out" / INE / f"{ID_A}.json"
    original = package.read_bytes()
    document = _load(package)
    document["tramo_sha256"] = "0" * 64
    package.write_text(json.dumps(document), encoding="utf-8")
    code, _, err = _arm(capsys, tmp_path, "--municipio-indicios", INE)
    assert code == 1 and "tramo_sha256: no casa" in err
    assert _tree(tmp_path / "despliegue") == both
    document = _load(package)
    document["record_id"] = "VALOR-SECRETO"
    package.write_text(json.dumps(document), encoding="utf-8")
    code, _, err = _arm(capsys, tmp_path, "--municipio-indicios", INE)
    assert code == 1 and "record_id" in err and "VALOR-SECRETO" not in err
    assert _tree(tmp_path / "despliegue") == both
    package.write_bytes(original)
    # Un municipio sin paquetes de indicios.
    code, _, err = _arm(capsys, tmp_path, "--municipio-indicios", "28001")
    assert code == 1 and "paquete-indicios" in err
    # Activos de origen con public/paquetes-indicios.
    worker = tmp_path / "worker"
    shutil.copytree(WORKER, worker, ignore=shutil.ignore_patterns("node_modules"))
    (worker / "public" / "paquetes-indicios").mkdir()
    code, _, err = _arm(capsys, tmp_path, "--municipio-indicios", INE, worker=worker)
    assert code == 1 and "paquetes-indicios" in err
    assert _tree(tmp_path / "despliegue") == both


def test_ca8_adr_y_documentacion() -> None:
    """CA8. Dado el repo, cuando se revisa la PR, entonces existe el ADR de #513 con el
    borrador de la issue (número = siguiente al mayor de `main` y de las PR abiertas),
    `CLAUDE.md` documenta `paquete-indicios` y las opciones nuevas de `armar-backoffice`, y
    `docs/runbook-backoffice.md` añade el paso de los paquetes de indicios al despliegue."""
    adrs = sorted((REPO / "docs" / "adr").glob("0107-*.md"))
    assert len(adrs) == 1
    text = adrs[0].read_text(encoding="utf-8")
    for needle in (
        "#513",
        "huella_indicio@1",
        "paquete_indicio@1",
        "indice_paquetes_indicios@1",
        "curated/indicios",
        "decisiones-indicios/",
        "INDICIO_REVIEW_TEXT_VALIDATION",
        "ENTORNO_GRADOS",
    ):
        assert needle in text, needle
    claude = (REPO / "docs" / "comandos.md").read_text(encoding="utf-8")
    for needle in ("paquete-indicios", "--municipio-indicios", "--paquetes-indicios"):
        assert needle in claude, needle
    runbook = (REPO / "docs" / "runbook-backoffice.md").read_text(encoding="utf-8")
    assert "paquete-indicios" in runbook and "--municipio-indicios" in runbook
    assert TRAMO_ID_RE.fullmatch("0123456789abcdef-2")


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca9_colmenar_real_pendiente_local(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA9. [integración local] Con el fichero publicado real de Colmenar de Oreja (28043), el
    fundador genera los paquetes y anota en la issue recuento y peso total (`pendiente-local`).
    Se pasa con `uv run pytest -m "acceptance and integration"
    tests/acceptance/test_historia_563.py` cuando `site/datos/discrepancias/28043.geojson`
    está ya en `indicios_por_tramo@1`."""
    path = REPO / "site" / "datos" / "discrepancias" / f"{INE}.geojson"
    if not path.is_file() or '"formato":"indicios_por_tramo@1"' not in path.read_text("utf-8"):
        pytest.skip("el fichero publicado de 28043 aún no está en indicios_por_tramo@1")
    code, out, err = _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(REPO / "site" / "datos"),
        "--salida",
        str(tmp_path / "out"),
    )
    assert code == 0, err
    print(out)
