"""Algebraic properties of the comparison scores, over generated FELNs.

These are the Python half of the statements `lean/` proves about the query meaning:
a property that fails here is a bug or does not belong in the formal spec.
"""

from __future__ import annotations

import itertools
import random

import pytest

from feln import FELN, FELNCompare, Layers, sample

SEEDS = range(300)


def _shuffled(feln: FELN, rng: random.Random) -> FELN:
    """Same query, secondaries in another order."""
    order = list(range(1, len(feln.layers)))
    rng.shuffle(order)
    return FELN(
        layers=[feln.layers[0], *(feln.layers[i] for i in order)],
        where=[feln.where[0], *(feln.where[i] for i in order)],
        relations=[feln.relations[i - 1] for i in order],
    )


@pytest.fixture(scope="module")
def felns() -> list[FELN]:
    from conftest import FIXTURE

    layers = list(Layers.load(str(FIXTURE)).layers)
    return [sample(random.Random(seed), layers)[1] for seed in SEEDS]


def test_identity(felns: list[FELN]) -> None:
    for a in felns:
        assert a.same(a)
        assert FELNCompare.structural(a, a) == pytest.approx(1.0)
        assert FELNCompare.partial(a, a) == pytest.approx(1.0)
        assert FELNCompare.cost(a, a) == pytest.approx(0.0)


def test_secondary_order_is_irrelevant(felns: list[FELN]) -> None:
    rng = random.Random(0)
    for a in felns:
        b = _shuffled(a, rng)
        assert a.same(b) and b.same(a)
        assert FELNCompare.structural(a, b) == pytest.approx(1.0)
        assert FELNCompare.partial(a, b) == pytest.approx(1.0)


def test_scores_are_bounded_and_symmetric(felns: list[FELN]) -> None:
    for a, b in itertools.combinations(felns[:60], 2):
        assert a.same(b) == b.same(a)
        for score in (FELNCompare.structural, FELNCompare.partial):
            ab, ba = score(a, b), score(b, a)
            assert 0.0 <= ab <= 1.0 + 1e-9
            assert ab == pytest.approx(ba), (a, b)
        if a.same(b):
            assert FELNCompare.structural(a, b) == pytest.approx(1.0)
            assert FELNCompare.partial(a, b) == pytest.approx(1.0)


def test_score_ignores_secondary_order_of_either_side(felns: list[FELN]) -> None:
    rng = random.Random(1)
    for a, b in itertools.pairwise(felns[:120]):
        b2 = _shuffled(b, rng)
        assert FELNCompare.structural(a, b) == pytest.approx(FELNCompare.structural(a, b2)), (a, b)
        assert FELNCompare.partial(a, b) == pytest.approx(FELNCompare.partial(a, b2)), (a, b)
