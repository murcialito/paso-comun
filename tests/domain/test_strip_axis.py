"""Eje de una franja (historia #458, ADR 0091): grafo de aristas sintéticas, sin shapely."""

from parcel_intel.domain import strip_axis as sa
from parcel_intel.domain.geometry import Line

X, Y = 460000.0, 4436000.0


def path_edges(*points: tuple[float, float]) -> list[sa.Segment]:
    return [(a, b) for a, b in zip(points, points[1:], strict=False)]


def rect_ring(x0: float, y0: float, x1: float, y1: float) -> tuple[tuple[float, float], ...]:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))


def test_part_path_de_un_camino_empieza_en_la_hoja_menor() -> None:
    edges = path_edges((X + 100, Y), (X + 50, Y), (X, Y))
    assert sa.part_path(edges, 10.0) == ((X, Y), (X + 50, Y), (X + 100, Y))


def test_part_path_ignora_aristas_de_longitud_cero_y_duplicadas() -> None:
    edges = [*path_edges((X, Y), (X + 50, Y), (X + 100, Y)), ((X, Y), (X, Y))]
    edges.append(((X + 50, Y), (X, Y)))
    assert sa.part_path(edges, 10.0) == ((X, Y), (X + 50, Y), (X + 100, Y))


def test_poda_los_espolones_cortos_y_conserva_la_rama_mas_larga_del_extremo() -> None:
    # Eje de 200 m con dos ramas cortas en el extremo este (como la tapa de un rectángulo)
    # y un espolón corto a media vía.
    edges = path_edges((X, Y), (X + 100, Y), (X + 190, Y))
    edges += path_edges((X + 190, Y), (X + 200, Y + 10))
    edges += path_edges((X + 190, Y), (X + 200, Y - 9))
    edges += path_edges((X + 100, Y), (X + 100, Y + 5))
    path = sa.part_path(edges, 10.0)
    # 14,14 m hacia (200, +10) frente a 13,45 m hacia (200, -9): se conserva la más larga.
    assert path == ((X, Y), (X + 100, Y), (X + 190, Y), (X + 200, Y + 10))


def test_union_con_dos_espinas_cortas_y_dos_aristas_que_siguen_se_limpia() -> None:
    # Precisión del ADR 0091 §2: la unión sigue en mitad del camino; no se conserva ninguna.
    edges = path_edges((X, Y), (X + 100, Y), (X + 200, Y))
    edges += path_edges((X + 100, Y), (X + 102, Y + 3))
    edges += path_edges((X + 100, Y), (X + 103, Y - 2))
    assert sa.part_path(edges, 10.0) == ((X, Y), (X + 100, Y), (X + 200, Y))


def test_rama_larga_da_un_ramal_desde_su_empalme() -> None:
    # Desde #904 (ADR 0160) una rama larga ya no es `ramificado`: es un ramal.
    edges = path_edges((X, Y), (X + 100, Y), (X + 200, Y))
    edges += path_edges((X + 100, Y), (X + 100, Y + 80))
    assert sa.part_path(edges, 10.0) == "ramificado"  # no es un camino único
    trees = sa.part_trees(edges, 10.0)
    assert not isinstance(trees, str)
    [tree] = trees
    assert tree.main == ((X, Y), (X + 100, Y), (X + 200, Y))
    assert tree.branches == ((((X + 100, Y), (X + 100, Y + 80)), 0),)


def test_dos_componentes_utiles_dan_dos_arboles_y_las_cortas_se_descartan() -> None:
    main = path_edges((X, Y), (X + 100, Y))
    short = path_edges((X, Y + 50), (X + 5, Y + 50))
    assert sa.part_path(main + short, 10.0) == ((X, Y), (X + 100, Y))
    other = path_edges((X, Y + 50), (X + 100, Y + 50))
    trees = sa.part_trees(main + other, 10.0)
    assert not isinstance(trees, str)
    assert [t.main for t in trees] == [((X, Y), (X + 100, Y)), ((X, Y + 50), (X + 100, Y + 50))]
    assert sa.part_path(short, 10.0) is None and sa.part_trees(short, 10.0) == ()


def test_un_ciclo_da_bucle() -> None:
    edges = path_edges((X, Y), (X + 100, Y), (X + 100, Y + 100), (X, Y + 100), (X, Y))
    assert sa.part_path(edges, 10.0) == "bucle"


def test_umbral_de_espolon() -> None:
    assert sa.spur_threshold_m(20.0) == 40.0
    assert sa.spur_threshold_m(2.0) == sa.AXIS_SPUR_MIN_M


