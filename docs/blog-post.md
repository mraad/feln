# How Lean checks a predicted map query in FELN

<!-- Published: https://thunderheadxpler.blogspot.com/2026/12/feln-proving-that-predicted-map-query.html -->

I want people to ask questions about their geographic data in plain text: "find suspended wells within 5 km of an oil pipeline". A model reads the question and writes a query. Then the query runs on the data.

The hard part is not the model. The hard part is the measurement. If I cannot measure a model, I cannot tune it. This post is about how I measure it, and about a new piece: a checker that Lean proves correct.

The code is at [github.com/mraad/feln](https://github.com/mraad/feln). It is a Python library with a command-line tool. It needs Python 3.11+, and it does not need GDAL or ArcGIS.

## Why not let the model write SQL

SQL is the obvious target. But two SQL texts are hard to compare. `depth > 100` and `100 < "DEPTH"` are the same test. A text diff says that they are different. An exact-match score then calls a correct answer wrong.

So I made a smaller target. I call it FELN, "Find Existing Location with N layers". A FELN query is JSON with three lists:

```json
{
  "layers": ["Wells", "Counties", "Pipelines"],
  "where": ["STATUS = 1", "NAME = 'County A'", "MEDIUM = 'GAS'"],
  "relations": ["within", "withinDistance 2 kilometers"]
}
```

<img src="img/overview-feln.svg" width="640" alt="The three lists of a FELN query, aligned by index">

The rules are fixed:

- `layers[0]` is the primary layer. The query returns its features only.
- `where[i]` filters `layers[i]`.
- `relations[i]` relates the primary layer to `layers[i + 1]`.

The relations are `intersects`, `within`, `contains`, `withinDistance` and `notWithinDistance`. The last one compiles to `NOT EXISTS`, not to `NOT ST_DWithin` in a join. That second form is a classic bug: it keeps a well when *one* pipeline is far away, not when *all* of them are.

<img src="img/overview-relations.svg" width="640" alt="The five relation kinds: intersects, within, contains, withinDistance, notWithinDistance">

## What the package does

<img src="img/overview-flow.svg" width="640" alt="Data flow: request text, model, FELN query, DuckDB SQL, features">

It does four things:

- **Generate.** It makes example pairs of text and FELN from a catalog file, `Layers.json`. The catalog lists the layers, the columns, the coded values and the units. A sibling project, [layers-json](https://github.com/mraad/layers-json), writes that file from an ArcGIS project.
- **Compile.** It turns a FELN query into DuckDB spatial SQL. Each WHERE goes through an AST allowlist first: no functions, no subqueries, no `LIMIT` riding in a filter.
- **Compare.** It scores a prediction against a reference that a person approved: an exact match, a graded score (0.4 layers, 0.3 WHERE, 0.3 relations) and a cost for tuning.
- **Paraphrase.** It rewrites the generated text into more natural sentences with a local model (Ollama). A paraphrase that drops a number or a quoted value is rejected.

The package does not hold the model and does not run SQL. It gives the format, the data, the compiler and the measurements.

## Two measurements, two weak points

Until now I had two ways to say that a prediction is right.

- **Exact match.** The normalized queries are the same. This is too strict. Two queries with different text can always return the same features.
- **Execution match.** Both queries return the same features on my test database. This is too lenient. A 3 km query and a 5 km query can return the same wells by chance. On the next database they do not.

## The proved verdict

Lean checks a proof about the comparison function. The proof applies to
every database that satisfies the FELN model. The Python exporter and the
DuckDB compiler need separate tests.

| Verdict | Relation in the model | Guarantee |
| --- | --- | --- |
| `equiv` | P = R | Both queries select the same features. |
| `subset` | P ⊆ R | No false positives. |
| `superset` | R ⊆ P | No false negatives. |
| `unknown` | No proof | Check for invalid input or an unsupported rule. |

R is the result of the reference. P is the result of the prediction.

<img src="img/verdict-sets.svg" width="640" alt="The four verdicts shown as sets">

## How the checker applies a rule

A depth of at least 100.5 meters is greater than 100 meters. The reverse
claim fails at 100.25 meters. The checker can prove one direction.

Distance tests have a similar rule. A well within 3 km of a pipeline is also
within 5 km. An exclusion changes the direction. A well with no pipeline
within 5 km also has no pipeline within 3 km.

## Where the proof stops

<img src="img/verdict-pipeline.svg" width="640" alt="Python converts the queries. Lean checks the relation between the converted queries.">

Lean checks the decision rules. Tests check the SQL parser, the exporter
and the SQL compiler. Three details affect the comparison.

- **NULL values.** SQL retains a row only when the filter is true. The
  exporter keeps an expression under `NOT` as a single test.
- **Numeric types.** A value of 5.5 satisfies `x > 5`. It fails `x >= 6`.
  The checker cannot assume that each number is an integer.
- **Rounding.** A decimal can lose precision during conversion to
  `DOUBLE`. Catalog mode restricts numeric comparisons to reduce this risk.

The checker can return `unknown` for equivalent queries. A missing proof
does not establish a difference.

## What it found

I ran the checker on 5,208 real reference and prediction pairs from model runs.

- Every pair that exact match accepted got `equiv`.
- No `equiv` pair had an execution mismatch.
- It found a bug in my own exact match. When a WHERE kept a value-changing cast, the code returned the raw string, so `"DEPTH"` and `depth` did not match. Seven pairs moved to exact match after the fix.
- 101 pairs matched on execution but were proved only one way (`subset` or `superset`). These pairs need additional boundary tests.
- On the pairs that exact match rejected, the checker proved a verdict for about 14%. That is less than I hoped. The rest stays `unknown`, and I count it as "no information", never as a miss.

A `superset` verdict can indicate a missing condition. A `subset` verdict
can indicate an extra condition. A one-way proof permits equal results.
Inspect a row at the boundary before you classify the error.

## Try it

The [NorthSea guide](lean-explained.md) includes a comparison and a DuckDB
test. The [technical reference](lean-verdict.md) explains the checker input,
the proof rules and the limits.

*ArcGIS is a trademark of Esri. This project is not affiliated with Esri.*
