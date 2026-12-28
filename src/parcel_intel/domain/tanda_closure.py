"""Cierre de una tanda en revisión — historia #1080, hija 3 de #1077 (ADR 0179 §3, §4 y §5).

Pieza de dominio, sin ficheros ni red, que convierte el mapa de una tanda (`traslados_tanda@1`,
`domain/tanda_transfer.py`) y las decisiones exportadas del Worker en lo que `curated/` entiende:

- `tanda_closure_steps`: el mapa como **pasos** `traslado_revision@1` encadenados, desde el origen
  más profundo con decisión raíz hasta el destino. `transfer_problem` rechaza un destino repetido,
  así que una cadena de hasta 8 orígenes no cabe en un solo paso por origen.
- `closure_transfer_file`: el fichero de traslado de `curated/indicios/<ine>/traslados/`.
- `classify_tanda_decisions`: reparte las decisiones exportadas en directas, raíces y otras.
- `tanda_queue_open`: los recuentos que impiden cerrar la tanda (cola abierta).

Las copias que dan estos pasos coinciden con las de `copiasDeTanda` del Worker (lo fija un fixture
común, `tests/fixtures/tanda_closure/`, que leen un test de Python y otro del Worker). Los
mensajes de error son fijos: nunca repiten un id, una huella ni un valor.

Solo stdlib y `domain`.
"""

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.indicio_package import PublishedIndicioFeature, ReviewableIndicio
from parcel_intel.domain.review_transfer import ReviewTransfer, ReviewTransferFile

BAD_DOCUMENT: Final = "cierre de tanda: el documento de traslados no tiene la forma esperada"
UNKNOWN_ORIGIN: Final = (
    "cierre de tanda: una referencia de origen no está en los índices con esa huella"
)
UNKNOWN_TARGET: Final = "cierre de tanda: un destino no está en el índice desplegado con esa huella"
REPEATED_TARGET: Final = "cierre de tanda: un paso repite un destino"
BAD_SUMMARY: Final = "cierre de tanda: el resumen de la exportación no tiene la forma esperada"
UNKNOWN_REASON: Final = "cierre de tanda: motivo de cola desconocido"

QUEUE_BLOCKING_REASONS: Final[tuple[str, ...]] = (
    "dudoso",
    "una_sola_decision",
    "disputa_sin_desempate",
    "inconsistente",
)
"""Motivos por los que un elemento no sale en la exportación y la cola sigue abierta (ADR 0179
§5, 1c). Es el régimen vigente del Worker: `tanda_queue_open` los recibe como parámetro por si el
fundador exige otro umbral (nota en #1077)."""
QUEUE_INFORMATIVE_REASONS: Final[tuple[str, ...]] = ("fuera_del_indice", "huella_caducada")
"""Decisiones que no viajan (ADR 0175 §7): se informan por recuento y no bloquean."""


class InvalidTandaClosureError(ValueError):
    """El cierre de una tanda no puede construirse. Mensaje fijo, sin ids ni valores."""


@dataclass(frozen=True)
class TandaRef:
    """Una referencia de un paso: un tramo con su huella y el id público de su indicio."""

    tramo_id: str
    fingerprint: str
    indicio: str


def _mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise InvalidTandaClosureError(BAD_DOCUMENT)
    return value


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise InvalidTandaClosureError(BAD_DOCUMENT)
    return value


def _ref(value: object) -> tuple[str, str]:
    ref = _mapping(value)
    return _text(ref.get("tramo_id")), _text(ref.get("tramo_sha256"))


def _pairs(document: Mapping[str, object]) -> list[Mapping[str, object]]:
    raw = document.get("pares")
    if not isinstance(raw, list):
        raise InvalidTandaClosureError(BAD_DOCUMENT)
    return [_mapping(pair) for pair in raw]


def _overlap(pair: Mapping[str, object]) -> float:
    value = pair.get("solape")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidTandaClosureError(BAD_DOCUMENT)
    return float(value)


def _origin(indicios: Mapping[tuple[str, str], str], ref: tuple[str, str]) -> TandaRef:
    indicio = indicios.get(ref)
    if indicio is None:
        raise InvalidTandaClosureError(UNKNOWN_ORIGIN)
    return TandaRef(ref[0], ref[1], indicio)


