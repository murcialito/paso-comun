"""Historia #820: calificativos informativos de una aprobación de indicio (parte interna).

`desplazado_transitable` y `acceso_dificil_sin_ocupacion` (aprobados por el fundador el
16-12-2026): internos, de prioridad baja, no se publican ni entran en ninguna huella.
"""

from __future__ import annotations

import inspect
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers import GeoJsonPublishedDiscrepancySink
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_package as _pkg
from parcel_intel.domain import indicio_public_review_texts as public_review_texts
from parcel_intel.domain.indicio_package import reviewable_indicios
from parcel_intel.domain.indicio_review import (
    INDICIO_QUALIFIERS,
    INFORMATIVE_QUALIFIERS,
    IndicioQualifier,
    qualifiers_problem,
)
from parcel_intel.domain.public_card import TextValidation
from tests.acceptance.test_historia_735 import PAIRS as PAIRS_735
from tests.acceptance.test_historia_735 import REPO as REPO_735
from tests.acceptance.test_historia_760 import (
    INE,
    _decision,
    _export,
    _import,
    _json,
    _listing,
    _roster,
    _sin_guarda,  # noqa: F401  (fixture)
)
from tests.application.test_publish_discrepancies import _approve, _Reviews, _Setup
from tests.domain.test_indicio_review import DOUBLE, _by_id, _review, _state
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    fingerprint_of,
    review_entry,
    write_reviews,
)
from tests.infra.nodo_revision import (
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

# ruff: noqa: E501  (las docstrings copian el criterio literal)

pytestmark = pytest.mark.acceptance

DESPLAZADO: IndicioQualifier = "desplazado_transitable"
DIFICIL: IndicioQualifier = "acceso_dificil_sin_ocupacion"
DESDIBUJADO: IndicioQualifier = "desdibujado_sin_ocupacion"
ESTRECHAMIENTO: IndicioQualifier = "estrechamiento_requiere_deslinde"
NUEVOS = (DESPLAZADO, DIFICIL, DESDIBUJADO)
SRC = Path(__file__).resolve().parents[2] / "src" / "parcel_intel"


def _casos(criterio: int, minimo: int) -> None:
    escritos = [n for n in written_case_names(criterio, 820)]
    assert len(escritos) >= minimo
    assert_node_tests_pass(rf"^H820 CA{criterio}:", len(escritos))


def test_ca1_lista_cerrada_con_orden_fijo_y_solo_al_aprobar() -> None:
    """CA1. Dado el dominio, cuando se lee `INDICIO_QUALIFIERS`, entonces contiene `desplazado_transitable` y `acceso_dificil_sin_ocupacion`, en un orden fijo, y `qualifiers_problem` lo acepta solo con `aprobado` y solo en indicios, como el actual."""
    assert INDICIO_QUALIFIERS == (ESTRECHAMIENTO, DESPLAZADO, DIFICIL, DESDIBUJADO)
    assert INFORMATIVE_QUALIFIERS == frozenset(NUEVOS)
    for q in NUEVOS:
        assert qualifiers_problem((q,), approved=True) is None
        assert qualifiers_problem((q,), approved=False) is not None
    assert qualifiers_problem((ESTRECHAMIENTO, DESPLAZADO, DIFICIL, DESDIBUJADO), True) is None
    assert qualifiers_problem((DIFICIL, DESPLAZADO), True) == "calificativos fuera de orden"
    assert qualifiers_problem(("desuso",), True) == "calificativo fuera de la lista cerrada"


def test_ca2_backoffice_comparte_la_lista_y_ofrece_los_rotulos() -> None:
    """CA2. Dado el backoffice, cuando se compara `CALIFICATIVOS_INDICIOS` de `colecciones.js` y de `config.js` con `INDICIO_QUALIFIERS`, entonces coinciden. El revisor ve los nuevos en el selector de la aprobación con rótulos de interfaz sin marca."""
    listas: Any = node_eval_json(
        "import { CALIFICATIVOS_INDICIOS as front, CALIFICATIVOS_INFORMATIVOS as inf } from './public/js/config.js';\n"
        "import { CALIFICATIVOS_INDICIOS as worker } from './src/colecciones.js';\n"
        "process.stdout.write(JSON.stringify({ front, worker, inf }));"
    )
    assert listas["front"] == list(INDICIO_QUALIFIERS) == listas["worker"]
    assert sorted(listas["inf"]) == sorted(INFORMATIVE_QUALIFIERS)
    _casos(2, 2)


def _orden(salida: str) -> list[str]:
    return [
        linea.split()[0]
        for linea in salida.splitlines()
        if linea.startswith("  ") and "revision=" in linea
    ]


@pytest.mark.parametrize("calificativo", NUEVOS)
def test_ca3_los_informativos_van_al_final_en_las_listas_internas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], calificativo: IndicioQualifier
) -> None:
    """CA3. Dado un municipio con indicios aprobados, cuando se ordenan las listas internas (`revision-indicios`), la cola de revisión del backoffice y el dossier para el ayuntamiento, entonces los tramos con alguno de estos calificativos vigentes van al final, sin cambiar el orden relativo del resto."""
    _roster(tmp_path)
    sin = _orden(_listing(tmp_path, capsys))
    assert ID_A in sin and len(sin) >= 3
    write_reviews(
        tmp_path / "curated",
        "revisora-a",
        [{**review_entry(ID_A, INDICIO_AB, "revisora-a"), "calificativos": [calificativo]}],
    )
    con = _orden(_listing(tmp_path, capsys))
    assert con == [i for i in sin if i != ID_A] + [ID_A]
    # El estrechamiento no es informativo: el orden no cambia.
    write_reviews(
        tmp_path / "curated",
        "revisora-a",
        [{**review_entry(ID_A, INDICIO_AB, "revisora-a"), "calificativos": [ESTRECHAMIENTO]}],
    )
    assert _orden(_listing(tmp_path, capsys)) == sin


