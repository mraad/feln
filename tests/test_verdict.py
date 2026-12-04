"""The Lean checker through its Python exporter. Skipped until `lake build` has run in lean/."""

from __future__ import annotations

import random

import pytest

from feln import FELN, Layers, sample
from scripts.verdict import BINARY, verdicts

pytestmark = pytest.mark.skipif(not BINARY.exists(), reason="run `lake build` in lean/")

GOLD = {
    "layers": ["Wells", "Fields", "Pipelines"],
    "where": ["depth > 100 AND status = 'OPEN'", "", "diameter BETWEEN 10 AND 20"],
    "relations": ["withinDistance 5 km", "notWithinDistance 1 mile"],
}


def _pred(**changes) -> dict:
    return GOLD | changes


@pytest.mark.parametrize(
    ("pred", "expected"),
    [
        # secondaries reordered, conjuncts reordered, units changed, literal flipped
        (
            {
                "layers": ["wells", "Pipelines", "Fields"],
                "where": [
                    "status = 'OPEN' AND 100 < DEPTH",
                    "diameter >= 10 AND diameter <= 20.0",
                    "",
                ],
                "relations": ["notWithinDistance 1609.34 m", "withinDistance 5000 meters"],
            },
            "equiv",
        ),
        # a DOUBLE cast is the number it wraps
        (
            _pred(
                where=[
                    "DEPTH > cast(100.0 as DOUBLE PRECISION) AND status = 'OPEN'",
                    "",
                    GOLD["where"][2],
                ]
            ),
            "equiv",
        ),
        (_pred(relations=["withinDistance 3 km", "notWithinDistance 1 mile"]), "subset"),
        (_pred(relations=["withinDistance 5 km", "notWithinDistance 2 mile"]), "subset"),
        (_pred(where=["depth > 100", "", "diameter BETWEEN 10 AND 20"]), "superset"),
        (
            _pred(where=["depth > 100 OR status = 'OPEN'", "", "diameter BETWEEN 10 AND 20"]),
            "superset",
        ),
        (
            _pred(where=["depth >= 100.5 AND status = 'OPEN'", "", "diameter BETWEEN 10 AND 20"]),
            "subset",
        ),
        # a tighter filter on a NOT EXISTS layer widens the result
        (
            _pred(where=["depth > 100 AND status = 'OPEN'", "", "diameter BETWEEN 12 AND 20"]),
            "superset",
        ),
        (
            _pred(where=["height > 100 AND status = 'OPEN'", "", "diameter BETWEEN 10 AND 20"]),
            "unknown",
        ),
        (_pred(relations=["intersects", "notWithinDistance 1 mile"]), "unknown"),
        (_pred(layers=["Fields", "Wells", "Pipelines"]), "unknown"),
        ({"layers": ["Wells"], "where": ["depth >"], "relations": []}, "unknown"),
        (None, "unknown"),
    ],
)
def test_verdict(pred: dict | None, expected: str) -> None:
    assert verdicts([(GOLD, pred)]) == [expected]


def test_same_is_always_proved_equivalent_on_generated_queries() -> None:
    from conftest import FIXTURE

    layers = list(Layers.load(str(FIXTURE)).layers)
    rng = random.Random(0)
    pairs = []
    for seed in range(200):
        a = sample(random.Random(seed), layers)[1]
        order = list(range(1, len(a.layers)))
        rng.shuffle(order)
        b = FELN(
            layers=[a.layers[0], *(a.layers[i] for i in order)],
            where=[a.where[0], *(a.where[i] for i in order)],
            relations=[a.relations[i - 1] for i in order],
        )
        assert a.same(b)
        pairs.append((a.model_dump(), b.model_dump()))
    assert set(verdicts(pairs)) == {"equiv"}
