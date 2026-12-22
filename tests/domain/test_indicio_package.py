"""Huella, paquete, índice y barrera de los indicios publicados (historia #563)."""

import copy
from collections.abc import Callable
from pathlib import Path

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.domain.indicio_package import (
    ENTORNO_GRADOS,
    INDICIO_FINGERPRINT_METHOD,
    INDICIO_INDEX_FILE_NAME,
    INDICIO_PACKAGE_KEYS,
    PACKAGE_EXCLUDED_KEYS,
    REVIEW_OUTPUT_KEYS,
    InvalidIndicioError,
    PublishedIndicioFeature,
    PublishedIndicioFile,
    boxes_touch,
    build_indicio_index,
    build_indicio_package,
    expanded_box,
    index_indicio_package_problems,
    indicio_fingerprint,
    indicio_package_problems,
    parse_reviewable_indicio,
    reviewable_indicios,
)
from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INE,
    mutated,
    write_published,
)


def _file(tmp_path: Path, document: dict[str, object] | None = None) -> PublishedIndicioFile:
    write_published(tmp_path, document, with_vias=False)
    result = PublishedIndicioFileReader(tmp_path).read(INE)
    assert result is not None
    return result


def _sha(tmp_path: Path, document: dict[str, object], position: int = 0) -> str:
    return indicio_fingerprint(reviewable_indicios(_file(tmp_path, document))[position])


def test_ids_y_orden_del_fichero(tmp_path: Path) -> None:
    items = reviewable_indicios(_file(tmp_path))
    assert [i.tramo_id for i in items] == [ID_A, ID_B, ID_C, ID_D]
    assert items[2].stretch["estado"] == "sin_eje"
    assert items[1].stretch["muy_corto"] is True
    assert items[0].legal_status is not None and items[1].legal_status is None


def test_huella_de_referencia(tmp_path: Path) -> None:
    sha = _sha(tmp_path, mutated(["type"], "FeatureCollection"))
    assert len(sha) == 64
    assert sha == "6bd4fa8ef79b3e53a6f5e05996ed097ed3df74470f2431f36646f9b086db4720"
    assert INDICIO_FINGERPRINT_METHOD == "huella_indicio@1"


UNCHANGED = [
    (["features", 0, "properties", "texto"], "Otro texto aprobado distinto."),
    (["features", 0, "properties", "etiqueta"], "Otra etiqueta"),
    (["features", 0, "properties", "aviso"], "Otro aviso"),
    (["features", 0, "properties", "tramo", "rotulo"], "km 0,0–1,2 · otro rótulo"),
    (["features", 0, "properties", "tramo", "aviso"], "Otro aviso de km"),
    (["features", 0, "properties", "tramo", "longitud_m"], 1199),
    (["features", 0, "properties", "evidencia", 0, "url"], "https://otra.url/ejemplo"),
    (["features", 0, "properties", "evidencia", 0, "atribucion"], "Otra atribución"),
    (["features", 0, "properties", "evidencia", 0, "fecha_descarga"], "2030-01-01"),
    (["features", 0, "properties", "convergencia", "filas", 0, "texto"], "Otro texto"),
    (["features", 0, "properties", "convergencia", "filas", 0, "fecha_consulta"], "2030-01-01"),
    (
        ["features", 0, "properties", "imagenes_comparacion", "ventanas", 0, "imagenes", 0, "url"],
        "x",
    ),
    (["features", 0, "properties", "estado_juridico", 0, "texto"], "Otro texto jurídico"),
    (["features", 0, "properties", "estado_juridico", 0, "actos", 0, "url"], "https://x/y"),
    (["features", 0, "properties", "ids_anteriores"], ["0123456789abcdef"]),
    (["features", 0, "properties", "revision"], "doble"),
]