def test_ca3_la_cola_del_backoffice_y_el_dossier() -> None:
    """CA3 (cola y dossier). La cola del backoffice pone los informativos vigentes al final con el orden relativo del resto intacto. El dossier (`generate_dossier.py`) no ordena indicios hoy, así que no hay nada que ordenar allí (se anota en la PR)."""
    _casos(3, 1)
    assert "indicio" not in (SRC / "application" / "generate_dossier.py").read_text().lower()


def test_ca4_el_calificativo_no_entra_en_ninguna_huella() -> None:
    """CA4. Dado el calificativo nuevo, cuando se calcula cualquier huella (`huella_indicio@1`, resolución de doble revisión), entonces no entra, como el de estrechamiento (ADR 0134 §7)."""
    assert "qualif" not in inspect.getsource(_pkg.indicio_fingerprint).lower()
    base = _review(ID_A, INDICIO_AB, "ana")
    for q in NUEVOS:
        con = replace(base, qualifiers=(q,))
        assert con.indicio_sha256 == base.indicio_sha256 == fingerprint_of(ID_A)
        # Con doble revisión, una sola aprobación con calificativo y otra sin él resuelven igual.
        otra = _review(ID_A, INDICIO_AB, "bea", at="2026-12-03T11:00:00+01:00")
        estado = _state(con, otra, roster=DOUBLE)
        sin = _state(base, otra, roster=DOUBLE)
        assert _by_id(estado)[ID_A].status == _by_id(sin)[ID_A].status == "approved"
        assert _by_id(estado)[ID_A].qualifiers == (q,)


@pytest.mark.parametrize("calificativo", NUEVOS)
def test_ca5_revision_indicios_cuenta_y_filtra_cada_calificativo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], calificativo: IndicioQualifier
) -> None:
    """CA5. Dado `revision-indicios`, cuando se ejecuta, entonces cuenta cada calificativo y `--calificativo` filtra por cada uno (`QUALIFIER_LABELS` en `cli/main.py`)."""
    _roster(tmp_path)
    write_reviews(
        tmp_path / "curated",
        "revisora-a",
        [
            {**review_entry(ID_A, INDICIO_AB, "revisora-a"), "calificativos": [calificativo]},
            review_entry(ID_D, INDICIO_D, "revisora-a"),
        ],
    )
    etiqueta = cli.QUALIFIER_LABELS[calificativo]
    assert set(cli.QUALIFIER_LABELS) == set(INDICIO_QUALIFIERS)
    assert f"  {etiqueta}: 1" in _listing(tmp_path, capsys)
    solo = _listing(tmp_path, capsys, "--calificativo", calificativo).splitlines()
    assert solo[0] == f"{INE}: {etiqueta}: 1" and len(solo) == 2 and ID_A in solo[1]
    otro = [q for q in NUEVOS if q != calificativo][0]
    assert _listing(tmp_path, capsys, "--calificativo", otro).splitlines() == [
        f"{INE}: {cli.QUALIFIER_LABELS[otro]}: 0"
    ]