def _target(targets: Mapping[str, tuple[str, str]], ref: tuple[str, str]) -> TandaRef:
    found = targets.get(ref[0])
    if found is None or found[0] != ref[1]:
        raise InvalidTandaClosureError(UNKNOWN_TARGET)
    return TandaRef(ref[0], ref[1], found[1])


def tanda_closure_steps(
    document: Mapping[str, object],
    roots: Collection[str],
    indicios: Mapping[tuple[str, str], str],
    targets: Mapping[str, tuple[str, str]],
) -> tuple[ReviewTransfer, ...]:
    """Los pasos `ok→…→o0→d` de cada par del mapa con alguna raíz, desde el origen más profundo
    con raíz (`ok`) hasta el destino, ordenados de más profundo a menos y, dentro de cada
    profundidad, por destino del paso. Un par sin raíces no escribe ningún paso.

    - `document`: `traslados_tanda@1` ya validado con `tanda_transfer_problems`. Los orígenes de
      un par van del más reciente al más antiguo.
    - `roots`: ids de origen con alguna decisión raíz exportada.
    - `indicios`: de (tramo_id, huella) de un despliegue anterior a su indicio. Cada origen del
      mapa tiene que estar con ese id y esa huella; si no, `InvalidTandaClosureError`.
    - `targets`: de tramo_id vigente a (huella, indicio) del índice desplegado.

    Cada origen intermedio es destino de un paso anterior, así que `transfer_problem` lo admite
    (con el índice desplegado como `present`)."""
    steps: list[tuple[int, ReviewTransfer]] = []
    for pair in _pairs(document):
        origins = pair.get("origenes")
        if not isinstance(origins, list):
            raise InvalidTandaClosureError(BAD_DOCUMENT)
        refs = [_ref(origin) for origin in origins]
        deepest = max((i for i, ref in enumerate(refs) if ref[0] in roots), default=None)
        if deepest is None:
            continue
        overlap = _overlap(pair)
        destination = _target(targets, _ref(pair.get("destino")))
        for depth in range(deepest, -1, -1):
            origin = _origin(indicios, refs[depth])
            target = _origin(indicios, refs[depth - 1]) if depth > 0 else destination
            steps.append(
                (
                    depth,
                    ReviewTransfer(
                        collection="indicios",
                        origin_id=origin.tramo_id,
                        origin_indicio=origin.indicio,
                        origin_fingerprint=origin.fingerprint,
                        target_id=target.tramo_id,
                        target_indicio=target.indicio,
                        target_fingerprint=target.fingerprint,
                        overlap=overlap,
                    ),
                )
            )
    steps.sort(key=lambda item: (-item[0], item[1].target_id))
    ordered = tuple(step for _, step in steps)
    if len({step.target_id for step in ordered}) != len(ordered):
        raise InvalidTandaClosureError(REPEATED_TARGET)
    return ordered


def closure_transfer_file(
    code: str,
    date: str,
    document: Mapping[str, object],
    steps: tuple[ReviewTransfer, ...],
) -> ReviewTransferFile:
    """El fichero de traslado de la colección `indicios` con los pasos: criterios y umbral del
    mapa, sin `commit`, sin candidatos anteriores y sin `sin_traslado` (las decisiones de esos
    tramos nunca llegaron a `curated/`)."""
    threshold = document.get("umbral")
    if isinstance(threshold, bool) or not isinstance(threshold, int | float):
        raise InvalidTandaClosureError(BAD_DOCUMENT)
    return ReviewTransferFile(
        collection="indicios",
        municipality_code=code,
        date=date,
        origin_criterion=_text(document.get("criterio_origen")),
        target_criterion=_text(document.get("criterio_destino")),
        threshold=float(threshold),
        commit=None,
        previous_candidates=None,
        transfers=steps,
        no_transfers=(),
    )


def _counts(summary: Mapping[str, object], reasons: Collection[str]) -> tuple[tuple[str, int], ...]:
    raw = summary.get("no_exportados")
    if not isinstance(raw, Mapping):
        raise InvalidTandaClosureError(BAD_SUMMARY)
    counts: list[tuple[str, int]] = []
    for reason in reasons:
        value = raw.get(reason, 0)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise InvalidTandaClosureError(BAD_SUMMARY)
        counts.append((reason, value))
    return tuple(counts)


