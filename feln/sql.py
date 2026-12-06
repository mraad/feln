"""DuckDB spatial SQL for a FELN query against a layers-json catalog."""

from __future__ import annotations

from textwrap import dedent

from layers_json.layers import Layer, Layers

from .model import FELN, Relation, parse_relation
from .sanitize import sanitize_identifier, sanitize_where_clause, table_ident
from .units import METERS_PER_DEGREE, METERS_PER_DEGREE_AT_85, to_meters

# The prefilter radius is metres / METERS_PER_DEGREE_AT_85: constant, so DuckDB keeps its R-tree
# spatial join (a per-row radius falls back to a nested loop), and wide enough below |lat| 85.
_SHORT_SPAN = 0.1  # degrees of latitude: a shape this short is measured at its own latitude
_GEOS_VERTICES = 10_000  # above this many vertices per pair, ST_Distance_GEOS beats ST_Distance


def _scale_x(geom: str, k: str) -> str:
    """*geom* with longitude multiplied by the SQL expression *k*."""
    return f"ST_Affine({geom}, {k}, 0, 0, 1, 0, 0)"


class FELNToDuckDB:
    """CTE chain: filtered L0..Ln, one join CTE per spatial relation, L0 rows in every J_i.

    Geometry is EPSG:4326 longitude/latitude, the layers-json export contract, so distances are
    spherical approximations in metres (docs/distance.md). Pass ``metric=True`` when the geometry column is already in metres (feln-dsl's ``geom_m``).
    """

    def __init__(
        self, objectid: str | None = None, geometry: str | None = None, *, metric: bool = False
    ) -> None:
        self.objectid = objectid or "OBJECTID"
        self.geometry = geometry or "geometry"
        self.metric = metric

    def __call__(
        self,
        layers: list[Layer],
        wheres: list[str],
        relations: list[Relation],
        st_as: str | None = None,
    ) -> str:
        n = len(layers)
        if n == 0:
            raise ValueError("layers must contain at least one layer.")
        if len(wheres) != n:
            raise ValueError(f"wheres must have {n} entries, got {len(wheres)}.")
        if len(relations) != n - 1:
            raise ValueError(
                f"relations must have {n - 1} entries for {n} layers, got {len(relations)}."
            )
        if n == 1:
            return self._single_layer(layers[0], wheres[0], st_as)

        objectid = sanitize_identifier(self.objectid)
        geometry = sanitize_identifier(self.geometry)
        cte_parts: list[str] = []
        for i, (layer, where) in enumerate(zip(layers, wheres, strict=True)):
            table = table_ident(layer.name, layer.table_name)
            where_clause = f" WHERE {sanitize_where_clause(where)}" if where else ""
            cte_parts.append(
                f"L{i} AS (\n    SELECT {objectid}, {geometry}\n    FROM {table}{where_clause}\n)"
            )

        join_indices: list[int] = []
        for i, relation in enumerate(relations):
            if relation.kind == "none":
                if wheres[i + 1]:
                    raise ValueError(
                        f"Relation {i} is a no-op but layer '{layers[i + 1].name}' "
                        f"has a non-empty WHERE clause ('{wheres[i + 1]}'). "
                        f"A no-op relation skips the spatial join, so the secondary "
                        f"layer's filter would be silently ignored."
                    )
                continue
            if relation.kind == "notWithinDistance":
                near = self._dwithin(f"A.{geometry}", f"B.{geometry}", self._distance_m(relation))
                cte_parts.append(
                    f"J{i} AS (\n"
                    f"    SELECT A.{objectid}\n"
                    f"    FROM L0 A\n"
                    f"    WHERE NOT EXISTS (\n"
                    f"        SELECT 1 FROM L{i + 1} B\n"
                    f"        WHERE {near}\n"
                    f"    )\n"
                    f")"
                )
            else:
                on_clause = self._on_clause(relation, f"A.{geometry}", f"B.{geometry}")
                cte_parts.append(
                    f"J{i} AS (\n"
                    f"    SELECT DISTINCT A.{objectid}\n"
                    f"    FROM L0 A\n"
                    f"    JOIN L{i + 1} B\n"
                    f"    ON {on_clause}\n"
                    f")"
                )
            join_indices.append(i)

        if not join_indices:
            return self._single_layer(layers[0], wheres[0], st_as)

        table0 = table_ident(layers[0].name, layers[0].table_name)
        select_clause = ",\n    ".join(self._select_columns(st_as))
        join_clauses = "\n".join(
            f"JOIN J{i} M{i} ON L.{objectid} = M{i}.{objectid}" for i in join_indices
        )
        cte_str = ",\n".join(cte_parts)
        return dedent(
            f"""WITH {cte_str}
SELECT
    {select_clause}
FROM {table0} L
{join_clauses}"""
        ).strip()

    def _single_layer(self, layer: Layer, where: str, st_as: str | None) -> str:
        table = table_ident(layer.name, layer.table_name)
        where_clause = f"\nWHERE {sanitize_where_clause(where)}" if where else ""
        select_clause = ",\n".join(self._select_columns(st_as))
        return f"SELECT\n{select_clause}\nFROM {table} L{where_clause}"

    def _select_columns(self, st_as: str | None) -> list[str]:
        geometry = sanitize_identifier(self.geometry)
        if st_as == "WKB":
            return [f"ST_AsWKB({geometry}) AS 'geometry'"]
        if st_as in ("WKT", "Text"):
            return [f"ST_AsText({geometry}) AS 'geometry'"]
        if st_as == "GeoJSON":
            return [f"ST_AsGeoJSON({geometry}) AS 'geometry'"]
        return [f"L.{sanitize_identifier(self.objectid)}"]

    def _on_clause(self, relation: Relation, lhs_geom: str, rhs_geom: str) -> str:
        match relation.kind:
            case "contains":
                return f"ST_Contains({lhs_geom}, {rhs_geom})"
            case "intersects":
                return f"ST_Intersects({lhs_geom}, {rhs_geom})"
            case "within" | "inside":
                return f"ST_Within({lhs_geom}, {rhs_geom})"
            case "withinDistance":
                return self._dwithin(lhs_geom, rhs_geom, self._distance_m(relation))
            case _:
                raise ValueError(f"Unknown relation kind: {relation.kind}")

    def _dwithin(self, lhs_geom: str, rhs_geom: str, metres: float) -> str:
        """Distance test in metres. Both parts grow with *metres*, as ``dwithin_mono`` in lean/ assumes."""
        if self.metric:
            return f"ST_DWithin({lhs_geom}, {rhs_geom}, {metres})"

        # Equirectangular: x scaled by cos(a latitude selected near where the pair is nearest), docs/distance.md § 2.
        # The scale never depends on *metres*. shortcut: sphere not WGS84 (~0.1% wrong either way at the
        # boundary), matches can be missed poleward of 85° and across ±180°; use metric=True there.
        a, b = lhs_geom, rhs_geom
        k0 = f"cos(radians(ST_Y(ST_Centroid({a}))))"
        first = f"ST_ShortestLine({_scale_x(a, k0)}, {_scale_x(b, k0)})"
        big = f"ST_NPoints({a}) + ST_NPoints({b}) > {_GEOS_VERTICES}"
        near = (
            f"CASE WHEN ST_YMax({a}) - ST_YMin({a}) <= {_SHORT_SPAN} THEN ST_Y(ST_Centroid({a})) "
            f"WHEN ST_YMax({b}) - ST_YMin({b}) <= {_SHORT_SPAN} THEN ST_Y(ST_Centroid({b})) "
            # large pairs: poleward edge of the shared latitude range, from bounding boxes only (the
            # native shortest line nearly doubled their time); smallest k there; wide ranges err, docs/distance.md § 6
            f"WHEN {big} THEN greatest(abs(greatest(ST_YMin({a}), ST_YMin({b}))), "
            f"abs(least(ST_YMax({a}), ST_YMax({b})))) "
            # one shortest-line call; ST_Centroid of a zero-length line is NULL, this midpoint is not
            f"ELSE ST_Y(ST_LineInterpolatePoint({first}, 0.5)) END"
        )
        k = f"cos(radians({near}))"
        lhs, rhs = _scale_x(a, k), _scale_x(b, k)
        # Same distance either way; GEOS ~3x faster on large polygons, ~1.3x slower on small ones.
        distance = f"CASE WHEN {big} THEN ST_Distance_GEOS({lhs}, {rhs}) ELSE ST_Distance({lhs}, {rhs}) END"
        return (
            f"ST_DWithin({a}, {b}, {metres / METERS_PER_DEGREE_AT_85!r}) "
            f"AND {distance} * {METERS_PER_DEGREE} <= {metres}"
        )

    @staticmethod
    def _distance_m(relation: Relation) -> float:
        metres = to_meters(relation.distance, relation.unit)
        if metres is None:
            raise ValueError(f"Unknown distance unit: {relation.unit!r}")
        return metres


def feln_to_sql(
    feln: FELN,
    catalog: Layers,
    *,
    st_as: str | None = None,
    geometry: str | None = None,
    objectid: str | None = None,
    metric: bool = False,
) -> str:
    """Resolve *feln* against *catalog* and return DuckDB SQL."""
    resolved: list[Layer] = []
    for name in feln.layers:
        layer = catalog.find_layer(name)
        if layer is None:
            raise ValueError(f"unknown layer {name!r}")
        resolved.append(layer)
    return FELNToDuckDB(objectid=objectid, geometry=geometry, metric=metric)(
        resolved,
        list(feln.where),
        [parse_relation(r) for r in feln.relations],
        st_as=st_as,
    )
