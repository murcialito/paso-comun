import pytest

from parcel_intel.domain.dossier_checks import DOSSIER_RULES, DossierViolation, check_dossier
from tests.acceptance.test_historia_191 import _html


def test_violation_validates() -> None:
    assert DossierViolation("correo", 2).term == ""
    with pytest.raises(ValueError):
        DossierViolation("otra", 1)
    with pytest.raises(ValueError):
        DossierViolation("correo", -1)
    with pytest.raises(ValueError):
        DossierViolation("correo", 1, "x")
    assert "palabra_vetada" in DOSSIER_RULES


def test_escaped_script_text_is_not_a_resource() -> None:
    assert check_dossier(_html("<p>&lt;script&gt;</p>")) == ()


def test_entity_encoded_banned_word_is_detected() -> None:
    result = check_dossier(_html("<p>&#105;legal</p>"))
    assert [v.term for v in result] == ["ilegal"]


def test_non_image_data_src_is_resource() -> None:
    result = check_dossier(_html('<img src="data:text/html;base64,AAAA">'))
    assert [v.rule for v in result] == ["recurso_externo"]


def test_relative_src_and_javascript_href_are_resources() -> None:
    result = check_dossier(_html('<img src="a.png"><a href="javascript:x()">y</a>'))
    assert result == (DossierViolation("recurso_externo", 2),)


def test_ordering_is_stable() -> None:
    page = _html("<p>ilegal juan@x.org 611 222 333</p>")
    assert [v.rule for v in check_dossier(page)] == ["palabra_vetada", "correo", "telefono"]
