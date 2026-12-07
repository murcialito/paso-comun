"""Tests unitarios de la sección de fotogramas históricos del dossier (historia #628)."""

import dataclasses
import hashlib
from datetime import date
from typing import Any

import pytest

from parcel_intel.domain import dossier_frames
from parcel_intel.domain.dossier import (
    Dossier,
    DossierImage,
    InvalidDossierError,
)
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.dossier_frames import (
    HISTORIC_FRAMES_TEXTS,
    DossierHistoricFrame,
    DossierHistoricFrames,
    compute_historic_frames_text_hash,
    historic_frames_text_fingerprint,
    historic_frames_texts_approved,
)
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.historic_frame import FRAME_ATTRIBUTION, FRAME_LICENSE, FrameCrop
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import TextValidation
from tests.fixtures.dossier.sintetico import dossier_sintetico

JPEG = b"\xff\xd8\xff\xe0fotograma-sintetico"
DOWNLOAD = "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_Nacional/HUSO_30/A-0005_x_cog.tif"


def base_dossier() -> Dossier:
    return dossier_sintetico()


def frame_provenance(redistribution: Redistribution = Redistribution.INTERNAL_ONLY) -> Provenance:
    return Provenance(
        "fototeca-cnig",
        "https://wms-fototeca.idee.es/fototeca?REQUEST=GetMap",
        date(2026, 12, 6),
        FRAME_LICENSE,
        redistribution,
    )


def frame(label: str = "Interministerial", **changes: Any) -> DossierHistoricFrame:
    base = DossierHistoricFrame(
        flight_label=label,
        frame_code="A-0004_0606_00D_0005"
        if label == "Interministerial"
        else "A-0005_0606_00K_0002",
        date_text="07/1977" if label == "Interministerial" else "29/06/1984",
        content=JPEG,
        alt_text="Fotograma sintético",
        margin_m=6,
        attribution=FRAME_ATTRIBUTION,
        provenance=frame_provenance(),
        download_url=DOWNLOAD,
    )
    return dataclasses.replace(base, **changes)


def make_frames(content: bytes = JPEG) -> DossierHistoricFrames:
    return DossierHistoricFrames(
        (frame("Interministerial", content=content), frame("Nacional", content=content)), ()
    )


def _body(document: str) -> str:
    start = document.index('<section id="fotogramas">')
    return document[start : document.index("</section>", start)]


def test_seis_textos_y_la_marca_del_repositorio_casa_con_ellos() -> None:
    assert len(HISTORIC_FRAMES_TEXTS) == 6 and len(set(HISTORIC_FRAMES_TEXTS)) == 6
    mark = dossier_frames.HISTORIC_FRAMES_TEXT_VALIDATION
    assert mark is not None
    assert dossier_frames.historic_frames_texts_approved(mark)
    assert dossier_frames.SECTION_HISTORIC_FRAMES == "Fotogramas históricos (1977, 1984)"


