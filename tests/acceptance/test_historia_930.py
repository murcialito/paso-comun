# ruff: noqa: E501  (las docstrings copian el criterio literal)
"""Historia #930: la unión por casi igualdad no pierde trozos de los indicios que une. ADR 0163.

Datos SINTÉTICOS (eje recto, km = metros desde `X0`) salvo CA3, que lee los datos del piloto en
local (variable `PASO_COMUN_930_RAIZ`, el checkout principal con `data/`; nunca se enlaza el
`data/` real en un worktree)."""

import argparse
import dataclasses
import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.discrepancy_sink import (
    UNION_COUNT_KEYS_V2,
    UNION_COUNT_KEYS_V3,
    GeoJsonPublishedDiscrepancySink,
)
from parcel_intel.application import publish_discrepancies as publish_module
from parcel_intel.application.build_indicio_planning_contexts import IndicioPlanningContexts
from parcel_intel.application.build_street_citations import StreetCitations
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_union, kit_campo
from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord, MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_images import build_indicio_images
from parcel_intel.domain.indicio_package import (
    PACKAGE_EXCLUDED_KEYS,
    build_indicio_index,
    indicio_fingerprint,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_planning_context import PlanningContextNotes
from parcel_intel.domain.indicio_public_review import public_review_mark
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet, reconcile_indicios
from parcel_intel.domain.indicio_stretches import (
    IndicioStretch,
    IndicioStretchFile,
    PieceMapping,
)
from parcel_intel.domain.indicio_union import (
    ContrastGroup,
    contrast_groups,
    merge_contrast_sources,
)
from parcel_intel.domain.indicio_union_rest import uncovered_m
from parcel_intel.domain.indicio_union_types import (
    NEAR_STEP_M,
    NEAR_TOLERANCE_M,
    REST_MIN_LENGTH_M,
    UNION_SIDECAR_METHOD_V3,
    UnionNotes,
)
from parcel_intel.domain.line_similarity import overlap_fraction
from parcel_intel.domain.published_discrepancy import (
    DiscrepancyLayerPublication,
    PublishedDiscrepancy,
    check_feature_ids,
)
from parcel_intel.domain.published_stretches import PublishedStretch
from tests.acceptance.test_historia_759 import AT
from tests.application.test_publish_discrepancies import _pair, _Setup
from tests.convergence_support import FakeStretchSource, no_axis_stretch_file
from tests.infra.nodo_revision import WORKER, assert_node_tests_pass, run_node_script
from tests.site.nodo import assert_node_tests_pass as assert_site_node_tests_pass
from tests.union_rest_support import axis_publication, by_kind, plain_contexts
from tests.union_support import (
    INE,
    ROUTE,
    approve_union_texts,
    fingerprints,
    near_pair,
    record,
    straight,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
REPO = "https://example.invalid/repo"
Km = tuple[int, int]


@pytest.fixture(autouse=True)
def _sin_guarda_de_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """`importar-decisiones-indicios` se niega con `CI` o `GITHUB_ACTIONS` (como #759 y #804)."""
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def marked(monkeypatch: pytest.MonkeyPatch) -> Any:
    return approve_union_texts(monkeypatch)


def _merged(catastro: Sequence[Km], ign: Sequence[Km]) -> DiscrepancyLayerPublication:
    pub = axis_publication(catastro, ign)
    groups = contrast_groups(pub)
    return merge_contrast_sources(
        pub, fingerprints(pub), groups, plain_contexts(groups)
    ).publication


def _union(pub: DiscrepancyLayerPublication) -> PublishedDiscrepancy:
    return next(i for i in pub.content.items if i.union is not None)


def _rests(pub: DiscrepancyLayerPublication) -> list[PublishedDiscrepancy]:
    return [i for i in pub.content.items if i.rest_of is not None]


# --- Publicación con el caso de uso y tramos sobre eje --------------------------------------


def _axis_file(internal: MunicipalDiscrepancyReport, km: Mapping[str, Km]) -> IndicioStretchFile:
    """Fichero de tramos SINTÉTICO: cada indicio, un tramo sobre el eje recto de `ROUTE` con los
    km de su contraparte; su línea es la zona del indicio (el trozo del eje entre sus km)."""
    base = no_axis_stretch_file(internal)
    records = {r.record_id: r for r in internal.records}
    entries = []
    for n, entry in enumerate(base.indicios, start=1):
        zone = records[entry.record_id].discrepancy.zone
        assert isinstance(zone, MultiLineGeometry)
        start, end = km[entry.counterpart_source]
        stretch = IndicioStretch(
            stretch_id=f"ti-{n:016x}",
            km_start=float(start),
            km_end=float(end),
            length_m=float(end - start),
            too_short=end - start < 50,
            municipality_code=internal.municipality_code,
            route_municipalities=(internal.municipality_code,),
            line=zone.lines[0],
        )
        entries.append(
            dataclasses.replace(
                entry,
                route_id=ROUTE,
                no_axis_reason=None,
                no_axis_detail=None,
                stretches=(stretch,),
                pieces=tuple(
                    PieceMapping(p.piece_index, p.length_m, stretch.stretch_id, (), None)
                    for p in entry.pieces
                ),
            )
        )
    return dataclasses.replace(base, indicios=tuple(entries))


class _RecordingCitations:
    """El caso de uso real del callejero, registrando las líneas que mide."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls: list[dict[str, tuple[MultiLineGeometry, ...]]] = []

    def execute(
        self, code: str, lines: dict[str, tuple[MultiLineGeometry, ...]]
    ) -> StreetCitations:
        self.calls.append(lines)
        result: StreetCitations = self._inner.execute(code, lines)
        return result


class _FakePlanning:
    """Planeamiento sin capa: cuenta cada línea como «bajo el umbral» para ver la suma."""

    def __init__(self) -> None:
        self.calls: list[dict[str, tuple[MultiLineGeometry, ...]]] = []

    def execute(
        self, code: str, features: Mapping[str, tuple[MultiLineGeometry, ...]], livestock: Any
    ) -> IndicioPlanningContexts:
        self.calls.append(dict(features))
        return IndicioPlanningContexts(
            contexts={r: (None,) * len(lines) for r, lines in features.items()},
            notes=PlanningContextNotes(
                status="sin_capa",
                method="planeamiento_sintetico@1",
                min_metres=10.0,
                validation=None,
                layer_provenance=None,
                with_block=0,
                below_threshold=sum(len(v) for v in features.values()),
                without_livestock_trail=0,
            ),
        )


@dataclasses.dataclass
class _Published:
    publication: DiscrepancyLayerPublication
    records: tuple[DiscrepancyRecord, ...]
    citations: _RecordingCitations
    planning: _FakePlanning
    setup: _Setup


def _publish(catastro: Km, ign: Km) -> _Published:
    records = (
        record("catastro_vt", zone=straight(*catastro)),
        record("ign_red_transporte", zone=straight(*ign)),
    )
    pair = _pair(INE, *records)
    file = _axis_file(pair[1], {"catastro_vt": catastro, "ign_red_transporte": ign})
    setup = _Setup([pair], stretches=FakeStretchSource({INE: file}))
    citations = _RecordingCitations(setup.street_citations)
    planning = _FakePlanning()
    setup.use_case._street_citations = citations  # type: ignore[assignment]
    setup.use_case._planning_contexts = planning  # type: ignore[assignment]
    result = setup.use_case.execute([INE])
    assert result.failures == (), result.failures
    ((published,),) = setup.sink.calls
    return _Published(published, records, citations, planning, setup)


# --- CA1 -----------------------------------------------------------------------------------


def test_ca1_el_resto_se_publica_con_la_ficha_de_su_origen(marked: Any) -> None:
    """CA1. Dado un grupo unido por casi igualdad con tramos sobre eje, cuando el intervalo de km de un origen absorbido sobresale del de la feature unida, cada trozo que sobresale es un **resto**. Es candidato si algún punto suyo queda a más de 10 m (`NEAR_TOLERANCE_M`) de la geometría publicada del grupo. Un resto candidato de ≥ 50 m (`REST_MIN_LENGTH_M`) se publica como feature propia, con la ficha, la confianza, la convergencia y el estado jurídico de su origen (ficha de una fuente, el texto de hoy) y con imágenes, recorrido, cita del callejero y planeamiento calculados sobre su línea. Un resto candidato de < 50 m no se publica y se cuenta (`restos_no_publicados`). Un resto con todos sus puntos a ≤ 10 m no es candidato y no se cuenta."""
    assert (NEAR_TOLERANCE_M, REST_MIN_LENGTH_M) == (10.0, 50.0)
    done = _publish((100, 300), (40, 300))
    pub = done.publication
    (rest,) = _rests(pub)
    union = _union(pub)
    origin = done.records[1]
    # Ficha de una sola fuente (la del IGN), como se publicaba antes de unir.
    assert [s.role for s in rest.card.sources] == ["sujeto", "contraparte"]
    assert len(rest.card.sources) == 2 and len(union.card.sources) == 3
    assert rest.card.text != union.card.text
    assert rest.counterpart_kind == "ign_red_transporte"
    assert rest.zone == straight(40, 100)
    # Imágenes y recorrido sobre la línea del resto, no sobre la del origen entero.
    setup = done.setup
    manifest = setup.comparisons.manifest
    assert manifest is not None
    comparison = manifest.stretch(origin.record_id)
    axis = image_axis(origin.discrepancy.zone)
    assert rest.images == build_indicio_images(axis, comparison, rest.zone)
    assert rest.recorrido is not None
    # Callejero y planeamiento: una llamada más, solo con la línea del resto.
    assert len(done.citations.calls) == 2 and len(done.planning.calls) == 2
    assert done.citations.calls[1] == {origin.record_id: (rest.zone,)}
    assert done.planning.calls[1] == {origin.record_id: (rest.zone,)}
    assert pub.planning_notes is not None and pub.planning_notes.below_threshold == 3
    assert pub.union_notes is not None
    assert (pub.union_notes.rests_published, pub.union_notes.rests_not_published) == (1, 0)
    # Resto candidato corto: se cuenta y no se publica; a <= 10 m: ni se cuenta.
    short = _merged([(100, 300)], [(70, 300)])
    assert _rests(short) == [] and short.union_notes is not None
    assert short.union_notes.rests_not_published == 1
    near = _merged([(100, 300)], [(92, 300)])
    assert near.union_notes is not None
    assert (near.union_notes.rests_published, near.union_notes.rests_not_published) == (0, 0)


def test_ca1_sin_restos_no_hay_llamadas_de_mas(marked: Any) -> None:
    """CA1 (diseño §3). Sin restos publicables, ni una llamada más al callejero ni al
    planeamiento."""
    done = _publish((100, 300), (92, 300))
    assert len(done.citations.calls) == 1 and len(done.planning.calls) == 1
    assert _rests(done.publication) == []


# --- CA2 -----------------------------------------------------------------------------------


def _published_shape(pub: DiscrepancyLayerPublication) -> MultiLineGeometry:
    lines = [line for item in pub.content.items for line in item.zone.lines]  # type: ignore[union-attr]
    return MultiLineGeometry(lines=tuple(lines), srid=25830)


@pytest.mark.parametrize(
    ("catastro", "ign"),
    [
        ([(100, 300)], [(40, 300)]),
        ([(100, 700)], [(40, 760)]),
        ([(100, 300)], [(70, 300)]),
        ([(100, 300)], [(40, 300), (2000, 2300)]),
    ],
)
def test_ca2_nada_de_ningun_origen_queda_fuera_salvo_lo_contado(
    marked: Any, catastro: list[Km], ign: list[Km]
) -> None:
    """CA2. Tras CA1, en toda unión por casi igualdad ningún punto de ningún origen queda a más de 10 m de lo publicado (unión más restos), salvo los restos contados en `restos_no_publicados`. El resto toca la feature unida: su línea empieza o acaba en la proyección del extremo de la unión sobre la línea del origen, y sus km lindan con los de la unión."""
    pub = axis_publication(catastro, ign)
    merged = _merged(catastro, ign)
    published = _published_shape(merged)
    notes = merged.union_notes
    assert notes is not None
    counted = notes.rests_not_published
    for origin in pub.content.items:
        assert isinstance(origin.zone, MultiLineGeometry)
        missing = uncovered_m(origin.zone, published)
        if counted == 0:
            assert missing == pytest.approx(0.0, abs=1e-6)
        else:
            assert missing < REST_MIN_LENGTH_M
    union = _union(merged)
    assert isinstance(union.placement, PublishedStretch)
    first, last = union.zone.lines[0][0], union.zone.lines[0][-1]  # type: ignore[union-attr]
    for rest in _rests(merged):
        placement = rest.placement
        assert isinstance(placement, PublishedStretch)
        line = rest.zone.lines[0]  # type: ignore[union-attr]
        if placement.km_end_m == union.placement.km_start_m:
            assert line[-1] == first
        else:
            assert placement.km_start_m == union.placement.km_end_m and line[0] == last


# --- CA3 -----------------------------------------------------------------------------------

SWEPT: tuple[str, ...] = ("28170", "28052", "28043")
"""Municipios del barrido. Los recuentos esperados (uniones casi iguales, restos publicados) se
leen del `.procedencia.json` publicado en `site/datos`, no de valores fijos: cambian cada vez que
se regenera el piloto (con @5 en 28052 son 7, no las 8 del diseño) (#1098)."""


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca3_barrido_del_piloto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. [integración] Barrido de `28043`, `28052` y `28170` con informe por unión, sin ids: longitud de cada origen, longitud no cubierta a más de 10 m y si sale como resto. Resultado esperado, medido en el diseño sobre `data/derived` con los orígenes reales:
    - 28170: un resto de 82 m de km antes del inicio de la unión (72 m a más de 10 m), que se publica. El hueco del límite deja de existir.
    - 28052: 10 grupos casi iguales, 8 unidos. Ninguna unión deja nada a más de 10 m: la mayor diferencia de km es de 10 m. **Se descartan las pérdidas de 139 y 339 m.** El único grupo con mucha diferencia (Hausdorff 161 m) no se une (ADR 0140 §2), así que se publican sus dos features y no se pierde nada.
    - 28043: 6 grupos casi iguales, 3 unidos, ninguno con nada a más de 10 m.

    También CA4 y CA7 con los datos reales: 28013 y 28180 salen idénticos a `site/datos` (geojson y `.procedencia.json`) y las uniones de los otros tres, byte a byte."""
    root = Path(os.environ.get("PASO_COMUN_930_RAIZ", ""))
    if not (root / "data" / "derived").is_dir():
        pytest.skip("sin PASO_COMUN_930_RAIZ (checkout principal con data/; pasada local)")
    seen: dict[str, list[tuple[ContrastGroup, DiscrepancyLayerPublication]]] = {}
    original = indicio_union.merge_contrast_sources

    def spy(
        publication: DiscrepancyLayerPublication,
        fps: Mapping[str, str],
        groups: Sequence[ContrastGroup] | None = None,
        rest_contexts: Any = None,
    ) -> indicio_union.UnionResult:
        result = original(publication, fps, groups, rest_contexts)
        for group in groups or ():
            seen.setdefault(publication.municipality_code, []).append((group, result.publication))
        return result

    monkeypatch.setattr(publish_module, "merge_contrast_sources", spy)
    codes = ("28013", "28043", "28052", "28170", "28180")
    out = tmp_path / "site"
    data = root / "data" / "derived"
    argv = ["publicar-discrepancias"]
    for code in codes:
        argv += ["--municipio", code]
    argv += [
        "--entrada", str(data / "discrepancias" / "publicable"),
        "--interno", str(data / "discrepancias" / "interno"),
        "--tramos", str(data / "tramos_indicio" / "interno"),
        "--zona-edificada", str(data / "zona_edificada" / "interno"),
        "--planeamiento-trozos", str(data / "planeamiento_trozos" / "interno"),
        "--red-ign-trozos", str(data / "red_ign_trozos" / "interno"),
        "--comparacion", str(data / "comparacion_indicios"),
        "--serie", str(data / "comparacion_serie_indicios"),
        "--capas", str(data),
        "--curated-historico", str(root / "curated" / "historico"),
        "--cache-historico", str(root / "data" / "raw" / "ign_planimetrias"),
        "--curated-vias", str(root / "curated" / "vias_pecuarias"),
        "--revisiones-indicios", str(root / "curated" / "indicios"),
        "--revisoras", str(root / "curated" / "candidatos" / "revisoras.json"),
        "--campo", str(root / "curated" / "campo"),
        "--cruces", str(tmp_path / "cruces"),
        "--retirados", str(tmp_path / "retirados"),
        "--salida", str(out),
        "--revisables", str(tmp_path / "revisables"),
    ]  # fmt: skip
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    assert int(args.func(args)) == 0
    capsys.readouterr()
    before = root / "site" / "datos" / "discrepancias"
    after = out / "discrepancias"
    report: list[str] = []
    for code in SWEPT:
        published = json.loads((before / f"{code}.geojson.procedencia.json").read_text("utf-8"))
        count = published["union_fuentes_contraste"]["recuento"]
        unions, rests = count["tramos_unidos_casi_iguales"], count["restos_publicados"]
        near = [(g, p) for g, p in seen.get(code, []) if not g.exact]
        merged = [(g, p) for g, p in near if any(i.union is not None and i.public_id ==
                  g.members[0].public_id for i in p.content.items)]  # fmt: skip
        assert len(merged) == unions, code
        published_rests = 0
        for n, (group, pub) in enumerate(merged, start=1):
            shape = _published_shape(pub)
            union = next(i for i in pub.content.items if i.public_id == group.members[0].public_id)
            own = [
                r for r in _rests(pub) if r.rest_of in (union.union.origins if union.union else ())
            ]
            published_rests += len(own)
            for origin in group.members:
                zone = origin.zone
                assert isinstance(zone, MultiLineGeometry)
                length = sum(
                    ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
                    for line in zone.lines
                    for a, b in zip(line, line[1:], strict=False)
                )
                before_m = uncovered_m(zone, union.zone)  # type: ignore[arg-type]
                after_m = uncovered_m(zone, shape)
                report.append(
                    f"{code} unión {n}: origen {length:.0f} m, a más de 10 m de la unión "
                    f"{before_m:.0f} m, tras los restos {after_m:.0f} m, restos {len(own)}"
                )
                assert after_m < REST_MIN_LENGTH_M
            for rest in own:
                placement = rest.placement
                assert isinstance(placement, PublishedStretch)
                report.append(f"{code} unión {n}: resto de {placement.length_m} m de km")
                if code == "28170":
                    assert 75 <= placement.length_m <= 90
        assert published_rests == rests, code
        sidecar = json.loads((after / f"{code}.geojson.procedencia.json").read_text("utf-8"))
        block = sidecar["union_fuentes_contraste"]
        assert block["metodo"] == UNION_SIDECAR_METHOD_V3 and set(block["recuento"]) == set(
            UNION_COUNT_KEYS_V3
        )
        assert block["recuento"]["restos_publicados"] == rests
        # CA4: las uniones de antes, byte a byte (la feature entera).
        old = json.loads((before / f"{code}.geojson").read_text("utf-8"))
        new = {
            f["id"]: f
            for f in json.loads((after / f"{code}.geojson").read_text("utf-8"))["features"]
        }
        for feature in old["features"]:
            if "union" in feature["properties"]:
                assert new.get(feature["id"]) == feature, code
    for code in ("28013", "28180"):
        for suffix in (".geojson", ".geojson.procedencia.json"):
            assert (after / f"{code}{suffix}").read_bytes() == (
                before / f"{code}{suffix}"
            ).read_bytes(), code
    print("\n".join(report))
    for line in report:
        assert not re.search(r"[0-9a-f]{16}|vp-", line)


# --- CA4 -----------------------------------------------------------------------------------


def _old(
    pub: DiscrepancyLayerPublication, monkeypatch: pytest.MonkeyPatch
) -> DiscrepancyLayerPublication:
    with monkeypatch.context() as patch:
        patch.setattr(indicio_union, "union_rests", lambda members: ())
        return merge_contrast_sources(pub, fingerprints(pub)).publication


def _features(pub: DiscrepancyLayerPublication, tmp_path: Path) -> dict[str, dict[str, Any]]:
    file = GeoJsonPublishedDiscrepancySink(tmp_path, REPO).render(pub)
    return {str(f.identifier): dict(f.properties) for f in file.features}


@pytest.mark.parametrize("split", [False, True])
def test_ca4_las_uniones_no_cambian_y_el_resto_tiene_id_propio(
    marked: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, split: bool
) -> None:
    """CA4. Las uniones existentes (id de tramo, id de indicio, `ids_anteriores`, geometría, km, huella y bloque `union`) no cambian byte a byte; 28013 y 28180 no cambian ni un byte, ni el geojson ni el `.procedencia.json`. El resto lleva un id `tramo_resto@1` estable (misma entrada, mismo id), que no es id anterior de ninguna feature, y sus `ids_anteriores` no repiten ninguno de la unión (ADR 0102 §6; `check_feature_ids` en verde). Test sintético con el indicio absorbido partido en varios tramos (sobrevive en otro tramo) y con él entero (no sobrevive) (lección de #759)."""
    ign: list[Km] = [(40, 300), (2000, 2300)] if split else [(40, 300)]
    pub = axis_publication([(100, 300)], ign)
    new = _merged([(100, 300)], ign)
    old = _old(pub, monkeypatch)
    union = _union(new)
    assert union == _union(old)
    new_features, old_features = _features(new, tmp_path / "n"), _features(old, tmp_path / "o")
    assert new_features[union.public_id] == old_features[union.public_id]
    new_items = reviewable_indicios(GeoJsonPublishedDiscrepancySink(tmp_path, REPO).render(new))
    old_items = reviewable_indicios(GeoJsonPublishedDiscrepancySink(tmp_path, REPO).render(old))
    fp = {i.tramo_id: indicio_fingerprint(i) for i in old_items}
    for item in new_items:
        if item.tramo_id in fp:
            assert indicio_fingerprint(item) == fp[item.tramo_id]
    (rest,) = _rests(new)
    assert rest.public_id == _rests(_merged([(100, 300)], ign))[0].public_id  # estable
    every_previous = {p for i in new.content.items for p in i.previous_ids}
    assert rest.public_id not in every_previous
    assert not set(rest.previous_ids) & {union.public_id, *union.previous_ids}
    (absorbed,) = [
        i for i in by_kind(pub, "ign_red_transporte") if i.public_id in union.previous_ids
    ]
    assert rest.previous_ids == ((absorbed.indicio_id,) if split else ())
    check_feature_ids(new.content.items)


def _exact_records() -> tuple[DiscrepancyRecord, ...]:
    return (record("ign_red_transporte"), record("catastro_vt"))


def test_ca4_sin_union_casi_igual_ni_un_byte(
    marked: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA4 (sintético de 28013 y 28180). Un municipio sin uniones casi iguales (solo exactas, o
    con candidatos casi iguales no unidos) sale con los mismos bytes que antes de #930."""
    for name, pub in (
        ("exacta", near_pair(straight(0, 200), straight(0, 200))),
        ("no_unida", near_pair(straight(0, 1000), straight(0, 1120))),
        ("lejos", axis_publication([(100, 300)], [(1000, 1200)])),
    ):
        new = merge_contrast_sources(pub, fingerprints(pub)).publication
        with monkeypatch.context() as patch:
            patch.setattr(indicio_union, "union_rests", lambda members: ())
            patch.setattr(indicio_union, "_no_axis_uncovered", lambda members: ())
            old = merge_contrast_sources(pub, fingerprints(pub)).publication
        assert new == old, name
        sink = GeoJsonPublishedDiscrepancySink(tmp_path / name, REPO)
        assert sink.layer_text(new) == sink.layer_text(old), name
        assert new.union_notes is None or not new.union_notes.rests_counted, name


# --- CA5 -----------------------------------------------------------------------------------


def _review_items(merged: DiscrepancyLayerPublication, tmp_path: Path) -> Any:
    return reviewable_indicios(GeoJsonPublishedDiscrepancySink(tmp_path, REPO).render(merged))


def test_ca5_un_rechazo_sobre_el_origen_retira_la_union_y_su_resto(
    marked: Any, tmp_path: Path
) -> None:
    """CA5. Un rechazo vigente sobre el origen absorbido (ADR 0133 §6) vale para su resto: el resto sale retirado como la unión (ADR 0153) y no vuelve al mapa sin marca. Una aprobación sobre el origen no pasa al resto (el resto queda sin revisión), salvo el conflicto de ADR 0133 §7, que se resuelve igual que en la unión. Tests: reconciliación, `importar-decisiones-indicios` (el mismo origen está en la unión y en su resto) y exportación del Worker (`escenarios-exportacion-union.mjs`, sin cambios en `api.js`). La medida real con `trasladar-revisiones` va en #933."""
    merged = _merged([(100, 300)], [(40, 300)])
    items = _review_items(merged, tmp_path)
    rest = next(i for i in items if "resto_union" in i.feature.properties)
    union = next(i for i in items if "union" in i.feature.properties)
    origin = rest.origins[1]
    assert origin in union.origins[1:]
    rejection = IndicioReview(
        origin.tramo_id, origin.indicio_id, "rejected", "revisora-a", AT, origin.fingerprint,
        "Visto en el terreno.",
    )  # fmt: skip
    state = reconcile_indicios(INE, items, IndicioReviewSet(reviews=(rejection,)))
    marks = {r.item.tramo_id: public_review_mark(r) for r in state.indicios}
    assert marks[rest.tramo_id] == "retirado" and marks[union.tramo_id] == "retirado"
    assert state.orphans == ()
    # Una aprobación sobre el origen no pasa: el resto queda sin revisión y con conflicto, como
    # la unión.
    approval = dataclasses.replace(rejection, status="approved", review_note=None)
    state = reconcile_indicios(INE, items, IndicioReviewSet(reviews=(approval,)))
    by_id = {r.item.tramo_id: r for r in state.indicios}
    for tramo in (rest.tramo_id, union.tramo_id):
        assert by_id[tramo].status != "approved"
        assert public_review_mark(by_id[tramo]) is None
        assert by_id[tramo].origin_conflict


def test_ca5_la_publicacion_retira_el_resto_con_el_rechazo(marked: Any, tmp_path: Path) -> None:
    """CA5 (ADR 0153). Con el rechazo vigente sobre el origen absorbido en `curated/`, el caso de
    uso retira la unión y su resto: ninguno sale al mapa sin marca."""
    first = _publish((100, 300), (40, 300))
    rest = _rests(first.publication)[0]
    assert rest.rest_of is not None
    origin = rest.rest_of
    rejection = IndicioReview(
        origin.tramo_id, origin.indicio_id, "rejected", "revisora-a", AT, origin.fingerprint,
        "Visto en el terreno.",
    )  # fmt: skip

    class _Reviews:
        def reviews(self, municipality_code: str) -> IndicioReviewSet:
            return IndicioReviewSet(reviews=(rejection,))

    records = first.records
    pair = _pair(INE, *records)
    file = _axis_file(pair[1], {"catastro_vt": (100, 300), "ign_red_transporte": (40, 300)})
    setup = _Setup([pair], stretches=FakeStretchSource({INE: file}), reviews=_Reviews())
    result = setup.use_case.execute([INE])
    assert result.failures == (), result.failures
    ((published,),) = setup.sink.calls
    shown = {i.public_id for i in published.content.items}
    withdrawn = {i.public_id for i in published.withdrawn_by_review}
    assert rest.public_id in withdrawn and _union(first.publication).public_id in withdrawn
    assert not shown & withdrawn


def test_ca5_importar_y_exportar_el_rechazo_del_origen(marked: Any, tmp_path: Path) -> None:
    """CA5. `importar-decisiones-indicios` guarda el rechazo del origen una sola vez (con el
    tramo y el indicio de origen) aunque el origen esté en la unión y en su resto; el Worker lo
    exporta con el índice unido que lleva las dos entradas con `origenes`."""
    merged = _merged([(100, 300)], [(40, 300)])
    file = GeoJsonPublishedDiscrepancySink(tmp_path, REPO).render(merged)
    items = reviewable_indicios(file)
    rest = next(i for i in items if "resto_union" in i.feature.properties)
    union = next(i for i in items if "union" in i.feature.properties)
    origin = rest.origins[1]
    argument = {
        "ine": INE,
        "unido": {"id": union.tramo_id, "sha": indicio_fingerprint(union)},
        "origenes": [{"id": o.tramo_id, "sha": o.fingerprint} for o in union.origins],
        "restos": [
            {
                "id": rest.tramo_id,
                "sha": indicio_fingerprint(rest),
                "origenes": [{"id": o.tramo_id, "sha": o.fingerprint} for o in rest.origins],
            }
        ],
        "decisiones": [[origin.tramo_id, origin.fingerprint, "rechazado", "revisora-a"]],
    }
    export = json.loads(
        run_node_script(WORKER / "test" / "escenarios-exportacion-union.mjs", json.dumps(argument))
    )
    assert [(d["tramo_id"], d["tramo_sha256"]) for d in export["decisiones"]] == [
        (origin.tramo_id, origin.fingerprint)
    ]
    assert export["resumen"]["no_exportados"]["fuera_del_indice"] == 0
    assert export["resumen"]["no_exportados"]["huella_caducada"] == 0
    # Importación con el fichero publicado que lleva la unión y el resto.
    pub_dir = tmp_path / "pub" / "discrepancias"
    pub_dir.mkdir(parents=True)
    GeoJsonPublishedDiscrepancySink(tmp_path / "pub", REPO).publish([merged])
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": [], "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )
    entry = tmp_path / "e.json"
    entry.write_text(json.dumps(export), encoding="utf-8")
    for policy in ("fallar", "informar"):
        curated = tmp_path / f"curated-{policy}"
        argv = [
            "importar-decisiones-indicios", "--municipio", INE, "--entrada", str(entry),
            "--curated", str(curated), "--publicado", str(tmp_path / "pub"),
            "--revisoras", str(tmp_path / "revisoras.json"), "--caducadas", policy,
        ]  # fmt: skip
        args: argparse.Namespace = cli._build_parser().parse_args(argv)
        assert int(args.func(args)) == 0
        written = json.loads((curated / INE / "revisiones" / "revisora-a.json").read_text("utf-8"))
        (saved,) = written["revisiones"]
        assert (saved["tramo"], saved["indicio"], saved["huella_sha256"]) == (
            origin.tramo_id,
            origin.indicio_id,
            origin.fingerprint,
        )


# --- CA6 -----------------------------------------------------------------------------------


def test_ca6_la_ficha_del_candidato_avisa_si_la_zona_sigue(tmp_path: Path) -> None:
    """CA6. Backoffice: la ficha del candidato muestra un texto fijo, sin valores, cuando la zona de algún registro de discrepancia del paquete supera en ≥ 10 m el tramo del candidato por algún extremo, medido a lo largo de la prolongación del primer o del último segmento. Test con una fixture del paquete, con un caso que supera el umbral y otro que no. El texto es interno: no sale a `site/`."""
    assert_node_tests_pass("^H930 CA6:", 2)
    text = "La zona de discrepancia de este registro sigue más allá del tramo del candidato."
    for path in (ROOT / "site").rglob("*"):
        if path.is_file() and path.suffix in {".js", ".html", ".json", ".css"}:
            assert text not in path.read_text("utf-8", errors="ignore"), path


# --- CA7 -----------------------------------------------------------------------------------


def _sidecar(pub: DiscrepancyLayerPublication, tmp_path: Path) -> dict[str, Any]:
    GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([pub])
    path = tmp_path / "discrepancias" / f"{pub.municipality_code}.geojson.procedencia.json"
    data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return data


def test_ca7_procedencia_3_con_union_casi_igual(marked: Any, tmp_path: Path) -> None:
    """CA7. El `.procedencia.json` de un municipio con alguna unión por casi igualdad lleva `union_fuentes_contraste` con `metodo: union_contraste@3`, la regla nueva y los recuentos de @2 más `restos_publicados` y `restos_no_publicados`. Un municipio sin uniones por casi igualdad (también uno con candidatos casi iguales no unidos, como 28013) no cambia ni un byte."""
    block = _sidecar(_merged([(100, 300)], [(40, 300)]), tmp_path / "a")["union_fuentes_contraste"]
    assert block["metodo"] == UNION_SIDECAR_METHOD_V3
    assert "Resto (ADR 0163)" in block["regla"]
    # El `.procedencia.json` se escribe con las claves ordenadas: se compara el conjunto.
    assert set(block["recuento"]) == {
        *UNION_COUNT_KEYS_V2,
        "restos_publicados",
        "restos_no_publicados",
    }
    assert (block["recuento"]["restos_publicados"], block["recuento"]["restos_no_publicados"]) == (
        1,
        0,
    )
    # Unión casi igual sin restos: también @3, con los recuentos a cero.
    zero = _sidecar(_merged([(100, 300)], [(92, 300)]), tmp_path / "b")["union_fuentes_contraste"]
    assert zero["metodo"] == UNION_SIDECAR_METHOD_V3
    assert (zero["recuento"]["restos_publicados"], zero["recuento"]["restos_no_publicados"]) == (
        0,
        0,
    )
    # Candidatos casi iguales no unidos: sigue @2 (y CA4 fija que no cambia ni un byte).
    pub = near_pair(straight(0, 1000), straight(0, 1120))
    not_merged = merge_contrast_sources(pub, fingerprints(pub)).publication
    assert not_merged.union_notes == UnionNotes(0, 0, 0, merged_near=0, near_not_merged=1)
    other = _sidecar(not_merged, tmp_path / "c")["union_fuentes_contraste"]
    assert other["metodo"] == "union_contraste@2"


# --- CA8 -----------------------------------------------------------------------------------


def test_ca8_sin_eje_no_se_une_antes_que_perder(marked: Any) -> None:
    """CA8. Los grupos casi iguales **sin eje** (`PublishedNoStretch`) no tienen km donde poner un resto. Si un origen absorbido deja ≥ 50 m a más de 10 m de lo publicado, el grupo no se une y se cuenta en `pares_casi_iguales_no_unidos`: sus dos features se publican como hoy. Si deja menos, se une como hoy y lo que sobresale a más de 10 m se cuenta en `restos_no_publicados`. En el piloto no hay ninguno (medido): nada cambia. Test sintético."""
    pub = near_pair(straight(0, 1000), straight(-70, 1000))
    assert uncovered_m(straight(-70, 1000), straight(0, 1000)) >= REST_MIN_LENGTH_M
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    assert result.content.items == pub.content.items
    assert result.union_notes == UnionNotes(0, 0, 0, merged_near=0, near_not_merged=1)
    pub = near_pair(straight(0, 1000), straight(-40, 1000))
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    (merged,) = result.content.items
    assert merged.union is not None and merged.union.near and merged.rest_of is None
    assert result.union_notes == UnionNotes(
        1, 1, 0, merged_near=1, near_not_merged=0, rests_published=0, rests_not_published=1
    )
    # Sin nada fuera: se une como hoy y no cuenta.
    pub = near_pair(straight(0, 1000), straight(5, 995, 3.0))
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    assert result.union_notes is not None and result.union_notes.rests_not_published == 0
    # Overlap mínimo de las pruebas: los pares de arriba son candidatos (ADR 0140 §1).
    assert (
        overlap_fraction(straight(-70, 1000), straight(0, 1000), NEAR_TOLERANCE_M, NEAR_STEP_M)
        > 0.8
    )


# --- CA9 -----------------------------------------------------------------------------------


def test_ca9_visor_gpx_kit_qfield_y_paquete_admiten_resto_union(
    marked: Any, tmp_path: Path
) -> None:
    """CA9. El visor, el GPX, el kit de campo y QField admiten `resto_union` y no lo exportan (como `union`). El paquete del backoffice lo quita de `propiedades` y el índice lleva `origenes` en la entrada del resto."""
    assert_site_node_tests_pass("H930 CA9", tmp_path / "node", minimum=2)
    allowed = kit_campo.ALLOWED_PROPERTIES["discrepancias"]  # el kit y QField (misma lista)
    assert "resto_union" in allowed and "union" in allowed
    assert "resto_union" in PACKAGE_EXCLUDED_KEYS
    merged = _merged([(100, 300)], [(40, 300)])
    file = GeoJsonPublishedDiscrepancySink(tmp_path, REPO).render(merged)
    items = reviewable_indicios(file)
    rest = next(i for i in items if "resto_union" in i.feature.properties)
    index = build_indicio_index(file, items)
    entries = index["indicios"]
    assert isinstance(entries, list)
    entry = next(e for e in entries if e["tramo_id"] == rest.tramo_id)
    assert entry["origenes"] == [
        {"tramo_id": o.tramo_id, "tramo_sha256": o.fingerprint} for o in rest.origins
    ]


# --- CA10 ----------------------------------------------------------------------------------


def test_ca10_dominio_solo_stdlib() -> None:
    """CA10. `uv run pytest` en los módulos tocados, `mypy`, `ruff`, `lint-imports` y los tests del Worker (`node --test` en `infra/revision-worker`) en verde; dominio solo stdlib."""
    source = (ROOT / "src" / "parcel_intel" / "domain" / "indicio_union_rest.py").read_text("utf-8")
    imports = re.findall(r"^(?:from|import) ([\w.]+)", source, re.MULTILINE)
    assert imports and all(
        name.startswith("parcel_intel.domain")
        or name.split(".")[0] in {"hashlib", "math", "collections", "dataclasses"}
        for name in imports
    ), imports
    assert "indicio_union import" not in source  # nunca importa el módulo que lo usa
