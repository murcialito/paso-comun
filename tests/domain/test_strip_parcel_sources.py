"""Dominio de la lectura por tramo de las señales de franja (historia #467)."""

import dataclasses
import itertools
import json
import typing
from datetime import date

import pytest

from parcel_intel.domain import strip_parcel_sources as sps
from parcel_intel.domain.convergence import (
    CONVERGENCE_TITLE,
    CONVERGENCE_WARNING,
    VALUE_TEXT,
)
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import BANNED_WORDS, CATASTRO_ATTRIBUTION
from parcel_intel.domain.strip_parcel_sources import (
    PieceSignal,
    PieceStripSources,
    SourceReading,
    SourceValue,
    StripSectionNotPublishableError,
    StripSourcesMismatchError,
    TramoStripSources,
    coincidence_of,
    compute_strip_parcels_text_hash,
    discrepancy_livestock_piece_ids,
    public_strip_parcel_section,
    public_strip_parcel_section_properties,
    reading_from_signal,
)
from tests.strip_sources_support import (
    CATASTRO_PROVENANCE,
    OLDER_CATASTRO_PROVENANCE,
    SIGPAC_PROVENANCE,
    catastro_file,
    discrepancy,
    signal,
    sigpac_file,
)

VALUES: tuple[SourceValue, ...] = ("indicio", "sin_indicio", "no_evaluable", "sin_cobertura")


def reading(value: SourceValue) -> SourceReading:
    return SourceReading(value, "media" if value == "indicio" else None, None, None)


def tramo(
    *pieces: PieceStripSources, provenance: tuple[Provenance, ...] | None = None
) -> TramoStripSources:
    return TramoStripSources(
        "t1",
        pieces,
        (CATASTRO_PROVENANCE,) if provenance is None else provenance,
        (SIGPAC_PROVENANCE,),
        "parcela_en_franja@1",
        "ocupacion_franja_sigpac@1",
    )


def piece_of(piece_id: str, catastro: SourceValue, sigpac: SourceValue) -> PieceStripSources:
    return PieceStripSources(piece_id, "C", f"Vía {piece_id}", reading(catastro), reading(sigpac))


EXPECTED = {
    ("indicio", "indicio"): "convergente",
    ("indicio", "sin_indicio"): "solo_catastro",
    ("sin_indicio", "indicio"): "solo_sigpac",
    ("sin_indicio", "sin_indicio"): "ninguna",
}


@pytest.mark.parametrize(("c", "s"), list(itertools.product(VALUES, VALUES)))
def test_tabla_de_verdad_de_coincidencia(c: SourceValue, s: SourceValue) -> None:
    assert coincidence_of(reading(c), reading(s)) == EXPECTED.get((c, s), "no_comparable")
    assert piece_of("A", c, s).coincidence == EXPECTED.get((c, s), "no_comparable")


def test_tramo_convergente_si_alguna_pieza_lo_es() -> None:
    both = tramo(piece_of("A", "indicio", "indicio"), piece_of("B", "indicio", "sin_indicio"))
    assert [p.coincidence for p in both.pieces] == ["convergente", "solo_catastro"]
    assert both.convergent
    assert not tramo(piece_of("B", "indicio", "sin_indicio")).convergent


def test_tramo_exige_piezas_ordenadas_y_no_vacias() -> None:
    with pytest.raises(ValueError):
        tramo()
    with pytest.raises(ValueError):
        tramo(piece_of("B", "indicio", "indicio"), piece_of("A", "indicio", "indicio"))
    with pytest.raises(ValueError):
        tramo(piece_of("A", "indicio", "indicio"), piece_of("A", "indicio", "indicio"))


# --- reading_from_signal -------------------------------------------------------------------
def test_sin_fichero_es_sin_cobertura_con_el_motivo_dado() -> None:
    result = reading_from_signal(None, None, "motivo fijo")
    assert (result.value, result.reason, result.fraction) == ("sin_cobertura", "motivo fijo", None)


