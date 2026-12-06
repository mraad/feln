"""DuckDB SQL from FELN."""

from __future__ import annotations

import pytest

from feln import FELN, Column, FELNToDuckDB, Layer, Layers, Relation, feln_to_sql, to_meters


def _layer(name: str, stype: str = "Point") -> Layer:
    return Layer(
        name=name,
        alias=name.lower(),
        stype=stype,  # type: ignore[arg-type]
        uri=f"uri/{name}",
        table_name=name.replace(" ", "_"),
        columns=[
            Column(name="status", alias="Status", dtype="String"),
            Column(name="depth", alias="Depth", dtype="Double"),
        ],
    )


def test_single_layer() -> None:
    sql = FELNToDuckDB()([_layer("wells")], ["depth > 1000"], [])
    assert "FROM Wells" in sql or "FROM wells" in sql
    assert "WHERE depth > 1000" in sql


def test_two_layers_distance() -> None:
    sql = FELNToDuckDB()(
        [_layer("wells"), _layer("pipeline", "Polyline")],
        ["", "status = 'IN-SERVICE'"],
        [Relation(kind="withinDistance", distance=5.0, unit="miles")],
    )
    assert "ST_DWithin" in sql
    assert "L0" in sql and "L1" in sql and "J0" in sql
    assert "status = 'IN-SERVICE'" in sql
    assert "8046.7" in sql  # 5 miles in metres


def test_not_within_distance_is_not_exists() -> None:
    sql = FELNToDuckDB()(
        [_layer("sites"), _layer("depots")],
        ["country='DE'", ""],
        [Relation(kind="notWithinDistance", distance=40.0, unit="kilometers")],
    )
    assert "NOT EXISTS" in sql
    assert "ST_DWithin" in sql
    assert "NOT ST_DWithin" not in sql
    assert "40000" in sql


def test_within_and_inside_both_st_within() -> None:
    layers = [_layer("wells"), _layer("counties", "Polygon")]
    for kind in ("within", "inside"):
        sql = FELNToDuckDB()(layers, ["", ""], [Relation(kind=kind)])
        assert "ST_Within" in sql


def test_noop_skips_join() -> None:
    sql = FELNToDuckDB()(
        [_layer("wells"), _layer("pipeline", "Polyline")],
        ["dist_pipeline_mi <= 5.0", ""],
        [Relation(kind="none")],
    )
    assert "dist_pipeline_mi <= 5.0" in sql
    assert "JOIN" not in sql
    assert "ST_" not in sql


def test_noop_with_secondary_where_raises() -> None:
    with pytest.raises(ValueError, match="no-op.*non-empty WHERE"):
        FELNToDuckDB()(
            [_layer("wells"), _layer("pipeline", "Polyline")],
            ["dist_pipeline_mi <= 5.0", "status = 'ACTIVE'"],
            [Relation(kind="none")],
        )


def test_feln_to_sql_resolves_catalog(catalog: Layers) -> None:
    query = FELN(
        layers=["Wells", "Pipelines"],
        where=["", ""],
        relations=["intersects"],
    )
    sql = feln_to_sql(query, catalog)
    assert "ST_Intersects" in sql
    assert "FROM Wells" in sql
    assert "FROM Pipelines" in sql


def test_to_meters() -> None:
    assert to_meters(1, "kilometers") == 1000
    assert to_meters(1, "miles") == pytest.approx(1609.34)
    assert to_meters(1, "parsecs") is None


def test_unknown_unit_raises() -> None:
    with pytest.raises(ValueError, match="Unknown distance unit"):
        FELNToDuckDB()(
            [_layer("Wells"), _layer("Pipelines", "Polyline")],
            ["", ""],
            [Relation(kind="withinDistance", distance=3.0, unit="nmi")],
        )


def test_st_as_rejects_bad_geometry_name() -> None:
    with pytest.raises(ValueError, match="Invalid SQL identifier"):
        FELNToDuckDB(geometry="g) FROM x --")([_layer("Wells")], [""], [], st_as="WKT")


def test_metric_keeps_plain_st_dwithin() -> None:
    layers = [_layer("wells"), _layer("pipeline", "Polyline")]
    rel = [Relation(kind="withinDistance", distance=5.0, unit="kilometers")]
    metric = FELNToDuckDB(geometry="geom_m", metric=True)(layers, ["", ""], rel)
    assert "ST_DWithin(A.geom_m, B.geom_m, 5000.0)" in metric
    assert "ST_Affine" not in metric


def _sql(relation: str) -> str:
    catalog = Layers(layers=[_layer("Wells"), _layer("Pipeline", "Polyline")])
    query = FELN(layers=["Wells", "Pipeline"], where=["", ""], relations=[relation])
    return feln_to_sql(query, catalog)


