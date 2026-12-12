"""Relate a predicted FELN to its reference in the FELN model, with the checker proved in ``lean/``.

    cd lean && lake build && cd ..
    uv run python scripts/verdict.py predictions.jsonl      # rows with "gold" and "pred", as predict.py writes

In this model: ``equiv`` (same result always), ``subset`` (prediction never returns a wrong feature),
``superset`` (prediction never misses one), ``unknown`` (nothing proved; says nothing about the pair).

Lean proves the checker; this file is trusted, not proved. It decides how SQL text becomes the
checker's input: sqlglot's parse, ``normalize_where`` for the text of opaque tests, the unit table.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import pathlib
import subprocess
import sys
import tempfile
from decimal import Decimal
from fractions import Fraction
from typing import Any

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

from feln import FELN, Layers, feln_to_sql
from feln.generate import INT_TYPES
from feln.identical import DIALECT, normalize_where, parse_where
from feln.model import canon_kind, parse_relation
from feln.sanitize import sanitize_where_clause
from feln.units import exact_meters, to_meters

BINARY = pathlib.Path(__file__).parent.parent / "lean" / ".lake" / "build" / "bin" / "feln-verdict"
_OPS = {exp.LT: "lt", exp.LTE: "le", exp.GT: "gt", exp.GTE: "ge"}
_FLIP = {"lt": "gt", "le": "ge", "gt": "lt", "ge": "le"}


def _number(node: exp.Expression) -> Fraction | None:
    # ``parse_where`` keeps ``cast(545.628 as DOUBLE)`` because the double is not exactly 545.628.
    # Here the literal counts at its decimal value, cast or not.
    if type(node) is exp.Cast and node.to.this == exp.DataType.Type.DOUBLE:
        node = node.this
    sign = -1 if isinstance(node, exp.Neg) else 1
    lit = node.this if isinstance(node, exp.Neg) else node
    if isinstance(lit, exp.Literal) and not lit.is_string:
        return sign * Fraction(Decimal(lit.this))
    return None


def _column(node: exp.Expression) -> str | None:
    return node.name.lower() if isinstance(node, exp.Column) and not node.table else None


def _cmp(col: str, op: str, lit: Fraction) -> dict:
    return {"atom": {"a": {"cmp": {"col": col, "op": op, "lit": lit}}}}


def _ordered(types: dict[str, str] | None, col: str, value: Fraction) -> bool:
    if types is None:
        return True
    # A rounded threshold can collapse the strict ordering Lean assumes.
    if types[col] == "Double":
        return float(value) == value
    return types[col] in INT_TYPES and value.denominator == 1 and abs(value) < 2**53


def _where(node: exp.Expression, types: dict[str, str] | None = None) -> dict:
    """AND / OR split only where they are not under a NOT; everything else is one atom."""
    if isinstance(node, exp.Paren):
        return _where(node.this, types)
    if isinstance(node, (exp.And, exp.Or)):
        key = "and" if isinstance(node, exp.And) else "or"
        return {key: {"a": _where(node.this, types), "b": _where(node.expression, types)}}
    # Reuse the value-preserving cast checks only for integer predicates.
    if types is not None and node.find(exp.Cast) is not None:
        if all(types[c.name.lower()] in INT_TYPES for c in node.find_all(exp.Column)) and all(
            c.to.this.value in {"SMALLINT", "INT", "BIGINT"} for c in node.find_all(exp.Cast)
        ):
            node = parse_where(node.sql(dialect=DIALECT))
    if type(node) in _OPS:
        op = _OPS[type(node)]
        for left, right, name in (
            (node.this, node.expression, op),
            (node.expression, node.this, _FLIP[op]),
        ):
            col, lit = _column(left), _number(right)
            if col is not None and lit is not None and _ordered(types, col, lit):
                return _cmp(col, name, lit)
    if type(node) is exp.Between:
        col, low, high = _column(node.this), _number(node.args["low"]), _number(node.args["high"])
        if (
            col is not None
            and low is not None
            and high is not None
            and _ordered(types, col, low)
            and _ordered(types, col, high)
        ):
            return {"and": {"a": _cmp(col, "ge", low), "b": _cmp(col, "le", high)}}
    if types is None:
        sql = normalize_where(node.sql(dialect=DIALECT))
    else:
        sql = normalize_identifiers(node, dialect=DIALECT).sql(dialect=DIALECT, identify=True)
    return {"atom": {"a": {"other": {"sql": sql}}}}


def validate_query(feln: FELN, catalog: Layers) -> None:
    """Check compiler acceptance and bind column names to their own layer."""
    feln_to_sql(feln, catalog)
    for name, where in zip(feln.layers, feln.where, strict=True):
        layer = catalog.find_layer(name)
        sanitize_where_clause(where, (c.name for c in layer.columns))


def _query(feln: FELN, catalog: Layers | None) -> dict:
    if catalog is not None:
        validate_query(feln, catalog)
    filters = []
    for name, where in zip(feln.layers, feln.where, strict=True):
        types = None
        if catalog is not None:
            types = {c.name.lower(): c.dtype for c in catalog.find_layer(name).columns}
        if not where.strip():
            filters.append("tt")
            continue
        node = parse_one(where, read=DIALECT) if types is not None else parse_where(where)
        filters.append(_where(node, types))
    secs = []
    for name, where, rel in zip(feln.layers[1:], filters[1:], feln.relations, strict=True):
        relation = parse_relation(rel)
        kind = canon_kind(relation.kind)
        if kind == "none":
            if where != "tt":
                raise ValueError("no-op relation with a filter")
            continue  # no join: the layer does not constrain the result
        if "Distance" in kind:
            metres = exact_meters(relation.distance, relation.unit)
            if metres is None:
                raise ValueError(f"unknown unit {relation.unit!r}")
            if catalog is not None:
                # Use the same rounded product as the SQL compiler.
                metres = Fraction(to_meters(relation.distance, relation.unit))
            kind = {"dwithin": {"d": metres}}
        secs.append(
            {
                "layer": name.strip().lower(),
                "filter": where,
                "kind": kind,
                "neg": relation.kind == "notWithinDistance",
            }
        )
    return {"layer": feln.layers[0].strip().lower(), "filter": filters[0], "secs": secs}


def _fractions(obj):
    if isinstance(obj, Fraction):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from _fractions(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _fractions(value)


def _scaled(obj: Any, scale: int) -> Any:
    if isinstance(obj, Fraction):
        return int(obj * scale)
    if isinstance(obj, dict):
        return {k: _scaled(v, scale) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scaled(v, scale) for v in obj]
    return obj


def export(gold: FELN, pred: FELN, catalog: Layers | None = None) -> dict:
    """One checker input. Every number in the pair is multiplied by one positive integer so
    all become integers; that keeps each comparison, so it keeps each query's result."""
    pair = {"gold": _query(gold, catalog), "pred": _query(pred, catalog)}
    scale = math.lcm(*(f.denominator for f in _fractions(pair)))
    return _scaled(pair, scale)


