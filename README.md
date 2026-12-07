# feln

Standalone library and CLI for **FELN** — Find Existing Location with N layers.
It sits on a [`layers-json`](https://github.com/mraad/layers-json) catalog
(`Layers.json`) and does not import `gait`.

Start with the examples below; [Goal](#goal) explains how structured queries
make generation measurable and support different execution engines.
New to the project? Read the [project description](docs/overview.md) first.

## Examples

These text/target pairs use the small catalog in
[`tests/fixtures/layers.json`](tests/fixtures/layers.json). Field names and coded
values must come from the catalog used for your data. The generator produces
synthetic text/target pairs; it does not parse arbitrary natural language.

Read each example as three parallel lists:

- `layers[0]` is the layer whose features are returned.
- `where[i]` filters `layers[i]`; `""` means no attribute filter.
- `relations[i]` relates the primary layer to `layers[i+1]`.
  With one layer, `relations` is empty. With three layers, it has two entries.

### 1. Filter one layer

**“Find wells deeper than 1,000 meters.”**

```json
{
  "layers": ["Wells"],
  "where": ["DEPTH > 1000"],
  "relations": []
}
```

Only wells are returned. `DEPTH > 1000` excludes wells exactly 1,000 meters
deep. No other layer is involved, so there is no spatial relationship to supply.

### 2. Filter both sides of a distance relationship

**“Find suspended wells within 5 kilometers of oil pipelines.”**

```json
{
  "layers": ["Wells", "Pipelines"],
  "where": ["STATUS = 2", "MEDIUM = 'OIL'"],
  "relations": ["withinDistance 5 kilometers"]
}
```

The fixture maps `STATUS = 2` to suspended wells and stores oil as `OIL`.
The first filter applies to wells; the second applies to pipelines. A well is
returned if at least one matching pipeline is within 5 kilometers, including
exactly 5 kilometers. Pipelines constrain the answer but are not returned.

### 3. Exclude nearby features

**“Find wells more than 500 meters from every pipeline.”**

```json
{
  "layers": ["Wells", "Pipelines"],
  "where": ["", ""],
  "relations": ["notWithinDistance 500 meters"]
}
```

Both attribute filters are empty, so every pipeline is considered.
`notWithinDistance` keeps a well only when no pipeline is within 500 meters.
A well exactly 500 meters from a pipeline is excluded. This checks the absence
of any nearby pipeline; finding one distant pipeline is not sufficient.

### 4. Combine attribute conditions

**“Find active wells named Alpha… with depths from 250 to 1,000 meters.”**

```json
{
  "layers": ["Wells"],
  "where": ["STATUS = 1 AND NAME LIKE 'Alpha%' AND DEPTH BETWEEN 250 AND 1000"],
  "relations": []
}
```

All three conditions must hold for the same well. `STATUS = 1` means active,
`LIKE 'Alpha%'` matches names beginning with `Alpha`, and `BETWEEN` includes
both depth endpoints. Multiple attribute conditions still occupy one `where`
entry because they apply to one layer.

### 5. Select points inside an area

**“Find wells inside County A.”**

```json
{
  "layers": ["Wells", "Counties"],
  "where": ["", "NAME = 'County A'"],
  "relations": ["within"]
}
```

The county-name filter selects the area used to constrain the wells. `within`
is evaluated from each well to that county. With the DuckDB compiler, a point
on the county boundary is not strictly within it. `County A` is a synthetic label
in the synthetic fixture, not a NorthSea catalog assumption.

### 6. Change which features are returned

**“Find counties containing at least one suspended well.”**

```json
{
  "layers": ["Counties", "Wells"],
  "where": ["", "STATUS = 2"],
  "relations": ["contains"]
}
```

Putting `Counties` first makes counties the output. The relationship is now
`contains`, from county to well. Each matching county is returned once even
if it contains several suspended wells; this query does not count wells.

### 7. Apply two spatial constraints to the same primary layer

**“Find active wells inside County A and within 2 kilometers of a gas pipeline.”**

```json
{
  "layers": ["Wells", "Counties", "Pipelines"],
  "where": ["STATUS = 1", "NAME = 'County A'", "MEDIUM = 'GAS'"],
  "relations": ["within", "withinDistance 2 kilometers"]
}
```

Each returned well must satisfy both spatial constraints. `relations[0]`
connects wells to counties; `relations[1]` connects wells to pipelines.
The relationships do not form a county-to-pipeline chain. The gas pipeline
does not itself have to be inside the selected county.

An empty relation string (`""`) is a separate case from an empty `relations`
list: it skips that secondary layer's spatial join when a precomputed column
(such as `dist_*`) already captures the constraint in a WHERE clause. That
secondary layer must also have an empty WHERE, or compilation rejects the query
instead of silently ignoring its filter.

### Generate examples from NorthSea

After [installation](#install), generate 20 text/FELN pairs with normalized
filters and compiled DuckDB SQL:

```bash
uv run feln generate "$HOME/Documents/ArcGIS/Projects/NorthSea/Layers.json" \
  -n 20 --seed 0 --normalize --sql --alias-suffix -o northsea-examples.jsonl
```

`Layers.json` itself is produced by
[`layers-json`](https://github.com/mraad/layers-json); this package consumes
that catalog to generate examples. See [CLI](#cli) for generation options,
SQL compilation, and comparison commands.

### Humanize generated text

Paraphrase the generator sentences into natural requests. This always runs
locally with Ollama and `qwen3.8:27b-mlx`: a local model is good enough for
rewording, so frontier-model tokens are not spent on it and project data never
leaves the machine. The original sentence is kept as `source_text`:

```bash
ollama pull qwen3.8:27b-mlx   # once
uv run python scripts/humanize.py FELN.json -o FELN.json --model qwen3.8:27b-mlx
```

Runs are resumable (batches in `FELN.json.batches/`). A paraphrase that drops
a number or quoted literal is retried, then kept verbatim and counted. A batch
the server never answers writes no checkpoint, so a rerun retries it. Expect
about 50 rows a minute on an M4 Max; parallel batches do not help there.

On your own GPU machines, serve the same model with vLLM (for example
`nvidia/Qwen3.8-27B-NVFP4-QAD`) and point `--host` at its OpenAI-compatible
`/v1` endpoint. vLLM batches concurrent requests, so keep several batches in
flight:

```bash
uv run python scripts/humanize.py FELN.json -o FELN.json \
  --host http://127.0.0.1:8010/v1 --model qwen3.8-27b --workers 16
```

One DGX Spark (GB10) gave 60–111 rows a minute at 16 workers; three in
parallel, one catalog slice each, gave 182 rows a minute together.

## Goal

Use [`layers-json`](https://github.com/mraad/layers-json) to generate the
`Layers.json` catalog from an ArcGIS project and its data sources. The catalog
captures layer names, field aliases, subtypes, coded values, and sample values
that connect the words in a request to the data. FELN consumes that context to
generate text/query examples and compare structured queries. For catalog setup
and generation, see the
[layers-json documentation](https://github.com/mraad/layers-json#create-a-metadata-catalog).

The idea is **text → structured output → measurement and execution**. A natural
language request becomes an explicit selection of layers, SQL predicates, and
spatial relationships. That structure makes the generated answer measurable
against a reference answer, so generation can be evaluated and optimized.

Measure different aspects separately:

- **Exact-match accuracy:** the fraction of predictions matching their reference
  FELN under `FELN.same()` normalization and secondary-order rules.
- **Precision and recall:** compare returned feature IDs with reference IDs
  from the same primary dataset.
  True positives (TP) are shared IDs, false positives (FP) are unexpected IDs,
  and false negatives (FN) are missed IDs. Precision is `TP / (TP + FP)`;
  recall is `TP / (TP + FN)`. For example,
  reference `{1, 2}` and prediction `{2, 3, 4}` give precision `1/3` and recall
  `1/2`. Define empty-set conventions before aggregating these metrics.
- **Graded similarity and cost:** compare layers, normalized SQL WHERE
  predicates, and spatial relations with `FELNCompare.partial`; minimize
  `FELNCompare.cost`, optionally incorporating execution results.

- **Proved verdict:** relate a prediction to its reference on *every*
  database, not only the database that was executed. The verdict is `equiv`
  (same result always), `subset` (no false positive), `superset` (no false
  negative) or `unknown` (nothing proved; not an error). A checker gives the
  verdict, and Lean 4 proves that the checker is correct. See
  [Proved verdict with Lean](docs/lean-verdict.md). For a short introduction
  with live examples, read the
  [proved verdict explainer](https://claude.ai/artifact/VzRpojFHehxwCTJXGPgPjc).
  You do not need to know Lean to read it.

  <img src="docs/img/verdict-levels.svg" width="560" alt="Three levels from strict to lenient: exact match, proved verdict, execution match">

This also supports evaluating a regression model that predicts a numeric
parameter such as a distance: measure numeric error, then compare the resulting
structured query and its selected features. Accuracy, precision, and recall
apply to that query or feature selection; they are not automatic metrics for
an unconstrained continuous prediction. SQL comparison provides a repeatable
structural signal, while execution tests whether queries select the same
features. Normalization is not a proof of SQL equivalence on every database.
The package supplies comparison scores and cost; aggregate accuracy,
precision, and recall are computed by the evaluation pipeline.

The same structure can also be implemented through different execution
mechanisms: DuckDB SQL, ArcPy operations, or Spark with suitable spatial
functions. Each implementation translates the layer filters and relationships
into its engine's operations, preserving types, units, coordinate systems,
and boundary semantics. **This package currently implements DuckDB SQL only**;
ArcPy and Spark are possible backends, not existing integrations. Separating
the structured query from execution lets generation improve against measurable
targets while the execution engine is chosen for the data and workload.

## Install

```bash
uv sync --extra dev
```

`layers-json[model]` is pinned to a commit of the public
[layers-json](https://github.com/mraad/layers-json) repo (no credentials needed).
Its `model` extra is the `Column` / `Layer` / `Layers` catalog model this package
imports and re-exports.
Runtime needs pydantic and sqlglot; GDAL is not required.

Working on both repos at once? Shadow the pin with the local checkout:

```bash
uv pip install -e ../layers-json      # edits in ../layers-json take effect immediately
uv run --no-sync pytest -q            # --no-sync, or plain uv run puts the pin back
```

`uv run` re-syncs the environment first, which silently reinstalls the pinned
commit — so use `uv run --no-sync` (or `.venv/bin/python`) while the override is
in place, and a plain `uv sync` to drop it. When a layers-json change is needed
for real, push it and bump the `rev` in `pyproject.toml`.

### Optional: the Lean checker

The proved verdict needs Lean 4. All other functions operate without it.

```bash
brew install elan-init
cd lean && lake build && cd ..
uv run python scripts/verdict.py predictions.jsonl
```

`scripts/predict.py` adds a `verdict` to each row and to the summary when the
checker is built. [Proved verdict with Lean](docs/lean-verdict.md) gives the
procedures, the query meaning, the checker rules, the theorems and the limits.

## CLI

```bash
# Sample synthetic FELN metas from a catalog (jsonl: text + meta).
uv run feln generate path/to/Layers.json -n 20 -o metas.jsonl

# DuckDB spatial SQL for one FELN against that catalog.
uv run feln sql path/to/Layers.json query.json

# Structural similarity (0..1) between two FELN JSON files.
uv run feln compare a.json b.json
```

`generate` writes one JSON object per line:

```json
{"text": "Show wells that are within 5 kilometers of pipelines", "meta": {"layers": ["Wells", "Pipelines"], "where": ["", ""], "relations": ["withinDistance 5 kilometers"]}}
```

Geometry is EPSG:4326 longitude/latitude, as layers-json exports it, so distance
relations approximate metres on a sphere: a planar `ST_DWithin` prefilter in degrees
(keeps the R-tree spatial join), then an equirectangular distance with longitude
scaled by the cosine of a latitude selected near where the two features are nearest
(`ST_Distance_GEOS` above 10,000 vertices per pair, about 3 times faster on large
polygons). It is not a WGS84 geodesic: near the boundary the distance can be about 0.1% off
either way (a pair can be returned or missed), and matches can be missed poleward of
85° and across ±180° longitude. Features that span many degrees of latitude get
larger errors (see the limits in docs/distance.md). [docs/distance.md](docs/distance.md) gives the
measurements, limits and literature. If the geometry column is already metric (for example a
UTM `geom_m`), pass `feln sql --geometry geom_m --metric` (`FELNToDuckDB(metric=True)`)
for plain `ST_DWithin` in metres. Before 2026-12-06 metres were compared with degrees,
so a distance of 5 km meant 5000 degrees and matched nearly everything; re-run any stored
distance results.

Pass `--sql` to add a DuckDB SQL string on each record. `--normalize` writes each
WHERE in the canonical `normalize_where` form `identical()` compares by — quoted
lower-case identifiers, sorted conjuncts, bare literals: `"content_type" = 2 AND
"countryname" LIKE '%Denmark%'`, not `content_type = cast(2 as SMALLINT) and (...)`.

When a layer has subtype labels, they always supply the feature name in text,
for both primary and spatial filter layers. For example, a subtype label `Oil wells` produces
`Show oil wells` with `kind = cast(1 as INTEGER)` while `meta.layers` keeps the catalog layer name.
Labels are lowercased in text; `--alias-suffix` (`generate(..., alias_suffix=True)`) appends the
layer alias — `Show oil discoveries`, `List all dry wells` — which disambiguates labels shared
across layers. Leave it off when the alias is not a noun (`all`). `--layer-only 0.25`
(`layer_only=0.25`) phrases that share of subtyped layers by alias alone — `Show wells`,
`List pipelines` — with no subtype filter, and the subtype column then competes as an
ordinary condition (`wells where content type is DRY`). Additional conditions are ANDed
with the subtype filter; no pluralization or dataset-specific filters are added. Missing
subtype metadata falls back to the layer alias and ordinary field conditions.

`--ignore-subtype` (`ignore_subtype=True`) uses layer aliases and excludes the
subtype column from all conditions, on primary and secondary layers.

Numeric comparisons cover decimals and non-boolean integers. “No more than”
and “at most” generate `<=`, including equality at the boundary. “Under” and
“less than” generate strict `<`. Previously generated datasets using the old
“no more than” → `<` mapping must be regenerated or audited; this fix does not
rewrite existing files. Distance text uses “within” and “no more than”,
represented by `withinDistance` (a distance test in metres, including the distance boundary).
It no longer uses strict “less than” wording for that inclusive relation;
regenerate or audit older distance examples as well. Seeded output may change.

Generation follows the catalog's string-match hints: ILIKE stays case-insensitive,
LIKE-only hints stay case-sensitive, and coded values use their stored codes.
Literal wildcard characters are escaped. Numeric ranges retain casts on both
bounds; omit `--normalize` when training against metadata that requires casts.

Human-readable field aliases and optional column hints such as
`Text for value YES: that are included in a field.` control boolean wording.
Composite subtype labels are quoted classifications (for example,
`wells classified as 'gas/condensate shows'`) when `--alias-suffix` is enabled.
Each spatial constraint names the returned primary layer explicitly, preventing
three-layer requests from reading as a chain. Mixed catalogs include tables in
single-layer requests, never in spatial relationships.

## Library

```python
from feln import FELN, FELNCompare, FELNToDuckDB, Layers, parse_relation

catalog = Layers.load("Layers.json")
query = FELN(
    layers=["Wells", "Pipelines"],
    where=["status = 'SUSPENDED'", ""],
    relations=["withinDistance 5 miles"],
)

score = FELNCompare.structural(query, other)
sql = FELNToDuckDB()(
    [catalog.find_layer(n) for n in query.layers],
    query.where,
    [parse_relation(r) for r in query.relations],
)
```

Structural compare pins the primary layer, matches secondaries by name
(order-independent), treats `within`/`inside` as the same kind, and scores
distance relations in meters so `5 miles` and `8.05 kilometers` can agree.
`FELNCompare.partial` is the graded version — layers matched at any position
(a swapped primary keeps half credit), WHERE scored per predicate (a dropped
conjunct ≈ 0.67, `OR` written as `AND` 0.75) — and `FELNCompare.cost(gold, pred,
gold_ids, pred_ids)` turns it into a minimisable `[0, 1]` cost. When execution
results are supplied, similarity is 70% OBJECTID Jaccard and 30% partial score;
when both result sets are empty, it falls back to partial score alone.
`identical()` parses as
DuckDB, so identifiers are case-insensitive and `cast(2 as SMALLINT)` equals `2`.
`canonical_text` prints one canonical string per FELN (sqlglot-normalized WHERE,
parsed relations, secondaries sorted), for callers that embed or deduplicate queries.

## Security

FELN generates SQL; it does not execute it or provide a SQL sandbox.

The compiler passes every WHERE through `sanitize_where_clause`, an allowlist
over the DuckDB syntax tree: comparisons, AND/OR/NOT, LIKE/ILIKE, IN, BETWEEN,
IS [NOT] NULL, literals with casts, and unqualified columns. Anything else is
rejected, including function calls (so no `read_csv` or other file and network
access), subqueries, `;`, comments, and trailing `LIMIT`/`UNION`. Table, object
ID and geometry names must be plain identifiers (`[A-Za-z_][A-Za-z0-9_]*`).

The guard does not check that a column exists, or that the caller may read it:
the compiler does not pass a column list, so any column of an allowed table can
appear in a filter. Call `sanitize_where_clause(where, columns=...)` yourself to
pin column names. Table names come from the catalog, so treat `Layers.json` as
trusted input.

Before executing model-generated or user-supplied queries, enforce the
application's allowed tables and columns, and isolate the database process
with restricted filesystem/network access and resource limits: a valid query
can still run a large spatial join. See
[DuckDB's security guidance](https://duckdb.org/docs/current/operations_manual/securing_duckdb/overview).
Structural similarity and successful SQL parsing are not security checks.

## Tests

```bash
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
```

`tests/test_verdict.py` skips its tests until the Lean checker is built
(`cd lean && lake build`).

Read-only smoke checks against NorthSea (1,000 records in each of five
generation modes):

```bash
uv run python -m tasks.smoke_catalogs \
  "$HOME/Documents/ArcGIS/Projects/NorthSea/Layers.json"
```

This checks generation, reproducibility, catalog field references, SQL parsing,
and comparison with normalized output. It does not execute SQL against project
data. See [review and smoke results](tasks/review-smoke-20260915.md).
