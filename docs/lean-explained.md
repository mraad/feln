# Use Lean to check FELN queries

**Start with one question.** If a user asks for wells within 5 km of a
pipeline, can a query with a 3 km limit return an extra well?

No, if all other conditions stay the same. Every well within 3 km is also
within 5 km. The query can miss a well at 4 km. The FELN checker reports
`subset` for this pair.

Lean checks the proof of this rule. The checker applies the rule to each
query pair. You can use the checker without writing Lean code.

## Choose a task

| Task | Section |
| --- | --- |
| Understand the result | [Read a verdict](#read-a-verdict) |
| Install the checker | [Build the checker](#build-the-checker) |
| Compare three queries without an AI model | [Try NorthSea](#try-northsea) |
| Check a generated request | [Check the text](#check-the-text) |
| Run a prediction test | [Measure a model](#measure-a-model) |
| Test a boundary in DuckDB | [Check the SQL](#check-the-sql) |
| Review generated code | [Check a code change](#check-a-code-change) |
| Investigate a disagreement | [Find the cause](#find-the-cause) |
| Inspect the proof rules | [Technical reference](lean-verdict.md) |

## What the checker receives

A **request** is a sentence. A **query** is a FELN object. Each query has
three lists. The first layer supplies the result. Each additional layer
sets a condition on the first layer.

| Term | Meaning in this guide | Field |
| --- | --- | --- |
| Catalog | A description of the layers, fields, codes and units | `Layers.json` |
| Reference | The query that defines the expected result | `gold` |
| Prediction | The query that the system must check | `pred` |
| Pair | One reference and one prediction for the same request | One input line |
| Result | The set of primary features that pass all conditions | Usually a set of `OBJECTID` values in SQL |
| Verdict | The relation that the checker could establish | `verdict` |

<img src="img/verdict-pipeline.svg" width="660" alt="The Python exporter converts two FELN queries to one checker input. The Lean checker returns a verdict.">

*Figure 1. The proof covers the decision inside the checker. Tests cover the Python exporter.*

The generator writes the target query in `meta`. The prediction script copies
this object to `gold`. This copy does not establish that the request is clear.
A reviewer must check the reference before using it to measure model accuracy.

### What Lean proves

Lean is a programming language with a proof checker. A **theorem** states a
property of a function. A **proof** shows why the property follows from the
definitions and assumptions. The Lean kernel checks the proof.

The FELN project defines a model of a database called `World`. For example,
the model requires a distance test to keep a match when the radius increases.
The theorem applies to every database that satisfies the model.

The build checks the general proof once. The executable then compares many
pairs. It does not train a model, read the request or run SQL.

| Component | Function | How to check it |
| --- | --- | --- |
| [Syntax](../lean/Feln/Syntax.lean) | Defines the input types | Compare the types with the exported JSON. |
| [Semantics](../lean/Feln/Semantics.lean) | Defines when a feature belongs to a result | Review the definitions against the intended query rules. |
| [Verdict](../lean/Feln/Verdict.lean) | Checks containment in both directions | Build the proofs of the decision rules. |
| [Guarantees](../lean/Feln/Guarantees.lean) | Relates containment to error counts | Check the theorems and the first-row counterexample. |
| [Main](../lean/Main.lean) | Reads the input and prints one verdict per pair | Run an integration test. |
| [Exporter](../scripts/verdict.py) | Converts FELN to checker input | Compare a known pair with its expected verdict. |
| [SQL compiler](../feln/sql.py) | Converts a FELN query to DuckDB SQL | Execute the SQL on controlled data. |

## Read a verdict

Let **R** be the reference result. Let **P** be the prediction result.
A false positive (FP) is a feature in P only. A false negative (FN) is a
feature in R only.

<img src="img/verdict-sets.svg" width="660" alt="Equal sets have no errors. A subset has no false positives. A superset has no false negatives. Unknown gives no guarantee.">

*Figure 2. The solid line marks R. The dashed line marks P.*

| Verdict | Guarantee in the model | Example with a 5 km reference |
| --- | --- | --- |
| `equiv` | P = R. Both error counts are zero. | 5,000 m |
| `subset` | P ⊆ R. The FP count is zero. | 3 km |
| `superset` | R ⊆ P. The FN count is zero. | 8 km |
| `unknown` | No guarantee. Check the input before you interpret the result. | A different primary layer |

A one-way proof permits equal results. For example, a database can have
no wells between 3 km and 5 km. The two limits then give the same result.

**Use full results.** A row limit can change the comparison. Suppose the
reference returns IDs 1 and 2. The prediction returns only ID 2. If each
query returns only its first ID in ascending order, the results are 1 and 2.
The full prediction is a subset. The two first rows do not have that relation.

### How the checker handles a filter

<img src="img/verdict-interval.svg" width="640" alt="Depth greater than or equal to 100.5 implies depth greater than 100. The reverse implication fails at 100.25.">

*Figure 3. The open circle excludes 100. The closed circle includes 100.5.*

In NorthSea, `water_depth` gives water depth in meters. The figure uses
“depth” as a short label. A depth of 100.25 passes `water_depth > 100`.
It fails `water_depth >= 100.5`. A SQL NULL passes neither comparison.

| Change to the prediction | Possible effect on the result |
| --- | --- |
| Add a condition with `AND` | Remove features. |
| Add an alternative with `OR` | Add features. |
| Reduce the radius of `withinDistance` | Remove features. |
| Reduce the radius of `notWithinDistance` | Add features. |
| Change the order of secondary layers with their filters and relations | Keep the same result. |

For a negative distance test, a match excludes a well. A pipeline at 4 km
excludes the well at a 5 km limit. It does not exclude the well at a 3 km
limit. This explains the change in direction.

## Build the checker

These commands use macOS, a shell, `uv` and the repository root.
The project pins the Lean version in [lean-toolchain](../lean/lean-toolchain).
Elan selects the toolchain. Lake builds the executable.

1. Install Elan if it is absent.

   ```bash
   brew install elan-init
   ```

2. Install the Python dependencies.

   ```bash
   uv sync --extra dev
   ```

3. Build the checker.

   ```bash
   (cd lean && lake build)
   ```

4. Check the dependencies of the six main theorems.

   ```bash
   uv run pytest -q tests/test_verdict.py -k proof_dependencies
   ```

The expected result is one passed test. A skipped test does not verify the
proof dependencies. The executable must exist at
`lean/.lake/build/bin/feln-verdict`. Repeat the build after a Lean source change.

## Try NorthSea

This example needs the NorthSea catalog. It does not need a model server or
access to the source features.

> Find oil wells within 5 kilometers of gas pipelines.

1. Set the catalog path in the current shell.

   ```bash
   export CATALOG="$HOME/Documents/ArcGIS/Projects/NorthSea/Layers.json"
   ```

2. Check the reference against the catalog.

   | Request text | FELN field | Expected value |
   | --- | --- | --- |
   | wells | `layers[0]` | `Wells` |
   | oil | `where[0]` | `content_type = 1` |
   | pipelines | `layers[1]` | `Pipelines` |
   | gas | `where[1]` | `PipelinesType = 2` |
   | within 5 kilometers | `relations[0]` | `withinDistance 5 km` |

3. Run the comparison from the repository root.

```bash
uv run python - <<'PY'
import os
from feln import Layers
from scripts.verdict import verdicts

catalog = Layers.load(os.environ["CATALOG"])
gold = {
    "layers": ["Wells", "Pipelines"],
    "where": ["content_type = 1", "PipelinesType = 2"],
    "relations": ["withinDistance 5 km"],
}
distances = ["5000 m", "3 km", "8 km"]
pairs = [(gold, gold | {"relations": [f"withinDistance {d}"]}) for d in distances]
print(verdicts(pairs, catalog=catalog))
PY
```

4. Compare the output with the expected sequence.

   ```text
   ['equiv', 'subset', 'superset']
   ```

The order of the output follows the order of the input pairs. Reversing
`gold` and `pred` reverses the meaning of the two containment verdicts.

## Check the text

The generator selects the query conditions before it joins the phrases.
The same choices supply the text and the FELN object. The SQL compiler
uses the FELN object. A second model pass is optional.

1. Generate 100 examples.

   ```bash
   uv run feln generate "$CATALOG" --seed 0 --alias-suffix --normalize --sql \
     -n 100 -o examples.jsonl
   ```

2. Display the first record.

   ```bash
   head -n 1 examples.jsonl | python3 -m json.tool
   ```

3. Compare `text` with `meta` using the checks below.

   | Check | Example of a defect |
   | --- | --- |
   | Returned feature | The request asks for wells. The first layer is pipelines. |
   | Field | The text says well depth. The field measures water depth. |
   | Boundary | The text says “less than”. The operator is `<=`. |
   | Unit | The request uses miles. The relation uses the same number in kilometers. |
   | Negative condition | The text says “no pipeline”. The query requires a match. |
   | Scope | The request puts the pipeline inside a discovery. The query puts the well there. |
   | Date | “After 2020” must exclude all of 2020. |
   | Text match | “Starts with” requires a trailing wildcard. A leading wildcard changes the test. |

4. Compare `meta` with the compiled `sql`.

For three layers, each spatial test starts at the primary layer. For a
negative distance test, look for `NOT EXISTS`. A distance threshold in
degrees can be a preliminary filter. The [distance guide](distance.md)
explains the second test in meters.

## Measure a model

Use an approved model endpoint. The prediction script sends catalog details,
example pairs and request text to the endpoint. Keep private data on an
authorized system.

1. Set `BASE_URL` to the endpoint URL that ends in `/v1`.
2. Set `MODEL` to the model name on that endpoint.
3. Run the prediction script.

   ```bash
   uv run python scripts/predict.py examples.jsonl "$CATALOG" \
     --base-url "$BASE_URL" --model "$MODEL" -n 90 -o predictions.jsonl
   ```

4. Inspect the first prediction.

   ```bash
   head -n 1 predictions.jsonl | python3 -m json.tool
   ```

5. Inspect the group results.

   ```bash
   python3 -m json.tool predictions.summary.json
   ```

The script reserves one example per layer count for the prompt. It excludes
these examples from the sample. The prediction receives the request text
without the target for that record.

| Field | Interpretation |
| --- | --- |
| `valid` | The prediction passed the FELN, compiler and catalog checks. |
| `error` | The reason for a failed prediction or validation check. |
| `exact` | The result of `FELN.same`. This test uses normalized queries. |
| `partial` | A structural score from 0 to 1. It does not measure the fraction of matching rows. |
| `verdict` | The result of the comparison when the checker is available. |
| `groups.all.verdict` | Counts by verdict in the summary file. |

A model can reconstruct an incorrect reference from ambiguous text. Review
a sample of successful pairs as well as disagreements. Keep the original
text when you test a paraphrase. A literal check cannot detect a lost
negation if all numbers and quoted values stay the same.

### Check saved predictions again

Use this command after a checker change. It does not contact the model.

```bash
uv run python scripts/verdict.py predictions.jsonl --catalog "$CATALOG" -o checked.jsonl
```

Each line needs `gold` and `pred`. The output retains the input fields and
updates `verdict`. It does not recompute the prediction scores. The printed
table uses the existing `exact` field. An absent field counts as false.

## Check the SQL

This test uses the NorthSea field names and synthetic coordinates in meters.
It creates two tables in memory. The connection closes at the end of the
test. The test does not read or change the project database.

**Use `metric=True` only for coordinates in meters.** NorthSea exports can
use longitude and latitude in degrees. The default compiler handles that
case. The metric test isolates the inclusive distance boundary.

1. Install the DuckDB spatial extension if it is absent.

   ```bash
   uv run python -c "import duckdb; duckdb.execute('INSTALL spatial')"
   ```

2. Review the expected results.

   | Well ID | Distance to the gas pipeline | Well type | 5 km reference | 3 km prediction |
   | --- | ---: | --- | --- | --- |
   | 1 | 3,000 m | Oil | Include | Include |
   | 2 | 4,999 m | Oil | Include | Exclude |
   | 3 | 5,000 m | Oil | Include | Exclude |
   | 4 | 5,001 m | Oil | Exclude | Exclude |
   | 5 | 100 m | NULL | Exclude | Exclude |

3. Run the boundary test.

```bash
uv run python - <<'PY'
import os
import duckdb
from feln import FELN, Layers, feln_to_sql

catalog = Layers.load(os.environ["CATALOG"])
with duckdb.connect() as db:
    db.execute("LOAD spatial")
    db.execute("""
        CREATE TABLE Wells AS
        SELECT id AS OBJECTID, code AS content_type, ST_Point(x, 0) AS geometry
        FROM (VALUES (1, 1, 3000), (2, 1, 4999), (3, 1, 5000),
                     (4, 1, 5001), (5, NULL, 100)) AS w(id, code, x)
    """)
    db.execute("""
        CREATE TABLE Pipelines AS
        SELECT 10 AS OBJECTID, 2 AS PipelinesType,
               ST_GeomFromText('LINESTRING(0 -10, 0 10)') AS geometry
    """)
    for km, expected in [(5, {1, 2, 3}), (3, {1})]:
        query = FELN(layers=["Wells", "Pipelines"],
                     where=["content_type = 1", "PipelinesType = 2"],
                     relations=[f"withinDistance {km} km"])
        sql = feln_to_sql(query, catalog, metric=True)
        ids = {row[0] for row in db.execute(sql).fetchall()}
        print(km, sorted(ids))
        assert ids == expected
PY
```

4. Compare the two lists of IDs.

   ```text
   5 [1, 2, 3]
   3 [1]
   ```

ID 3 tests equality at the boundary. ID 5 tests SQL NULL. The prediction
misses IDs 2 and 3. It adds no IDs. This result agrees with `subset` for
these rows. The test does not establish the result for every database.

### Why a decimal can change a verdict

Consider a `DOUBLE` value of 100. The reference uses `water_depth > 100`.
The prediction uses `water_depth >= 100.000000000000001`.

| Check | Result | Reason |
| --- | --- | --- |
| Model-only comparison | `subset` | The decimal threshold exceeds 100. |
| DuckDB execution | Only the prediction selects the row. | Conversion to `DOUBLE` rounds the threshold to 100. |
| Catalog comparison | `unknown` | The exporter cannot use the decimal as an exact binary threshold. |

The exporter treats the last comparison as an **opaque test**. The checker
can match the same test in both queries. It cannot order this threshold
against another threshold. See [export rules](lean-verdict.md#12-the-exporter).

## Check a code change

Use this procedure when a person or an AI assistant changes a decision rule.
A proof applies to the statement that the developer wrote. A weak statement
can pass the build and miss the intended requirement.

1. Write the intended rule in one sentence.
2. Write a pair that must satisfy the rule.
3. Write a pair that would expose a reversed implication.
4. Review the definition of the result in `Semantics.lean`.
5. Implement the decision rule in `Verdict.lean`.
6. Prove the implication for a single feature.
7. Build the checker.
8. Add a Python test for the exported pair.
9. Add a DuckDB test for the boundary.
10. Run the test suite.

    ```bash
    uv run pytest -q -rs
    ```

11. Inspect the list of skipped tests.

For example, a change to positive distance containment must handle the
negative case in reverse. The following example gives a coding assistant a test case.

> Add a test for a prediction with a 3 km exclusion radius and a reference
> with a 5 km exclusion radius. Expect `superset`. Use a well 4 km from one
> matching pipeline as the witness. Keep the definition of distance fixed.

A **witness** is a specific example that shows the difference. This well
passes the prediction and fails the reference.

Do not use `sorry` to finish a proof. A new assumption about `World` changes
the scope of the guarantee. Review such a change separately. The
[verification workflow](../.github/workflows/verify.yml) builds Lean before
it runs the Python tests.

## Find the cause

| Observation | First check | Next action |
| --- | --- | --- |
| No `verdict` field | Does the checker executable exist? | Build the checker. |
| `valid` is false | What does `error` report? | Correct the input or the prediction. |
| `valid` is true and the verdict is `unknown` | Does the reference use valid catalog fields? | Inspect casts and unsupported predicates. |
| `exact` is false and the verdict is `equiv` | Are the units or operand order different? | Compare the normalized filters. |
| `subset` has an extra ID | Did both queries use the same database snapshot? | Isolate the first extra ID. |
| `superset` has a missing ID | Did either query use a row limit? | Compare the full results. |
| `equiv` gives different IDs | Do the column types agree with the catalog? | Save the smallest failing pair and row. |

For a reproducible report, retain the request, catalog version, pair, SQL,
checker mode, tool versions and differing IDs. Remove sensitive values
before sharing the report. The [technical reference](lean-verdict.md)
describes the proof rules and the checker input format.
