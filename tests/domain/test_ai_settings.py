from parcel_intel.domain.ai_settings import AiOff, AiSettings, parse_ai_settings

OK = {
    "formato": "ajustes_ia@1",
    "activa": True,
    "proveedor": "deepseek",
    "modelo": "deepseek-flash",
    "tope_usd_pasada": 2.0,
    "tope_usd_total": 10,
}


def test_valido_y_encendido() -> None:
    assert parse_ai_settings(OK) == AiSettings(True, "deepseek", "deepseek-flash", 2.0, 10.0)


def test_apagado_si_activa_es_false() -> None:
    assert parse_ai_settings({**OK, "activa": False}) == AiOff("apagada")


def test_invalido_por_tipo_proveedor_tope_o_formato() -> None:
    for cambio in (
        {"activa": "si"},
        {"proveedor": "otro"},
        {"tope_usd_pasada": 0},
        {"tope_usd_total": True},
        {"tope_usd_total": float("inf")},
        {"formato": "ajustes_ia@2"},
        {"modelo": " "},
    ):
        assert parse_ai_settings({**OK, **cambio}) == AiOff("fichero_invalido")
    faltante = {k: v for k, v in OK.items() if k != "modelo"}
    assert parse_ai_settings(faltante) == AiOff("fichero_invalido")