@pytest.mark.usefixtures("_sin_guarda")
@pytest.mark.parametrize("calificativo", NUEVOS)
def test_ca6_importar_lleva_el_calificativo_a_curated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], calificativo: IndicioQualifier
) -> None:
    """CA6. Dada la exportación e importación (`mis_decisiones_indicios@1`, `exportacion_indicios@1`, `importar-decisiones-indicios`), cuando lleva el calificativo nuevo, entonces llega a `curated/indicios/<ine>/revisiones/<alias>.json` en la clave opcional `calificativos`, sin cambio de esquema."""
    _roster(tmp_path)
    out = _import(tmp_path, _export([_decision([calificativo])]), capsys)
    assert f"1 con calificativo {calificativo}" in out
    fichero = tmp_path / "curated" / INE / "revisiones" / "revisora-a.json"
    (entrada,) = _json(fichero)["revisiones"]
    assert entrada["calificativos"] == [calificativo]


def test_ca7_el_rotulo_del_estrechamiento_no_sugiere_deslinde() -> None:
    """CA7. Dado el rótulo de `estrechamiento_requiere_deslinde`, cuando la vía ya está deslindada, entonces el texto interno no sugiere «requiere deslinde» sin matiz: queda «Estrechamiento de la franja»."""
    assert cli.QUALIFIER_LABELS[ESTRECHAMIENTO] == "estrechamiento de la franja"
    rotulos: Any = node_eval_json(
        "import { TEXTOS_NAVEGACION as t } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(t.calificativos));"
    )
    assert rotulos[ESTRECHAMIENTO] == "Estrechamiento de la franja"
    assert all("deslinde" not in v.lower() for v in rotulos.values())


def test_ca8_publicar_no_cambia_ni_un_byte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CA8. Dado lo publicado (`site/`, kit, GPX, marca pública del ADR 0129), cuando se publica un municipio con estos calificativos, entonces nada cambia ni un byte: siguen sin salir."""
    monkeypatch.setattr(
        public_review_texts,
        "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION",
        TextValidation(
            date(2026, 12, 9),
            "https://example.invalid/sintetico",
            public_review_texts.compute_indicio_public_review_text_hash(),
        ),
    )
    # Historia #825 (ADR 0145) deja obsoleta la mitad de este criterio: un tramo con calificativo
    # informativo publica ya su texto aprobado (`informativo`) y el bloque `indicios_informativos`.
    # Se conserva lo que sigue en pie: `estrechamiento_requiere_deslinde` no cambia ni un byte y el
    # identificador de ningún calificativo sale publicado.
    salidas = []
    for nombre, calificativos in (
        ("sin", ()),
        ("con", (ESTRECHAMIENTO,)),
        ("informativos", NUEVOS),
    ):
        directorio = tmp_path / nombre
        base = _Setup(PAIRS_735, sink=GeoJsonPublishedDiscrepancySink(directorio / "x", REPO_735))
        base.use_case.execute([INE])
        file = PublishedIndicioFileReader(directorio / "x").read(INE)
        assert file is not None
        review = replace(_approve(reviewable_indicios(file)[0]), qualifiers=calificativos)
        sink = GeoJsonPublishedDiscrepancySink(directorio / "site", REPO_735)
        setup = _Setup(PAIRS_735, reviews=_Reviews(_set(review)), sink=sink)
        assert setup.use_case.execute([INE]).failures == ()
        salidas.append(
            {
                p.relative_to(directorio / "site").as_posix(): p.read_bytes()
                for p in sorted((directorio / "site").rglob("*"))
                if p.is_file()
            }
        )
    assert salidas[0] == salidas[1] and salidas[0]
    for salida in salidas[1:]:
        for contenido in salida.values():
            texto = contenido.decode("utf-8", errors="ignore")
            assert not any(q in texto for q in INDICIO_QUALIFIERS)


def _set(review: Any) -> Any:
    from parcel_intel.domain.indicio_review import IndicioReviewSet

    return IndicioReviewSet((review,))
