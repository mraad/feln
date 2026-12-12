"""Have an OpenAI-compatible model (e.g. vLLM) turn FELN ``text`` into ``meta`` and score it against the reference.

The model sees the FELN rules, the catalog (Layers.json) and three worked examples drawn from outside the sample,
and answers through a JSON schema. Scores are feln's own: exact match (``FELN.same``) and ``FELNCompare.partial``,
plus the proved verdict of ``scripts/verdict.py`` when ``lean/`` is built.

    uv run python scripts/predict.py FELN.json Layers.json --base-url http://127.0.0.1:8000/v1 \\
        --model Qwen/Qwen3-Coder-Next-FP8 -n 300 -o predictions.jsonl
"""

from __future__ import annotations

import argparse
import collections
import json
import pathlib
import random
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from feln import FELN, FELNCompare, Layers
from feln.identical import identical
from feln.model import parse_relation

try:
    from scripts.verdict import BINARY, validate_query, verdicts
except ImportError:  # run as a script: scripts/ itself is on the path
    from verdict import BINARY, validate_query, verdicts

RULES = """You translate a GIS request into FELN (Find Existing Location with N layers), a JSON object:
- "layers": layer names from the catalog, the layer whose features are returned FIRST, then each related layer.
- "where": one DuckDB SQL WHERE expression per layer, same order as "layers"; "" means no filter on that layer.
- "relations": one per related layer (len(layers) - 1), how the FIRST layer relates to it: "within" (inside),
  "contains", "intersects", "withinDistance <n> <unit>" or "notWithinDistance <n> <unit>" (unit as the request says it).
Use only column names from the catalog. Follow each column's hints: coded columns compare the code, not the label,
with the cast the hint shows; numeric columns use the cast the hint shows. A subtype word ("villas", "churches")
filters the layer's subtype column by its keyval code, e.g. buildingtypeid = CAST(<code> AS SMALLINT).
All conditions on one layer go in that layer's single "where" string, joined with AND (or OR as the request says):
"where" has exactly one entry per layer. Return only the JSON object."""

SCHEMA = {
    "type": "object",
    "properties": {
        "layers": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "where": {"type": "array", "items": {"type": "string"}},
        "relations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["layers", "where", "relations"],
}


def catalog_text(path: pathlib.Path, values: int) -> str:
    """Layers.json without what carries nothing for the model (uri, empty ranges, nulls), sample values capped."""
    layers = []
    for layer in json.loads(path.read_text())["layers"]:
        columns = []
        for c in layer.get("columns", []):
            kept = {k: v for k, v in c.items() if v not in (None, [], {}, "")}
            if "values" in kept:
                kept["values"] = kept["values"][:values]
            columns.append(kept)
        brief = {
            k: layer.get(k)
            for k in ("name", "alias", "stype", "display", "subtype", "hints")
            if layer.get(k)
        }
        layers.append(brief | {"columns": columns})
    return json.dumps({"layers": layers}, ensure_ascii=False)


def stratified(rows: list[dict], n: int, seed: int) -> tuple[list[int], list[int]]:
    """n row indexes in proportion to the layer count, and one example index per layer count outside them."""
    rng = random.Random(seed)
    by_size = collections.defaultdict(list)
    for i, row in enumerate(rows):
        by_size[len(row["meta"]["layers"])].append(i)
    capacity = len(rows) - len(by_size)
    if not 0 <= n <= capacity:
        raise ValueError(f"sample size must be between 0 and {capacity} after holding out examples")
    groups = [idx for _, idx in sorted(by_size.items())]
    quotas = [n * len(idx) / len(rows) for idx in groups]
    counts = [min(round(q), len(idx) - 1) for idx, q in zip(groups, quotas, strict=True)]
    while sum(counts) < n:
        available = (i for i, idx in enumerate(groups) if counts[i] < len(idx) - 1)
        i = max(available, key=lambda i: quotas[i] - counts[i])
        counts[i] += 1
    picked, examples = [], []
    for idx, take in zip(groups, counts, strict=True):
        rng.shuffle(idx)
        picked.extend(idx[:take])
        examples.append(idx[take])
    return sorted(picked[:n]), examples


def ask(
    base_url: str, model: str, system: str, text: str, timeout: float
) -> tuple[dict | None, str, float]:
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
        "temperature": 0,
        "max_tokens": 1024,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "feln", "schema": SCHEMA},
        },
    }
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    start = time.time()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as res:
            content = json.load(res)["choices"][0]["message"]["content"] or ""
    except Exception as err:  # a failed request is a failed prediction, not a stopped run
        return None, f"request failed: {err}", time.time() - start
    try:
        return json.loads(content), "", time.time() - start
    except json.JSONDecodeError:
        return None, f"not JSON: {content[:200]}", time.time() - start


