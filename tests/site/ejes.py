"""Invariante del eje publicado (historia #1148, CA9; ADR 0184).

Sobre `site/datos/vias.json` y `site/datos/ejes.json`: una vía tiene `longitud_eje_m` no nula
si y solo si tiene eje principal en `ejes.json`; las longitudes y los `ejes_secundarios`
coinciden; el último km de cada línea es su longitud (a 0,1 m); los km crecen y cada hueco cae
dentro de su línea. Lo usan los tests de aceptación de #1148 y los de sus hermanas (#1150,
#1151).

Desde #1151 (ADR 0185), `assert_published_contacts`: cada lado de cada contacto apunta a una vía
publicada con eje (ni anejo ni sin eje) y a una línea que existe, las dos vías son distintas y
van en orden, no hay contactos repetidos y los km caen dentro de la longitud de su eje.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATOS = Path(__file__).resolve().parents[2] / "site" / "datos"


def load(datos: Path = DATOS) -> tuple[dict[str, Any], dict[str, Any]]:
    vias = json.loads((datos / "vias.json").read_text(encoding="utf-8"))
    ejes = json.loads((datos / "ejes.json").read_text(encoding="utf-8"))
    return vias, ejes


def assert_published_axes(datos: Path = DATOS) -> None:
    vias, ejes = load(datos)
    by_route: dict[str, dict[int, dict[str, Any]]] = {}
    for feature in ejes["features"]:
        props = feature["properties"]
        lines = by_route.setdefault(props["via"], {})
        assert props["n"] not in lines, (props["via"], props["n"])
        lines[props["n"]] = feature
    routes = {via["id"]: via for via in vias["vias"]}
    assert set(by_route) <= set(routes), set(by_route) - set(routes)
    for route_id, via in routes.items():
        lines = by_route.get(route_id, {})
        assert (via["longitud_eje_m"] is not None) == (0 in lines), route_id
        if not lines:
            assert "ejes_secundarios" not in via, route_id
            continue
        principal = lines[0]["properties"]
        assert principal["tipo"] == "principal" and principal["sale_de"] is None, route_id
        assert principal["longitud_eje_m"] == via["longitud_eje_m"], route_id
        secondary = [
            {k: lines[n]["properties"][k] for k in ("n", "tipo", "sale_de", "km_empalme_m")}
            | {"longitud_eje_m": lines[n]["properties"]["longitud_eje_m"]}
            for n in sorted(lines)
            if n != 0
        ]
        published = [
            {k: v for k, v in e.items() if k != "fuera_ambito_km_m"}  # #1156
            for e in via.get("ejes_secundarios", [])
        ]
        assert secondary == published, route_id
    for feature in ejes["features"]:
        _assert_line(feature)


def _assert_line(feature: dict[str, Any]) -> None:
    props = feature["properties"]
    where = f"{props['via']}~{props['n']}"
    coordinates = feature["geometry"]["coordinates"]
    km = props["km"]
    assert feature["geometry"]["type"] == "LineString", where
    assert len(coordinates) == len(km) >= 2, where
    assert km[0] == 0.0, where
    assert abs(km[-1] - props["longitud_eje_m"]) <= 0.1, where
    assert all(b >= a for a, b in zip(km, km[1:], strict=False)), where
    for start, end in props["huecos"]:
        assert 0.0 <= start <= end <= km[-1], where
    if props["tipo"] == "ramal":
        assert props["sale_de"] is not None and props["km_empalme_m"] is not None, where
        assert props["huecos"] == [], where
    else:
        assert props["sale_de"] is None and props["km_empalme_m"] is None, where


def assert_published_contacts(datos: Path = DATOS) -> int:
    """Invariantes de `contactos` (#1151, CA3); devuelve cuántos hay."""
    vias, ejes = load(datos)
    routes = {via["id"]: via for via in vias["vias"]}
    lengths = {
        (f["properties"]["via"], f["properties"]["n"]): f["properties"]["longitud_eje_m"]
        for f in ejes["features"]
    }
    contacts = ejes["contactos"]
    assert isinstance(contacts, list)
    seen: set[str] = set()
    keys = []
    for contact in contacts:
        assert set(contact) == {"a", "b"}, contact
        for side in (contact["a"], contact["b"]):
            assert set(side) == {"via", "n", "km"}, side
            via = routes.get(side["via"])
            assert via is not None, side
            assert via["longitud_eje_m"] is not None, side  # los anejos tampoco tienen eje
            length = lengths.get((side["via"], side["n"]))
            assert length is not None, side
            start, end = side["km"]
            assert 0.0 <= start <= end <= length, side
        assert contact["a"]["via"] < contact["b"]["via"], contact
        key = json.dumps(contact, sort_keys=True)
        assert key not in seen, contact
        seen.add(key)
        keys.append(
            (
                contact["a"]["via"],
                contact["b"]["via"],
                contact["a"]["n"],
                contact["a"]["km"][0],
                contact["b"]["n"],
                contact["b"]["km"][0],
            )
        )
    assert keys == sorted(keys)
    return len(contacts)


def not_electable_contact_routes(datos: Path = DATOS) -> set[str]:
    """Vías de los contactos que no se pueden elegir en Recorre (#1151, revisión de la PR): sin
    ningún municipio del índice en `municipios`. Son vías de municipios vecinos que solo tienen
    astillas en el ámbito (diferencia entre la linde del IGN y la de la IDEM, ADR 0083); su eje sale
    del elemento completo de la IDEM (ADR 0184). Se exige que sea así: ninguna otra causa."""
    vias, ejes = load(datos)
    indice = json.loads((datos / "indice.json").read_text(encoding="utf-8"))
    published = {m["ine"] for m in indice["municipios"]}
    routes = {via["id"]: via for via in vias["vias"]}
    found: set[str] = set()
    for contact in ejes["contactos"]:
        for side in ("a", "b"):
            via = routes[contact[side]["via"]]
            if set(via["municipios"]) & published:
                continue
            assert via["municipios"] == [], via["id"]
            assert via["trozos"] and all(t.get("astilla") is True for t in via["trozos"]), via["id"]
            found.add(via["id"])
    return found
