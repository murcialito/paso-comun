"""Ayudas de los tests del cierre de tanda (#1080): lee el fixture común con el Worker y arma
las revisiones raíz y las copias en la forma comparable."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from parcel_intel.domain.field_check import FieldCheck, FieldCheckSet, transferred_field_checks
from parcel_intel.domain.indicio_review import (
    IndicioReview,
    IndicioReviewSet,
    transferred_indicio_reviews,
)
from parcel_intel.domain.review_transfer import ReviewTransfer
from parcel_intel.domain.tanda_closure import tanda_closure_steps

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "tanda_closure" / "equivalencia.json"


@dataclass(frozen=True)
class Fixture:
    data: dict[str, Any]

    @property
    def document(self) -> dict[str, object]:
        return cast(dict[str, object], self.data["mapa"])

    @property
    def pairs(self) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], self.data["mapa"]["pares"])

    @property
    def targets(self) -> dict[str, tuple[str, str]]:
        return {t["tramo_id"]: (t["tramo_sha256"], t["indicio"]) for t in self.data["indice"]}

    @property
    def indicios(self) -> dict[tuple[str, str], str]:
        return {(t["tramo_id"], t["tramo_sha256"]): t["indicio"] for t in self.data["anteriores"]}

    @property
    def root_keys(self) -> set[str]:
        return set(self.data["esperado"]["raices"])


def load_fixture() -> Fixture:
    return Fixture(json.loads(FIXTURE_PATH.read_text(encoding="utf-8")))


def _when(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def root_reviews(fx: Fixture) -> tuple[IndicioReview, ...]:
    """Las decisiones R2 que el Worker emite como raíces (`esperado.raices`)."""
    reviews: list[IndicioReview] = []
    for d in fx.data["decisiones"]:
        if f"{d['id']}|{d['persona']}|{d['decidido_en']}" not in fx.root_keys:
            continue
        indicio = _indicio_of(fx, d["id"], d["sha"])
        rejected = d["decision"] == "rechazado"
        reviews.append(
            IndicioReview(
                tramo_id=d["id"],
                indicio=indicio,
                status="rejected" if rejected else "approved",
                reviewed_by=d["persona"],
                reviewed_at=_when(d["decidido_en"]),
                indicio_sha256=d["sha"],
                review_note="Motivo de la revisión, sin más." if rejected else None,
            )
        )
    return tuple(reviews)


def _indicio_of(fx: Fixture, tramo_id: str, sha: str) -> str:
    known = fx.indicios.get((tramo_id, sha))
    if known is not None:
        return known
    # Un rechazo con otra huella: el indicio del id (el único conocido).
    for (other_id, _), indicio in fx.indicios.items():
        if other_id == tramo_id:
            return indicio
    raise AssertionError("fixture sin indicio")


def root_checks(fx: Fixture) -> tuple[FieldCheck, ...]:
    checks: list[FieldCheck] = []
    for n, c in enumerate(fx.data["campo"], start=1):
        if f"campo|indicios|{c['id']}|{c['persona']}|{c['registrado_en']}" not in fx.root_keys:
            continue
        checks.append(
            FieldCheck(
                collection="indicios",
                element_id=c["id"],
                result=c["resultado"],
                month=c["mes"],
                fingerprint=c["sha"],
                checked_by=c["persona"],
                registered_at=_when(c["registrado_en"]),
                record_id=f"{n:016x}",
                indicio=_indicio_of(fx, c["id"], c["sha"]),
            )
        )
    return tuple(checks)


def closure_steps(fx: Fixture) -> tuple[ReviewTransfer, ...]:
    roots = {r.tramo_id for r in root_reviews(fx)} | {c.element_id for c in root_checks(fx)}
    return tanda_closure_steps(fx.document, roots, fx.indicios, fx.targets)


def decision_copies(fx: Fixture) -> list[dict[str, object]]:
    steps = closure_steps(fx)
    found = transferred_indicio_reviews(IndicioReviewSet(reviews=root_reviews(fx), transfers=steps))
    return sorted(
        (
            {
                "destino": target,
                "persona": copy.reviewed_by,
                "decision": "aprobado" if copy.status == "approved" else "rechazado",
                "sha": copy.indicio_sha256,
                "origen_id": root.tramo_id,
                "origen_sha": root.indicio_sha256 if root.status == "approved" else None,
                "instante": root.reviewed_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            for target, pairs in found.items()
            if target in fx.targets
            for copy, root in pairs
        ),
        key=lambda item: json.dumps(item, sort_keys=True),
    )


def field_copies(fx: Fixture) -> list[dict[str, object]]:
    steps = closure_steps(fx)
    found = transferred_field_checks(FieldCheckSet(checks=root_checks(fx), transfers=steps))
    return sorted(
        (
            {
                "destino": target,
                "persona": copy.checked_by,
                "resultado": copy.result,
                "sha": copy.fingerprint,
                "origen_id": root.element_id,
                "origen_sha": root.fingerprint,
                "instante": root.registered_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "mes": copy.month,
            }
            for (_, target), pairs in found.items()
            if target in fx.targets
            for copy, root in pairs
        ),
        key=lambda item: json.dumps(item, sort_keys=True),
    )


def expected(fx: Fixture, key: str) -> list[dict[str, object]]:
    return sorted(fx.data["esperado"][key], key=lambda item: json.dumps(item, sort_keys=True))