def test_fichero_completo_sin_la_pieza_es_un_desajuste() -> None:
    with pytest.raises(StripSourcesMismatchError):
        reading_from_signal(None, catastro_file(signal("A")), "x")


def test_fichero_de_indicios_sin_la_pieza_es_sin_indicio() -> None:
    result = reading_from_signal(None, sigpac_file(signal("A")), "x")
    assert result.value == "sin_indicio"
    assert result.reason == sps.REASON_NOT_AN_INDICIO


def test_sin_datos_no_copia_el_motivo_del_fichero() -> None:
    file = catastro_file(signal("A", "sin_datos"))
    result = reading_from_signal(file.pieces[0], file, "x")
    assert (result.value, result.reason) == ("sin_cobertura", sps.REASON_NO_DATA)


def test_no_evaluable_con_motivo_fijo() -> None:
    file = catastro_file(signal("A", "no_evaluable"))
    result = reading_from_signal(file.pieces[0], file, "x")
    assert (result.value, result.reason) == ("no_evaluable", sps.REASON_NOT_EVALUABLE)


def test_indicio_y_sin_indicio_tal_cual() -> None:
    file = catastro_file(
        signal("A", confidence="alta", fraction=0.7), signal("B", "sin_indicio", fraction=0.05)
    )
    a = reading_from_signal(file.pieces[0], file, "x")
    b = reading_from_signal(file.pieces[1], file, "x")
    assert (a.value, a.confidence, a.fraction, a.reason) == ("indicio", "alta", 0.7, None)
    assert (b.value, b.confidence, b.fraction, b.reason) == ("sin_indicio", None, 0.05, None)


# --- contratos de las entidades de entrada ------------------------------------------------
@pytest.mark.parametrize(
    "kwargs",
    [
        {"outcome": "otro"},
        {"outcome": "sin_indicio", "confidence": "alta"},
        {"outcome": "indicio", "confidence": "enorme"},
        {"outcome": "no_evaluable", "confidence": None, "fraction": 0.3},
        {"outcome": "indicio", "fraction": 1.5},
        {"outcome": "indicio", "fraction": -0.1},
        {"outcome": "indicio", "fraction": float("nan")},
        {"outcome": "indicio", "fraction": float("inf")},
    ],
)
def test_pieza_de_senal_invalida(kwargs: dict[str, typing.Any]) -> None:
    base: dict[str, typing.Any] = {
        "piece_id": "A",
        "trail_code": "A",
        "name": "n",
        "outcome": "indicio",
        "confidence": None,
        "fraction": None,
    }
    with pytest.raises(ValueError):
        PieceSignal(**{**base, **kwargs})


def test_fichero_de_senal_invalido() -> None:
    with pytest.raises(ValueError):
        catastro_file(signal("A"), signal("A"))
    with pytest.raises(ValueError):
        sigpac_file(signal("A", "sin_indicio"))
    public = Provenance(
        "x", "https://example.invalid", date(2026, 1, 1), None, Redistribution.PUBLIC
    )
    with pytest.raises(ValueError):
        catastro_file(signal("A"), provenance=(public,))


# --- discrepancy_livestock_piece_ids ------------------------------------------------------
def test_ids_de_vias_pecuarias_de_una_discrepancia() -> None:
    ids = discrepancy_livestock_piece_ids(
        [
            discrepancy("via_pecuaria_oficial", "VP-2", "ign_red_transporte", ("X-1",)),
            discrepancy("catastro_vt", "9000", "via_pecuaria_oficial", ("VP-3", "VP-1", "VP-3")),
            discrepancy("via_pecuaria_oficial", "VP-1", "via_pecuaria_oficial", ("VP-2",)),
        ]
    )
    assert ids == ("VP-1", "VP-2", "VP-3")
    assert discrepancy_livestock_piece_ids([]) == ()