CHANGED = [
    (["features", 0, "geometry", "coordinates", 0, 0], -3.2),
    (["features", 0, "properties", "tramo", "km_inicio"], 0.1),
    (["features", 0, "properties", "tramo", "km_fin"], 1.3),
    (["features", 0, "properties", "tramo", "muy_corto"], True),
    (["features", 0, "properties", "tramo", "via"], "vp-2804399"),
    (["features", 0, "properties", "tipo"], "aparece"),
    (["features", 0, "properties", "confianza"], "alta"),
    (["features", 0, "properties", "criterio"], "otro_criterio v2"),
    (["features", 0, "properties", "evidencia", 0, "origen"], "Otro origen"),
    (["features", 0, "properties", "evidencia", 0, "papel"], "contraparte"),
    (["features", 0, "properties", "evidencia", 0, "anio"], "2001"),
    (["features", 0, "properties", "convergencia", "filas", 0, "valor"], "no_aparece"),
    (["features", 0, "properties", "estado_juridico", 0, "estado"], "clasificada"),
    (["features", 0, "properties", "estado_juridico", 0, "actos", 0, "fecha"], "2004-01-01"),
    (
        [
            "features",
            0,
            "properties",
            "imagenes_comparacion",
            "ventanas",
            0,
            "imagenes",
            1,
            "periodo",
        ],
        "2021",
    ),
    (
        [
            "features",
            0,
            "properties",
            "imagenes_comparacion",
            "ventanas",
            0,
            "imagenes",
            0,
            "franja",
        ],
        "1975",
    ),
    (["features", 0, "properties", "indicio"], "0000000000000001"),
]


@pytest.mark.parametrize(("path", "value"), UNCHANGED)
def test_la_huella_no_cambia(tmp_path: Path, path: list[str | int], value: object) -> None:
    base = _sha(tmp_path / "a", mutated(["type"], "FeatureCollection"))
    assert _sha(tmp_path / "b", mutated(path, value)) == base


@pytest.mark.parametrize(("path", "value"), CHANGED)
def test_la_huella_cambia(tmp_path: Path, path: list[str | int], value: object) -> None:
    base = _sha(tmp_path / "a", mutated(["type"], "FeatureCollection"))
    assert _sha(tmp_path / "b", mutated(path, value)) != base


def test_quitar_el_estado_juridico_cambia_la_huella(tmp_path: Path) -> None:
    document = mutated(["type"], "FeatureCollection")
    base = _sha(tmp_path / "a", document)
    stripped = copy.deepcopy(document)
    del stripped["features"][0]["properties"]["estado_juridico"]  # type: ignore[index]
    assert _sha(tmp_path / "b", stripped) != base


def _feature(**overrides: object) -> PublishedIndicioFeature:
    document = mutated(["type"], "FeatureCollection")
    raw = copy.deepcopy(document["features"][0])  # type: ignore[index]
    raw.update(overrides)
    return PublishedIndicioFeature(raw["id"], raw["geometry"], raw["properties"])


def test_parseo_con_motivos_fijos() -> None:
    with pytest.raises(InvalidIndicioError) as error:
        parse_reviewable_indicio(_feature(id="NO-ES-UN-ID"), INE, 3)
    assert "NO-ES-UN-ID" not in str(error.value)
    assert str(error.value).startswith("elemento 3:")
    properties = dict(_feature().properties)
    del properties["tramo"]
    with pytest.raises(InvalidIndicioError, match="falta el bloque tramo"):
        parse_reviewable_indicio(_feature(properties=properties), INE, 0)
    with pytest.raises(InvalidIndicioError, match="sin geometría"):
        parse_reviewable_indicio(_feature(geometry=None), INE, 0)


def test_id_repetido_falla(tmp_path: Path) -> None:
    document = mutated(["features", 1, "id"], ID_A)
    with pytest.raises(InvalidIndicioError, match="id repetido"):
        reviewable_indicios(_file(tmp_path, document))


def test_paquete_e_indice_pasan_la_barrera(tmp_path: Path) -> None:
    file = _file(tmp_path)
    items = reviewable_indicios(file)
    entorno = {"vias_pecuarias": {"estado": "sin_datos", "motivo": "capa sin publicar"}}
    entorno["camino_actual"] = entorno["vias_pecuarias"]
    package = build_indicio_package(file, items[0], entorno)
    assert indicio_package_problems(package, "paquete") == ()
    assert package["tramo_sha256"] == indicio_fingerprint(items[0])
    assert package["propiedades"] == dict(items[0].feature.properties)
    index = build_indicio_index(file, items)
    assert indicio_package_problems(index, "indice") == ()
    entries = index["indicios"]
    assert isinstance(entries, list)
    assert [e["tramo_id"] for e in entries] == [ID_A, ID_B, ID_C, ID_D]
    assert entries[2]["estado_tramo"] == "sin_eje" and entries[2]["km_inicio"] is None
    documents = {f"{i.tramo_id}.json": build_indicio_package(file, i, entorno) for i in items}
    assert index_indicio_package_problems(index, documents) == ()
    assert INDICIO_INDEX_FILE_NAME == "indice.json"


def _valid_package(tmp_path: Path) -> dict[str, object]:
    file = _file(tmp_path)
    block = {"estado": "sin_datos", "motivo": "capa sin publicar"}
    return build_indicio_package(
        file,
        reviewable_indicios(file)[0],
        {"vias_pecuarias": block, "camino_actual": block},
    )


