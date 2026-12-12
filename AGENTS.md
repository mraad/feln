# FELN project instructions

Use this guide for Codex and Claude. Keep shared project instructions here.
Read [README.md](README.md) for the CLI and library interfaces.

## Documentation

Use direct technical English. Give each term one meaning. Use one action
per procedural step. Include medium-sized diagrams with descriptive alt text.

## Commands

```bash
uv sync --extra dev
uv run feln generate tests/fixtures/layers.json -n 5
uv run feln sql tests/fixtures/layers.json /tmp/q.json
uv run feln compare a.json b.json
```

Runtime dependencies are pydantic, sqlglot, and `layers-json[model]`
pinned to a commit of the public [layers-json](https://github.com/mraad/layers-json)
repo — the `model` extra is the catalog model this package imports. No credentials
are needed; the pin means a local edit in `../layers-json` is invisible here until it is pushed
and the `rev` bumped. To work across both, `uv pip install -e ../layers-json`
and then run with `uv run --no-sync` — a plain `uv run` re-syncs and silently
restores the pin. GDAL is **not** required: this project reads `Layers.json`, it
does not author one.

## Checks

Build the checker before testing changes to Lean or its integration.
Check the test summary for skipped proof and DuckDB spatial tests.

```bash
(cd lean && lake build)
uv run pytest -q -rs
uv run ruff check .
uv run ruff format --check .
git diff --check
```

## Architecture

```text
Layers.json ──layers_json.layers.Layers──> catalog
                 │
                 ├── generate.py ──> synthetic {text, meta} jsonl
                 ├── sql.py      ──> DuckDB spatial SQL
                 └── compare.py  ──> structural / partial score, cost
```

`layers-json` is the catalog **producer** *and* owns the consumer-side model.
`Column` / `Layer` / `Layers` live in `layers_json.layers` (the `model` extra)
and are re-exported from `feln` for convenience — there is no `feln/layers.py`,
and re-adding one puts the `Layers.pyt` byte shape back in two places. A new
field on the toolbox `Layer.to_dict()` is ignored until `layers_json.layers`
grows it, and `layers-json`'s own `tests/test_layers_model.py` is the round-trip
that catches the drift. Do not import toolbox classes at runtime: they are
producer-side plain dicts reachable only via `load_toolbox()` with arcpy stubbed.
`table_name` is already modelled because SQL uses it.

FELN list lengths are the invariant: `len(where) == len(layers)` and
`len(relations) == len(layers) - 1`. `layers[0]` is primary;
`relations[i]` applies to `layers[i+1]`. Changing that breaks SQL, compare,
and generate together.

## Compare (do not regress)

`FELNCompare.structural` is **not** positional `zip`. It pins the primary
layer and greedily matches secondaries by case-insensitive stripped name, so
a permutation of the same filters scores ~1. `within` and `inside` are the
same kind (DuckDB already emits `ST_Within` for both). Distance relations
convert to meters before scoring; unknown units fall back to kind-only
partial credit (SQL rejects them). All three greedy matchers (`FELN.same`,
`_align`, `_align_any`) go through `model.pair_up`.

`canonical_text` is one canonical string per FELN (secondaries sorted, WHERE
through `normalize_where`, relations as `kind [meters]`); feln-laya and feln-qwen
import it. `FELNCompare.semantic` was removed 2026-11-17 (no callers); with it
went numpy. `FELN` cannot have zero layers: no `max_n == 0` branch.

Weights stay 0.4 layers / 0.3 WHERE / 0.3 relations.

`FELNCompare.partial` / `cost` are the optimisation-side scores and keep the
same weights. `partial` differs from `structural` in two ways only: layers
align by name at *any* position (a swapped primary scores `_SWAP_PENALTY`, not
0) and WHERE credit is `where_credit` — DNF atoms `(columns, op, literals)`
matched best-pair-first, F1 of atom credit (column 0.5 / op 0.25 / literal
0.25, numeric literals by relative closeness), times `_SHAPE_PENALTY` when the
OR-group count differs. `cost` is `1 - partial`, or `1 - (0.7 jaccard + 0.3
partial)` when both OBJECTID sets are given, except when both sets are empty
(jaccard is blind there). `pred=None` costs 1. Tests lock these values
(dropped conjunct 2/3, AND↔OR 0.75, swap 0.5); do not loosen them.

`identical()` / `normalize_where()` parse with `read="duckdb"` and strip
`Cast(Literal)` before normalising: DuckDB identifiers are case-insensitive
and `cast(2 as SMALLINT)`, `timestamp '…'`, `CAST(250 AS DOUBLE)` all compare
as the bare literal. Without this every quoted or cast column from a compiler
(`"Pipeline_Distance" < CAST(250 AS DOUBLE)`) scored 0 against `Pipeline_Distance <
250`. String literals stay case-sensitive, as in DuckDB.
A cast that changes the value (`cast(545.628 as DOUBLE)`) is kept and the
optimizer is skipped for that WHERE, but identifiers are still folded: before
2026-12-04 that branch returned the raw string and column case decided the match.

Normalization caches at most 4,096 immutable strings; do not cache mutable ASTs.
Keep the final simplification after normalization: expanding ORs of BETWEEN
ranges can otherwise leave conjuncts in a different order on the second pass.
Graded literal comparison must retain unary minus (`x > -5` is not `x > 5`).

## Verdict (Lean)

`lean/` is a Lean 4 project with no dependencies (toolchain pinned in
`lean/lean-toolchain`; `brew install elan-init`, then `cd lean && lake build`).
`Feln/Semantics.lean` defines the result in the FELN model. Review it alongside
`sql.py`: change how SQL treats a relation and the semantics must change with
it. `Feln/Verdict.lean` holds the checker and `verdict_equiv` /
`verdict_subset` / `verdict_superset`; keep it free of `sorry` and new axioms
(`#print axioms` shows only `propext`, `Classical.choice`, `Quot.sound`).
`Feln/Guarantees.lean` restates them as zero false-positive / false-negative
counts and proves that `LIMIT` breaks them (`firstRow_breaks_subset`): the
guarantee is about full results, which is one reason `LIMIT`/`ORDER BY` must
stay out of `_ALLOWED_NODES`. `tests/test_verdict_execution.py` is translation
validation of the trusted path: every proved verdict on generated pairs must hold
on DuckDB results; a failure is an exporter, SQL or `Semantics.lean` defect.

Lean proves the comparison rules for full results in the FELN model.
Test the Python exporter, generated text and DuckDB SQL separately.
Use `uv run python scripts/verdict.py predictions.jsonl --catalog Layers.json`
for catalog checks. This mode validates names and restricts numeric comparisons
to avoid unsafe rounding. It uses the compiler’s distance conversion.
Without a catalog, the exporter uses decimal thresholds, exact meter products
and normalized text for opaque tests.

Both modes use sqlglot and one integer scale per pair. Split AND/OR only
outside NOT. SQL NULL makes it unsafe to split a negation. Only numeric
`<`, `<=`, `>`, `>=` and `BETWEEN` support comparison by value.
Other tests match by their exported text.

`Main.lean` derives its JSON reader from the
types in `Syntax.lean`, so renaming a constructor or field there changes the
wire format `verdict.py` must write. `tests/test_verdict.py` skips when the
binary is not built.

`unknown` means nothing was proved. Inspect validation errors separately.
Do not count an inconclusive proof as a prediction error.

`docs/lean-verdict.md` is the full description (rules, theorems, wire format,
limits). It is written in Simplified Technical English: one meaning per term
(reference, prediction, checker, exporter, verdict), one action per step. A
change to a checker rule, an exporter rule or the wire format must change that
document in the same commit. Its diagrams are hand-written SVG in `docs/img/`.
Update [the tutorial](docs/lean-explained.md) with related changes.
If an example verdict changes, flag the corresponding update for the
[public explainer](https://claude.ai/artifact/VzRpojFHehxwCTJXGPgPjc).

## SQL

`FELNToDuckDB` is the only dialect. No-op relations (`kind == "none"`) skip
the spatial join; a no-op plus a non-empty secondary WHERE is an error
(the filter would be silently dropped). `notWithinDistance` is `NOT EXISTS`,
never `NOT ST_DWithin` inside an inner join. Distances go through
`feln.units.to_meters`; an unknown unit raises (it used to be read as meters,
so `3 nmi` became 3 m). `parse_relation` rejects negative, NaN and infinite
distances. Geometry is EPSG:4326 degrees (the layers-json export contract,
`sp_ref` says 4326), so `_dwithin` emits a constant-radius `ST_DWithin` prefilter
in degrees (a per-row radius drops the R-tree spatial join to a nested loop) and
an equirectangular test scaled at a selected latitude near where the pair is nearest (a short
shape's own latitude, else a first-pass `ST_ShortestLine`; the centroid scale missed
pairs on long pipelines; above `_GEOS_VERTICES` the poleward edge of the shared bbox latitude range instead (the middle missed parallel lines; wide ranges still err, docs/distance.md § 6),
as the shortest line nearly doubled large pairs). The prefilter radius uses `METERS_PER_DEGREE_AT_85`
(`feln/units.py`, beside `METERS_PER_DEGREE`), the distance test's own scale. No antimeridian handling (documented limit). `ST_ShortestLine` +
haversine was tried and lost about 10% of true matches at 60°N (wrong nearest
points in raw degrees). Use no session `SET` (callers run the string on their own
connection; spheroid/`ST_Transform` need `geometry_always_xy`). `metric=True` keeps
plain `ST_DWithin` for metric columns; feln-dsl's guard passes it for `geom_m`.
Both parts must stay monotone in the distance (`dwithin_mono` in lean/). The
distance test switches to `ST_Distance_GEOS` above `_GEOS_VERTICES` (10,000) vertices per
pair: same values, ~3x faster on large polygons, ~1.3x slower on small ones;
`ST_DWithin_GEOS` ran out of memory. `docs/distance.md` holds the measurements and
sources; change it with `_dwithin`.
`sanitize_where_clause` is an AST allowlist (comparisons, AND/OR/NOT,
LIKE/ILIKE, IN, BETWEEN, IS NULL, literal casts, unqualified columns), not a
keyword blocklist: no functions, subqueries, or `LIMIT`/`ORDER BY` riding in a
WHERE. Pass `columns` to also pin column names; feln-dsl's guard does. Every
WHERE in NorthSea's FELN.json and the generator's output fits; a new SQL shape
must be added to `_ALLOWED_NODES` on purpose. Table names come from `Layer.table_name` when set,
else `name` with spaces turned into underscores, then
`sanitize_identifier`.

## Generate

Generate text and FELN from the same sampled conditions. Preserve the query
sequence for a fixed seed when changing only the wording. Keep paraphrasing
optional. Back up an existing dataset before replacing it.

`generate.sample` is a grammar over the catalog: it does **not** execute SQL
and does not need DuckDB. NorthSea-specific skip lists do not belong here.
If you add a new relation kind, teach `model.parse_relation`, `compare`,
`sql._on_clause`, and `generate.relation` in the same change.

`withinDistance` includes equality, so its text uses only "within" or "no more
than", never strict "less than". Table-only catalogs sample one layer per query
to avoid generating spatial relations without geometry.

## Testing notes

- Use NorthSea when a named project example is necessary. Keep other
  project names out of the repository, commits and pull requests.
  Keep private data, reports and derived artifacts in their project folders.
  Keep shared code and regression cases independent of a specific catalog.
- Use `$HOME` in shell examples and `~` in descriptive paths; never commit
  personal home-directory names, credentials, or real personal records in fixtures.
- `tests/fixtures/layers.json` is a hand-written catalog in the Layers.pyt
  byte shape. Prefer it over a live ArcGIS project.
- `test_layers.py` covers the fixture contract only. The producer→consumer
  round-trip moved to `layers-json`'s `tests/test_layers_model.py`, which is
  where the model now lives; do not re-add a copy here.
- Compare tests lock exact scores for permutation, `within`/`inside`, and
  mile/kilometre equivalence. Do not widen them to `0 < score < 1`.

## Humanize (paraphrase FELN text)

Humanization and paraphrasing of generated `text` is **always local**:
`scripts/humanize.py` against the Mac's Ollama with `qwen3.8:27b-mlx`. The
point is to save frontier-model tokens: a local model is good enough for this
task, so never route FELN text through the `claude` CLI, subagents, or any
hosted API for it. Chosen 2026-09-20 over `gemma4:31b-mxfp8` (3x slower, same
quality) and `nemotron3:33b` (near-verbatim copies); measured about 50 rows a
minute, 3000 rows in roughly 55 minutes. The script keeps the generator
sentence as `source_text`, passes `meta.layers` so subtype words resolve to
the right layer, rejects a paraphrase that drops any number or quoted literal
(numbers compared numerically, apostrophes in contractions ignored), retries,
and falls back to the source sentence (counted as "kept verbatim"); a batch the
server never answered raises instead, so it is retried on resume, never silently
kept verbatim. The same model served by vLLM on the user's own GPU machines
(`--host …/v1 --workers 16`) also counts as local; parallel batches help only
there, not on Ollama/MLX (2026-12-03: 66 vs 68–71 rows/min). Batches
land in `<out>.batches/` so a stopped run resumes; launch long runs with
`nohup`. Back up the target `FELN.json` first
(`FELN.pre-humanize-<YYYYMMDD-HHMMSS>.json.bak`, project convention).