def tanda_queue_open(
    summary: Mapping[str, object],
    blocking: Collection[str] = QUEUE_BLOCKING_REASONS,
) -> tuple[tuple[str, int], ...]:
    """Los recuentos de `summary["no_exportados"]` (el `resumen` de una exportación) para los
    motivos que bloquean, en el orden de `blocking` (por defecto `dudoso`, `una_sola_decision`,
    `disputa_sin_desempate` e `inconsistente`). La cola está abierta si cualquiera pasa de 0:
    `queue_is_open`. `blocking` deja el umbral como parámetro (régimen vigente del Worker)."""
    if any(reason not in QUEUE_BLOCKING_REASONS + QUEUE_INFORMATIVE_REASONS for reason in blocking):
        raise InvalidTandaClosureError(UNKNOWN_REASON)
    return _counts(summary, tuple(blocking))


def tanda_queue_informative(summary: Mapping[str, object]) -> tuple[tuple[str, int], ...]:
    """`fuera_del_indice` y `huella_caducada`: se informan aparte y no bloquean."""
    return _counts(summary, QUEUE_INFORMATIVE_REASONS)


def queue_is_open(counts: Iterable[tuple[str, int]]) -> bool:
    """`True` si algún recuento de `tanda_queue_open` pasa de 0."""
    return any(count > 0 for _, count in counts)


@dataclass(frozen=True)
class TandaClassification[R]:
    """Las decisiones exportadas repartidas, cada lista en el orden de entrada."""

    direct: tuple[R, ...]
    roots: tuple[R, ...]
    other: tuple[R, ...]


def classify_tanda_decisions[R](
    decisions: Iterable[R],
    document: Mapping[str, object],
    targets: Mapping[str, tuple[str, str]],
    ref: Callable[[R], tuple[str, str, bool]],
) -> TandaClassification[R]:
    """Reparte las decisiones exportadas. `ref` da (id, huella, ¿rechazo?) de cada una.

    - directa: su id y su huella son los del índice desplegado (`targets`);
    - raíz: su id es un origen del mapa y su huella la de su referencia, o es un rechazo con
      cualquier huella (un rechazo viaja siempre, ADR 0148 §3);
    - otra: el resto (se informa y no se escribe).

    Una decisión directa nunca cuenta como raíz, aunque su id sea también un origen del mapa
    (un origen con el mismo id que su destino y otra huella)."""
    origin_shas: dict[str, set[str]] = {}
    for pair in _pairs(document):
        origins = pair.get("origenes")
        if not isinstance(origins, list):
            raise InvalidTandaClosureError(BAD_DOCUMENT)
        for origin in origins:
            tramo_id, sha = _ref(origin)
            origin_shas.setdefault(tramo_id, set()).add(sha)
    direct: list[R] = []
    roots: list[R] = []
    other: list[R] = []
    for decision in decisions:
        tramo_id, fingerprint, rejected = ref(decision)
        found = targets.get(tramo_id)
        if found is not None and found[0] == fingerprint:
            direct.append(decision)
        elif tramo_id in origin_shas and (rejected or fingerprint in origin_shas[tramo_id]):
            roots.append(decision)
        else:
            other.append(decision)
    return TandaClassification(tuple(direct), tuple(roots), tuple(other))


def index_reviewable(
    municipality_code: str, tramo_id: str, indicio: str, previous_ids: Iterable[str] = ()
) -> ReviewableIndicio:
    """Un tramo del índice desplegado como `ReviewableIndicio` (#1081, ADR 0179 §5): solo lleva
    lo que `reconcile_indicios` y `reconcile_field_checks` leen sin calcular la huella (id,
    indicio e ids anteriores). Su huella no es calculable (no hay feature): se da aparte, con
    `fingerprints`, desde `tramo_sha256` del índice."""
    return ReviewableIndicio(
        municipality_code=municipality_code,
        tramo_id=tramo_id,
        indicio=indicio,
        lines=(),
        polygons=(),
        kind="",
        confidence="",
        criterion="",
        evidence=(),
        stretch={},
        convergence_method="",
        convergence_criterion="",
        convergence_rows=(),
        legal_status=None,
        images=(),
        feature=PublishedIndicioFeature(None, None, {"ids_anteriores": list(previous_ids)}),
    )