def test_la_barrera_rechaza_sin_repetir_el_valor(tmp_path: Path) -> None:
    secret = "VALOR-SECRETO"
    cases: list[tuple[str, object]] = [
        ("record_id", secret),
        ("trail_id", secret),
        ("propietario_secreto", secret),
    ]
    for key, value in cases:
        package = _valid_package(tmp_path)
        package[key] = value
        problems = indicio_package_problems(package, "paquete")
        assert problems == (f"{key}: clave fuera de la lista blanca",)
        assert secret not in " ".join(problems)
    for text, motivo in [
        ("ti-0123456789abcdef", "id interno de tramo"),
        ("28043A00100005", "referencia catastral"),
        ("https://x/y?parcela=3", "localizador de parcela"),
        ("12345678Z", "DNI, NIE o NIF"),
        ("Es ilegal", "palabra vetada"),
    ]:
        package = _valid_package(tmp_path)
        package["nombre_municipio"] = text
        problems = indicio_package_problems(package, "paquete")
        assert any(motivo in p for p in problems), (text, problems)
        assert all(text not in p for p in problems)
    package = _valid_package(tmp_path)
    props = package["propiedades"]
    assert isinstance(props, dict)
    props["tramo"] = {**props["tramo"], "ti_interno": "x"}
    assert indicio_package_problems(package, "paquete") == (
        "propiedades.tramo.ti_interno: clave fuera de la lista blanca",
    )
    package = _valid_package(tmp_path)
    package["tramo_id"] = "ti-0123456789abcdef"
    assert any("tramo_id" in p for p in indicio_package_problems(package, "paquete"))
    package = _valid_package(tmp_path)
    package["esquema"] = "paquete@2"
    assert "esquema: no es el esquema esperado" in indicio_package_problems(package, "paquete")


def test_la_lista_blanca_de_propiedades_es_la_del_kit() -> None:
    schema = INDICIO_PACKAGE_KEYS["propiedades"]
    # `revision` y `campo` (#735) se admiten en el kit y no entran en el paquete (revisión ciega);
    # tampoco `union` (#759), que va al índice como `origenes`.
    assert set(schema) == set(ALLOWED_PROPERTIES["discrepancias"]) - PACKAGE_EXCLUDED_KEYS


def test_casacion_indice_paquetes(tmp_path: Path) -> None:
    file = _file(tmp_path)
    items = reviewable_indicios(file)
    block = {"estado": "sin_datos", "motivo": "x"}
    entorno = {"vias_pecuarias": block, "camino_actual": block}
    index = build_indicio_index(file, items)
    documents: dict[str, dict[str, object] | None] = {
        f"{i.tramo_id}.json": build_indicio_package(file, i, entorno) for i in items
    }
    documents["sobra.json"] = {"tramo_id": "x"}
    first = documents[f"{ID_A}.json"]
    assert first is not None
    first["tramo_sha256"] = "0" * 64
    del documents[f"{ID_B}.json"]
    problems = index_indicio_package_problems(index, documents)
    assert any("tramo_sha256: no casa" in p for p in problems)
    assert any("el fichero no existe" in p for p in problems)
    assert any("sobra.json: sobra" in p for p in problems)


def test_cajas() -> None:
    box = (0.0, 0.0, 1.0, 1.0)
    window = expanded_box(box)
    assert window == (-ENTORNO_GRADOS, -ENTORNO_GRADOS, 1 + ENTORNO_GRADOS, 1 + ENTORNO_GRADOS)
    assert boxes_touch(window, (1.002, 0.5, 2.0, 0.6))
    assert not boxes_touch(window, (1.004, 0.5, 2.0, 0.6))


_MARKS: dict[str, object] = {
    "revision": {"estado": "revisado", "texto": "Revisado a mano."},
    "campo": {
        "valor": "comprobado_en_campo",
        "mes": "2026-12",
        "texto": "Comprobado sobre el terreno, diciembre de 2026",
    },
    # Historia #825 (ADR 0145): la capa informativa sale de la revisión; fuera del paquete.
    "informativo": {
        "textos": ["Informativo: trazado desplazado respecto al oficial, transitable."]
    },
}


def _marked_document() -> dict[str, object]:
    document = mutated([], None) if False else mutated(["type"], "FeatureCollection")
    features = document["features"]
    assert isinstance(features, list)
    properties = features[0]["properties"]
    properties.update(copy.deepcopy(_MARKS))
    properties["imagenes_comparacion"]["aviso"] = "Aviso de revisado distinto."
    return document