def _match(sql: str, wells: list[str], pipeline: str) -> set[int]:
    """OBJECTIDs (1-based) of *wells* returned against the one-row *pipeline* layer."""
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    try:
        con.execute("LOAD spatial")
    except duckdb.Error:
        pytest.skip("DuckDB spatial extension not installed")
    rows = ", ".join(f"({i}, '{w}'::GEOMETRY)" for i, w in enumerate(wells, 1))
    con.execute(f"CREATE TABLE Wells AS SELECT * FROM (VALUES {rows}) t(OBJECTID, geometry)")
    con.execute(
        f"CREATE TABLE Pipeline AS SELECT 1 AS OBJECTID, '{pipeline}'::GEOMETRY AS geometry"
    )
    return {row[0] for row in con.execute(sql).fetchall()}


def _dense(x0: float, y0: float, x1: float, y1: float, n: int = 10_000) -> str:
    """Straight line with n + 1 vertices: enough to cross _GEOS_VERTICES."""
    pts = (f"{x0 + (x1 - x0) * i / n} {y0 + (y1 - y0) * i / n}" for i in range(n + 1))
    return f"LINESTRING({', '.join(pts)})"


# 60°N: one degree of longitude is about 55.6 km (haversine), one degree of latitude about 111 km.
_WELLS = ["POINT(10 60)", "POINT(10 61.5)"]


@pytest.mark.parametrize(
    ("relation", "expected"),
    [
        ("withinDistance 50 km", set()),
        ("withinDistance 60 km", {1}),  # well 1: 55.6 km east of the line
        ("withinDistance 120 km", {1}),  # well 2: 123.6 km from the line end (11, 60.5)
        ("withinDistance 125 km", {1, 2}),
        ("notWithinDistance 60 km", {2}),
        ("notWithinDistance 50 km", {1, 2}),
    ],
)
def test_geodesic_distance_on_degrees(relation: str, expected: set[int]) -> None:
    assert _match(_sql(relation), _WELLS, "LINESTRING(11 59, 11 60.5)") == expected


@pytest.mark.parametrize(
    "line",
    ["LINESTRING(10.3 59.2, 11.5 60.4)", _dense(10.3, 59.2, 11.5, 60.4)],
    ids=["native", "geos"],
)
@pytest.mark.parametrize(("km", "expected"), [(56, {1}), (54, set())])
def test_slanted_line_nearest_point_is_found_in_metric_space(
    km: int, expected: set[int], line: str
) -> None:
    # Well 1 is 54.8 km from this line (dense geodesic sampling). The nearest point taken in raw
    # degrees is 68.5 km away, so a haversine on ST_ShortestLine would miss it at 56 km.
    assert _match(_sql(f"withinDistance {km} km"), _WELLS, line) == expected


@pytest.mark.parametrize(
    ("relation", "expected"),
    [("withinDistance 6 km", {1}), ("notWithinDistance 6 km", set())],
)
def test_long_primary_is_measured_at_the_nearest_latitude(
    relation: str, expected: set[int]
) -> None:
    # 50-60°N line; the point is 5.56 km from its 60° end. At the 55° centroid scale it read 6.38 km.
    assert _match(_sql(relation), ["LINESTRING(0 50, 0 60)"], "POINT(0.1 60)") == expected


def test_prefilter_keeps_pairs_the_exact_test_accepts_near_85() -> None:
    # 4,998 m apart at 84.999°N; the prefilter once used 111,320 m per degree and dropped it.
    sql = _sql("withinDistance 5000 meters")
    assert _match(sql, ["POINT(0 84.999)"], "POINT(0.5156 84.999)") == {1}


@pytest.mark.parametrize(
    ("relation", "expected"),
    [
        ("withinDistance 6 km", {1}),
        ("notWithinDistance 6 km", set()),
        ("withinDistance 5 km", set()),
    ],
)
@pytest.mark.parametrize("other", ["LINESTRING(0.1 59.9, 0.1 60.1)", "LINESTRING(0.1 50, 0.1 60)"])
def test_large_long_pair_uses_the_shared_latitude_range(
    relation: str, expected: set[int], other: str
) -> None:
    # Both span > 0.1° and the pair has > 10,000 vertices: the scale comes from the poleward edge
    # of the shared latitude range, no shortest line. The nearest points are 5.56 km apart at 60°;
    # the middle of a 50-60° shared range (55°) read 6.38 km.
    assert _match(_sql(relation), [_dense(0, 50, 0, 60)], other) == expected
