# Distance relations on longitude and latitude

This document describes how feln turns `withinDistance` and
`notWithinDistance` into DuckDB SQL. It gives the method, the measurements
that chose it, the limits, and the sources.

## Contents

1. [The problem](#1-the-problem)
2. [The SQL](#2-the-sql)
3. [Why this method](#3-why-this-method)
4. [Accuracy](#4-accuracy)
5. [Speed](#5-speed)
6. [Limits](#6-limits)
7. [Metric geometry columns](#7-metric-geometry-columns)
8. [The proved verdict](#8-the-proved-verdict)
9. [Methods in the literature](#9-methods-in-the-literature)
10. [Methods not used](#10-methods-not-used)
11. [Sources](#11-sources)

## 1. The problem

layers-json exports each layer to DuckDB in EPSG:4326. The coordinates are
longitude and latitude in degrees. The `sp_ref` table records 4326.

DuckDB `ST_DWithin` and `ST_Distance` measure in coordinate units. Before
2026-12-06, feln gave them metres. Thus `withinDistance 5 km` became
`ST_DWithin(A.geometry, B.geometry, 5000)`, which means 5000 degrees.

The result: a distance relation matched nearly every feature. On NorthSea, all
9,299 wells were "within 5 km" of a pipeline. The geodesic reference gives 1,365.
`notWithinDistance` matched almost nothing.

## 2. The SQL

For `withinDistance 5 km`, feln writes this join condition:

```sql
ON ST_DWithin(A.geometry, B.geometry, 0.5159278955285939)
AND CASE WHEN ST_NPoints(A.geometry) + ST_NPoints(B.geometry) > 10000
         THEN ST_Distance_GEOS(<A scaled>, <B scaled>)
         ELSE ST_Distance(<A scaled>, <B scaled>) END
    * 111194.93 <= 5000.0
```

`<A scaled>` is `ST_Affine(A.geometry, k, 0, 0, 1, 0, 0)` and `<B scaled>` uses
the same `k`. `k` is the cosine of a selected latitude, chosen to be near
where the two features are nearest (section 6 lists when it is not):

```sql
k = cos(radians(CASE
      WHEN ST_YMax(A.geometry) - ST_YMin(A.geometry) <= 0.1 THEN ST_Y(ST_Centroid(A.geometry))
      WHEN ST_YMax(B.geometry) - ST_YMin(B.geometry) <= 0.1 THEN ST_Y(ST_Centroid(B.geometry))
      WHEN ST_NPoints(A.geometry) + ST_NPoints(B.geometry) > 10000
        THEN greatest(abs(greatest(ST_YMin(A.geometry), ST_YMin(B.geometry))),
                      abs(least(ST_YMax(A.geometry), ST_YMax(B.geometry))))
      ELSE ST_Y(ST_LineInterpolatePoint(s, 0.5)) END))
```

1. If the primary spans 0.1° of latitude or less, use its latitude.
2. Else, if the secondary spans 0.1° or less, use the secondary's latitude.
   The nearest point of the primary is within the distance of it.
3. Else, if the pair has more than 10,000 vertices, use the poleward edge of
   the latitude range that both features share (or of the gap between their
   ranges). This needs only the bounding boxes. The shortest line in step 4
   nearly doubled the time of large polygon pairs. The poleward edge gives the
   smallest `k` in the range. When the nearest points are inside that range,
   this scale does not make the distance longer, so the latitude choice adds
   only extra pairs. The spherical approximation itself can still miss pairs
   (section 6). (The middle of the
   range, used before, missed two parallel 50–60°N lines 5.56 km apart: at 55°
   they measured 6.38 km.)
4. Else, `s` is the shortest line between the two features, scaled by the
   cosine of the primary's centroid latitude. Use the latitude of its midpoint
   (`ST_LineInterpolatePoint`; `ST_Centroid` of a zero-length line is NULL).
   The first pass can pick the wrong nearest points when the distance changes
   slowly along both features (section 6).

Before 2026-12-06 `k` always used the primary's centroid. A long primary then
had the wrong scale away from its centre. A line from 50°N to 60°N against a
point 5.56 km from its 60°N end measured 6.38 km.

The condition has two parts:

1. **Prefilter.** `ST_DWithin` in degrees, with a constant radius. The radius
   is the distance divided by 9,691 m: 111,194.93 m times cos 85°, one degree
   of longitude at latitude 85° in the scale of the distance test. For any `k` of
   at least cos 85°, a pair that passes the distance test is no further apart in
   raw degrees than this radius. Thus the prefilter keeps every pair that the
   distance test accepts below latitude 85°. (An earlier radius used 111,320 m and
   dropped pairs near 85°.)
2. **Distance test.** Longitude is multiplied by `k`. After that scale, one unit is about one degree of arc
   in both directions. The planar distance times 111,194.93 m (one degree on a
   sphere of radius 6,371,008.8 m) gives metres.

The distance test uses `ST_Distance_GEOS` when the two features have more than
10,000 vertices together. Otherwise it uses `ST_Distance`. Both functions give
the same distance. Only the speed is different (see [Speed](#5-speed)).

`notWithinDistance` uses the same condition inside `NOT EXISTS`.

## 3. Why this method

Each rejected method failed a measurement or a hard requirement.

| Method | Result |
| --- | --- |
| `ST_DWithin_Spheroid`, `ST_Distance_Spheroid`, `ST_Distance_Sphere` | DuckDB 2.0 accepts only points. Lines and polygons fail. They also fail unless the session runs `SET geometry_always_xy`. |
| `ST_Transform` to a local projection per row | Accurate. It is 15 to 35 times slower on line and polygon joins, and it also needs the axis-order setting (or `always_xy := true`). |
| `ST_ShortestLine` and haversine | Wrong. It finds the nearest points in raw degrees. At 60°N one degree of longitude is half a degree of latitude, so it picks the wrong points. It lost 135 of 138 disputed NorthSea wells at 5 km. |
| A per-row prefilter radius (by latitude) | Correct, but DuckDB then uses a nested-loop join. A constant radius keeps the R-tree spatial join. |
| One projected CRS for all data | One UTM zone distorts data far from the zone. A catalog can cover a continent. |

The SQL must not need a session `SET`. Callers run the SQL string on their own
connection: the CLI, feln-dsl, and evaluation scripts.

## 4. Accuracy

The reference is an azimuthal equidistant projection centred on each primary
feature (`ST_Transform` with `+proj=aeqd`). For a point feature this is the
geodesic distance.

| Query | Reference | feln | Missed | Extra |
| --- | --- | --- | --- | --- |
| NorthSea wells within 5 km of pipelines | 1,365 | 1,369 | 0 | 4 |
| NorthSea wells within 50 km of pipelines | 5,986 | 5,991 | 0 | 5 |
| Polygon layer within 1 km of polygon layer (other catalog) | 225 | 225 | 0 | 0 |
| 75,585 points within 10 km of 132 points (other catalog) | 75,584 | 75,584 | 0 | 0 |
| NorthSea pipeline-well pairs within 5 km (pipelines are the primary) | 2,131 | 2,136 | 0 | 5 |
| NorthSea pipeline-well pairs within 20 km | 10,210 | 10,231 | 0 | 21 |

For the pipeline rows the reference is centred on each well, so it is exact
for a point and a line. With the old centroid scale, 13 and 57 true pairs were
missed.

feln never missed a match. The extras are at the boundary. They come from the
sphere radius: the reference uses the WGS84 ellipsoid.

A UTM column (EPSG:32631, as feln-dsl builds it) gives 1,368 for the 5 km
query.

The unit test `test_slanted_line_nearest_point_is_found_in_metric_space` holds
a case that the haversine method fails. A well is 54.8 km from a slanted line
at 60°N. The nearest point in raw degrees is 68.5 km away.

## 5. Speed

### Spatial join

With a constant prefilter radius, `EXPLAIN` shows `Spatial Join` with an R-tree
index scan. With a primary layer of 4.2 million points and a filtered
secondary layer, both `withinDistance 20 km` and `notWithinDistance 20 km` run
in less than 0.5 s.

### Large polygons

The ERGIS `Fields` layer has 48,622 polygons with 213 vertices on average and
up to 222,928 vertices. A distance join between `Competitor_Leases` and
`Fields` is slow with every method. The old SQL (5000 "degrees") also timed out after 180 s.
Thus the cost is in the polygons, not in the prefilter.

### ST_Distance or ST_Distance_GEOS

ERGIS `Competitor_Leases` against `Fields`, grouped by field size. Same 1,500
candidate pairs per row, distance test only, best of two runs:

| Vertices per pair (median) | `ST_Distance` | `ST_Distance_GEOS` |
| --- | --- | --- |
| 233 | 0.011 s | 0.010 s |
| 615 | 0.017 s | 0.022 s |
| 1,434 | 0.051 s | 0.050 s |
| 3,700 | 0.101 s | 0.126 s |
| 26,197 | 4.209 s | 1.266 s |

On 3,000 ERGIS pairs with the largest fields (104,014 vertices on average),
`ST_Distance` took 14.4 s and `ST_Distance_GEOS` took 4.0 s. On points and
lines, `ST_Distance_GEOS` is 1.3 to 1.7 times slower. All runs gave the same
counts. The switch is at 10,000 vertices per pair (`_GEOS_VERTICES` in
`feln/sql.py`).

The nearest-latitude scale costs time only when both features are long (steps
3 and 4 in [The SQL](#2-the-sql)). Timed on an idle machine, distance test
only, best of two runs:

| Pairs | Centroid scale | Nearest latitude |
| --- | --- | --- |
| NorthSea pipelines against discoveries, 20 km (2,186 of 25,883 long) | 3.26 s | 3.71 s |
| ERGIS leases against the 40 largest fields, 30 km (68 of 3,000 long) | 5.40 s | 6.21 s |
| ERGIS 40 largest fields against fields, 30 km (349 of 3,000 long) | 8.48 s | 10.71 s |

With the shortest line also for large pairs (no step 3), the last row took
14.89 s. Point workloads did not change.

`ST_DWithin_GEOS` ran out of memory on the large ERGIS polygons. feln does not use it.

## 6. Limits

- The earth is a sphere, not the WGS84 ellipsoid. Near the boundary the
  distance can be about 0.1% too short or too long, so a pair can be returned
  or missed in error. Example: `POINT(0 0)` and `POINT(0 0.045)` are 4,976 m
  apart on WGS84 and 5,004 m in the distance test, so a 5 km query misses
  them. The 0.1% is a measurement on the catalogs here, not a bound.
- One scale per pair, at one latitude. Over long distances the latitude
  changes along the shortest line, so the error grows with the distance.
- The chosen latitude is not always the latitude of the true nearest points:
  - Step 4 picks it from a first pass at the primary's centroid scale. That
    pass can pick other points when the gap changes slowly along both
    features. `LINESTRING(0 50, 0 60)` and `LINESTRING(0.08 50, 0.1 60)`: the
    first pass picks the 50°N ends and measures 5.72 km; the 60°N ends are
    5.56 km apart, so a 5.6 km query misses the pair.
  - Step 3 (large pairs) uses the poleward edge of the shared range. If the
    nearest points are near the other edge, the longitude part of the
    distance shrinks by the ratio of the two cosines: extra pairs, up to about
    2 times the distance for a range from 0° to 60°. `LINESTRING(0 0, 0 60)`
    with 10,001 vertices and `LINESTRING(0.1 0, 10.1 60)` are 11.12 km apart
    at 0°N; step 3 measures 5.56 km, so a 6 km query returns them. With 2
    vertices the same lines go to step 4 and are measured correctly, so the
    answer can depend on the vertex count.
  - The nearest points can lie up to the distance outside the shared range.
    Step 3 can then miss a pair by a small margin: about 0.04% (3 m at
    7.9 km near 60°N) in a constructed case.
  These errors are small when the features span a few degrees of latitude or
  less, which covers the catalogs here (see the ERGIS checks below).
- If both features are short (0.1° or less), the scale comes from the
  primary's centroid, which is inside its bounding box: up to 0.1° from the
  nearest point. If one is short, from
  its centroid, up to the distance from the nearest point.
- ERGIS checks of step 3. On 1,000 ERGIS pairs of large fields at 10 km, the poleward edge and the
  middle gave the same 418 matches in the same time (7.4 s and 7.5 s).
  On 104 pairs of mid-size ERGIS fields (10,000–30,000 vertices each), both
  rules agreed with the first-pass shortest line at 1, 5 and 10 km: no miss,
  no extra. ERGIS lies near 28°N, where the scale changes slowly.
- Poleward of latitude 85° matches can be missed: the prefilter radius is
  correct only up to 85°. Matches there are still possible (two coincident
  points at 86° pass both tests), so the results are incomplete, not empty.
- No matches across ±180° longitude. Points at 179.99° and −179.99° are 2.2 km
  apart, but both tests see 359.98°. No catalog here comes near ±180°; the
  westernmost ERGIS feature is at −162.9°. A fix needs a second, shifted join.
- For long distances or polar data, use a projected column and `metric=True`.

## 7. Metric geometry columns

If the geometry column is already in metres, pass `metric=True`
(`FELNToDuckDB(geometry="geom_m", metric=True)`, or
`feln sql --geometry geom_m --metric`). feln then writes plain
`ST_DWithin(A.geom_m, B.geom_m, <metres>)`.

feln-dsl builds such a column (`geom_m`, UTM) and must pass `metric=True`.

## 8. The proved verdict

`lean/Feln/Semantics.lean` treats `dwithin d` as an unknown relation. The
proofs need one property only: if `d ≤ e`, then within `d` implies within `e`
(`dwithin_mono`). Both parts of the SQL condition grow with the distance:

- The prefilter radius is the distance times a constant.
- The distance test compares a distance with the given distance. Its scale
  `k` does not depend on the given distance.

Thus the Lean semantics did not change. A future change to the SQL must keep
both parts monotone in the distance.

The verdicts were also checked against executed results. Each pair is a query
and a changed copy (or the same query twice). Both run on the project database,
and the result sets must obey the verdict.

| Project | Pairs | SQL | Checked on real rows | Not run (time or memory) | Broken claims |
| --- | --- | --- | --- | --- | --- |
| NorthSea | 1,423 | centroid scale | 538 | 0 | 0 |
| ERGIS | 1,286 | centroid scale | 543 | 129 | 0 |
| Naperville | 1,349 | centroid scale with GEOS | 326 | 8 | 0 |

The checks ran before the nearest-latitude scale. Every version grows with the
distance, which is all the verdicts rely on, so the claims carry over. The ERGIS
queries that did not run are large polygon joins (see
[Speed](#5-speed)). Of the 8 Naperville queries, 7 compare a FLOAT column that
holds empty strings, and 1 meets three two-point polygons in
`Structure_Boundary`; `intersects` alone fails on those rows, with any distance
SQL.

## 9. Methods in the literature

The common idea: do not compare every edge of one shape with every edge of the
other. Index the edges, or test a simpler shape first.

| Method | Source | Use in feln |
| --- | --- | --- |
| Edge index (`IndexedFacetDistance`): an R-tree over the edges of both shapes; only near edges are compared | GEOS and JTS | Used, through `ST_Distance_GEOS` above 10,000 vertices. |
| Circular-tree index for geography distance, cached across rows (`ST_DistanceCached`, `geography_measurement_trees.c`) | PostGIS, 2012 onward | Not possible. DuckDB SQL cannot keep an index across rows. |
| S2 closest-edge search on the sphere (`s2_dwithin`, metres) | Google S2. BigQuery geography functions. DuckDB community extension `geography`. | Not tested (see [Methods not used](#10-methods-not-used)). |
| Raster interval approximations (APRIL), an intermediate filter for spatial joins | Georgiadis and Mamoulis, VLDB Journal 2024 | Not used. It is for intersection joins, not distance joins, and it needs stored approximations. |
| Envelope expanded by the distance, then refinement | Apache Sedona | Used. This is the prefilter. |
| Simplified shapes with a known error bound decide most pairs; the full distance test runs only near the threshold | "The Case for Distance-Bounded Spatial Approximations" | Not used yet (see below). |

## 10. Methods not used

- **DuckDB `geography` extension (S2).** It gives true spherical distance for
  all geometry types, and it is listed for DuckDB 2.0.1. Every feln caller
  would have to install a community extension. Its speed on very large
  polygons is not known. It was not installed or measured.
- **Simplified shapes.** Simplify each row once with `ST_Simplify` (tolerance
  10% of the distance). Accept a pair when the simplified distance is at least
  20% inside the threshold. Reject it when it is at least 20% outside. Run the
  full distance test only between. In theory the result is identical. It was
  measured on ERGIS (leases within 10 km of 40 fields, 2026-12-06) and it was
  not identical:

  | Fields | Exact test | Decision in the join `CASE` | Two steps (band only) |
  | --- | --- | --- | --- |
  | 10,000–30,000 vertices | 3,486 leases, 26.7 s | 3,348, 22.4 s | 1,286, 18.6 s |
  | 40 largest | 17,716 leases, 797 s | 17,397, 765 s | 11,215, 691 s |

  Both forms lost matches (2–4% with the `CASE`) and saved only 4–16% of the
  time. Cause: `ST_Simplify` drops parts smaller than the tolerance. All 40
  mid-size fields lost parts (one went from 149 parts to 35), and all 169 pairs
  rejected in error had a field that lost the part near the lease. The error
  bound holds only for the parts that remain. 7,607 of 19,589 leases became
  empty, and the two-step form dropped those pairs. Computing the scale from
  the full shapes did not change the misses. A correct form must keep every
  part, for example by simplifying each part on its own and keeping its
  bounding box when it collapses. A smaller tolerance (2%)
  and `ST_SimplifyPreserveTopology` kept more vertices and ran past the
  10-minute limit on the 40 largest fields. feln does not simplify.

## 11. Sources

- [JTS `IndexedFacetDistance`](https://locationtech.github.io/jts/javadoc/org/locationtech/jts/operation/distance/IndexedFacetDistance.html)
- [GEOS `IndexedFacetDistance`](https://libgeos.org/doxygen/classgeos_1_1operation_1_1distance_1_1IndexedFacetDistance.html)
- [GEOS pull request 959: prepared line distance fix](https://github.com/libgeos/geos/pull/959)
- [postgis-devel: optimizing distance routines (2016)](https://lists.osgeo.org/pipermail/postgis-devel/2016-October/026006.html)
- [postgis-devel: `ST_DistanceCached`, `ST_DWithinCached` (2012)](https://lists.osgeo.org/pipermail/postgis-devel/2012-June/021139.html)
- [PostGIS `geography_measurement_trees.c`](https://postgis.net/docs/doxygen/3.7/d8/de3/geography__measurement__trees_8c_source.html)
- [PostGIS ticket 2602: slow geography distance](https://trac.osgeo.org/postgis/ticket/2602)
- [Crunchy Data: Inside PostGIS, calculating distance](https://crunchydata.com/blog/inside-postgis-calculating-distance)
- [PostGIS `ST_DWithin`](https://postgis.net/docs/ST_DWithin.html)
- [DuckDB `geography` community extension](https://duckdb.org/community_extensions/extensions/geography)
- [duckdb-geography repository](https://github.com/paleolimbot/duckdb-geography)
- [R s2 package reference](https://search.r-project.org/CRAN/packages/s2/s2.pdf)
- [BigQuery geography functions](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/geography_functions)
- [BigQuery: best practices for spatial analysis](https://docs.cloud.google.com/bigquery/docs/best-practices-spatial-analysis)
- [Snowflake `ST_DWITHIN`](https://docs.snowflake.com/en/sql-reference/functions/st_dwithin.html)
- [Georgiadis, Mamoulis et al.: Raster interval object approximations for spatial intersection joins, VLDB Journal 2024](https://link.springer.com/article/10.1007/s00778-024-00887-4)
- [arXiv 2307.01716 (same work)](https://arxiv.org/abs/2307.01716)
- [APRIL source code](https://github.com/ThanGeo/APRIL-paper)
- [The Case for Distance-Bounded Spatial Approximations (arXiv 2010.12548)](https://arxiv.org/pdf/2010.12548)
- [Apache Sedona query optimization](https://sedona.apache.org/latest/api/sql/Optimizer/)
- [DuckDB spatial function reference](https://github.com/duckdb/duckdb_spatial/blob/main/docs/functions.md)