def test_735_la_huella_no_cambia_con_revision_campo_ni_aviso_de_revisado(tmp_path: Path) -> None:
    plain = _sha(tmp_path, mutated(["type"], "FeatureCollection"))
    assert _sha(tmp_path, _marked_document()) == plain


def test_735_el_paquete_quita_revision_y_campo_y_la_barrera_los_veta(tmp_path: Path) -> None:
    file = _file(tmp_path, _marked_document())
    item = reviewable_indicios(file)[0]
    assert REVIEW_OUTPUT_KEYS <= set(item.feature.properties)
    block = {"estado": "sin_datos", "motivo": "capa sin publicar"}
    package = build_indicio_package(file, item, {"vias_pecuarias": block, "camino_actual": block})
    properties = package["propiedades"]
    assert isinstance(properties, dict)
    assert not REVIEW_OUTPUT_KEYS & set(properties)
    assert indicio_package_problems(package, "paquete") == ()
    properties.update(copy.deepcopy(_MARKS))
    problems = indicio_package_problems(package, "paquete")
    for key in sorted(REVIEW_OUTPUT_KEYS):
        assert f"propiedades.{key}: resultado de la revisión fuera del paquete" in problems


# --- Historia #759 (ADR 0133 §5, CA15): orígenes de un tramo unido ------------------------


def test_759_union_fuera_de_la_huella_del_paquete_y_en_el_indice(tmp_path: Path) -> None:
    from tests.union_support import (
        ABSORBED_ORIGIN_SHA,
        ABSORBED_TRAMO,
        KEPT_ORIGIN_SHA,
        united_document,
    )

    plain = reviewable_indicios(_file(tmp_path))
    file = _file(tmp_path, united_document())
    items = reviewable_indicios(file)
    united = next(i for i in items if i.tramo_id == ID_D)
    assert [o.tramo_id for o in united.origins] == [ID_D, ABSORBED_TRAMO]
    assert all(i.origins == () for i in items if i.tramo_id != ID_D)
    # `union` no entra en la huella (solo cambian los `ids_anteriores`, que tampoco entran).
    assert indicio_fingerprint(united) == indicio_fingerprint(plain[3])
    block = {"estado": "sin_datos", "motivo": "capa sin publicar"}
    package = build_indicio_package(file, united, {"vias_pecuarias": block, "camino_actual": block})
    properties = package["propiedades"]
    assert isinstance(properties, dict) and "union" not in properties
    assert indicio_package_problems(package, "paquete") == ()
    properties["union"] = {"metodo": "x"}
    assert "propiedades.union: clave fuera de la lista blanca" in indicio_package_problems(
        package, "paquete"
    )
    index = build_indicio_index(file, items)
    entries = index["indicios"]
    assert isinstance(entries, list)
    assert entries[3]["origenes"] == [
        {"tramo_id": ID_D, "tramo_sha256": KEPT_ORIGIN_SHA},
        {"tramo_id": ABSORBED_TRAMO, "tramo_sha256": ABSORBED_ORIGIN_SHA},
    ]
    assert all("origenes" not in e for e in entries[:3])
    assert indicio_package_problems(index, "indice") == ()
    entries[3]["origenes"][1]["tramo_sha256"] = "no-es-huella"
    assert indicio_package_problems(index, "indice") == (
        "indicios[3].origenes[1].tramo_sha256: no es un sha256 de 64 hexadecimales",
    )


def _drop_last(union: dict[str, list[dict[str, str]]]) -> None:
    union["origenes"].pop()


def _reverse(union: dict[str, list[dict[str, str]]]) -> None:
    union["origenes"].reverse()


def _bad_id(union: dict[str, list[dict[str, str]]]) -> None:
    union["origenes"][1]["tramo"] = "ti-x"


def _bad_sha(union: dict[str, list[dict[str, str]]]) -> None:
    union["origenes"][1]["huella_sha256"] = "ti-x"


def _repeated(union: dict[str, list[dict[str, str]]]) -> None:
    union["origenes"][1]["tramo"] = ID_D


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_drop_last, "menos de dos orígenes"),
        (_reverse, "primer origen no es el tramo"),
        (_bad_id, "origen 1 sin la forma de un id"),
        (_bad_sha, "origen 1 sin una huella"),
        (_repeated, "orígenes repetidos"),
    ],
)
def test_759_union_mal_formada_falla_con_motivo_fijo(
    tmp_path: Path, change: Callable[[dict[str, list[dict[str, str]]]], None], reason: str
) -> None:
    from tests.union_support import united_document

    document = united_document()
    features = document["features"]
    assert isinstance(features, list)
    change(features[3]["properties"]["union"])
    with pytest.raises(InvalidIndicioError, match=reason) as error:
        reviewable_indicios(_file(tmp_path, document))
    assert "ti-x" not in str(error.value)


