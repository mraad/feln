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


def test_invalid_prediction_column(catalog):
    from feln import FELN
    from scripts.predict import score

    gold = FELN(layers=["Wells"], where=[""], relations=[])
    result = score(gold, gold.model_dump() | {"where": ["missing = 10"]}, "", catalog)
    assert not result["valid"] and "missing" in result["error"]


def test_generated_jsonl_to_catalog_verdict(tmp_path, monkeypatch, catalog):
    import json
    import sys

    from conftest import FIXTURE

    from feln.generate import generate, records_to_jsonl
    from scripts import predict

    if not predict.BINARY.exists():
        pytest.skip("run lake build in lean/")
    rows = generate(catalog, 20, alias_suffix=True)
    source, dest = tmp_path / "generated.jsonl", tmp_path / "results.jsonl"
    source.write_text(records_to_jsonl(rows))
    answers = {row["text"]: row["meta"] for row in rows}

    def replay(url, model, system, text, timeout):
        return answers[text], "", 0.1

    monkeypatch.setattr(predict, "ask", replay)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "predict",
            str(source),
            str(FIXTURE),
            "--model",
            "replay",
            "--base-url",
            "unused",
            "-n",
            "10",
            "-o",
            str(dest),
        ],
    )
    assert predict.main() == 0
    results = [json.loads(line) for line in dest.read_text().splitlines()]
    assert len(results) == 10
    assert all(r["valid"] and r["verdict"] == "equiv" for r in results)