def test_chain_parts_encadena_por_extremos_y_mide_el_hueco() -> None:
    a: Line = ((X, Y), (X + 100, Y))
    b: Line = ((X + 300, Y), (X + 200, Y))  # al revés
    c: Line = ((X + 400, Y), (X + 500, Y))
    [(line, gaps, members, ends)] = sa.chain_parts([c, a, b])
    assert line == ((X, Y), (X + 100, Y), (X + 200, Y), (X + 300, Y), (X + 400, Y), (X + 500, Y))
    assert gaps == (100.0, 100.0) and members == (0, 1, 2)
    assert ends == (((X + 100, Y), (X + 200, Y)), ((X + 300, Y), (X + 400, Y)))


def test_chain_parts_con_hueco_mayor_que_el_maximo_da_dos_grupos() -> None:
    # Desde #904 (ADR 0160 §2) ya no es `partes_no_encadenables`: un grupo por lado del hueco.
    a: Line = ((X, Y), (X + 100, Y))
    b: Line = ((X + 100 + sa.AXIS_PART_MAX_GAP_M + 1, Y), (X + 600, Y))
    c: Line = ((X + 700, Y), (X + 800, Y))
    groups = sa.chain_parts([a, b, c])
    assert [g[2] for g in groups] == [(0,), (1, 2)]
    assert groups[0][:2] == (a, ())
    assert groups[1][1] == (100.0,)
    assert groups[0][3] == () and groups[1][3] == (((X + 600, Y), (X + 700, Y)),)


def test_simplify_indices_son_los_vertices_que_conserva_simplify() -> None:
    line: Line = ((X, Y), (X + 1, Y + 0.2), (X + 2, Y - 0.2), (X + 3, Y), (X + 3, Y + 10))
    assert sa.simplify_indices(line, 0.5) == (0, 3, 4)
    assert sa.simplify_indices(line[:2], 0.5) == (0, 1)


def test_strip_axis_da_los_huecos_como_intervalos_de_km_tambien_al_invertir() -> None:
    # #1148: dos partes encadenadas de este a oeste; al orientar se invierte la línea.
    ring_a = rect_ring(X + 300, Y - 10, X + 500, Y + 10)
    ring_b = rect_ring(X, Y - 10, X + 200, Y + 10)
    a = path_edges((X + 500, Y), (X + 300, Y))
    b = path_edges((X + 200, Y), (X, Y))
    axis = sa.strip_axis("vp-2804399", 420.0, [(ring_a, a), (ring_b, b)])
    assert isinstance(axis, sa.StripAxis)
    assert axis.line[0] == (X, Y) and axis.gaps_m == (100.0,)
    assert axis.gap_intervals_m == ((200.0, 300.0),)


def test_strip_axis_conserva_los_huecos_de_una_parte_separada() -> None:
    # #1148: la parte separada (a más de 250 m) tiene dos partes encadenadas por 50 m.
    rings_edges = [
        (rect_ring(X, Y - 10, X + 1000, Y + 10), path_edges((X, Y), (X + 1000, Y))),
        (rect_ring(X, Y + 990, X + 200, Y + 1010), path_edges((X, Y + 1000), (X + 200, Y + 1000))),
        (
            rect_ring(X + 250, Y + 990, X + 400, Y + 1010),
            path_edges((X + 250, Y + 1000), (X + 400, Y + 1000)),
        ),
    ]
    axis = sa.strip_axis("vp-2804399", 420.0, rings_edges)
    assert isinstance(axis, sa.StripAxis)
    assert axis.gap_intervals_m == () and axis.gaps_m == ()
    [part] = axis.secondary
    assert part.kind == "parte" and part.gap_intervals_m == ((200.0, 250.0),)


def test_orient_pone_el_km_0_al_oeste_o_al_sur() -> None:
    line: Line = ((X + 100, Y), (X, Y))
    assert sa.orient(line) == ((X, Y), (X + 100, Y))
    vertical: Line = ((X + 0.5, Y + 100), (X, Y))
    assert sa.orient(vertical) == ((X, Y), (X + 0.5, Y + 100))


def test_simplify_quita_el_zigzag_y_conserva_los_extremos() -> None:
    line: Line = ((X, Y), (X + 1, Y + 0.2), (X + 2, Y - 0.2), (X + 3, Y), (X + 3, Y + 10))
    assert sa.simplify(line, 0.5) == ((X, Y), (X + 3, Y), (X + 3, Y + 10))