# --- sección pública ----------------------------------------------------------------------
def test_ca1_seccion_con_indicio() -> None:
    section = public_strip_parcel_section(
        tramo(
            piece_of("A", "indicio", "sin_indicio"),
            provenance=(CATASTRO_PROVENANCE, OLDER_CATASTRO_PROVENANCE),
        )
    )
    assert section is not None
    properties = public_strip_parcel_section_properties(section)
    assert properties == {
        "titulo": "Qué fuentes muestran parcelas dentro de la franja",
        "valor": "indicio",
        "texto": (
            "Según Catastro, parte de la franja de este tramo cae en parcelas que no "
            "figuran como camino. Indicio a verificar, no es un dictamen"
        ),
        "cita": "Dirección General del Catastro, 04/03/2026",
        "atribucion": CATASTRO_ATTRIBUTION,
        "aviso": CONVERGENCE_WARNING,
        "metodo": "fuentes_parcelas_franja@1",
    }


def test_sin_indicio_ni_no_evaluable_no_hay_seccion() -> None:
    assert public_strip_parcel_section(tramo(piece_of("A", "sin_indicio", "indicio"))) is None
    assert public_strip_parcel_section(tramo(piece_of("A", "no_evaluable", "indicio"))) is None


def test_ca3_sin_cobertura() -> None:
    section = public_strip_parcel_section(
        tramo(piece_of("A", "sin_cobertura", "sin_cobertura"), provenance=())
    )
    assert section is not None
    properties = public_strip_parcel_section_properties(section)
    assert properties["valor"] == "sin_cobertura"
    assert properties["texto"] == VALUE_TEXT["sin_cobertura"] == "Sin cobertura"
    assert properties["cita"] is None and properties["atribucion"] is None


def test_un_indicio_gana_a_una_pieza_sin_cobertura() -> None:
    section = public_strip_parcel_section(
        tramo(piece_of("A", "sin_cobertura", "indicio"), piece_of("B", "indicio", "indicio"))
    )
    assert section is not None and section.value == "indicio"


def test_indicio_sin_procedencia_no_se_publica() -> None:
    with pytest.raises(StripSectionNotPublishableError):
        public_strip_parcel_section(tramo(piece_of("A", "indicio", "indicio"), provenance=()))


def test_ca4_la_seccion_no_depende_de_sigpac() -> None:
    base = tramo(piece_of("A", "indicio", "indicio"))
    other = tramo(piece_of("A", "indicio", "sin_cobertura"))
    third = dataclasses.replace(other, sigpac_provenance=(), sigpac_method=None)
    texts = {
        json.dumps(
            public_strip_parcel_section_properties(section), sort_keys=True, ensure_ascii=False
        )
        for t in (base, other, third)
        if (section := public_strip_parcel_section(t)) is not None
    }
    assert len(texts) == 1


def _type_names(annotation: object, seen: set[type]) -> set[str]:
    names: set[str] = set()
    for arg in typing.get_args(annotation) or (annotation,):
        if dataclasses.is_dataclass(arg) and isinstance(arg, type) and arg not in seen:
            seen.add(arg)
            names |= _class_names(arg, seen)
        elif typing.get_args(arg):
            names |= _type_names(arg, seen)
    return names


def _class_names(cls: type, seen: set[type]) -> set[str]:
    names = {cls.__name__}
    hints = typing.get_type_hints(cls)
    for field in dataclasses.fields(cls):
        names.add(field.name)
        names |= _type_names(hints[field.name], seen)
    return names


FORBIDDEN_FIELD_PARTS = ("geometry", "ring", "use", "enclosure", "recinto", "reference", "owner")


def test_ca2_ninguna_entidad_de_lectura_lleva_geometria_usos_ni_referencias() -> None:
    names: set[str] = set()
    for cls in (
        SourceReading,
        PieceStripSources,
        TramoStripSources,
        PieceSignal,
        sps.StripSignalFile,
    ):
        names |= _class_names(cls, {cls})
    lowered = {name.lower() for name in names}
    for part in FORBIDDEN_FIELD_PARTS:
        assert not [n for n in lowered if part in n.split("_")], part
    assert "usos" not in lowered and "geometry" not in lowered


