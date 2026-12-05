"""Lector de `estado_juridico.json` (historia #390). Sin red; ficheros en `tmp_path`."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
from parcel_intel.domain.legal_status import BOPM_LICENSE, BulletinDisposition
from parcel_intel.domain.legal_width import BOE_REUSE_LICENSE
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import LegalStatusCatalogFileError
from tests.legal_status_support import acts, colmenar_document, document, write_statuses
from tests.legal_width_support import SENTINEL

Doc = dict[str, object]


def _dispositions(doc: Doc) -> list[dict[str, object]]:
    value = doc["disposiciones"]
    assert isinstance(value, list)
    return value


def _reject(tmp_path: Path, doc: Doc | str, code: str = "28180") -> str:
    path = tmp_path / code / "estado_juridico.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = doc if isinstance(doc, str) else json.dumps(doc, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(LegalStatusCatalogFileError) as info:
        CuratedLegalStatusCatalog(tmp_path).get_catalog(code)
    message = str(info.value)
    assert message.startswith(f"Fichero de estado jurídico no válido {path}: ")
    assert SENTINEL not in message
    return message


def test_fichero_ausente_es_none(tmp_path: Path) -> None:
    assert CuratedLegalStatusCatalog(tmp_path).get_catalog("28180") is None
    assert (
        CuratedLegalStatusCatalog(tmp_path).location("28180").endswith("28180/estado_juridico.json")
    )


def test_lee_el_documento_sintetico(tmp_path: Path) -> None:
    write_statuses(tmp_path, document())
    catalog = CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")
    assert catalog is not None
    assert [d.identifier for d in catalog.dispositions][:3] == [
        "BOCM-20100826-21",
        "BOCM-20120726-25",
        "BOCM-20130417-22",
    ]
    for disposition in catalog.dispositions:
        assert disposition.provenance.redistribution is Redistribution.INTERNAL_ONLY
        assert disposition.provenance.url == disposition.url
    asperillas = catalog.trails[2]
    assert asperillas.section_count == 2
    assert asperillas.acts[2].scope.sections == (2,)
    write_statuses(tmp_path, colmenar_document(), "28043")
    mesa = CuratedLegalStatusCatalog(tmp_path).get_catalog("28043")
    assert mesa is not None and mesa.trails[0].acts[0].date_precision == "mes"


def test_disposicion_boe_con_fecha_de_publicacion(tmp_path: Path) -> None:
    doc = document()
    _dispositions(doc).append(
        {
            "id": "BOE-A-2001-1",
            "boletin": "BOE",
            "url": "https://www.boe.es/buscar/doc.php?id=BOE-A-2001-1",
            "fecha_publicacion": "2001-01-02",
            "fecha_descarga": "2026-11-29",
            "licencia": BOE_REUSE_LICENSE,
        }
    )
    acts(doc, 0).append(
        {
            "tipo": "deslinde_inicio",
            "disposicion": "BOE-A-2001-1",
            "fecha": "2000-12-01",
            "alcance": "via_completa",
        }
    )
    write_statuses(tmp_path, doc)
    catalog = CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")
    assert catalog is not None
    last = catalog.dispositions[-1]
    assert isinstance(last, BulletinDisposition) and last.bulletin == "BOE"
    del _dispositions(doc)[-1]["fecha_publicacion"]
    assert "falta fecha_publicacion" in _reject(tmp_path, doc)


def _set(path: tuple[object, ...], value: object) -> Callable[[Doc], None]:
    def mutate(doc: Doc) -> None:
        target: object = doc
        for key in path[:-1]:
            target = target[key]  # type: ignore[index]
        target[path[-1]] = value  # type: ignore[index]

    return mutate


def _delete(path: tuple[object, ...]) -> Callable[[Doc], None]:
    def mutate(doc: Doc) -> None:
        target: object = doc
        for key in path[:-1]:
            target = target[key]  # type: ignore[index]
        del target[path[-1]]  # type: ignore[attr-defined]

    return mutate


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (_set(("municipio",), SENTINEL), "municipio no coincide"),
        (_set(("disposiciones", 0, "boletin"), SENTINEL), "disposición 1: boletin no reconocido"),
        (_set(("disposiciones", 0, "boletin"), "BOPM"), "disposición 1: boletin no casa"),
        (_set(("disposiciones", 0, "licencia"), SENTINEL), "disposición 1: licencia no es"),
        (_set(("disposiciones", 0, "url"), SENTINEL), "disposición 1: url no es el PDF"),
        (_set(("disposiciones", 0, "fecha_descarga"), SENTINEL), "fecha_descarga no es"),
        (_set(("disposiciones", 0, "fecha_publicacion"), "2010-08-26"), "1 claves desconocidas"),
        (_set(("disposiciones", 1), _dispositions(document())[0]), "disposición 2: id repetido"),
        (_set(("vias", 0, "nombre"), "Vereda  doble"), "vía 1: nombre lleva espacios"),
        (_set(("vias", 0, "numero_tramos"), 0), "vía 1: numero_tramos"),
        (_set(("vias", 0, "actos"), []), "vía 1: actos debe ser una lista no vacía"),
        (_set(("vias", 0, "actos", 1, "tipo"), SENTINEL), "vía 1, acto 2: tipo no reconocido"),
        (_set(("vias", 0, "actos", 1, "alcance"), SENTINEL), "vía 1, acto 2: alcance no"),
        (_set(("vias", 0, "actos", 1, "alcance"), [True]), "alcance debe ser una lista"),
        (_set(("vias", 0, "actos", 1, "alcance"), [1]), "un solo tramo"),
        (_set(("vias", 2, "actos", 2, "alcance"), [3]), "pasa de numero_tramos"),
        (_set(("vias", 0, "actos", 1, "fecha"), "2010-07"), "precisión de mes solo vale"),
        (_set(("vias", 0, "actos", 1, "fecha"), "2010-09-01"), "posterior a la de publicación"),
        (
            _set(("vias", 0, "actos", 1, "disposicion"), "BOCM-20000101-9"),
            "vía 1, acto 2: disposicion no está declarada",
        ),
        (_set(("vias", 0, "actos", 0, "disposicion"), SENTINEL), "vía 1, acto 1: disposicion"),
        (
            _set(("vias", 0, "actos", 0, "alcance"), "sin_tramo_asignado"),
            "vía 1, acto 1: una clasificación no admite",
        ),
        (_set(("vias", 0, "actos", 1, "tramo_descrito"), SENTINEL + "_x"), "caracteres fuera"),
        (_delete(("vias", 0, "actos", 1, "alcance")), "vía 1, acto 2: falta alcance"),
        (_delete(("disposiciones", 4)), "vía 3, acto 3: disposicion no está declarada"),
        (_set(("vias", 1, "nombre"), "Vereda del Cañuelo"), "mismo nombre normalizado"),
    ],
)
def test_rechazos_nombran_posicion_y_campo_sin_valor(
    tmp_path: Path, mutate: Callable[[Doc], None], expected: str
) -> None:
    doc = document()
    mutate(doc)
    assert expected in _reject(tmp_path, doc)


def test_disposicion_sin_citar_se_rechaza(tmp_path: Path) -> None:
    doc = document()
    extra = dict(_dispositions(doc)[0])
    extra["id"] = "BOCM-20100826-22"
    extra["url"] = "https://www.bocm.es/boletin/CM_Orden_BOCM/2010/08/26/BOCM-20100826-22.PDF"
    _dispositions(doc).append(extra)
    assert "disposición 6: ningún acto la cita" in _reject(tmp_path, doc)


def test_bopm_y_su_url(tmp_path: Path) -> None:
    doc = colmenar_document()
    _dispositions(doc)[0]["url"] = "https://example.invalid/" + SENTINEL
    assert "Biblioteca Digital" in _reject(tmp_path, doc, "28043")
    doc = colmenar_document()
    _dispositions(doc)[0]["licencia"] = BOPM_LICENSE + " "
    assert "licencia no es la del boletín" in _reject(tmp_path, doc, "28043")


def test_texto_no_json_ni_utf8_ni_catastral(tmp_path: Path) -> None:
    assert "no es JSON válido" in _reject(tmp_path, "{" + SENTINEL)
    assert "referencia catastral" in _reject(tmp_path, '{"x": "28043A01200034"}')
    path = tmp_path / "28180" / "estado_juridico.json"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(LegalStatusCatalogFileError, match="no es UTF-8"):
        CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")


def test_codigo_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        CuratedLegalStatusCatalog(tmp_path).get_catalog("../x")
