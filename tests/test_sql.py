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


def test_distance_is_geodesic_by_default_and_planar_when_metric() -> None:
    layers = [_layer("wells"), _layer("pipeline", "Polyline")]
    rel = [Relation(kind="withinDistance", distance=5.0, unit="kilometers")]
    geodesic = FELNToDuckDB()(layers, ["", ""], rel)
    assert "ST_Affine(A.geometry, cos(radians(CASE WHEN" in geodesic
    assert "<= 5000.0" in geodesic
    assert "THEN ST_Distance_GEOS(" in geodesic and "ELSE ST_Distance(" in geodesic
    metric = FELNToDuckDB(geometry="geom_m", metric=True)(layers, ["", ""], rel)
    assert "ST_DWithin(A.geom_m, B.geom_m, 5000.0)" in metric
    assert "ST_Affine" not in metric


def _run(sql: str, line: str = "LINESTRING(11 59, 11 60.5)") -> set[int]:
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    try:
        con.execute("LOAD spatial")
    except duckdb.Error:
        pytest.skip("DuckDB spatial extension not installed")
    # 60°N: one degree of longitude is about 55.6 km (haversine), one degree of latitude about 111 km.
    con.execute(
        "CREATE TABLE Wells AS SELECT * FROM (VALUES "
        "(1, ST_Point(10, 60)), (2, ST_Point(10, 61.5))) t(OBJECTID, geometry)"
    )
    con.execute(f"CREATE TABLE Pipeline AS SELECT 1 AS OBJECTID, '{line}'::GEOMETRY AS geometry")
    return {row[0] for row in con.execute(sql).fetchall()}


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
    catalog = Layers(layers=[_layer("Wells"), _layer("Pipeline", "Polyline")])
    query = FELN(layers=["Wells", "Pipeline"], where=["", ""], relations=[relation])
    assert _run(feln_to_sql(query, catalog)) == expected


_SLANTED = "LINESTRING(10.3 59.2, 11.5 60.4)"
# Same line with 10,001 vertices: the pair crosses _GEOS_VERTICES, so ST_Distance_GEOS runs.
_SLANTED_DENSE = (
    "LINESTRING("
    + ", ".join(f"{10.3 + 1.2 * i / 10_000} {59.2 + 1.2 * i / 10_000}" for i in range(10_001))
    + ")"
)


@pytest.mark.parametrize("line", [_SLANTED, _SLANTED_DENSE], ids=["native", "geos"])
@pytest.mark.parametrize(("km", "expected"), [(56, {1}), (54, set())])
def test_slanted_line_nearest_point_is_found_in_metric_space(
    km: int, expected: set[int], line: str
) -> None:
    # Well 1 is 54.8 km from this line (dense geodesic sampling). The nearest point taken in raw
    # degrees is 68.5 km away, so a haversine on ST_ShortestLine would miss it at 56 km.
    catalog = Layers(layers=[_layer("Wells"), _layer("Pipeline", "Polyline")])
    query = FELN(
        layers=["Wells", "Pipeline"], where=["", ""], relations=[f"withinDistance {km} km"]
    )
    assert _run(feln_to_sql(query, catalog), line) == expected


def _pair(sql: str, a: str, b: str) -> bool:
    """True when the one-row primary *a* is returned against the one-row secondary *b*."""
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    try:
        con.execute("LOAD spatial")
    except duckdb.Error:
        pytest.skip("DuckDB spatial extension not installed")
    con.execute(f"CREATE TABLE Wells AS SELECT 1 AS OBJECTID, '{a}'::GEOMETRY AS geometry")
    con.execute(f"CREATE TABLE Pipeline AS SELECT 1 AS OBJECTID, '{b}'::GEOMETRY AS geometry")
    return bool(con.execute(sql).fetchall())


def _sql(relation: str) -> str:
    catalog = Layers(layers=[_layer("Wells", "Polyline"), _layer("Pipeline")])
    return feln_to_sql(
        FELN(layers=["Wells", "Pipeline"], where=["", ""], relations=[relation]), catalog
    )


@pytest.mark.parametrize(
    ("relation", "returned"),
    [("withinDistance 6 km", True), ("notWithinDistance 6 km", False)],
)
def test_long_primary_is_measured_at_the_nearest_latitude(relation: str, returned: bool) -> None:
    # 50-60°N line; the point is 5.56 km from its 60° end. At the 55° centroid scale it read 6.38 km.
    assert _pair(_sql(relation), "LINESTRING(0 50, 0 60)", "POINT(0.1 60)") is returned


def test_prefilter_keeps_pairs_the_exact_test_accepts_near_85() -> None:
    # 4,998 m apart at 84.999°N; the prefilter once used 111,320 m per degree and dropped it.
    assert _pair(_sql("withinDistance 5000 meters"), "POINT(0 84.999)", "POINT(0.5156 84.999)")


def test_large_long_pair_uses_the_shared_latitude_range() -> None:
    # Both span > 0.1° and the pair has > 10,000 vertices: the scale comes from the middle of the
    # shared latitude range (59.95°), no shortest line. True distance is about 5.56 km.
    dense = "LINESTRING(" + ", ".join(f"0 {50 + 10 * i / 10_000}" for i in range(10_001)) + ")"
    other = "LINESTRING(0.1 59.9, 0.1 60.1)"
    assert _pair(_sql("withinDistance 6 km"), dense, other)
    assert not _pair(_sql("notWithinDistance 6 km"), dense, other)
    assert not _pair(_sql("withinDistance 5 km"), dense, other)