def test_ca4_la_entidad_publica_no_tiene_campos_de_sigpac() -> None:
    fields = {f.name for f in dataclasses.fields(sps.PublicStripParcelSection)}
    assert fields == {"title", "value", "text", "citation", "attribution", "warning", "method"}
    assert not any("sigpac" in name or "enclosure" in name for name in fields)


def test_ca4_ninguna_cadena_publica_lleva_terminos_vetados() -> None:
    for tr in (
        tramo(piece_of("A", "indicio", "indicio")),
        tramo(piece_of("A", "sin_cobertura", "indicio"), provenance=()),
    ):
        section = public_strip_parcel_section(tr)
        assert section is not None
        text = json.dumps(public_strip_parcel_section_properties(section), ensure_ascii=False)
        folded = text.casefold()
        assert "sigpac" not in folded and "recinto" not in folded
        for word in (*BANNED_WORDS, *OWNERSHIP_TERMS):
            assert word.casefold() not in folded, word


def test_la_seccion_rechaza_un_texto_cambiado() -> None:
    section = public_strip_parcel_section(tramo(piece_of("A", "indicio", "indicio")))
    assert section is not None
    for change in (
        {"text": "Hay una invasión de la franja"},
        {"citation": "Dirección General del Catastro, 4/3/2026"},
        {"citation": None},
        {"attribution": "otra"},
        {"value": "sin_indicio"},
        {"title": "otro"},
        {"warning": "otro"},
        {"method": "otro@1"},
    ):
        with pytest.raises(StripSectionNotPublishableError):
            dataclasses.replace(section, **change)
    cobertura = public_strip_parcel_section(
        tramo(piece_of("A", "sin_cobertura", "indicio"), provenance=())
    )
    assert cobertura is not None
    with pytest.raises(StripSectionNotPublishableError):
        dataclasses.replace(cobertura, citation="Dirección General del Catastro, 04/03/2026")
    with pytest.raises(StripSectionNotPublishableError):
        dataclasses.replace(cobertura, text="SIGPAC")


def test_ca5_la_tabla_de_convergencia_sigue_validada() -> None:
    from parcel_intel.domain import convergence

    assert (
        convergence.compute_convergence_text_hash()
        == convergence.CONVERGENCE_TEXT_VALIDATION.text_hash
    )
    assert (convergence.CONVERGENCE_METHOD.identifier, convergence.CONVERGENCE_METHOD.version) == (
        "convergencia_fuentes",
        2,
    )
    assert sps.STRIP_PARCELS_TITLE != CONVERGENCE_TITLE


def test_ca11_huella_del_texto_aprobado() -> None:
    validation = sps.STRIP_PARCELS_TEXT_VALIDATION
    assert compute_strip_parcels_text_hash() == validation.text_hash
    assert validation.validated_by_founder == date(2026, 12, 1)
    assert validation.validation_url == (
        "https://github.com/murcialito/paso-comun/issues/445#issuecomment-7302917477"
    )
    assert sps.STRIP_PARCELS_TITLE == "Qué fuentes muestran parcelas dentro de la franja"
    assert sps.CATASTRO_STRIP_PARCEL_TEXT.endswith("no es un dictamen")


def test_seccion_de_pieza_usa_la_fecha_mas_antigua_y_exige_procedencia() -> None:
    """#446: misma sección y cita que la de un tramo; sin procedencia no se construye."""
    old = Provenance("Catastro", "https://example.invalid/a", date(2026, 11, 3))
    new = Provenance("Catastro", "https://example.invalid/b", date(2026, 12, 1))
    section = sps.public_strip_parcel_section_for_piece((new, old))
    assert section.value == "indicio"
    assert section.citation == "Dirección General del Catastro, 03/11/2026"
    assert section.text == sps.CATASTRO_STRIP_PARCEL_TEXT
    assert sps.strip_parcels_texts_approved()
    with pytest.raises(sps.StripSectionNotPublishableError):
        sps.public_strip_parcel_section_for_piece(())
