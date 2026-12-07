# Lean in FELN: an introduction

This page explains why FELN uses Lean and what Lean proves. It is for
engineers who do not know Lean. [lean-verdict.md](lean-verdict.md) gives
the full rules.

## Contents

1. [Terms](#1-terms)
2. [The problem](#2-the-problem)
3. [What Lean is](#3-what-lean-is)
4. [What the checker does](#4-what-the-checker-does)
5. [The four verdicts](#5-the-four-verdicts)
6. [How the checker decides](#6-how-the-checker-decides)
7. [What Lean proves](#7-what-lean-proves)
8. [What Lean does not prove](#8-what-lean-does-not-prove)
9. [Try it](#9-try-it)
10. [Summary](#10-summary)

## 1. Terms

This page uses each term with one meaning only.

| Term | Meaning |
| --- | --- |
| FELN query | A JSON object with `layers`, `where` and `relations`. It selects features from a GIS catalog. |
| Reference | The FELN query that a person approved. Code calls it `gold`. |
| Prediction | The FELN query that a model made. Code calls it `pred`. |
| Result | The set of features of the primary layer (`layers[0]`) that a query returns. |
| R, P | The result of the reference, the result of the prediction. |
| Checker | The Lean program `feln-verdict`. It compares two FELN queries. |
| Exporter | The Python module `scripts/verdict.py`. It converts FELN queries into checker input. |
| Verdict | The output of the checker: `equiv`, `subset`, `superset` or `unknown`. |
| Proof | An argument that Lean examined step by step and accepted. |

## 2. The problem

A model changes a request into a FELN query. You must decide if the
prediction is correct. FELN had two methods before Lean:

- **Exact match.** Compare the text of the two queries after normalization.
- **Execution match.** Run the two queries on one database. Compare the
  feature IDs.

Each method has a weak point.

- Exact match is too strict. `depth > 100` and `100 < DEPTH` have different
  text. They select the same features on every database.
- Execution match is too lenient. Two different queries can return the
  same features on one database. That database did not contain a feature
  that shows the difference.

The question that you must answer is this: *do the two queries return the
same features on every possible database?* A test cannot answer it,
because you cannot test every database. A proof can answer it, for a model
of a database (section 7).

<img src="img/verdict-levels.svg" width="600" alt="Three levels from strict to lenient: exact match, proved verdict, execution match">

*Figure 1. Exact match is the strictest method. Execution match is the
most lenient. The proved verdict is between them.*

The three methods relate as follows:

- An exact match gives `equiv`. Before version 0.1.4, `FELN.same` accepted
  distances that differ by up to 0.01 m, and this was not true. Now
  `FELN.same` and the checker compare the same exact metres.
- `equiv` does not give an exact match. `depth > 100` and `100 < DEPTH` are
  `equiv`, but their text is different.
- The verdict is proved for the Lean model of a database. DuckDB can differ
  from the model (section 8.1). Then an `equiv` pair can fail an execution
  match.

## 3. What Lean is

Lean 4 is a programming language and a proof checker.

- You write functions in Lean, as in other functional languages.
- You also write **theorems**. A theorem is a statement about your
  functions, for example "this function never returns a wrong answer".
- You write a **proof** for each theorem.
- The Lean compiler examines each proof. If a step is not correct, the
  build fails.

Thus a successful build is a proof check. If `lake build` completes, every
theorem in the project is true.

Lean has one escape: the word `sorry`. It accepts a theorem without a proof.
The FELN checker contains no `sorry` and adds no axioms. It uses only the
three standard axioms of Lean (`propext`, `Classical.choice`, `Quot.sound`).

The FELN Lean project is small. It has about 340 lines in four files and no
library dependencies. The file `lean/lean-toolchain` pins Lean 4.36.0.

| File | Content |
| --- | --- |
| `lean/Feln/Syntax.lean` | The shape of a query: tests, filters, relations, layers. |
| `lean/Feln/Semantics.lean` | The meaning of a query: which features it returns from a database. |
| `lean/Feln/Verdict.lean` | The checker and its theorems. |
| `lean/Main.lean` | The command-line program. It reads JSON and prints verdicts. |

## 4. What the checker does

The checker gets a reference and a prediction. It returns one verdict.

<img src="img/verdict-pipeline.svg" width="600" alt="Data flow: pair, exporter, checker input, checker, verdict">

*Figure 2. The exporter converts the pair. The checker gives the verdict.
Lean proves the checker. Lean does not prove the exporter.*

The data flows in four steps:

1. The exporter reads the reference and the prediction.
2. The exporter writes one JSON line of checker input.
3. The checker reads the line.
4. The checker prints the verdict.

The exporter does these conversions:

- It changes layer names and column names to lower case.
- It changes each distance to metres.
- It changes `BETWEEN` into two comparisons.
- It keeps each test that it cannot compare by value as text.

## 5. The four verdicts

<img src="img/verdict-sets.svg" width="600" alt="Four verdicts shown as sets: equiv, subset, superset, unknown">

*Figure 3. The four verdicts. Each statement is true on every Lean `World`.*

| Verdict | Statement on every Lean `World` | Meaning for a model |
| --- | --- | --- |
| `equiv` | P = R | The prediction is correct. |
| `subset` | P is inside R | No false positives. The prediction can be too narrow. |
| `superset` | R is inside P | No false negatives. The prediction can be too wide. |
| `unknown` | Nothing is proved | Use the other methods. |

Obey these rules when you read a verdict:

- `unknown` is not an error. It tells you that the checker found no proof.
  If a proof is an acceptance criterion, a person must examine the pair.
- `subset` permits P = R. It does not tell you that P is smaller.
- The checker has no verdict "different". It never proves that two
  queries differ.

## 6. How the checker decides

The checker uses one question two times: *does every feature in the result
of query A also occur in the result of query B?* It asks the question for
prediction-inside-reference. Then it asks it for reference-inside-prediction.

| Prediction inside reference | Reference inside prediction | Verdict |
| --- | --- | --- |
| yes | yes | `equiv` |
| yes | no | `subset` |
| no | yes | `superset` |
| no | no | `unknown` |

To answer the question, the checker compares the parts of the two queries.

### 6.1 The primary layer

The primary layers must have the same name. If not, the verdict is
`unknown`.

### 6.2 Numeric tests

The checker compares `<`, `<=`, `>`, `>=` and `BETWEEN` by value. For
example, `depth >= 100.5` forces `depth > 100`.

<img src="img/verdict-interval.svg" width="600" alt="Number line: depth >= 100.5 is inside depth > 100">

*Figure 4. Every value that obeys `depth >= 100.5` also obeys `depth > 100`.*

The checker does not use integer steps. It does not claim that `x > 5`
forces `x >= 6`. That is true only for integer columns, and the checker
does not know the column types.

The checker compares all other tests by text. Examples are `=`, `LIKE`,
`IN` and `IS NULL`.

### 6.3 Filters with AND and OR

The checker changes each filter into an OR of groups. Each group is an AND
of tests. Lean proves that this form has the same meaning as the filter.
Then the checker makes sure that each group of one filter forces one group
of the other filter.

A filter with more AND conditions selects fewer features. A filter with
more OR alternatives selects more features.

### 6.4 Secondary layers and relations

A secondary layer filters the primary features through a spatial relation.

- `withinDistance 3 km` is inside `withinDistance 5 km`. A smaller distance
  gives fewer matches.
- `notWithinDistance 2 mile` is inside `notWithinDistance 1 mile`. A larger
  "not within" distance removes more features. The direction is opposite.
- `intersects`, `contains` and `within` match only the same kind.

The sequence of secondary layers has no effect.

### 6.5 Examples

These pairs ran through the checker on 2026-12-07. All use this reference:

```json
{"layers": ["Wells", "Fields"],
 "where": ["depth > 100 AND status = 'OPEN'", ""],
 "relations": ["withinDistance 5 km"]}
```

| Change in the prediction | Verdict | Cause |
| --- | --- | --- |
| `100 < DEPTH AND status = 'OPEN'`, `withinDistance 5000 meters` | `equiv` | Letter case, operand order and units have no effect. |
| `depth >= 100.5 AND status = 'OPEN'`, `withinDistance 3 km` | `subset` | The filter is narrower, and the distance is smaller. |
| `depth > 100` | `superset` | The condition on `status` is missing. |
| `height > 100 AND status = 'OPEN'` | `unknown` | A different column. |

## 7. What Lean proves

Lean proves that the checker is **sound**: each verdict that it gives is
true on every Lean `World`. A `World` is the Lean model of a database. These are the three main theorems in
`lean/Feln/Verdict.lean`:

```lean
theorem verdict_equiv {gold pred : Query} (h : verdict gold pred = .equiv) (p : W.Feat) :
    pred.result W p ↔ gold.result W p

theorem verdict_subset {gold pred : Query} (h : verdict gold pred = .subset) (p : W.Feat) :
    pred.result W p → gold.result W p

theorem verdict_superset {gold pred : Query} (h : verdict gold pred = .superset) (p : W.Feat) :
    gold.result W p → pred.result W p
```

Read the first theorem as follows:

- `W` is any `World`.
- `p` is any feature.
- If the verdict is `equiv`, then `p` is in the result of the prediction
  exactly when `p` is in the result of the reference.

`lean/Feln/Guarantees.lean` states the same contract as confusion-matrix
cells. For any list of features (all rows, a sample or a page):

- `subset` gives a false-positive count of 0 (`subset_no_false_pos`).
- `superset` gives a false-negative count of 0 (`superset_no_false_neg`).
- `equiv` gives 0 for both counts (`equiv_no_errors`).
- Lean also checks the 3 km against 5 km example: the verdict is `subset`
  (`example_3km_in_5km`).

The guarantee is about full results. With `ORDER BY … LIMIT 1`, a `subset`
prediction can return a well that the reference does not return. Lean proves
this counterexample too (`firstRow_breaks_subset`). A FELN query cannot hold
`LIMIT` or `ORDER BY`: the WHERE allowlist rejects them.

A `World` has only three laws:

1. "Less than" is transitive.
2. A larger number literal has a larger value.
3. If two features are within distance d, they are also within any larger
   distance.

The model has no other laws for geometry. Fewer laws permit more worlds.
Thus a theorem for all worlds is also true for each real database that the
model describes correctly. Section 8.1 gives the cases where DuckDB and the
model differ.

## 8. What Lean does not prove

Lean proves the checker only. Some parts stay trusted. Tests examine
these parts:

- The exporter `scripts/verdict.py`, which includes the SQL parser (sqlglot)
  and the unit table.
- The agreement between `Semantics.lean` and the SQL that `feln/sql.py`
  writes.
- The JSON reader in `Main.lean`.

### 8.1 From the model to DuckDB

A verdict applies to DuckDB only when the exporter and the model keep the
meaning of the SQL. In these cases they do not:

- The model reads a literal at its decimal value. DuckDB rounds a `DOUBLE`
  literal. For reference `x > CAST(9007199254740992 AS DOUBLE)` and
  prediction `x >= CAST(9007199254740993 AS DOUBLE)`, the verdict is
  `subset`. DuckDB rounds the two literals to the same value. A row at that
  value matches only the prediction, so the prediction is not inside the
  reference.
- The model computes a distance in metres as an exact product.
  `feln/sql.py` uses a float product. The two can differ in the last digit.
- The model has no NaN value and does not know the column types.

### 8.2 Validation of the trusted parts

`tests/test_verdict_execution.py` runs the trusted path end to end. It makes
448 query pairs and 3 random DuckDB databases. For each proved verdict, it runs
the two queries and compares the result sets. In a run on 2026-12-07 it
examined 390 `equiv`, 297 `subset` and 645 `superset` results. All held. When
the exporter was changed on purpose to drop `notWithinDistance`, the test
failed on the first such pair.

### 8.3 Not complete

The checker is also not **complete**. Many true relations get `unknown`.
These are examples:

- `status = 'A'` and `status IN ('A')` have different text.
- The checker does not find a filter that is never true, for example
  `x > 5 AND x < 3`.
- The checker does not relate `intersects`, `within` and `withinDistance`.

### 8.4 Outside the proof

Lean does not prove these statements:

- A model is accurate.
- A reference agrees with the request text.

A person approves the reference. A held-out dataset measures the model.

## 9. Try it

Do these steps from the repository root.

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

   The last line shows `Build completed successfully`. All proofs are now
   checked.

4. Go back to the repository root.

   ```bash
   cd ..
   ```

5. Get the verdict for one pair.

   ```bash
   uv run python -c "
   from scripts.verdict import verdicts
   gold = {'layers': ['Wells', 'Fields'], 'where': ['depth > 100', ''], 'relations': ['withinDistance 5 km']}
   pred = {'layers': ['Wells', 'Fields'], 'where': ['depth > 100', ''], 'relations': ['withinDistance 3 km']}
   print(verdicts([(gold, pred)]))"
   ```

   The output is `['subset']`.

To get verdicts for a file of predictions, see section 7 of
[lean-verdict.md](lean-verdict.md).

## 10. Summary

| Question | Answer |
| --- | --- |
| Why Lean? | Tests cannot cover every database. A proof covers every Lean `World`. |
| What does Lean prove? | Each verdict of the checker is true on every Lean `World`, the model of a database. |
| What stays trusted? | The exporter, the SQL parser, and the match between the Lean model and DuckDB. Section 8.1 lists where they differ. |
| What does `unknown` mean? | Nothing was proved. It is not an error and not a miss. |
| Is Lean necessary to use FELN? | No. Without the checker, all other functions operate. |