def test_la_huella_cubre_los_seis_textos_y_cambia_con_cualquiera(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fingerprint = historic_frames_text_fingerprint()
    assert all(text in fingerprint for text in HISTORIC_FRAMES_TEXTS)
    assert (
        compute_historic_frames_text_hash()
        == hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()
    )
    monkeypatch.setattr(
        dossier_frames,
        "HISTORIC_FRAMES_TEXTS",
        (*HISTORIC_FRAMES_TEXTS[:3], "otro texto", *HISTORIC_FRAMES_TEXTS[4:]),
    )
    assert historic_frames_text_fingerprint() != fingerprint


def test_marca_vigente_solo_con_la_huella_de_hoy() -> None:
    good = TextValidation(
        date(2026, 12, 7), "https://example.invalid/x", compute_historic_frames_text_hash()
    )
    bad = dataclasses.replace(good, text_hash="0" * 64)
    assert historic_frames_texts_approved(good)
    assert not historic_frames_texts_approved(bad)
    assert not historic_frames_texts_approved(None)


def test_la_procedencia_del_recorte_es_de_uso_interno_y_la_puerta_no_la_deja_pasar() -> None:
    """El recorte deriva de candidatos que salen de Catastro: `solo_uso_interno`. La puerta de
    imágenes publicables del dossier (`DossierImage`) y la de la sección rechazan `publicable`."""
    crop_provenance = FrameCrop(b"x", "0" * 64, frame_provenance()).provenance
    assert crop_provenance.redistribution is Redistribution.INTERNAL_ONLY
    with pytest.raises(InvalidDossierError, match="marcada como publicable"):
        DossierImage(
            content=b"\x89PNG\r\n\x1a\nx",
            mime_type="image/png",
            alt_text="x",
            period="1977",
            period_start=1977,
            resolution_m=0.5,
            attribution=FRAME_ATTRIBUTION,
            provenance=crop_provenance,
        )
    with pytest.raises(InvalidDossierError, match="solo uso interno"):
        frame(provenance=frame_provenance(Redistribution.PUBLIC))


@pytest.mark.parametrize(
    "changes",
    [
        {"flight_label": "Otro"},
        {"content": b""},
        {"content": b"\x89PNG\r\n\x1a\n"},
        {"margin_m": 0},
        {"margin_m": True},
        {"alt_text": " "},
        {"download_url": ""},
    ],
)
def test_un_fotograma_no_valido_se_rechaza(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidDossierError):
        frame(**changes)


def test_cada_vuelo_sale_una_vez_y_en_orden() -> None:
    DossierHistoricFrames((), ("Interministerial", "Nacional"))
    DossierHistoricFrames((frame("Nacional"),), ("Interministerial",))
    with pytest.raises(InvalidDossierError):
        DossierHistoricFrames((frame("Nacional"), frame("Interministerial")), ())
    with pytest.raises(InvalidDossierError):
        DossierHistoricFrames((frame("Nacional"),), ())
    with pytest.raises(InvalidDossierError):
        DossierHistoricFrames((frame("Nacional"),), ("Nacional", "Interministerial"))


def test_dossier_rechaza_un_bloque_que_no_es_del_tipo() -> None:
    with pytest.raises(InvalidDossierError):
        dataclasses.replace(base_dossier(), historic_frames="x")  # type: ignore[arg-type]


def test_render_sin_bloque_no_trae_seccion_y_con_bloque_va_tras_las_imagenes() -> None:
    plain = render_dossier(base_dossier())
    assert "fotogramas" not in plain
    page = render_dossier(dataclasses.replace(base_dossier(), historic_frames=make_frames()))
    assert page.index("Serie de imágenes") < page.index('<section id="fotogramas">')
    assert page.index('<section id="fotogramas">') < page.index('<section id="aviso"')
    assert page.count("data:image/jpeg;base64,") == 2
    assert check_dossier(page) == ()


def test_render_figuras_en_orden_con_pie_aviso_atribucion_y_descarga() -> None:
    body = _body(render_dossier(dataclasses.replace(base_dossier(), historic_frames=make_frames())))
    assert body.index("Vuelo Interministerial (07/1977)") < body.index(
        "Vuelo Nacional (29/06/1984)"
    )
    assert "fotograma A-0004_0606_00D_0005." in body
    assert "unos 6 m de su posición real" in body
    assert dossier_frames.FRAME_NO_ORTHO in body
    assert "Sistema Cartográfico Nacional (SCNE)" in body and "CC BY 4.0 scne.es" in body
    assert DOWNLOAD in body and "06/12/2026" in body


def test_render_vuelo_sin_dato_y_seccion_sin_dato() -> None:
    one = DossierHistoricFrames((frame("Nacional"),), ("Interministerial",))
    body = _body(render_dossier(dataclasses.replace(base_dossier(), historic_frames=one)))
    assert "Vuelo Interministerial: sin dato en las fuentes consultadas." in body
    assert body.index("Vuelo Interministerial:") < body.index("Vuelo Nacional (")
    none = DossierHistoricFrames((), ("Interministerial", "Nacional"))
    body = _body(render_dossier(dataclasses.replace(base_dossier(), historic_frames=none)))
    assert "Fotogramas históricos: sin dato en las fuentes consultadas." in body
    assert "data:image" not in body


def test_render_escapa_el_texto_y_es_determinista() -> None:
    risky = DossierHistoricFrames(
        (frame("Nacional", alt_text='"><script>'),), ("Interministerial",)
    )
    page = render_dossier(dataclasses.replace(base_dossier(), historic_frames=risky))
    assert "<script>" not in page
    again = render_dossier(dataclasses.replace(base_dossier(), historic_frames=risky))
    assert page == again
