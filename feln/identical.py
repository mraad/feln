"""Logical identity of SQL WHERE fragments via sqlglot."""

from __future__ import annotations

import contextlib
from datetime import date
from decimal import Decimal
from functools import lru_cache

import sqlglot
from sqlglot import exp
from sqlglot.optimizer import optimize
from sqlglot.optimizer.normalize import normalize
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.optimizer.qualify_columns import quote_identifiers
from sqlglot.optimizer.simplify import simplify

DIALECT = "duckdb"


def _trim_number(lit: exp.Literal) -> exp.Literal:
    # ``1000.0`` and ``1000`` compare equal in DuckDB; only the digits carry meaning.
    # Exponent forms (``1.0e10``) are left alone: trimming would change the value.
    if lit.is_string or "." not in lit.this or "e" in lit.this.lower():
        return lit
    return exp.Literal.number(lit.this.rstrip("0").rstrip(".") or "0")


def _strip_literal_casts(node: exp.Expression) -> exp.Expression:
    if type(node) is not exp.Cast:
        return _trim_number(node) if isinstance(node, exp.Literal) else node
    inner = node.this
    literal = inner.this if isinstance(inner, exp.Neg) else inner
    if not isinstance(literal, exp.Literal):
        return node
    target = node.to.this.value
    if literal.is_string:
        if target in {"DATE", "TIMESTAMPNTZ", "TIMESTAMP"} and len(literal.this) == 10:
            with contextlib.suppress(ValueError):
                if date.fromisoformat(literal.this).isoformat() == literal.this:
                    return literal
        return node
    value = Decimal(("-" if isinstance(inner, exp.Neg) else "") + literal.this)
    bits = {"TINYINT": 8, "SMALLINT": 16, "INT": 32, "BIGINT": 64}.get(target)
    if bits:
        bound = 1 << (bits - 1)
        if value != value.to_integral_value() or not -bound <= value < bound:
            return node
    elif target != "DOUBLE" or Decimal.from_float(float(value)) != value:
        return node
    trimmed = _trim_number(literal)
    return exp.Neg(this=trimmed) if isinstance(inner, exp.Neg) else trimmed


def parse_where(where: str) -> exp.Expression:
    """DuckDB-dialect AST of *where* with value-preserving literal casts stripped. Raises on bad SQL."""
    return sqlglot.parse_one(where, read=DIALECT).transform(_strip_literal_casts)


@lru_cache(maxsize=4096)
def normalize_where(where: str, dnf: bool = False) -> str:
    """Return a canonical SQL form of *where*, or the stripped original on failure.

    Empty / whitespace-only clauses become ``""``. Parsed as DuckDB, so identifiers
    are case-insensitive (``Pipeline_Distance`` ≡ ``"pipeline_distance"``) and supported value-preserving literal casts
    are dropped (``cast(2 as SMALLINT)`` ≡ ``2``, ``timestamp '…'`` ≡ ``'…'``).
    """
    where = where.strip()
    if not where:
        return ""
    with contextlib.suppress(Exception):
        parsed = parse_where(where)
        # The optimizer can discard precision-changing casts, so it is skipped for them.
        # Identifiers still fold, or a column's case would decide the comparison.
        if any(
            isinstance(c.this.unnest(), (exp.Literal, exp.Neg)) for c in parsed.find_all(exp.Cast)
        ):
            parsed = normalize_identifiers(parsed, dialect=DIALECT)
            return quote_identifiers(parsed, dialect=DIALECT).sql(dialect=DIALECT)
        parsed = optimize(parsed, dialect=DIALECT)
        # Normalization can expand BETWEEN/OR after optimize's final sort.
        return simplify(normalize(parsed, dnf=dnf)).sql(dialect=DIALECT)
    return where


def identical(where1: str, where2: str) -> bool:
    """True if two WHERE fragments are the same string or logically equivalent."""
    if where1 == where2:
        return True
    a, b = where1.strip(), where2.strip()
    if a == b:
        return True
    na, nb = normalize_where(a), normalize_where(b)
    return bool(na) and na == nb
