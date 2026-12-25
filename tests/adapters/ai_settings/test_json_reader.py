from pathlib import Path

from parcel_intel.adapters.ai_settings.json_reader import JsonAiSettingsSource
from parcel_intel.domain.ai_settings import AiOff


def test_ausente_ilegible_o_no_objeto_falla_cerrado(tmp_path: Path) -> None:
    assert JsonAiSettingsSource(tmp_path / "no.json").settings() == AiOff("sin_fichero")
    malo = tmp_path / "malo.json"
    malo.write_text("{", encoding="utf-8")
    assert JsonAiSettingsSource(malo).settings() == AiOff("fichero_invalido")
    lista = tmp_path / "lista.json"
    lista.write_text("[]", encoding="utf-8")
    assert JsonAiSettingsSource(lista).settings() == AiOff("fichero_invalido")
