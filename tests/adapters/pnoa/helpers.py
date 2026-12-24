from pathlib import Path

FIXTURES_DIR = Path(__file__).parents[2] / "fixtures" / "pnoa"


class SequenceHttpGetter:
    """Mismo patrón que `tests/adapters/catastro/helpers.py`: devuelve, en
    orden, el contenido de una fixture por llamada."""

    def __init__(self, fixture_paths: list[Path]) -> None:
        self._fixture_paths = fixture_paths
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, params))
        path = self._fixture_paths[len(self.calls) - 1]
        return path.read_bytes()


class LayerFixtureHttpGet:
    """`HttpGet` doble para `CachedRawFetcher`: sirve la fixture que corresponde
    al parámetro `layers` y registra las llamadas (nunca toca la red)."""

    def __init__(self, fixtures_by_layer: dict[str, Path]) -> None:
        self._fixtures_by_layer = fixtures_by_layer
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, dict(params)))
        return self._fixtures_by_layer[params["layers"]].read_bytes()


PROVISIONALES_FIXTURES = Path(__file__).parents[2] / "fixtures" / "pnoa_provisionales"


class ProvisionalesFakeHttpGet:
    """Doble del WMS de provisionales: respuesta por capa para `GetMap` y por `info_format`
    para `GetFeatureInfo`. `fail_on` hace que esa capa lance el error dado."""

    def __init__(
        self,
        by_layer: dict[str, bytes],
        feature_info: bytes = b"",
        fail_on: dict[str, Exception] | None = None,
    ) -> None:
        self._by_layer = by_layer
        self._feature_info = feature_info
        self._fail_on = fail_on or {}
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, dict(params)))
        if params["request"] == "GetFeatureInfo":
            return self._feature_info
        layer = params["layers"]
        if layer in self._fail_on:
            raise self._fail_on[layer]
        return self._by_layer[layer]
