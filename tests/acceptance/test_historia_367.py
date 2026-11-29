"""Historia #367: núcleo de dominio del aviso (estados, plantillas con hash, plazos y registro)."""

import dataclasses
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.domain import notice as n

pytestmark = pytest.mark.acceptance

TRAIL = "0123456789abcdef"
RECEIVED = date(2026, 11, 29)


def _new() -> n.Notice:
    return n.new_notice(TRAIL, n.NoticeStance.CONFIRMA, "2026-10", RECEIVED)


def test_ca1_aviso_nuevo_con_codigo_aleatorio_y_sin_datos_sensibles() -> None:
    """Dado un aviso, cuando se crea, entonces lleva un `notice_code` aleatorio (no derivado de
    ningún contacto), un `trail_public_id`, un sentido, el mes de la visita (`AAAA-MM`, nunca el
    día), un estado `pendiente` y ningún campo de GPS, referencia catastral ni titularidad."""
    a, b = _new(), _new()
    assert a.notice_code != b.notice_code
    assert n.NOTICE_CODE_RE.fullmatch(a.notice_code)
    assert a.trail_public_id == TRAIL
    assert a.stance is n.NoticeStance.CONFIRMA
    assert a.visit_month == "2026-10"
    assert a.status is n.NoticeStatus.PENDIENTE
    with pytest.raises(ValueError):
        n.new_notice(TRAIL, n.NoticeStance.CONFIRMA, "2026-10-05", RECEIVED)
    names = " ".join(f.name for f in dataclasses.fields(n.Notice))
    for word in ("gps", "catastr", "titular", "owner", "contact", "photo", "point", "lat", "lon"):
        assert word not in names


def test_ca2_plantillas_exactas_con_hash_y_sin_palabras_vetadas() -> None:
    """Dadas las tres plantillas de «Lenguaje del aviso» del ADR 0058, cuando se renderiza una con
    `{mes_anyo}`, entonces el texto es exactamente el validado; si la forma canónica cambia sin
    actualizar el hash y la marca de validación, un test falla; ninguna lleva palabras de
    `public_card.BANNED_WORDS` ni «denuncia»."""
    assert n.public_text("confirma", "2026-03") == (
        "Aviso ciudadano (marzo de 2026): quien lo envía indica que en su visita no se podía "
        "pasar por este tramo. Es un indicio más que hay que verificar; no es un dictamen."
    )
    assert n.public_text("desmiente", "2026-03") == (
        "Aviso ciudadano (marzo de 2026): quien lo envía indica que en su visita el camino se "
        "podía recorrer por este tramo. El indicio puede no corresponder a un corte; hay "
        "que verificarlo."
    )
    assert n.public_text("no_concluyente", "2026-03") == (
        "Aviso ciudadano (marzo de 2026): la visita no permitió saber si se puede pasar por "
        "este tramo. Hace falta verificarlo sobre el terreno."
    )
    assert n.compute_notice_text_hash() == n.NOTICE_TEXT_VALIDATION.text_hash
    assert n.NOTICE_TEXT_VALIDATION.validated_by_founder == date(2026, 11, 29)
    assert all(n.forbidden_words_in(t) == () for t in n.PUBLIC_TEMPLATES.values())


def test_ca3_sin_texto_libre_ni_sentido_desconocido() -> None:
    """Dado un aviso, cuando se pide texto público con un sentido desconocido o con texto libre,
    entonces se rechaza: solo existen las tres plantillas (R8)."""
    assert len(n.PUBLIC_TEMPLATES) == 3
    for bad in ("acusa", "El camino está cortado por la finca", ""):
        with pytest.raises(ValueError):
            n.public_text(bad, "2026-03")


