"""FELN / Relation grammar."""

from __future__ import annotations

import pytest

from feln import FELN, Relation, parse_relation


def test_two_layers_with_distance() -> None:
    query = FELN(
        layers=["wells", "pipeline"],
        where=["", "status = 'IN-SERVICE'"],
        relations=["withinDistance 5 miles"],
    )
    assert len(query.layers) == 2
    assert len(query.relations) == 1


def test_rejects_wrong_where_count() -> None:
    with pytest.raises(ValueError, match="where must have 2 entries"):
        FELN(layers=["wells", "pipeline"], where=[""], relations=["intersects"])


def test_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="Unknown relation kind"):
        FELN(layers=["a", "b"], where=["", ""], relations=["overlaps"])


def test_parse_empty_is_none() -> None:
    assert parse_relation("").kind == "none"
    assert parse_relation("   ").kind == "none"


def test_parse_distance_case_insensitive() -> None:
    parsed = parse_relation("WITHINDISTANCE 2.5 km")
    assert parsed.kind == "withinDistance"
    assert parsed.distance == 2.5
    assert parsed.unit == "km"


def test_same_ignores_secondary_order() -> None:
    left = FELN(
        layers=["wells", "pipeline", "counties"],
        where=["", "", ""],
        relations=["intersects", "within"],
    )
    right = FELN(
        layers=["wells", "counties", "pipeline"],
        where=["", "", ""],
        relations=["within", "intersects"],
    )
    assert left.same(right)


def test_same_within_equals_inside() -> None:
    left = FELN(layers=["wells", "counties"], where=["", ""], relations=["within"])
    right = FELN(layers=["wells", "counties"], where=["", ""], relations=["inside"])
    assert left.same(right)


def test_same_distance_unit_conversion() -> None:
    miles = Relation(kind="withinDistance", distance=5.0, unit="miles")
    km = Relation(kind="withinDistance", distance=8.0467, unit="kilometers")
    assert miles.same(km)


@pytest.mark.parametrize(
    "rel", ["withinDistance -5 km", "withinDistance nan km", "notWithinDistance inf m"]
)
def test_parse_rejects_bad_distance(rel: str) -> None:
    with pytest.raises(ValueError, match="finite"):
        parse_relation(rel)


def test_same_pairs_duplicate_secondaries_by_filter() -> None:
    a = FELN(layers=["P", "W", "W"], where=["", "x = 1", "x = 2"], relations=["within", "within"])
    b = FELN(layers=["P", "W", "W"], where=["", "x = 2", "x = 1"], relations=["within", "within"])
    assert a.same(b)


def test_same_distance_is_exact() -> None:
    # The Lean checker compares exact metres; a tolerance made same() pass a proved superset.
    five = Relation(kind="withinDistance", distance=5.0, unit="m")
    assert not five.same(Relation(kind="withinDistance", distance=5.0005, unit="m"))
    assert Relation(kind="withinDistance", distance=1.0, unit="mile").same(
        Relation(kind="withinDistance", distance=1609.34, unit="m")
    )
