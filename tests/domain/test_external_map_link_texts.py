"""Textos de los enlaces a mapas externos (historia #682)."""

import pytest

from parcel_intel.domain import external_map_link_texts as texts


def test_la_huella_cubre_cada_texto_en_orden_de_clave() -> None:
    lines = texts.external_map_link_text_fingerprint().splitlines()
    assert lines == [
        f"{key}|{texts.EXTERNAL_MAP_LINK_TEXTS[key]}"
        for key in sorted(texts.EXTERNAL_MAP_LINK_TEXTS)
    ]
    assert len(texts.compute_external_map_link_text_hash()) == 64


def test_un_texto_con_palabra_vetada_se_senala_sin_repetirlo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed = {**texts.EXTERNAL_MAP_LINK_TEXTS, "enlaces_titulo": "Un propietario ilegal"}
    monkeypatch.setattr(texts, "EXTERNAL_MAP_LINK_TEXTS", changed)
    problems = texts.external_map_link_text_problems()
    assert problems == ("enlaces_titulo: texto con una palabra vetada",)


def test_cambiar_un_texto_cambia_la_huella(monkeypatch: pytest.MonkeyPatch) -> None:
    before = texts.compute_external_map_link_text_hash()
    monkeypatch.setattr(
        texts, "EXTERNAL_MAP_LINK_TEXTS", {**texts.EXTERNAL_MAP_LINK_TEXTS, "enlaces_bing": "Otro"}
    )
    assert texts.compute_external_map_link_text_hash() != before
