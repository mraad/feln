"""Translation validation: every proved verdict must hold on real DuckDB results.

Lean proves the checker against its model of a query (lean/Feln/Semantics.lean). The step
from FELN text to checker input (scripts/verdict.py) and from FELN to SQL (feln/sql.py) is
trusted, not proved. This test runs both queries of each proved pair on random synthetic
databases and checks the result sets: `equiv` P = R, `subset` P ⊆ R, `superset` R ⊆ P.
A failure here is a defect in the exporter, the SQL compiler or the Lean model.
"""

from __future__ import annotations

import random
import re

import pytest

from feln import FELN, Layers, feln_to_sql, sample
from scripts.verdict import BINARY, verdicts

pytestmark = pytest.mark.skipif(not BINARY.exists(), reason="run `lake build` in lean/")

_DIST = re.compile(r"^(withinDistance|notWithinDistance) (\S+) (.+)$")


def _database(rng: random.Random, catalog: Layers):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect()
    try:
        con.execute("LOAD spatial")
    except duckdb.Error:
        pytest.skip("DuckDB spatial extension not installed")
    for layer in catalog.layers:
        cols = [c for c in layer.columns]
        rows = []
        for oid in range(1, 41):
            x, y = rng.uniform(9.0, 11.0), rng.uniform(59.5, 60.5)
            if layer.stype == "Point":
                geom = f"POINT({x} {y})"
            elif layer.stype == "Polyline":
                geom = f"LINESTRING({x} {y}, {x + rng.uniform(-0.3, 0.3)} {y + rng.uniform(-0.2, 0.2)})"
            else:
                d = rng.uniform(0.02, 0.15)
                geom = f"POLYGON(({x} {y}, {x + d} {y}, {x + d} {y + d}, {x} {y + d}, {x} {y}))"
            vals = []
            for c in cols:
                if rng.random() < 0.1:
                    vals.append("NULL")  # SQL NULL must stay "not TRUE", as in the Lean model
                elif c.dtype in ("Double", "Integer") and c.minmax:
                    vals.append(repr(rng.uniform(*c.minmax)))
                elif c.dtype == "Integer":
                    vals.append(rng.choice(c.values))
                else:
                    vals.append("'" + rng.choice(c.values).replace("'", "''") + "'")
            rows.append(f"({oid}, '{geom}'::GEOMETRY, {', '.join(vals)})")
        names = ", ".join(["OBJECTID", "geometry", *(c.name for c in cols)])
        con.execute(
            f"CREATE TABLE {layer.table_name} AS SELECT * FROM (VALUES {', '.join(rows)}) t({names})"
        )
    return con


def _scale(rel: str, factor: float) -> str:
    m = _DIST.match(rel)
    return f"{m[1]} {float(m[2]) * factor:g} {m[3]}" if m else rel


def _mutants(gold: FELN) -> list[FELN]:
    """Predictions that are narrower, wider or unrelated, so every verdict occurs."""
    out = []
    for factor in (0.5, 2.0):
        out.append(
            gold.model_copy(update={"relations": [_scale(r, factor) for r in gold.relations]})
        )
    if gold.layers[0] == "Wells":
        w = gold.where[0]
        out.append(
            gold.model_copy(
                update={
                    "where": [f"({w}) AND DEPTH > 2500" if w else "DEPTH > 2500", *gold.where[1:]]
                }
            )
        )
        out.append(
            gold.model_copy(
                update={"where": [f"({w}) OR DEPTH > 2500" if w else "", *gold.where[1:]]}
            )
        )
    out.append(gold.model_copy(update={"where": ["", *gold.where[1:]]}))
    return out


def test_proved_verdicts_hold_on_duckdb(catalog: Layers) -> None:
    layers = list(catalog.layers)
    pairs = []
    for seed in range(120):
        gold = sample(random.Random(seed), layers)[1]
        pairs += [(gold, pred) for pred in _mutants(gold)]
    found = verdicts([(g.model_dump(), p.model_dump()) for g, p in pairs], catalog=catalog)
    checked = {"equiv": 0, "subset": 0, "superset": 0}
    for db_seed in range(3):
        con = _database(random.Random(db_seed), catalog)

        def run(q: FELN, con=con) -> set[int]:
            return {row[0] for row in con.execute(feln_to_sql(q, catalog)).fetchall()}

        for (gold, pred), verdict in zip(pairs, found, strict=True):
            if verdict == "unknown":
                continue
            r, p = run(gold), run(pred)
            ok = {"equiv": p == r, "subset": p <= r, "superset": r <= p}[verdict]
            assert ok, (verdict, gold, pred, sorted(p - r), sorted(r - p))
            checked[verdict] += 1
    # the test must exercise every affirmative verdict, not pass by finding none
    assert min(checked.values()) >= 30, checked


def test_double_rounding_breaks_model_only_subset(catalog):
    import duckdb

    gold, pred = [
        FELN(layers=["Wells"], where=[f"DEPTH {condition}"], relations=[])
        for condition in ("> 100", ">= 100.000000000000001")
    ]
    pairs = [(gold.model_dump(), pred.model_dump())]
    assert verdicts(pairs) == ["subset"]
    with duckdb.connect() as con:
        con.execute("CREATE TABLE Wells AS SELECT 1 AS OBJECTID, 100::DOUBLE AS DEPTH")
        assert con.execute(feln_to_sql(gold, catalog)).fetchall() == []
        assert con.execute(feln_to_sql(pred, catalog)).fetchall() == [(1,)]
    assert verdicts(pairs, catalog=catalog) == ["unknown"]