def test_strip_axis_descarta_astillas_y_partes_sin_esqueleto() -> None:
    ring = rect_ring(X, Y - 10, X + 200, Y + 10)
    sliver = rect_ring(X, Y + 100, X + 200, Y + 100.2)
    edges = path_edges((X + 10, Y), (X + 190, Y))
    axis = sa.strip_axis("vp-2804399", 420.0, [(ring, edges), (sliver, edges), (ring, None)])
    assert isinstance(axis, sa.StripAxis)
    assert (axis.parts_used, axis.parts_discarded) == (1, 2)
    assert axis.line == ((X + 10, Y), (X + 190, Y))
    assert axis.length_m == 180.0 and axis.idem_length_m == 420.0


def test_strip_axis_sin_partes_utiles() -> None:
    sliver = rect_ring(X, Y, X + 200, Y + 0.2)
    ring = rect_ring(X, Y - 10, X + 200, Y + 10)
    assert sa.strip_axis("vp-2804399", 1.0, [(sliver, [])]) == sa.AxisFailure(
        "vp-2804399", "sin_geometria"
    )
    assert sa.strip_axis("vp-2804399", 1.0, [(ring, None)]) == sa.AxisFailure(
        "vp-2804399", "esqueleto_no_disponible"
    )


def test_strip_axis_invierte_los_huecos_al_orientar() -> None:
    ring = rect_ring(X, Y - 10, X + 900, Y + 10)
    parts = [
        (ring, path_edges((X + 800, Y), (X + 700, Y))),
        (ring, path_edges((X + 600, Y), (X + 500, Y))),
        (ring, path_edges((X + 300, Y), (X + 100, Y))),
    ]
    axis = sa.strip_axis("vp-2804399", 1.0, parts)
    assert isinstance(axis, sa.StripAxis)
    assert axis.line[0] == (X + 100, Y)
    assert axis.gaps_m == (200.0, 100.0)


# --- Ejes secundarios (historia #904, ADR 0160) -------------------------------------------


def test_decompose_tree_principal_ramales_y_padres() -> None:
    edges = path_edges((X, Y), (X + 500, Y), (X + 1000, Y))
    edges += path_edges((X + 500, Y), (X + 500, Y + 200), (X + 500, Y + 400))
    edges += path_edges((X + 500, Y + 200), (X + 650, Y + 200))
    main, branches, discarded = sa.decompose_tree(edges, 10.0)
    assert main == ((X, Y), (X + 500, Y), (X + 1000, Y))
    assert branches == (
        (((X + 500, Y), (X + 500, Y + 200), (X + 500, Y + 400)), 0),
        (((X + 500, Y + 200), (X + 650, Y + 200)), 1),
    )
    assert discarded == 0
    # Con un umbral mayor que el ramal de ramal, se descarta y se cuenta.
    _, short, dropped = sa.decompose_tree(edges, 200.0)
    assert [parent for _, parent in short] == [0] and dropped == 1


def test_decompose_tree_dos_subarboles_del_mismo_nodo_y_empate_del_principal() -> None:
    # Cruz: cuatro brazos de 100 m; todos los pares de hojas miden 200 m. El principal es el par
    # de hojas menor por coordenadas (oeste y sur); los otros dos brazos, ramales del mismo nodo.
    c = (X + 100, Y)
    edges = [(c, (X, Y)), (c, (X + 200, Y)), (c, (X + 100, Y + 100)), (c, (X + 100, Y - 100))]
    main, branches, _ = sa.decompose_tree(edges, 10.0)
    assert main == ((X, Y), c, (X + 100, Y - 100))
    assert [b for b, _ in branches] == [(c, (X + 100, Y + 100)), (c, (X + 200, Y))]
    axis = sa.strip_axis("vp-2804399", 1.0, [(rect_ring(X, Y - 10, X + 200, Y + 10), edges)])
    assert isinstance(axis, sa.StripAxis)
    # Mismo km de empalme: el empate va por el primer punto tras el empalme.
    assert [(s.number, s.junction_km_m, s.line[1]) for s in axis.secondary] == [
        (1, 100.0, (X + 100, Y + 100)),
        (2, 100.0, (X + 200, Y)),
    ]


def test_axis_key() -> None:
    assert sa.axis_key("vp-2804399", 0) == "vp-2804399"
    assert sa.axis_key("vp-2804399", 3) == "vp-2804399~3"