def score(gold: FELN, raw: dict | None, error: str, catalog: Layers | None = None) -> dict:
    if raw is None:
        return {"valid": False, "error": error, "exact": False, "partial": 0.0}
    try:
        pred = FELN(**raw)
        if catalog is not None:
            validate_query(pred, catalog)
    except Exception as err:  # pydantic: lengths, unknown relation kind
        return {
            "valid": False,
            "error": f"invalid FELN: {err}".splitlines()[0],
            "exact": False,
            "partial": 0.0,
        }
    same_layers = sorted(x.lower() for x in pred.layers) == sorted(x.lower() for x in gold.layers)
    return {
        "valid": True,
        "exact": gold.same(pred),
        "partial": round(FELNCompare.partial(gold, pred), 4),
        "primary_ok": pred.layers[0].lower() == gold.layers[0].lower(),
        "layers_ok": same_layers,
        "where0_ok": pred.layers[0].lower() == gold.layers[0].lower()
        and identical(gold.where[0], pred.where[0]),
        "relations_ok": same_layers and relations_match(gold, pred),
    }


def relations_match(gold: FELN, pred: FELN) -> bool:
    """Each gold relation has its own matching predicted one (Relation.same: inside = within, units in metres)."""
    unused = [parse_relation(r) for r in pred.relations]
    for rel in map(parse_relation, gold.relations):
        match = next((p for p in unused if rel.same(p)), None)
        if match is None:
            return False
        unused.remove(match)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Score a model's FELN meta from text against the reference."
    )
    parser.add_argument("feln", type=pathlib.Path, help="JSON array or JSONL of {text, meta}")
    parser.add_argument(
        "catalog", type=pathlib.Path, help="Layers.json the FELN was generated from"
    )
    parser.add_argument("--base-url", required=True, help="OpenAI-compatible API, ending in /v1")
    parser.add_argument("--model", required=True)
    parser.add_argument("-n", type=int, default=300)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--values", type=int, default=10, help="sample values shown per column")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("-o", "--out", type=pathlib.Path, required=True, help="predictions .jsonl")
    args = parser.parse_args()

    catalog = Layers.load(str(args.catalog))
    rows = (
        [json.loads(line) for line in args.feln.read_text().splitlines() if line.strip()]
        if args.feln.suffix == ".jsonl"
        else json.loads(args.feln.read_text())
    )
    try:
        picked, examples = stratified(rows, args.n, args.seed)
    except ValueError as err:
        parser.error(str(err))
    shots = "\n\n".join(
        f"Request: {rows[i]['text']}\nFELN: {json.dumps(rows[i]['meta'])}" for i in examples
    )
    system = (
        f"{RULES}\n\nCatalog:\n{catalog_text(args.catalog, args.values)}\n\nExamples:\n\n{shots}"
    )
    print(f"{len(picked)} rows, system prompt {len(system):,} characters", file=sys.stderr)

    def run(i: int) -> dict:
        raw, error, seconds = ask(args.base_url, args.model, system, rows[i]["text"], args.timeout)
        gold = FELN(**rows[i]["meta"])
        return {
            "index": i,
            "text": rows[i]["text"],
            "gold": rows[i]["meta"],
            "pred": raw,
            "seconds": round(seconds, 2),
        } | score(gold, raw, error, catalog)

    results = []
    with ThreadPoolExecutor(args.workers) as pool, args.out.open("w") as out:
        for k, result in enumerate(pool.map(run, picked), 1):
            results.append(result)
            out.write(json.dumps(result, ensure_ascii=False) + "\n")
            if k % 25 == 0:
                print(f"{k}/{len(picked)}", file=sys.stderr)

    if BINARY.exists():
        pairs = [(r["gold"], r["pred"]) for r in results]
        for result, verdict in zip(results, verdicts(pairs, catalog=catalog), strict=True):
            result["verdict"] = verdict
        args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results))
    else:
        print("no proved verdicts: run `lake build` in lean/", file=sys.stderr)

    report = summary(results)
    args.out.with_suffix(".summary.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0


def summary(results: list[dict]) -> dict:
    def rate(items: list[dict], key: str) -> float:
        return round(sum(bool(r.get(key)) for r in items) / len(items), 3) if items else 0.0

    groups = {"all": results}
    for size in sorted({len(r["gold"]["layers"]) for r in results}):
        groups[f"{size} layer(s)"] = [r for r in results if len(r["gold"]["layers"]) == size]
    for primary in sorted({r["gold"]["layers"][0] for r in results}):
        groups[f"primary {primary}"] = [r for r in results if r["gold"]["layers"][0] == primary]
    seconds = sorted(r["seconds"] for r in results)
    return {
        "rows": len(results),
        "median_seconds": seconds[len(seconds) // 2],
        "groups": {
            name: {
                "rows": len(items),
                "exact": rate(items, "exact"),
                "partial_mean": round(sum(r["partial"] for r in items) / len(items), 3),
                "valid": rate(items, "valid"),
                "primary_ok": rate(items, "primary_ok"),
                "layers_ok": rate(items, "layers_ok"),
                "where0_ok": rate(items, "where0_ok"),
                "relations_ok": rate(items, "relations_ok"),
                # proved in the FELN model; "unknown" is not a miss (scripts/verdict.py)
                "verdict": dict(collections.Counter(r["verdict"] for r in items if "verdict" in r)),
            }
            for name, items in groups.items()
        },
        "errors": collections.Counter(
            r["error"].split(":")[0] for r in results if r.get("error")
        ).most_common(),
    }


if __name__ == "__main__":
    raise SystemExit(main())
