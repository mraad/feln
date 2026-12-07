"""Length units used by distance relations and DuckDB ST_DWithin."""

from __future__ import annotations

import math
from fractions import Fraction

# One degree of arc on the mean-radius sphere (6,371,008.8 m), the scale of the distance test.
METERS_PER_DEGREE = 111_194.93
# One degree of longitude at 85°, the shortest planar degree the prefilter allows for.
METERS_PER_DEGREE_AT_85 = METERS_PER_DEGREE * math.cos(math.radians(85))

METERS_PER: dict[str, float] = {
    "m": 1.0,
    "meter": 1.0,
    "meters": 1.0,
    "km": 1000.0,
    "kilometer": 1000.0,
    "kilometers": 1000.0,
    "ft": 0.3048,
    "foot": 0.3048,
    "feet": 0.3048,
    "mi": 1609.34,
    "mile": 1609.34,
    "miles": 1609.34,
    "yd": 0.9144,
    "yard": 0.9144,
    "yards": 0.9144,
}


def to_meters(distance: float, unit: str) -> float | None:
    """Convert *distance* in *unit* to metres. ``None`` if the unit is unknown."""
    factor = METERS_PER.get(unit.strip().lower())
    if factor is None:
        return None
    return distance * factor


def exact_meters(distance: float, unit: str) -> Fraction | None:
    """*distance* in metres as an exact decimal product; the Lean exporter uses this value too."""
    factor = METERS_PER.get(unit.strip().lower())
    if factor is None:
        return None
    return Fraction(repr(distance)) * Fraction(repr(factor))
