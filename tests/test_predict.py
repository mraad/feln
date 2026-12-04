import pytest

from scripts.predict import stratified, summary


def test_stratified_fills_sample_and_preserves_holdouts():
    rows = [{"meta": {"layers": ["a"] * size}} for size in [1, 1, 2, 2]]
    picked, examples = stratified(rows, 1, 0)
    assert len(picked) == 1 and len(set(examples)) == 2
    assert set(picked).isdisjoint(examples)
    with pytest.raises(ValueError, match="between 0 and 2"):
        stratified(rows, 3, 0)


def test_summary_counts_verdicts_when_present():
    row = {"gold": {"layers": ["a"]}, "seconds": 1.0, "partial": 1.0, "exact": True, "valid": True}
    groups = summary([row | {"verdict": "equiv"}, row | {"verdict": "unknown"}, row])["groups"]
    assert groups["all"]["verdict"] == {"equiv": 1, "unknown": 1}
