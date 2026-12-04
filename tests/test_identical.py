"""WHERE identity under the DuckDB dialect: case-insensitive identifiers, literal casts dropped."""

from __future__ import annotations

import pytest

from feln import identical, normalize_where


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Pipeline_Distance < 250", '"Pipeline_Distance" < CAST(250 AS DOUBLE)'),
        ("status = 13", "status = cast(13 as SMALLINT)"),
        ("d > timestamp '1995-01-01'", "d > CAST('1995-01-01' AS DATE)"),
        ("d > timestamp '1995-01-01'", "d > '1995-01-01'"),
        ("a = 1 AND (b = 2 OR c = 3)", "(a = 1 AND b = 2) OR (a = 1 AND c = 3)"),
        ("a = 1 AND b = 2", "b = 2 AND a = 1"),
    ],
)
def test_equivalent(left: str, right: str) -> None:
    assert identical(left, right)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("content = 'GAS'", "content = 'gas'"),  # string literals stay case-sensitive
        ("Female > 200 OR Male > 300", "Female > 200 AND Male > 300"),
        ("status = 2 AND depth > 1000", "depth > 1000"),
        ("a = 1", ""),
    ],
)
def test_different(left: str, right: str) -> None:
    assert not identical(left, right)


def test_normalize_falls_back_on_bad_sql() -> None:
    assert normalize_where("garbage (((") == "garbage ((("
    assert normalize_where("   ") == ""


def test_negative_literal_cast_is_stripped():
    assert identical("discovery_type = cast(-1 as INTEGER)", "discovery_type = -1")
    assert not identical("discovery_type = cast(-1 as INTEGER)", "discovery_type = 1")


def test_normalized_ranges_compare_equal_to_their_source():
    where = "depth BETWEEN 0 AND 1 or distance BETWEEN 0 AND 10"
    normalized = normalize_where(where)
    assert normalize_where(normalized) == normalized
    assert identical(where, normalized)


def test_numeric_literals_ignore_trailing_zeros():
    assert identical("DEPTH > cast(1000.0 as DOUBLE PRECISION)", "DEPTH > 1000")
    assert identical("DEPTH BETWEEN 250.0 AND 1000.0", "DEPTH BETWEEN 250 AND 1000")
    assert identical("x = 0.50", "x = 0.5")
    assert not identical("x = 1000.5", "x = 1000")


def test_negative_cast_matches_bare_negative() -> None:
    assert identical("x = CAST(-1.0 AS DOUBLE)", "x = -1.0")
    assert identical("x = CAST(-1.0 AS DOUBLE)", "x = -1")


def test_exponent_is_not_trimmed() -> None:
    assert not identical("x = 1.0e10", "x = 1.0e1")


@pytest.mark.parametrize(
    ("expression", "bare"),
    [
        ("CAST(1.9 AS INT)", "1.9"),  # DuckDB spells INTEGER as INT
        ("CAST(128 AS TINYINT)", "128"),
        ("CAST(9007199254740993 AS DOUBLE)", "9007199254740993"),
        ("CAST('2020-01-02 03:04:05' AS DATE)", "'2020-01-02 03:04:05'"),
    ],
)
def test_value_changing_cast_is_preserved(expression, bare):
    where = f"x = {expression}"
    assert normalize_where(where) == f'"x" = {expression}'  # cast kept, column folded
    assert not identical(where, f"x = {bare}")


def test_kept_cast_does_not_make_columns_case_sensitive() -> None:
    # 545.628 is not a double, so the cast stays; the column name must still fold.
    assert identical(
        "Pipeline_Distance >= cast(545.628 as DOUBLE PRECISION)",
        '"pipeline_distance" >= CAST(545.628 AS DOUBLE)',
    )
    assert not identical("d >= cast(545.628 as DOUBLE)", "d >= cast(545.629 as DOUBLE)")
    assert not identical(
        "name = 'A' AND d > cast(0.1 as DOUBLE)", "name = 'a' AND d > cast(0.1 as DOUBLE)"
    )
