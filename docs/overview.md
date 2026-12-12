# feln: project description

This document describes the project `feln` for a person who knows software
and does not know this project.

`feln` is a Python library and a command-line tool. It defines a small
structured query for geographic data, named FELN. It generates example
queries, compiles a query to DuckDB SQL, and compares two queries.

## Contents

1. [Terms](#1-terms)
2. [The problem](#2-the-problem)
3. [The FELN query](#3-the-feln-query)
4. [The relations](#4-the-relations)
5. [The catalog](#5-the-catalog)
6. [The parts of the package](#6-the-parts-of-the-package)
7. [Install the package](#7-install-the-package)
8. [Procedures](#8-procedures)
9. [The measurements](#9-the-measurements)
10. [Use the library](#10-use-the-library)
11. [Safety](#11-safety)
12. [Limits](#12-limits)
13. [Tests](#13-tests)
14. [Files](#14-files)
15. [Related documents](#15-related-documents)

## 1. Terms

This document uses each term with one meaning.

| Term | Meaning |
| --- | --- |
| FELN | "Find Existing Location with N layers". The name of the query format. |
| Layer | One table of geographic features, for example `Wells`. |
| Feature | One row of a layer. A feature has column values and a geometry. |
| Catalog | The file `Layers.json`. It describes the layers and their columns. |
| Query | One FELN object: `layers`, `where`, `relations`. |
| Primary layer | `layers[0]`. The query returns features of this layer. |
| Secondary layer | `layers[1]` and later. A secondary layer filters the result. |
| Filter | The SQL WHERE text of one layer. |
| Relation | The spatial condition between the primary layer and one secondary layer. |
| Request | The text that a person writes, for example "Find wells deeper than 1,000 meters". |
| Reference | The query that a person approved for a request. |
| Prediction | The query that a model made for a request. |
| Pair | One reference and one prediction for the same request. |

## 2. The problem

A person asks a question about geographic data in plain text. A model must
change this text into an operation on the data.

SQL text is a possible target for the model. But two SQL texts are difficult
to compare. Thus it is difficult to measure a model that writes SQL.

FELN is a smaller target. A FELN query has three lists with fixed rules.
Two FELN queries are easy to compare, part by part. Thus you can measure a
model, and you can tune a model against the measurement.

<img src="img/overview-flow.svg" width="640" alt="Data flow: request text, model, FELN query, DuckDB SQL, features; the catalog and the reference support the flow">

The flow has three steps.

1. A model reads the request and the catalog.
2. The model writes a FELN query.
3. The package compiles the FELN query to DuckDB SQL.

The package does not contain the model. The package does not execute SQL. The
package gives the format, the example data, the SQL compiler and the
measurements.

## 3. The FELN query

A FELN query is a JSON object with three lists.

```json
{
  "layers": ["Wells", "Counties", "Pipelines"],
  "where": ["STATUS = 1", "NAME = 'County A'", "MEDIUM = 'GAS'"],
  "relations": ["within", "withinDistance 2 kilometers"]
}
```

<img src="img/overview-feln.svg" width="640" alt="The three lists of a FELN query, aligned by index">

| List | Content | Length |
| --- | --- | --- |
| `layers` | Layer names from the catalog. The primary layer is first. | N, where N ≥ 1 |
| `where` | One filter for each layer. `""` is "no filter". | N |
| `relations` | One relation for each secondary layer. | N − 1 |

These rules always apply:

- `where[i]` filters `layers[i]`.
- `relations[i]` relates the primary layer to `layers[i + 1]`.
- The query returns features of the primary layer only.
- A feature of the primary layer is in the result when its filter is true and
  each relation is true.
- Relations do not make a chain. In the example, the pipeline can be outside
  the county.
- All conditions on one layer are in one filter. Join them with `AND` or `OR`.

The class `feln.FELN` examines the lengths. A query with incorrect lengths
causes an error.

### 3.1 Examples

| Request | `layers` | `where` | `relations` |
| --- | --- | --- | --- |
| Find wells deeper than 1,000 meters. | `["Wells"]` | `["DEPTH > 1000"]` | `[]` |
| Find suspended wells within 5 kilometers of oil pipelines. | `["Wells", "Pipelines"]` | `["STATUS = 2", "MEDIUM = 'OIL'"]` | `["withinDistance 5 kilometers"]` |
| Find wells more than 500 meters from every pipeline. | `["Wells", "Pipelines"]` | `["", ""]` | `["notWithinDistance 500 meters"]` |
| Find wells inside County A. | `["Wells", "Counties"]` | `["", "NAME = 'County A'"]` | `["within"]` |
| Find counties containing at least one suspended well. | `["Counties", "Wells"]` | `["", "STATUS = 2"]` | `["contains"]` |

The two last examples use the same two layers. The primary layer is
different, and thus the result is different: wells in the first, counties in
the second.

## 4. The relations

A relation goes from a primary feature to the features of one secondary layer.

<img src="img/overview-relations.svg" width="640" alt="The five relation kinds: intersects, within, contains, withinDistance, notWithinDistance">

| Relation text | True for a primary feature when | DuckDB SQL |
| --- | --- | --- |
| `intersects` | One secondary feature touches or crosses it. | `ST_Intersects` |
| `within` or `inside` | It is inside one secondary feature. | `ST_Within` |
| `contains` | One secondary feature is inside it. | `ST_Contains` |
| `withinDistance <n> <unit>` | One secondary feature is at a distance ≤ n metres (spherical approximation). | `ST_DWithin` prefilter, then an equirectangular distance |
| `notWithinDistance <n> <unit>` | No secondary feature is at a distance ≤ n metres (spherical approximation). | `NOT EXISTS` with the same test |
| `""` (empty text) | Always. The package makes no spatial join. | none |

Notes:

- "Secondary feature" is a feature that passes the filter of its layer.
- `within` and `inside` are the same relation.
- `withinDistance` includes the distance n itself.
- The package changes each distance to metres.
- The units are: `m`, `meter`, `meters`, `km`, `kilometer`, `kilometers`,
  `ft`, `foot`, `feet`, `mi`, `mile`, `miles`, `yd`, `yard`, `yards`.
- A negative distance causes an error when the query is made.
- An unknown unit causes an error in the SQL compiler.
- Use the empty relation when a column already contains the distance. Then
  the filter of that secondary layer must be empty.

## 5. The catalog

The catalog is the file `Layers.json`. A different project,
[layers-json](https://github.com/mraad/layers-json), makes this file from an
ArcGIS project. This package only reads the file.

The catalog connects the words of a request to the data. For example, the
word "suspended" connects to the code `STATUS = 2`.

| Level | Field | Content |
| --- | --- | --- |
| Layer | `name` | The layer name that a query uses. |
| Layer | `table_name` | The table name that the SQL uses. |
| Layer | `alias` | The name in plain text, for example `wells`. |
| Layer | `stype` | The geometry type: `Point`, `Polyline`, `Polygon`. |
| Layer | `subtype` | The column that divides the layer into kinds. |
| Layer | `hints` | Notes for a model. |
| Column | `name` | The column name. |
| Column | `alias` | The name in plain text. |
| Column | `dtype` | The data type: `String`, `Integer`, `Double` and others. |
| Column | `utype` | The unit, for example `m`. |
| Column | `minmax` | The smallest and largest value. |
| Column | `keyval` | The coded values, for example `{"1": "Active", "2": "Suspended"}`. |
| Column | `values` | Sample values. |
| Column | `hints` | Notes for a model, for example "Use LIKE for partial name matches." |

The repository has a small catalog for tests: `tests/fixtures/layers.json`.
It has three layers.

| Layer | Geometry | Columns |
| --- | --- | --- |
| `Wells` | Point | `NAME`, `STATUS` (1 = Active, 2 = Suspended), `DEPTH` |
| `Pipelines` | Polyline | `NAME`, `MEDIUM` |
| `Counties` | Polygon | `NAME` |

## 6. The parts of the package

<img src="img/overview-modules.svg" width="640" alt="The modules of the package and their outputs">

| Module | Function |
| --- | --- |
| `feln/model.py` | The classes `FELN` and `Relation`. `parse_relation` reads a relation text. |
| `feln/generate.py` | Makes example requests with their queries from a catalog. |
| `feln/sql.py` | Compiles a query to DuckDB spatial SQL. |
| `feln/compare.py` | Gives scores for two queries. |
| `feln/identical.py` | Tells if two filters are the same after normalization. |
| `feln/sanitize.py` | Rejects a filter that has SQL forms that are not permitted. |
| `feln/units.py` | Changes a distance to metres. |
| `feln/cli.py` | The command-line tool `feln`. |
| `scripts/humanize.py` | Changes generated request text to more natural text with a local model. |
| `scripts/predict.py` | Asks a model for queries and gives the scores. |
| `scripts/verdict.py` and `lean/` | Give a proved verdict for a pair. Optional. |

The package needs `pydantic`, `sqlglot` and the catalog model of
`layers-json`. It does not need GDAL, DuckDB or credentials.

## 7. Install the package

1. Install [uv](https://docs.astral.sh/uv/).

2. Go to the repository directory.

3. Install the package and the development tools.

   ```bash
   uv sync --extra dev
   ```

4. Make sure that the tests pass.

   ```bash
   uv run pytest -q
   ```

## 8. Procedures

### 8.1 Generate example data

The generator makes pairs of request text and query. It uses a grammar on the
catalog. It does not use a model, and it does not read the data.

1. Run the generator.

   ```bash
   uv run feln generate tests/fixtures/layers.json -n 4 --seed 3
   ```

2. Read the output. Each line is one JSON object.

   ```json
   {"text": "Show counties where name is 'County A'.",
    "meta": {"layers": ["Counties"], "where": ["NAME = 'County A'"], "relations": []}}
   ```

| Option | Effect |
| --- | --- |
| `-n N` | The number of different queries. The default is 20. |
| `-o FILE` | Write to a file. |
| `--seed N` | Make the same output for the same number. |
| `--sql` | Add the DuckDB SQL to each line. |
| `--normalize` | Write each filter in its normalized form. |
| `--alias-suffix` | Add the layer name to a subtype word, for example "oil discoveries". |
| `--layer-only SHARE` | Use the layer name without a subtype filter for this share of layers. |
| `--ignore-subtype` | Do not use the subtype column. |

### 8.2 Compile a query to SQL

1. Write the query to a file `query.json`.

   ```json
   {"layers": ["Wells", "Pipelines"],
    "where": ["STATUS = 2", "MEDIUM = 'OIL'"],
    "relations": ["withinDistance 5 kilometers"]}
   ```

2. Run the compiler.

   ```bash
   uv run feln sql tests/fixtures/layers.json query.json
   ```

3. Read the SQL.

   ```sql
   WITH L0 AS (
       SELECT OBJECTID, geometry
       FROM Wells WHERE STATUS = 2
   ),
   L1 AS (
       SELECT OBJECTID, geometry
       FROM Pipelines WHERE MEDIUM = 'OIL'
   ),
   J0 AS (
       SELECT DISTINCT A.OBJECTID
       FROM L0 A
       JOIN L1 B
       ON ST_DWithin(A.geometry, B.geometry, 0.5159278955285939)
      AND CASE WHEN ST_NPoints(A.geometry) + ST_NPoints(B.geometry) > 10000
               THEN ST_Distance_GEOS(<A scaled>, <B scaled>)
               ELSE ST_Distance(<A scaled>, <B scaled>) END
          * 111194.93 <= 5000.0
   )
   SELECT
       L.OBJECTID
   FROM Wells L
   JOIN J0 M0 ON L.OBJECTID = M0.OBJECTID
   ```

The SQL has one filtered table for each layer (`L0`, `L1`). It has one join
for each relation (`J0`). The last SELECT returns the IDs of the primary
layer. The distance `5 kilometers` became `5000.0` metres. The geometry is
longitude and latitude in degrees (EPSG:4326). The first test is a fast filter
in degrees. It is wide, so it does not lose a match below latitude 85°. The
second test scales longitude by the cosine of a latitude selected near where
the features are nearest, and gives approximate metres. `<A scaled>` is
`ST_Affine(A.geometry, k, 0, 0, 1, 0, 0)`; [Distance relations](distance.md#2-the-sql)
shows how `k` is chosen.
[Distance relations](distance.md) gives the method, the measurements and the sources.

| Option | Effect |
| --- | --- |
| `--st-as WKB`, `WKT`, `Text` or `GeoJSON` | Return the geometry in this format, not the ID. |
| `--geometry NAME` | The name of the geometry column. The default is `geometry`. |

### 8.3 Compare two queries

1. Write the reference to a file `reference.json`.

   ```json
   {"layers": ["Wells", "Pipelines"],
    "where": ["STATUS = 2", "MEDIUM = 'OIL'"],
    "relations": ["withinDistance 5 kilometers"]}
   ```

2. Write the prediction to a file `prediction.json`.

   ```json
   {"layers": ["Wells", "Pipelines"],
    "where": ["status = cast(2 as INTEGER)", "MEDIUM = 'OIL'"],
    "relations": ["withinDistance 3 km"]}
   ```

3. Run the comparison.

   ```bash
   uv run feln compare reference.json prediction.json
   ```

4. Read the score.

   ```text
   0.940000
   ```

The score is `FELNCompare.structural`. Section 9 gives the calculation.

### 8.4 Make the request text more natural

The generator writes regular sentences. A local language model can write them
again in more natural words. This procedure always uses a local model. It
does not send data to a hosted service.

1. Install [Ollama](https://ollama.com/).

2. Get the model.

   ```bash
   ollama pull qwen3.8:27b-mlx
   ```

3. Make a copy of the data file.

4. Run the script.

   ```bash
   uv run python scripts/humanize.py FELN.json -o FELN.json --model qwen3.8:27b-mlx
   ```

The script keeps the generator sentence in the field `source_text`. The
script rejects new text that lost a number or a quoted value. You can stop the
script and start it again. It continues from the last completed batch.

### 8.5 Measure a model

`scripts/predict.py` asks a model for a query for each request. Then it
compares each prediction with its reference. The model must have an
OpenAI-compatible interface, for example vLLM.

1. Start the model server.

2. Run the script.

   ```bash
   uv run python scripts/predict.py FELN.json Layers.json \
       --base-url http://127.0.0.1:8000/v1 --model MODEL -n 300 -o predictions.jsonl
   ```

3. Read `predictions.jsonl`. It has one line for each request.

4. Read `predictions.summary.json`. It has the rates for each group.

| Field | Meaning |
| --- | --- |
| `valid` | The prediction passed FELN validation, SQL compilation and catalog checks. |
| `exact` | `FELN.same` is true for the pair. |
| `partial` | The graded score, 0 to 1. |
| `primary_ok` | The primary layer is correct. |
| `layers_ok` | The set of layers is correct. |
| `where0_ok` | The filter of the primary layer is correct. |
| `relations_ok` | The relations are correct. |
| `verdict` | The proved verdict. Only when the Lean checker is built. |

The summary has one group for all rows, one group for each number of layers
and one group for each primary layer.

### 8.6 Get a proved verdict

This procedure is optional. It needs Lean 4.

1. Install the Lean version manager.

   ```bash
   brew install elan-init
   ```

2. Go to the Lean directory.

   ```bash
   cd lean
   ```

3. Build the checker.

   ```bash
   lake build
   ```

4. Go back to the repository directory.

   ```bash
   cd ..
   ```

5. Run the verdict script on a file that has `gold` and `pred` in each line.

   ```bash
   uv run python scripts/verdict.py predictions.jsonl --catalog Layers.json -o checked.jsonl
   ```

[Proved verdict with Lean](lean-verdict.md) gives all details.

## 9. The measurements

A pair has five measurements. Each measurement answers a different question.

| Measurement | Source | Value | Question |
| --- | --- | --- | --- |
| Exact match | `FELN.same` | true or false | Is the prediction the same query? |
| Structural score | `FELNCompare.structural` | 0 to 1 | How near is the prediction, with strict rules? |
| Partial score | `FELNCompare.partial` | 0 to 1 | How near is the prediction, with graded rules? |
| Cost | `FELNCompare.cost` | 0 to 1 | What number must an optimizer make smaller? |
| Proved verdict | `scripts/verdict.py` | one of four words | Which relation holds in the FELN model? |

The package does not calculate precision and recall. Your evaluation code
calculates them from the feature IDs that your database returns.

### 9.1 Exact match

`FELN.same` is true when all of these conditions are true:

- The number of layers is equal.
- The primary layer is the same.
- The filter of the primary layer is the same.
- Each secondary layer has a partner with the same name, the same filter and
  the same relation.

"The same" has these rules:

- The sequence of the secondary layers has no effect.
- Layer names ignore letter case and spaces at the two ends.
- Column names ignore letter case.
- A cast that does not change the value has no effect: `cast(2 as INTEGER)` is `2`.
- The sequence of conditions in an `AND` has no effect.
- `within` is the same as `inside`.
- Distances compare in metres: `5 km` is `5000 meters`.
- Text values keep their letter case: `'OIL'` is not `'oil'`.

### 9.2 Structural score

The structural score has three parts with fixed weights.

| Part | Weight | Credit |
| --- | --- | --- |
| Layers | 0.4 | 1 for each layer with a partner of the same name. |
| Filters | 0.3 | 1 for each pair of filters that are the same. No part credit. |
| Relations | 0.3 | 1 for the same relation. Part credit for a distance that is near. |

The primary layer of one query compares only with the primary layer of the
other query. Secondary layers find their partner by name.

Example with the pair of section 8.3:

| Part | Calculation | Value |
| --- | --- | --- |
| Layers | 2 of 2 | 1.0 |
| Filters | 2 of 2 (`cast(2 as INTEGER)` is `2`) | 1.0 |
| Relations | 0.5 + 0.5 × (1 − 2000 / 5000) | 0.8 |
| Score | 0.4 × 1.0 + 0.3 × 1.0 + 0.3 × 0.8 | 0.94 |

A relation with the same kind and a different distance gets 0.5 plus a share
for the nearness of the two distances.

### 9.3 Partial score

The partial score uses the same weights. It is different in two points.

| Point | Structural | Partial |
| --- | --- | --- |
| Primary layer is different, names are the same | The layer part gets no credit for it. | The layer part is multiplied by 0.5. |
| Filter is different | 0 | Credit for each test in the filter. |

The filter credit compares the tests of the two filters. One test gives 0.5
for the same column, 0.25 for the same operator and 0.25 for the same value.
A number that is near gets a share of the value credit.

| Change in the filter | Filter credit |
| --- | --- |
| One of two conditions is missing | 2/3 |
| `AND` is written as `OR` | 0.75 |

### 9.4 Cost

The cost is the number that an optimizer makes smaller. 0 is a perfect
prediction.

| Input | Cost |
| --- | --- |
| No prediction, or the prediction is not valid | 1 |
| Reference and prediction only | 1 − partial score |
| Also the feature IDs of the two results | 1 − (0.7 × Jaccard + 0.3 × partial score) |
| The two ID sets are empty | 1 − partial score |

Jaccard is the number of shared IDs divided by the number of all IDs.

Example with the pair of section 8.3:

| Input | Calculation | Cost |
| --- | --- | --- |
| No IDs | 1 − 0.94 | 0.06 |
| IDs `{1, 2}` and `{2, 3, 4}` | 1 − (0.7 × 0.25 + 0.3 × 0.94) | 0.543 |

### 9.5 Proved verdict

The four measurements above use the query text or one database. The proved
verdict is true on every database of the Lean model. DuckDB can differ from the
model, for example when it rounds a `DOUBLE` literal
([lean-verdict.md § 15.2](lean-verdict.md#152-limits-of-the-model)).

<img src="img/verdict-sets.svg" width="640" alt="The solid line shows the reference result. The dashed line shows the prediction result.">

| Verdict | Meaning on every database of the model |
| --- | --- |
| `equiv` | The prediction returns the same features as the reference. |
| `subset` | The prediction returns no feature that the reference does not return. |
| `superset` | The prediction returns each feature that the reference returns. |
| `unknown` | No guarantee. Check for invalid input first. |

In section 8.3, a 3 km limit can remove wells from the 5 km result.
It cannot add wells. The verdict is `subset`. Both queries can return the
same wells if the data contains no match in the extra 2 km.

The [practical guide](lean-explained.md) shows how to test this rule in
DuckDB. The [technical reference](lean-verdict.md) gives the proof and
its assumptions.

## 10. Use the library

```python
from feln import FELN, FELNCompare, Layers, feln_to_sql, identical

catalog = Layers.load("tests/fixtures/layers.json")

reference = FELN(
    layers=["Wells", "Pipelines"],
    where=["STATUS = 2", "MEDIUM = 'OIL'"],
    relations=["withinDistance 5 kilometers"],
)
prediction = FELN(
    layers=["Wells", "Pipelines"],
    where=["status = cast(2 as INTEGER)", "MEDIUM = 'OIL'"],
    relations=["withinDistance 3 km"],
)

reference.same(prediction)  # False
FELNCompare.structural(reference, prediction)  # 0.94
FELNCompare.partial(reference, prediction)  # 0.94
FELNCompare.cost(reference, prediction)  # 0.06
FELNCompare.cost(reference, prediction, {1, 2}, {2, 3, 4})  # 0.543
identical("STATUS = 2", "status = cast(2 as INTEGER)")  # True

sql = feln_to_sql(reference, catalog)  # DuckDB SQL text
```

| Name | Function |
| --- | --- |
| `FELN` | The query class. It examines the list lengths and the relation texts. |
| `FELN.same` | Exact match. |
| `FELNCompare.structural`, `.partial`, `.cost` | The scores. |
| `feln_to_sql` | Compile a query with a catalog. |
| `FELNToDuckDB` | The compiler class, for callers that have the layers already. |
| `parse_relation` | Change a relation text to a `Relation` object. |
| `identical` | Tell if two filters are the same. |
| `normalize_where` | Give the normalized text of a filter. |
| `to_meters` | Change a distance to metres. |
| `sample` | Make one example request with its query. |
| `Layers`, `Layer`, `Column` | The catalog model, from `layers-json`. |
| `feln.compare.canonical_text` | Give one text for a query, for search or to remove duplicates. |

`canonical_text` gives this text for the reference:

```text
layer: Wells | where: "status" = 2 | rel: withinDistance 5000 meters Pipelines | where: "medium" = 'OIL'
```

## 11. Safety

The package writes SQL. The package does not execute SQL, and it is not a
sandbox.

- The filter guard permits only these forms: comparisons, `AND`, `OR`, `NOT`,
  `LIKE`, `ILIKE`, `IN`, `BETWEEN`, `IS NULL`, casts of values, and columns
  with no table name.
- The filter guard rejects functions, subqueries, comments and semicolons.
- The filter guard is not a full safety control.

Before you execute a query from a model or from a user, do these steps.

1. Permit only the tables and columns of your application.
2. Run the database with limits on files, network and resources.
3. Do not pass the geometry column name or the output format from a user
   directly to the compiler.

A high score is not a safety check. SQL that parses is not a safety check.

## 12. Limits

- The package has one SQL compiler: DuckDB. ArcPy and Spark are possible, and
  they are not implemented.
- The package does not execute SQL.
- The generator does not understand free text. It makes text from a grammar.
- The package does not contain a model.
- A relation goes only from the primary layer to one secondary layer. A
  relation between two secondary layers is not possible.
- A FELN query has at least one layer.
- The package does not calculate precision and recall.
- The scores compare query text. They do not prove that two queries return
  the same features. An `equiv` verdict establishes equality in the FELN model.
- The example catalog and the name NorthSea are the only project data that
  this repository refers to.

## 13. Tests

1. Run the tests.

   ```bash
   uv run pytest -q
   ```

2. Run the code checks.

   ```bash
   uv run ruff check .
   ```

3. Run the format check.

   ```bash
   uv run ruff format --check .
   ```

The tests use `tests/fixtures/layers.json`. They do not need a database, a
model or a network. The tests of `tests/test_verdict.py` do not run until the
Lean checker is built.

Some tests keep exact score values. Do not make these tests less strict. The
file [AGENTS.md](../AGENTS.md) gives the rules for each module.

## 14. Files

| Path | Content |
| --- | --- |
| `feln/` | The library. |
| `scripts/` | `humanize.py`, `predict.py`, `verdict.py`. |
| `lean/` | The Lean 4 checker and its proofs. |
| `tests/` | The tests and the example catalog. |
| `tasks/` | Review records, the task list and `smoke_catalogs.py`. |
| `docs/` | This document, the Lean document and the diagrams. |
| `README.md` | Examples, options and the goal of the project. |
| [AGENTS.md](../AGENTS.md) | Shared project instructions for Codex and Claude. |
| `CLAUDE.md` | Imports the shared instructions from `AGENTS.md`. |
| `pyproject.toml` | The package definition. |

## 15. Related documents

| Document | Content |
| --- | --- |
| [README](../README.md) | Seven examples with explanations. All generator options. |
| [Proved verdict with Lean](lean-verdict.md) | The checker, the theorems, the procedures and the limits. |
| [layers-json](https://github.com/mraad/layers-json) | How to make the catalog. |
