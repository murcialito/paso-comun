"""`RepublishDecisionsUseCase` con dobles de sus ports (historia #831)."""

import json
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from parcel_intel.application.republish_decisions import RepublishDecisionsUseCase
from parcel_intel.domain.republication import (
    INDEX_PROVENANCE_PATH,
    PublicationInputManifest,
    PublishedChange,
    published_fingerprint,
    published_paths,
    required_input_members,
)
from parcel_intel.ports.republication import RehearsalOutcome
from tests.fixtures.publicacion_entrada.generar import INE, OTHER_INE, discrepancies, index

SHA = "a" * 64
COMMIT = "b" * 40


def raw(document: object) -> bytes:
    return json.dumps(document, sort_keys=True).encode()


def published(review: bool = False) -> dict[str, bytes | None]:
    return {
        f"discrepancias/{INE}.geojson": raw(discrepancies(review=review)),
        f"discrepancias/{INE}.geojson.procedencia.json": raw({"fuente": "x"}),
        "indice.json": raw(index()),
        INDEX_PROVENANCE_PATH: raw({"fecha_descarga": "2026-12-01"}),
    }


def manifest(code: str, files: Mapping[str, bytes | None]) -> PublicationInputManifest:
    members = tuple((m, SHA, 1) for m in sorted(required_input_members(code)))
    return PublicationInputManifest(
        code, COMMIT, date(2026, 12, 1), members, published_fingerprint(code, files)
    )


class Inputs:
    def __init__(
        self, manifests: dict[str, PublicationInputManifest], missing: tuple[str, ...] = ()
    ):
        self.manifests, self.missing = manifests, missing

    def manifest(self, municipality_code: str) -> PublicationInputManifest | None:
        return self.manifests.get(municipality_code)

    def missing_members(self, municipality_code: str) -> tuple[str, ...]:
        return self.missing


class Tree:
    def __init__(self, files: dict[str, bytes | None]) -> None:
        self.files, self.writes = dict(files), 0

    def read(self, relative_path: str) -> bytes | None:
        return self.files.get(relative_path)

    def write(self, changes: Sequence[PublishedChange]) -> None:
        self.writes += 1
        for change in changes:
            if change.after is None:
                self.files.pop(change.relative_path, None)
            else:
                self.files[change.relative_path] = change.after


class Rehearsal:
    def __init__(self, outcome: RehearsalOutcome) -> None:
        self.outcome, self.calls = outcome, 0

    def rehearse(
        self, municipality_code: str, current: Mapping[str, bytes | None]
    ) -> RehearsalOutcome:
        self.calls += 1
        return self.outcome


def run(
    outcome: RehearsalOutcome,
    *,
    tree: Tree | None = None,
    inputs: Inputs | None = None,
    codes: Sequence[str] = (INE,),
) -> tuple[Any, Tree, Rehearsal]:
    files = published()
    tree = tree or Tree(files)
    inputs = inputs or Inputs({INE: manifest(INE, files)})
    rehearsal = Rehearsal(outcome)
    return RepublishDecisionsUseCase(inputs, tree, rehearsal).execute(codes), tree, rehearsal


def test_republica_si_solo_cambia_la_revision() -> None:
    result, tree, _ = run(RehearsalOutcome(published(review=True)))
    item = result.municipalities[0]
    assert (item.status, item.files_written) == ("republicado", 1)
    assert (
        tree.files[f"discrepancias/{INE}.geojson"]
        == published(review=True)[f"discrepancias/{INE}.geojson"]
    )


def test_sin_diferencias_no_escribe() -> None:
    result, tree, _ = run(RehearsalOutcome(published()))
    assert result.municipalities[0].status == "sin_cambios"
    assert tree.writes == 0 and not result.failed


def test_entrada_ausente_e_incompleta_y_desactualizada() -> None:
    files = published()
    result, tree, rehearsal = run(RehearsalOutcome(files), inputs=Inputs({}))
    assert result.municipalities[0].reason == "entrada_ausente" and rehearsal.calls == 0
    result, *_ = run(RehearsalOutcome(files), inputs=Inputs({INE: manifest(INE, files)}, ("x",)))
    assert result.municipalities[0].reason == "entrada_incompleta"
    other = discrepancies()
    other["properties"] = {"capa": "discrepancias", "municipio": "otro"}  # #871: huella @2
    stale = manifest(INE, {**files, f"discrepancias/{INE}.geojson": raw(other)})
    result, _, rehearsal = run(RehearsalOutcome(files), inputs=Inputs({INE: stale}))
    assert result.municipalities[0].reason == "entrada_desactualizada" and rehearsal.calls == 0


def test_fallos_del_ensayo_y_de_la_guarda_no_escriben() -> None:
    for failure, reason in (("reloj", "reloj"), ("publicacion_fallida", "publicacion_fallida")):
        result, tree, _ = run(RehearsalOutcome({}, failure=failure))
        assert result.municipalities[0].reason == reason and tree.writes == 0
    changed = published()
    changed[f"discrepancias/{INE}.geojson.procedencia.json"] = raw(
        {"convergencia": {"fuentes": [{"fecha_consulta": "2030-01-01"}]}}
    )
    base = published()
    base[f"discrepancias/{INE}.geojson.procedencia.json"] = raw(
        {"convergencia": {"fuentes": [{"fecha_consulta": "2026-01-01"}]}}
    )
    tree = Tree(base)
    result, tree, _ = run(
        RehearsalOutcome(changed), tree=tree, inputs=Inputs({INE: manifest(INE, base)})
    )
    assert result.municipalities[0].reason == "fecha_consulta" and tree.writes == 0


def test_un_municipio_fallido_no_frena_al_otro() -> None:
    files = published()
    result, tree, _ = run(
        RehearsalOutcome(published(review=True)),
        inputs=Inputs({INE: manifest(INE, files)}),
        codes=(OTHER_INE, INE),
    )
    assert [m.status for m in result.municipalities] == ["fallo", "republicado"]
    assert result.failed and tree.writes == 1


def test_no_approved_borra_la_capa() -> None:
    files = published()
    files[f"candidatos/{INE}.geojson"] = raw(
        {"type": "FeatureCollection", "features": [], "properties": {}}
    )
    files[f"candidatos/{INE}.geojson.procedencia.json"] = raw({"fuente": "c"})
    after = {
        **files,
        f"candidatos/{INE}.geojson": None,
        f"candidatos/{INE}.geojson.procedencia.json": None,
    }
    after["indice.json"] = raw(index())
    tree = Tree(files)
    result, tree, _ = run(
        RehearsalOutcome(after, no_approved_candidates=True),
        tree=tree,
        inputs=Inputs({INE: manifest(INE, files)}),
    )
    assert result.municipalities[0].status == "republicado"
    assert f"candidatos/{INE}.geojson" not in tree.files
    assert set(published_paths(INE)) >= {f"candidatos/{INE}.geojson"}