def test_ca4_transiciones_y_moderador_obligatorio() -> None:
    """Dados los estados `pendiente`, `aprobado`, `rechazado`, `caducado`, `retirado`, cuando se
    intenta una transición no permitida (p. ej. `rechazado` → `aprobado`), entonces falla con un
    error claro; la transición a `aprobado` exige moderador y fecha, y nunca puede venir de un
    agente (el tipo exige un `reviewed_by` no vacío)."""
    rejected = n.reject(_new(), "moderadora", date(2026, 12, 1), n.RejectionReason.CON_METADATOS)
    with pytest.raises(n.InvalidTransitionError, match="rechazado → aprobado"):
        n.approve(rejected, "moderadora", date(2026, 12, 2))
    with pytest.raises(ValueError):
        n.approve(_new(), "", date(2026, 12, 1))
    with pytest.raises(ValueError):
        dataclasses.replace(_new(), status=n.NoticeStatus.APROBADO, decided_on=RECEIVED)
    approved = n.approve(_new(), "moderadora", date(2026, 12, 1))
    assert approved.reviewed_by == "moderadora" and approved.decided_on == date(2026, 12, 1)
    for terminal in (rejected, n.expire(_new(), date(2027, 3, 1)), n.withdraw(_new(), RECEIVED)):
        with pytest.raises(n.InvalidTransitionError):
            n.approve(terminal, "moderadora", date(2027, 3, 2))


def test_ca5_plazos_de_conservacion() -> None:
    """Dado un aviso y una fecha de referencia, cuando se calculan los plazos, entonces: sin
    moderar caduca a los 3 meses desde la recepción; rechazado, la foto se borra a los 7 días de
    la decisión; el contacto se borra 30 días tras la decisión o la caducidad y, como máximo, 120
    días desde la recepción; el punto marcado se borra al decidir; la foto publicada no caduca.
    Casos límite cubiertos (fin de mes, año bisiesto)."""
    assert n.unmoderated_expiry(date(2026, 11, 30)) == date(2027, 2, 28)
    assert n.unmoderated_expiry(date(2023, 11, 30)) == date(2024, 2, 29)
    rejected = n.reject(_new(), "mod", date(2026, 12, 10), n.RejectionReason.IDENTIFICA_PERSONA)
    d = n.retention_deadlines(rejected)
    assert d.photo_delete_on == date(2026, 12, 17)
    assert d.point_delete_on == date(2026, 12, 10)
    assert d.contact_delete_on == date(2027, 1, 9)
    expired = n.retention_deadlines(n.expire(_new(), date(2027, 2, 28)))
    assert expired.contact_delete_on == date(2027, 3, 29)  # tope de 120 días desde la recepción
    published = n.retention_deadlines(n.approve(_new(), "mod", date(2026, 12, 1)))
    assert published.photo_delete_on is None


def test_ca6_registro_de_decision_sin_datos_personales() -> None:
    """Dado un aviso decidido, cuando se genera su registro de decisión, entonces contiene solo
    código, tramo, estado, motivo (de la lista cerrada de comprobación), fecha de decisión y mes
    de visita; nunca foto, contacto ni punto."""
    notice = n.reject(_new(), "mod", date(2026, 12, 1), n.RejectionReason.CARAS_O_MATRICULAS)
    record = n.decision_record(notice)
    assert dataclasses.asdict(record) == {
        "notice_code": notice.notice_code,
        "trail_public_id": TRAIL,
        "status": n.NoticeStatus.RECHAZADO,
        "reason": n.RejectionReason.CARAS_O_MATRICULAS,
        "decided_on": date(2026, 12, 1),
        "visit_month": "2026-10",
    }
    with pytest.raises(ValueError):
        n.decision_record(_new())


def test_ca7_el_dominio_solo_importa_stdlib() -> None:
    """Dado `domain/notice.py`, cuando corre `lint-imports`, entonces no importa nada fuera de la
    stdlib ni de otras capas."""
    result = subprocess.run(
        [sys.executable, "-m", "importlinter.cli", "--config", "pyproject.toml"],
        cwd=Path(__file__).parents[2],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 and "No module named" in result.stderr:
        pytest.skip("import-linter no está disponible como módulo")
    assert result.returncode == 0, result.stdout + result.stderr