def verdicts(pairs: list[tuple[dict, dict | None]], *, catalog: Layers | None = None) -> list[str]:
    """Verdict per ``(gold meta, pred meta)``. Failed exports and catalog checks give ``unknown``."""
    if not BINARY.exists():
        raise FileNotFoundError(f"{BINARY} missing: run `lake build` in lean/")
    out = ["unknown"] * len(pairs)
    sent, lines = [], []
    for i, (gold, pred) in enumerate(pairs):
        try:
            lines.append(
                json.dumps(export(FELN(**gold), FELN(**(pred or {})), catalog), ensure_ascii=False)
            )
        except (ValueError, TypeError, ArithmeticError, SqlglotError):
            continue
        sent.append(i)
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl") as tmp:
        tmp.write("".join(line + "\n" for line in lines))
        tmp.flush()
        result = subprocess.run([BINARY, tmp.name], capture_output=True, text=True, check=True)
    for i, verdict in zip(sent, result.stdout.split(), strict=True):
        out[i] = verdict
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Proved verdict per gold/pred pair.")
    parser.add_argument(
        "rows", type=pathlib.Path, help='.jsonl of {"gold": meta, "pred": meta, ...}'
    )
    parser.add_argument("-o", "--out", type=pathlib.Path, help="rows again, with a 'verdict' field")
    parser.add_argument(
        "--catalog", type=pathlib.Path, help="Validate both queries against Layers.json"
    )
    args = parser.parse_args()
    catalog = Layers.load(str(args.catalog)) if args.catalog else None
    rows = [json.loads(line) for line in args.rows.read_text().splitlines() if line.strip()]
    found = verdicts([(r["gold"], r.get("pred")) for r in rows], catalog=catalog)
    if args.out:
        with args.out.open("w") as out:
            for row, verdict in zip(rows, found, strict=True):
                out.write(json.dumps(row | {"verdict": verdict}, ensure_ascii=False) + "\n")
    # Report structural agreement separately from model equivalence.
    table = collections.Counter(
        ("exact" if r.get("exact") else "not exact", v) for r, v in zip(rows, found, strict=True)
    )
    json.dump(
        {f"{exact} / {v}": n for (exact, v), n in sorted(table.items())}, sys.stdout, indent=2
    )
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