# --- Historia #760: `centro` del índice e `imagenes_revision` del paquete --------------------


def _index_with(centre: object) -> dict[str, object]:
    import json
    from pathlib import Path

    path = Path("tests/fixtures/backoffice_indicios/paquetes/28043/indice.json")
    document: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    entries = document["indicios"]
    assert isinstance(entries, list)
    entries[0]["centro"] = centre
    return document


def test_760_centro_del_indice_valido_y_rangos() -> None:
    from parcel_intel.domain.indicio_package import indicio_package_problems

    assert indicio_package_problems(_index_with([-3.379, 40.1005]), "indice") == ()
    for bad in ([-3.0], [200.0, 40.0], ["a", 40.0]):
        problems = indicio_package_problems(_index_with(bad), "indice")
        assert any(p.startswith("indicios[0].centro") for p in problems)


def test_760_imagenes_revision_en_lista_blanca_y_metodo() -> None:
    import json
    from pathlib import Path

    from parcel_intel.domain.indicio_package import indicio_package_problems

    path = Path(
        "tests/fixtures/backoffice_indicios/paquetes_sin_ventana/28043/c3d4e5f607182930-2.json"
    )
    document = json.loads(path.read_text(encoding="utf-8"))
    assert indicio_package_problems(document, "paquete") == ()
    document["imagenes_revision"]["metodo"] = "otro@1"
    assert "imagenes_revision.metodo: no es el método esperado" in indicio_package_problems(
        document, "paquete"
    )
    document["imagenes_revision"]["extra"] = 1
    assert "imagenes_revision.extra: clave fuera de la lista blanca" in indicio_package_problems(
        document, "paquete"
    )


_AXIS_BLOCK = {"n": 1, "tipo": "ramal", "sale_de": 0, "km_empalme_m": 1234}


def test_905_el_eje_del_tramo_solo_cambia_la_huella_si_esta_presente(tmp_path: Path) -> None:
    """#905, CA7: el bloque `tramo.eje` es opcional; con él la huella cambia, y la barrera y el
    paquete lo admiten. Sin él, la huella de referencia no cambia."""
    path: list[str | int] = ["features", 0, "properties", "tramo", "eje"]
    base = _sha(tmp_path / "a", mutated(["type"], "FeatureCollection"))
    assert base == "6bd4fa8ef79b3e53a6f5e05996ed097ed3df74470f2431f36646f9b086db4720"
    branch = _sha(tmp_path / "b", mutated(path, _AXIS_BLOCK))
    assert branch != base
    other = _sha(tmp_path / "c", mutated(path, {**_AXIS_BLOCK, "n": 2}))
    assert other not in (base, branch)
    part = _sha(
        tmp_path / "d",
        mutated(path, {"n": 2, "tipo": "parte", "sale_de": None, "km_empalme_m": None}),
    )
    assert part not in (base, branch, other)
    file = _file(tmp_path / "e", mutated(path, _AXIS_BLOCK))
    item = reviewable_indicios(file)[0]
    entorno = {"vias_pecuarias": {"estado": "sin_datos", "motivo": "capa sin publicar"}}
    entorno["camino_actual"] = entorno["vias_pecuarias"]
    package = build_indicio_package(file, item, entorno)
    assert indicio_package_problems(package, "paquete") == ()
    properties = package["propiedades"]
    assert isinstance(properties, dict) and properties["tramo"]["eje"] == _AXIS_BLOCK


def test_905_un_eje_fuera_de_la_lista_blanca_se_rechaza(tmp_path: Path) -> None:
    file = _file(tmp_path, mutated(["features", 0, "properties", "tramo", "eje"], _AXIS_BLOCK))
    item = reviewable_indicios(file)[0]
    entorno = {"vias_pecuarias": {"estado": "sin_datos", "motivo": "capa sin publicar"}}
    entorno["camino_actual"] = entorno["vias_pecuarias"]
    package = build_indicio_package(file, item, entorno)
    properties = package["propiedades"]
    assert isinstance(properties, dict)
    properties["tramo"]["eje"] = {**_AXIS_BLOCK, "propietario": "x"}
    assert indicio_package_problems(package, "paquete") != ()
