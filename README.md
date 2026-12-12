# feln

Standalone library and CLI for **FELN** — Find Existing Location with N layers.
It sits on a [`layers-json`](https://github.com/mraad/layers-json) catalog
(`Layers.json`) and does not import `gait`.

Start with the examples below; [Goal](#goal) explains how structured queries
make generation measurable and support different execution engines.
New to the project? Read the [project description](docs/overview.md) first.

## Examples

These examples use the **NorthSea** catalog. FELN generates synthetic requests
and their structured targets together. It does not parse arbitrary natural language.

Read each example as three parallel lists:

- `layers[0]` is the layer whose features are returned.
- `where[i]` filters `layers[i]`; `""` means no attribute filter.
- `relations[i]` relates the primary layer to `layers[i+1]`.
  With one layer, `relations` is empty. With three layers, it has two entries.

### 1. Filter one layer

**“Find wells in water deeper than 100 meters.”**

```json
{
  "layers": ["Wells"],
  "where": ["water_depth > 100"],
  "relations": []
}
```

The strict comparison excludes wells at exactly 100 meters of water depth.

### 2. Filter both sides of a distance relationship

**“Find oil wells within 5 kilometers of gas pipelines.”**

```json
{
  "layers": ["Wells", "Pipelines"],
  "where": ["content_type = 1", "PipelinesType = 2"],
  "relations": ["withinDistance 5 kilometers"]
}
```

NorthSea uses code 1 for oil wells and code 2 for gas pipelines. A well
qualifies if at least one gas pipeline is within 5 kilometers, including the
boundary.

### 3. Exclude nearby features

**“Find oil pipelines with no water wells within 25 kilometers.”**

```json
{
  "layers": ["Pipelines", "Wells"],
  "where": ["PipelinesType = 4", "content_type = 14"],
  "relations": ["notWithinDistance 25 kilometers"]
}
```

The compiler uses `NOT EXISTS`. A single water well at or within 25 kilometers
excludes the pipeline. Other well types have no effect.

### 4. Combine attribute conditions

**“Find oil or gas wells in water deeper than 100 meters.”**

```json
{
  "layers": ["Wells"],
  "where": ["(content_type = 1 OR content_type = 2) AND water_depth > 100"],
  "relations": []
}
```

The parentheses make the depth limit apply to both well types.

### 5. Select points inside an area

**“Find wells inside gas discoveries.”**

```json
{
  "layers": ["Wells", "Discoveries"],
  "where": ["", "discovery_type = 1"],
  "relations": ["within"]
}
```

A well on the polygon boundary is outside the strict `within` test.

### 6. Change which features are returned

**“Find gas discoveries containing at least one oil well.”**

```json
{
  "layers": ["Discoveries", "Wells"],
  "where": ["discovery_type = 1", "content_type = 1"],
  "relations": ["contains"]
}
```

Putting `Discoveries` first returns each matching discovery once, even if it
contains several oil wells.

### 7. Apply two spatial constraints to the same primary layer

**“Which oil wells lie inside gas discoveries and are within 2 kilometers of gas pipelines?”**

```json
{
  "layers": ["Wells", "Discoveries", "Pipelines"],
  "where": ["content_type = 1", "discovery_type = 1", "PipelinesType = 2"],
  "relations": ["within", "withinDistance 2 kilometers"]
}
```

Both relationships start at the well. The pipeline can lie outside the
discovery.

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

### First-pass wording

`feln generate` builds requests from the same comparisons and spatial relations
used for SQL. It varies questions, commands and short requests without a model.
For example, a negative distance test becomes “Find oil pipelines with no water
wells within 25 kilometers.” Case-insensitive matches say “ignoring case”.
The command above produces ready-to-use requests in a single pass. Adding
`--sql` includes the compiled query alongside each request. Omitting it leaves
the wording unchanged.

### Optional paraphrasing

For more variety, optionally run `scripts/humanize.py` with a local Ollama
model. The original sentence is kept as `source_text`:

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

- **Formally verified query comparison.** Lean 4 proves that the checker’s
  affirmative answers hold for all databases satisfying the FELN model.
  `equiv` means equal feature sets, `subset` rules out false positives, and
  `superset` rules out false negatives relative to the reference. `unknown`
  gives no guarantee. These statements concern full results. They depend on
  accurate translation of both queries. We test the Python exporter and
  DuckDB compiler separately. Rounding and type coercion can change the
  outcome in SQL. See the [worked example](docs/lean-explained.md#try-northsea).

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

Lean checks the rules that compare two FELN queries. The generator and SQL
compiler work without Lean. Start with the [NorthSea tutorial](docs/lean-explained.md#try-northsea)
to compare queries without an AI model.

<img src="docs/img/verdict-sets.svg" width="640" alt="The reference and prediction can have equal results, one result inside the other, or no proved relation.">

The solid line shows the reference result. The dashed line shows the
prediction result. Each guarantee applies to the full result in the FELN
model. A query with a smaller radius can still return the same features on
a particular database.

### Check saved predictions

Each line of `predictions.jsonl` must contain a reference (`gold`) and a
prediction (`pred`). Run the commands from the repository root on macOS.

1. Install Elan if it is absent.

   ```bash
   brew install elan-init
   ```

2. Build the checker.

   ```bash
   (cd lean && lake build)
   ```

3. Compare the pairs against the NorthSea catalog.

   ```bash
   uv run python scripts/verdict.py predictions.jsonl \
     --catalog "$HOME/Documents/ArcGIS/Projects/NorthSea/Layers.json" -o checked.jsonl
   ```

4. Inspect the `verdict` field in `checked.jsonl`.

The catalog check can reject an unknown field before Lean receives the
pair. Check `valid` and `error` in the prediction record when a verdict is
`unknown`. Without `--catalog`, the exporter uses the abstract model alone.

| Task | Instructions |
| --- | --- |
| Generate text and check it against the target | [Check the text](docs/lean-explained.md#check-the-text) |
| Test an AI model with generated JSONL | [Measure a model](docs/lean-explained.md#measure-a-model) |
| Run a DuckDB boundary test | [Check the SQL](docs/lean-explained.md#check-the-sql) |
| Review a change to the comparison rules | [Check a code change](docs/lean-explained.md#check-a-code-change) |
| Inspect the formal assumptions | [Technical reference](docs/lean-verdict.md#9-the-meaning-of-a-feln-query) |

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
"water_depth" > 100`, not `content_type = cast(2 as SMALLINT) and (...)`.

When a layer has subtype labels, they always supply the feature name in text,
for both primary and spatial filter layers. For example, the NorthSea subtype `OIL` with `--alias-suffix` produces
`Show oil wells` with `content_type = cast(1 as SMALLINT)` while `meta.layers` keeps the catalog layer name.
Labels are lowercased in text; `--alias-suffix` (`generate(..., alias_suffix=True)`) appends the
layer alias — `Show oil discoveries`, `List dry wells` — which disambiguates labels shared
across layers. Leave it off when the alias is not a noun (`all`). `--layer-only 0.25`
(`layer_only=0.25`) phrases that share of subtyped layers by alias alone — `Show wells`,
`List pipelines` — with no subtype filter, and the subtype column then competes as an
ordinary condition (`wells whose content type is DRY`). Additional conditions are ANDed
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
Spatial constraints share the primary subject. When a filtered target could
make a three-layer request ambiguous, separate sentences repeat the subject. Mixed catalogs include tables in
single-layer requests, never in spatial relationships.

## Library

```python
from feln import FELN, FELNCompare, FELNToDuckDB, Layers, parse_relation

catalog = Layers.load("Layers.json")
query = FELN(
    layers=["Wells", "Pipelines"],
    where=["content_type = 1", ""],
    relations=["withinDistance 5 miles"],
)

other = query.model_copy(update={"relations": ["withinDistance 8.05 kilometers"]})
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
