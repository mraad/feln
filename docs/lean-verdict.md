# Proved verdict with Lean

This document describes the proved verdict. The proved verdict compares a
prediction with its reference on every possible database. A checker gives the
verdict. Lean 4 proves that the checker is correct.

Read the [proved verdict explainer](https://claude.ai/artifact/VzRpojFHehxwCTJXGPgPjc)
first if you do not know Lean. The explainer is a public web page. It shows
eight example predictions and their verdicts. This document gives the full
rules.

## Contents

1. [Terms](#1-terms)
2. [Purpose](#2-purpose)
3. [The four verdicts](#3-the-four-verdicts)
4. [Parts](#4-parts)
5. [Install Lean](#5-install-lean)
6. [Build the checker](#6-build-the-checker)
7. [Run the checker](#7-run-the-checker)
8. [Read the results](#8-read-the-results)
9. [The meaning of a FELN query](#9-the-meaning-of-a-feln-query)
10. [The checker rules](#10-the-checker-rules)
11. [The theorems](#11-the-theorems)
12. [The exporter](#12-the-exporter)
13. [The checker input](#13-the-checker-input)
14. [Examples](#14-examples)
15. [Limits](#15-limits)
16. [Change the checker](#16-change-the-checker)
17. [Tests](#17-tests)
18. [Faults](#18-faults)
19. [Files](#19-files)

## 1. Terms

This document uses each term with one meaning.

| Term | Meaning |
| --- | --- |
| Reference | The FELN query that a person approved. Code calls it `gold`. |
| Prediction | The FELN query that a model made. Code calls it `pred`. |
| Pair | One reference and one prediction for the same text. |
| Database | Layers, features, column values and geometry. |
| Feature | One row of a layer. |
| Result | The set of primary-layer features that a query returns. |
| R | The result of the reference. |
| P | The result of the prediction. |
| Primary layer | `layers[0]`. The query returns features of this layer. |
| Secondary layer | `layers[1]` and later. A secondary layer filters the result. |
| Filter | The WHERE text of one layer. |
| Test | One condition in a filter, for example `depth > 100`. |
| Checker | The Lean program `feln-verdict`. |
| Exporter | The Python module `scripts/verdict.py`. |
| Verdict | The answer of the checker: `equiv`, `subset`, `superset` or `unknown`. |
| Proved | Lean accepted a proof. No test data is necessary. |
| Trusted | Not proved. Tests examine it. |

## 2. Purpose

The package has three measurements for a pair.

| Measurement | Source | Question |
| --- | --- | --- |
| Exact match | `FELN.same` | Is the query text the same after normalization? |
| Graded score | `FELNCompare.partial`, `FELNCompare.cost` | How near is the query text? |
| Execution match | Feature IDs from one database | Are the results the same on this database? |

Each measurement has a weak point.

- Exact match is too strict. Two queries with different text can return the
  same result on every database. Exact match rejects such a prediction.
- Execution match is too lenient. Two different queries can return the same
  result on one database. The data did not show the difference.

The proved verdict is between these two measurements.

<img src="img/verdict-levels.svg" width="640" alt="Three levels from strict to lenient: exact match, proved verdict, execution match">

The three measurements relate as follows:

- An exact match gives `equiv`. `FELN.same` and the exporter use the same
  exact metres (`feln.units.exact_meters`). Before version 0.1.4,
  `FELN.same` accepted distances that differ by up to 0.01 m, and an exact
  match could get `superset`.
- The checker proves its verdict for the model of section 9, not for DuckDB.
  Section 15.2 gives the cases where the two differ. In these cases an
  `equiv` pair can fail an execution match.

Lean does **not** prove these statements:

- A model is accurate.
- A reference agrees with the request text.

These statements stay empirical. A person approves the reference. A held-out
dataset measures the model.

## 3. The four verdicts

<img src="img/verdict-sets.svg" width="640" alt="Four verdicts shown as sets: equiv, subset, superset, unknown">

| Verdict | Statement for every database | False positives | False negatives |
| --- | --- | --- | --- |
| `equiv` | P = R | 0 | 0 |
| `subset` | P is inside R | 0 | Possible |
| `superset` | R is inside P | Possible | 0 |
| `unknown` | Nothing is proved | Possible | Possible |

A false positive is a feature in P that is not in R. A false negative is a
feature in R that is not in P.

- `subset` gives precision 1 on each database where precision is defined.
- `superset` gives recall 1 on each database where recall is defined.
- `equiv` gives precision 1 and recall 1.

Obey these rules when you read a verdict:

- `unknown` is not an error. `unknown` tells you that the checker found no proof.
- `subset` does not tell you that P is smaller than R. P can be equal to R.
- `superset` does not tell you that P is larger than R. P can be equal to R.
- The checker has no verdict for "different". The checker never proves that
  two queries are different.

## 4. Parts

<img src="img/verdict-pipeline.svg" width="640" alt="Data flow: pair, exporter, checker input, checker, verdict">

| Part | Location | Status |
| --- | --- | --- |
| Exporter | `scripts/verdict.py` | Trusted |
| Query syntax | `lean/Feln/Syntax.lean` | Definitions |
| Query meaning | `lean/Feln/Semantics.lean` | Definitions |
| Checker and proofs | `lean/Feln/Verdict.lean` | Proved |
| Guarantees as error counts | `lean/Feln/Guarantees.lean` | Proved |
| Command-line program | `lean/Main.lean` | Trusted (JSON reader only) |
| Prediction script | `scripts/predict.py` | Calls the exporter |

The proof covers the checker. The proof does not cover the exporter.

## 5. Install Lean

The checker uses Lean 4.36.0. The file `lean/lean-toolchain` pins this
version. The checker uses no Lean libraries. Mathlib is not necessary.

1. Install the Lean version manager.

   ```bash
   brew install elan-init
   ```

2. Install the Lean toolchain.

   ```bash
   elan toolchain install leanprover/lean4:v4.36.0
   ```

3. Make sure that Lean starts.

   ```bash
   lean --version
   ```

The Python package does not need Lean. Without Lean, all other functions
operate.

## 6. Build the checker

1. Go to the Lean directory.

   ```bash
   cd lean
   ```

2. Build the checker.

   ```bash
   lake build
   ```

3. Make sure that the last line is `Build completed successfully`.

4. Go back to the repository root.

   ```bash
   cd ..
   ```

The build makes the program `lean/.lake/build/bin/feln-verdict`. Git ignores
the directory `lean/.lake/`.

A successful build is the proof check. Lean compiles a theorem only if its
proof is correct.

## 7. Run the checker

### 7.1 With the prediction script

`scripts/predict.py` gives the verdicts automatically when the checker is built.

1. Build the checker (section 6).

2. Run the prediction script.

   ```bash
   uv run python scripts/predict.py FELN.json Layers.json \
       --base-url http://127.0.0.1:8000/v1 --model MODEL -n 300 -o predictions.jsonl
   ```

3. Read the field `verdict` in each line of `predictions.jsonl`.

4. Read the field `verdict` of each group in `predictions.summary.json`.

   ```json
   "all": { "rows": 300, "exact": 0.8, "verdict": { "equiv": 243, "subset": 6, "superset": 9, "unknown": 42 } }
   ```

If the checker is not built, the script prints this message and continues:

```text
no proved verdicts: run `lake build` in lean/
```

Then the rows have no `verdict` field, and the group field `verdict` is `{}`.

### 7.2 With an existing file

Use this procedure for a file that has `gold` and `pred` in each line.

1. Run the exporter.

   ```bash
   uv run python scripts/verdict.py predictions.jsonl -o with-verdict.jsonl
   ```

2. Read the table that the exporter prints.

   ```json
   {
     "exact / equiv": 1,
     "not exact / subset": 1,
     "not exact / unknown": 1
   }
   ```

3. Read the field `verdict` in each line of `with-verdict.jsonl`.

The option `-o` is optional. Without `-o`, the exporter prints only the table.

### 7.3 From Python

```python
from scripts.verdict import verdicts

gold = {
    "layers": ["Wells", "Fields"],
    "where": ["depth > 100", ""],
    "relations": ["withinDistance 5 km"],
}
pred = {
    "layers": ["Wells", "Fields"],
    "where": ["depth > 100", ""],
    "relations": ["withinDistance 3 km"],
}

verdicts([(gold, pred)])  # ['subset']
```

`verdicts` takes a list of pairs. It returns one verdict for each pair, in the
same sequence. It starts the checker one time for the full list.

### 7.4 The checker alone

The checker reads one file. Each line of the file is one checker input
(section 13). The checker prints one verdict for each line.

```bash
lean/.lake/build/bin/feln-verdict pairs.jsonl
```

| Exit code | Meaning |
| --- | --- |
| 0 | The checker printed all verdicts. |
| 1 | One line is not a correct checker input. |
| 2 | The number of arguments is not one. |

## 8. Read the results

Compare the verdict with exact match and with execution match.

| Exact match | Execution match | Verdict | Meaning | Action |
| --- | --- | --- | --- | --- |
| Yes | Yes | `equiv` | All measurements agree. | None. |
| No | Yes | `equiv` | The prediction is correct. Exact match rejected it. | Give the prediction cost 0. Examine `FELN.same`. |
| No | Yes | `subset` or `superset` | The execution match can be a coincidence of the data. | Examine the pair. Add data that shows the difference. |
| No | No | `subset` | The prediction is too narrow. | Look for an added condition or a smaller distance. |
| No | No | `superset` | The prediction is too wide. | Look for a missing condition or a larger distance. |
| No | Yes or No | `unknown` | Nothing is proved. | Use the other measurements. |
| Yes | Any | not `equiv` | The exporter or `FELN.same` is incorrect. | Record a defect. |
| Any | No | `equiv` | The exporter, the SQL compiler or the proof model is incorrect. | Record a defect. |

The line before the last must not occur. `tests/test_verdict.py` examines it
on generated queries. The last line must not occur, except in the cases of
section 15.2.

Use `subset` and `superset` to divide model errors by direction. A model that
gives many `superset` verdicts drops conditions. A model that gives many
`subset` verdicts adds conditions.

## 9. The meaning of a FELN query

The file `lean/Feln/Semantics.lean` defines the result of a query on a
database. The definition agrees with the SQL that `feln/sql.py` writes.

### 9.1 The database

Lean calls a database a `World`. A `World` has these parts.

| Part | Type | Meaning |
| --- | --- | --- |
| `Feat` | type | The features. |
| `Val` | type | The numeric values. |
| `mem` | layer name, feature | The feature is in the layer. |
| `num` | feature, column name | The numeric value of a column. `none` is SQL NULL. |
| `holds` | feature, SQL text | The opaque test is TRUE on the feature. |
| `lt` | value, value | The order "less than". |
| `lit` | integer | The value of a numeric literal. |
| `intersects`, `contains`, `within` | feature, feature | The spatial relations. |
| `dwithin` | distance, feature, feature | The two features are within the distance. |

A `World` has only three laws.

| Law | Statement |
| --- | --- |
| `lt_trans` | If a < b and b < c, then a < c. |
| `lit_mono` | If integer i < integer j, then `lit i` < `lit j`. |
| `dwithin_mono` | If d ≤ e, and two features are within d, then they are within e. |

The model has no other laws for geometry. For example, the model does not
know that `within` is the opposite of `contains`. Fewer laws give more
worlds. A theorem for all worlds is thus true for each real database.

### 9.2 A test

A test is one of two forms.

| Form | Lean | TRUE when |
| --- | --- | --- |
| Numeric comparison | `cmp col op lit` | The column is not NULL, and the value compares correctly with the literal. |
| Opaque test | `other sql` | The database tells us that the SQL text is TRUE (`holds`). |

The operator `op` is one of `lt`, `le`, `gt`, `ge`.

| `op` | SQL | Meaning in Lean |
| --- | --- | --- |
| `lt` | `<` | `lt v l` |
| `le` | `<=` | `lt v l` or `v = l` |
| `gt` | `>` | `lt l v` |
| `ge` | `>=` | `lt l v` or `v = l` |

### 9.3 A filter

A filter is one of four forms.

| Lean | SQL | TRUE when |
| --- | --- | --- |
| `tt` | empty filter | Always. |
| `atom a` | one test | The test is TRUE. |
| `and a b` | `a AND b` | The two filters are TRUE. |
| `or a b` | `a OR b` | One filter or the two filters are TRUE. |

SQL has three values: TRUE, FALSE and NULL. A WHERE keeps a row only when the
filter is TRUE. The model records only "is TRUE". This is correct for AND and
OR:

- `a AND b` is TRUE only when `a` is TRUE and `b` is TRUE.
- `a OR b` is TRUE only when `a` is TRUE or `b` is TRUE.

This is not correct for NOT. `NOT a` is TRUE when `a` is FALSE, and the model
does not record FALSE. Thus a filter has no NOT form. The exporter keeps each
NOT expression as one opaque test.

### 9.4 A secondary layer

A secondary layer has a layer name, a filter, a relation kind and a flag `neg`.

| Relation text | Kind | `neg` |
| --- | --- | --- |
| `intersects` | `intersects` | false |
| `contains` | `contains` | false |
| `within`, `inside` | `within` | false |
| `withinDistance <n> <unit>` | `dwithin d` | false |
| `notWithinDistance <n> <unit>` | `dwithin d` | true |

A secondary layer has a **hit** for a primary feature `p` when one feature `x`
obeys all of these conditions:

- `x` is in the secondary layer.
- The filter of the secondary layer is TRUE on `x`.
- The relation kind is true for `p` and `x`.

A secondary layer is **satisfied** for `p` as follows:

- `neg` is false: the secondary layer has a hit.
- `neg` is true: the secondary layer has no hit.

This agrees with `feln/sql.py`. A usual relation is a join that keeps distinct
IDs, which is the same as `EXISTS`. `notWithinDistance` is `NOT EXISTS`.

### 9.5 A query

A feature `p` is in the result of a query when all of these conditions are true:

- `p` is in the primary layer.
- The filter of the primary layer is TRUE on `p`.
- Each secondary layer is satisfied for `p`.

```lean
def Query.result (q : Query) (p : W.Feat) : Prop :=
  W.mem q.layer p ∧ q.filter.eval W p ∧ ∀ s ∈ q.secs, s.sat W p
```

## 10. The checker rules

The file `lean/Feln/Verdict.lean` defines the checker. Each rule is a
function that returns true or false. `true` is a claim that Lean proves.
`false` is not a claim.

### 10.1 Test implies test

`Atom.imp a b` is true when test `a` forces test `b`.

For two numeric comparisons, the column must be the same. Then this table
applies. `l` is the literal of `a`. `l'` is the literal of `b`.

| `a` | `b` | Condition |
| --- | --- | --- |
| `<  l` | `<  l'` | `l ≤ l'` |
| `<  l` | `<= l'` | `l ≤ l'` |
| `<= l` | `<= l'` | `l ≤ l'` |
| `<= l` | `<  l'` | `l < l'` |
| `>  l` | `>  l'` | `l' ≤ l` |
| `>  l` | `>= l'` | `l' ≤ l` |
| `>= l` | `>= l'` | `l' ≤ l` |
| `>= l` | `>  l'` | `l' < l` |
| all other combinations | | false |

For two opaque tests, the SQL text must be equal. A numeric comparison and an
opaque test give false.

<img src="img/verdict-interval.svg" width="640" alt="Number line: depth >= 100.5 is inside depth > 100">

The checker does not use integer steps. The checker does not claim that
`x > 5` forces `x >= 6`. That is true only for integer columns, and the model
does not know the column type.

### 10.2 Filter implies filter

`Where.imp a b` is true when filter `a` forces filter `b`.

1. The checker changes each filter to disjunctive normal form (`Where.dnf`).
   This form is an OR of groups. Each group is an AND of tests.
2. For each group `g` of `a`, the checker looks for one group `h` of `b`.
3. Each test of `h` must be forced by one test of `g`.

| Filter | Disjunctive normal form |
| --- | --- |
| empty | one group with no tests |
| `t` | `[[t]]` |
| `a OR b` | the groups of `a`, then the groups of `b` |
| `a AND b` | each group of `a` joined with each group of `b` |

Lean proves that the normal form has the same meaning as the filter
(`Where.dnf_eval`).

The size of the normal form can grow fast when a filter has many ORs in an
AND. FELN filters are small, and this is not a problem.

### 10.3 Relation kind implies relation kind

`Kind.imp k k'` is true in these cases only.

| `k` | `k'` | Condition |
| --- | --- | --- |
| `intersects` | `intersects` | always |
| `contains` | `contains` | always |
| `within` | `within` | always |
| `dwithin d` | `dwithin e` | `d ≤ e` |

### 10.4 Secondary layer implies secondary layer

`Sec.imp s t` is true when "s is satisfied" forces "t is satisfied".

The layer names must be equal. The `neg` flags must be equal. Then:

| `neg` | Condition |
| --- | --- |
| false | `s.kind` implies `t.kind`, and `s.filter` implies `t.filter` |
| true | `t.kind` implies `s.kind`, and `t.filter` implies `s.filter` |

With `neg` true the direction is opposite. "No feature within 2 km" forces
"no feature within 1 km". "No feature of a large set" forces "no feature of a
smaller set".

### 10.5 Query inside query

`Query.sub q r` is true when the checker can show that the result of `q` is
inside the result of `r`. All of these conditions are necessary:

- The primary layer names are equal.
- The primary filter of `q` implies the primary filter of `r`.
- For each secondary layer `t` of `r`, one secondary layer `s` of `q` implies `t`.

The sequence of the secondary layers has no effect. An added secondary layer
in `q` makes the result of `q` smaller, and the rule permits it.

### 10.6 The verdict

| `pred.sub gold` | `gold.sub pred` | Verdict |
| --- | --- | --- |
| true | true | `equiv` |
| true | false | `subset` |
| false | true | `superset` |
| false | false | `unknown` |

## 11. The theorems

Lean proves these theorems in `lean/Feln/Verdict.lean`. `W` is any database.
`p` is any feature.

| Theorem | Statement |
| --- | --- |
| `Atom.imp_sound` | If `a.imp b` is true, then `a` TRUE forces `b` TRUE. |
| `Where.dnf_eval` | The normal form of a filter has the same meaning as the filter. |
| `Where.imp_sound` | If `a.imp b` is true, then filter `a` TRUE forces filter `b` TRUE. |
| `Kind.imp_sound` | If `k.imp k'` is true, then relation `k` forces relation `k'`. |
| `Sec.hit_mono` | A hit of `s` is a hit of `t` when the layer is equal and kind and filter imply. |
| `Sec.imp_sound` | If `s.imp t` is true, then `s` satisfied forces `t` satisfied. |
| `Query.sub_sound` | If `q.sub r` is true, then each feature in the result of `q` is in the result of `r`. |
| `verdict_equiv` | If the verdict is `equiv`, then P = R. |
| `verdict_subset` | If the verdict is `subset`, then P is inside R. |
| `verdict_superset` | If the verdict is `superset`, then R is inside P. |

The three last theorems are the contract of the checker.

`lean/Feln/Guarantees.lean` states the contract as cells of a confusion
matrix. `fs` is any finite list of features: all rows of a database, a
sample or a page.

| Theorem | Statement |
| --- | --- |
| `subset_no_false_pos` | If the verdict is `subset`, the false-positive count over `fs` is 0. |
| `superset_no_false_neg` | If the verdict is `superset`, the false-negative count over `fs` is 0. |
| `equiv_no_errors` | If the verdict is `equiv`, the two counts are 0. |
| `example_3km_in_5km` | "Within 3 km of a field" against "within 5 km of a field" gives `subset`. |
| `firstRow_breaks_subset` | With `ORDER BY … LIMIT 1`, a `subset` prediction can return a feature that the reference does not return. |

The last theorem marks the edge of the guarantee. The guarantee is about full
results. It is not about a page or a first row. A FELN query has no `LIMIT`
and no `ORDER BY`: `sanitize_where_clause` rejects them
(`tests/test_sanitize.py`). Thus the result of a FELN query is a full result.

```lean
theorem verdict_equiv {gold pred : Query} (h : verdict gold pred = .equiv) (p : W.Feat) :
    pred.result W p ↔ gold.result W p

theorem verdict_subset {gold pred : Query} (h : verdict gold pred = .subset) (p : W.Feat) :
    pred.result W p → gold.result W p

theorem verdict_superset {gold pred : Query} (h : verdict gold pred = .superset) (p : W.Feat) :
    gold.result W p → pred.result W p
```

The theorems are **soundness** theorems. They tell you that a verdict is
correct. They do not tell you that the checker finds each correct verdict.
The checker is not complete.

### 11.1 Examine the proofs

Do these steps to make sure that the proofs have no gaps.

1. Search for the word `sorry`.

   ```bash
   grep -rn "sorry" lean/Feln lean/Main.lean
   ```

2. Make sure that the search prints nothing.

3. Make a file `axioms.lean` with this content.

   ```lean
   import Feln
   #print axioms Feln.verdict_equiv
   #print axioms Feln.verdict_subset
   #print axioms Feln.verdict_superset
   ```

4. Run Lean on the file from the directory `lean`.

   ```bash
   lake env lean axioms.lean
   ```

5. Make sure that each line shows only these axioms.

   ```text
   'Feln.verdict_equiv' depends on axioms: [propext, Classical.choice, Quot.sound]
   ```

`propext`, `Classical.choice` and `Quot.sound` are the standard axioms of
Lean. An axiom with a different name is an assumption that is not proved.

## 12. The exporter

The exporter `scripts/verdict.py` changes a pair into the checker input. The
exporter is trusted. Each rule below is a decision that Lean does not examine.

### 12.1 Names

| Item | Rule |
| --- | --- |
| Layer name | Remove the spaces at the two ends. Change to lower case. |
| Column name | Change to lower case. |
| Relation `inside` | Change to `within`. |

### 12.2 Filters

The exporter parses each filter with `feln.identical.parse_where`. This
function uses the DuckDB dialect of sqlglot. It removes each literal cast that
does not change the value.

| SQL | Checker input |
| --- | --- |
| empty filter | `tt` |
| `a AND b` | `and` |
| `a OR b` | `or` |
| `( a )` | the content |
| `col < n`, `col <= n`, `col > n`, `col >= n` | `cmp` |
| `n < col` and equivalent | `cmp` with the opposite operator |
| `col BETWEEN n AND m` | `and` of `col >= n` and `col <= m` |
| `CAST(n AS DOUBLE)` in a comparison | the number `n` |
| all other expressions | `other` with the normalized SQL text |

The last line includes `=`, `<>`, `LIKE`, `IN`, `IS NULL`, `NOT`, text
comparisons and date comparisons. The text of an opaque test comes from
`feln.identical.normalize_where`.

The exporter divides AND and OR only when they are not below a NOT. An
expression below a NOT stays one opaque test.

### 12.3 Relations

| Relation | Rule |
| --- | --- |
| Empty relation, empty filter | Remove the secondary layer. `feln/sql.py` makes no join for it. |
| Empty relation, filter not empty | No checker input. The verdict is `unknown`. `feln/sql.py` rejects this query. |
| Distance relation | Change the distance to metres with `feln.units.METERS_PER`. |
| Unit not in the table | No checker input. The verdict is `unknown`. |

### 12.4 Numbers

The checker uses integers only. The exporter does these steps for each pair.

1. The exporter reads each literal and each distance as an exact fraction.
2. The exporter finds the least common multiple of all denominators in the pair.
3. The exporter multiplies each number by this multiple.

Example: `100`, `100.5`, `5000` metres and `3000` metres have the multiple 2.
The checker gets `200`, `201`, `10000` and `6000`.

One positive multiplier for all numbers does not change a comparison. Thus it
does not change a result.

### 12.5 Pairs with no checker input

The exporter gives `unknown` and sends nothing to the checker in these cases:

- The prediction is not a valid FELN.
- A filter is not valid SQL.
- A distance unit is not in the unit table.
- An empty relation has a filter.

## 13. The checker input

One line of the input file is one pair. `Main.lean` makes the JSON reader
from the types in `Syntax.lean`. A change of a constructor name or a field
name in `Syntax.lean` changes this format.

This pair is the source:

```json
{"gold": {"layers": ["Wells", "Fields"],
          "where": ["depth > 100 AND status = 'OPEN'", ""],
          "relations": ["withinDistance 5 km"]},
 "pred": {"layers": ["Wells", "Fields"],
          "where": ["depth >= 100.5 AND status = 'OPEN'", ""],
          "relations": ["withinDistance 3 km"]}}
```

This is the checker input for the reference. The multiplier is 2.

```json
{
  "layer": "wells",
  "filter": {"and": {
    "a": {"atom": {"a": {"cmp": {"col": "depth", "op": "gt", "lit": 200}}}},
    "b": {"atom": {"a": {"other": {"sql": "\"status\" = 'OPEN'"}}}}}},
  "secs": [
    {"layer": "fields", "filter": "tt", "kind": {"dwithin": {"d": 10000}}, "neg": false}
  ]
}
```

The prediction has `"op": "ge"`, `"lit": 201` and `"d": 6000`. The verdict is
`subset`.

| JSON | Lean type |
| --- | --- |
| `"tt"` | `Where.tt` |
| `{"atom": {"a": …}}` | `Where.atom` |
| `{"and": {"a": …, "b": …}}` | `Where.and` |
| `{"or": {"a": …, "b": …}}` | `Where.or` |
| `{"cmp": {"col": …, "op": …, "lit": …}}` | `Atom.cmp` |
| `{"other": {"sql": …}}` | `Atom.other` |
| `"lt"`, `"le"`, `"gt"`, `"ge"` | `Op` |
| `"intersects"`, `"contains"`, `"within"` | `Kind` |
| `{"dwithin": {"d": …}}` | `Kind.dwithin` |

## 14. Examples

All examples use this reference. They are the cases of `tests/test_verdict.py`.

```json
{"layers": ["Wells", "Fields", "Pipelines"],
 "where": ["depth > 100 AND status = 'OPEN'", "", "diameter BETWEEN 10 AND 20"],
 "relations": ["withinDistance 5 km", "notWithinDistance 1 mile"]}
```

| Change in the prediction | Verdict | Cause |
| --- | --- | --- |
| Secondary layers in a different sequence; `100 < DEPTH`; `5000 meters`; `1609.34 m` | `equiv` | Sequence, letter case and units have no effect. |
| `DEPTH > cast(100.0 as DOUBLE PRECISION)` | `equiv` | A DOUBLE cast is the number. |
| `withinDistance 3 km` | `subset` | A smaller distance gives fewer hits. |
| `notWithinDistance 2 mile` | `subset` | A larger "not within" distance removes more features. |
| `depth >= 100.5 AND status = 'OPEN'` | `subset` | The filter is narrower. |
| `depth > 100` (the condition on `status` is missing) | `superset` | A missing condition gives more features. |
| `depth > 100 OR status = 'OPEN'` | `superset` | OR is wider than AND. |
| `diameter BETWEEN 12 AND 20` on the "not within" layer | `superset` | Fewer features to keep away from. |
| `height > 100 AND status = 'OPEN'` | `unknown` | A different column. |
| `intersects` as the first relation | `unknown` | A different relation kind. |
| `Fields` as the primary layer | `unknown` | A different primary layer. |
| Filter `depth >` | `unknown` | Not valid SQL. |
| No prediction | `unknown` | Nothing to compare. |

## 15. Limits

### 15.1 Limits of the checker

- A verdict is about full results. It does not apply to a page or to the
  first rows of a result (`firstRow_breaks_subset`).
- Treat `unknown` as not verified. If a proof is an acceptance criterion,
  a person must examine each `unknown` pair.

- The checker is not complete. Many true relations get `unknown`.
- The checker compares only `<`, `<=`, `>`, `>=` and `BETWEEN` by value.
- The checker compares all other tests by text. `status = 'A'` and
  `status IN ('A')` are different texts.
- The checker does not find a filter that can never be TRUE, for example
  `x > 5 AND x < 3`.
- The checker does not know that `within` is the opposite of `contains`.
- The checker does not relate `intersects`, `within` and `withinDistance`.
- The checker has no verdict "different" and gives no example database.

### 15.2 Limits of the model

- A literal has its decimal value. The model ignores the rounding of a
  literal to a DOUBLE. Two literals that differ only after 15 digits can be
  equal in DuckDB and different in the model.
- A distance in metres is an exact product. `feln/sql.py` uses a float
  product. The two can differ in the last digit.
- The model has no NaN value.
- The model does not know the column types.

### 15.3 Limits of the trust

These parts are trusted and not proved:

- The sqlglot parser.
- `normalize_where`, for the text of opaque tests.
- The unit table `METERS_PER`.
- The exporter rules of section 12.
- The agreement between `Semantics.lean` and `feln/sql.py`.
- The JSON reader of Lean.

`tests/test_verdict_execution.py` examines these trusted parts together. It
runs each proved pair as SQL on random DuckDB databases and compares the
result sets with the verdict.

If `feln/sql.py` changes how a relation becomes SQL, change
`Semantics.lean` in the same commit.

## 16. Change the checker

### 16.1 Add a comparison by value

This procedure adds a new test form, for example equality with a number.

1. Add the constructor to `Op` or `Atom` in `lean/Feln/Syntax.lean`.
2. Add its meaning to `Op.sem` or `Atom.eval` in `lean/Feln/Semantics.lean`.
3. Add its lines to `Atom.imp` in `lean/Feln/Verdict.lean`.
4. Run `lake build` in the directory `lean`.
5. Correct the proof of `Atom.imp_sound` until the build is successful.
6. Add the SQL form to `_where` in `scripts/verdict.py`.
7. Add one case to `tests/test_verdict.py`.
8. Run `uv run pytest -q`.

Do not add `sorry`. Do not add an `axiom`. If the proof needs a new law of
the database, add the law as a field of `World`. Then make sure that each
real database obeys the law.

### 16.2 Add a relation kind

1. Add the kind to `model.parse_relation`, `compare`, `sql._on_clause` and
   `generate.relation`. `CLAUDE.md` gives this rule.
2. Add the constructor to `Kind` in `lean/Feln/Syntax.lean`.
3. Add its meaning to `Kind.sem` and a field to `World`.
4. Add its line to `Kind.imp`.
5. Run `lake build` in the directory `lean`.
6. Add the kind to `_query` in `scripts/verdict.py`.
7. Add one case to `tests/test_verdict.py`.

### 16.3 Rules for a change

- Keep `true` as the only claim. A rule that returns `false` claims nothing.
- Keep `unknown` apart from errors in all reports.
- Do not use integer steps between literals.
- Do not divide AND or OR below a NOT.

## 17. Tests

| File | Tests | Lean necessary |
| --- | --- | --- |
| `tests/test_properties.py` | Identity, symmetry, limits 0 to 1, and no effect of the secondary sequence, for `same`, `structural`, `partial` and `cost`. 300 generated queries. | No |
| `tests/test_verdict.py` | The examples of section 14. Also: each of 200 generated pairs where `FELN.same` is true gets `equiv`. | Yes |
| `tests/test_verdict_execution.py` | Translation validation: 448 generated pairs on 3 random DuckDB databases. Each proved `equiv`, `subset` and `superset` must hold on the real results. | Yes |
| `tests/test_predict.py` | The summary counts the verdicts. | No |

`tests/test_verdict.py` skips its tests when the checker is not built.

1. Build the checker (section 6).

2. Run the tests.

   ```bash
   uv run pytest -q
   ```

3. Make sure that no test of `tests/test_verdict.py` shows as skipped.

   ```bash
   uv run pytest -q -rs tests/test_verdict.py
   ```

## 18. Faults

| Symptom | Cause | Action |
| --- | --- | --- |
| `no proved verdicts: run lake build in lean/` | The checker is not built. | Do section 6. |
| `FileNotFoundError: … feln-verdict missing` | The checker is not built. | Do section 6. |
| `lake: command not found` | Lean is not installed. | Do section 5. |
| `bad pair: …` and exit code 1 | The input format does not agree with `Syntax.lean`. | Build the checker again. Then compare `_query` in `scripts/verdict.py` with section 13. |
| All verdicts are `unknown` | The predictions are not valid FELN, or the filters are not valid SQL. | Read the field `error` in the prediction rows. |
| The tests of `tests/test_verdict.py` show as skipped | The checker is not built. | Do section 6. |
| The build shows `declaration uses 'sorry'` | A proof is not complete. | Complete the proof. |

## 19. Files

| File | Content |
| --- | --- |
| `lean/lean-toolchain` | The Lean version. |
| `lean/lakefile.toml` | The build targets: library `Feln`, program `feln-verdict`. |
| `lean/lake-manifest.json` | The dependency list. It is empty. |
| `lean/Feln.lean` | Imports the three modules. |
| `lean/Feln/Syntax.lean` | `Op`, `Atom`, `Where`, `Kind`, `Sec`, `Query`. |
| `lean/Feln/Semantics.lean` | `World`, `Op.sem`, `Atom.eval`, `Where.eval`, `Kind.sem`, `Sec.hit`, `Sec.sat`, `Query.result`. |
| `lean/Feln/Verdict.lean` | `Atom.imp`, `Where.dnf`, `Where.imp`, `Kind.imp`, `Sec.imp`, `Query.sub`, `verdict`, and the soundness theorems. |
| `lean/Feln/Guarantees.lean` | `falsePos`, `falseNeg`, the error-count theorems, the 3 km example and the `LIMIT` counterexample. |
| `tests/test_verdict_execution.py` | Translation validation of proved verdicts on DuckDB. |
| `lean/Main.lean` | The JSON reader and the command-line program. |
| `scripts/verdict.py` | The exporter: `export`, `verdicts`, and a command-line program. |
| `scripts/predict.py` | Adds `verdict` to each row and to each group of the summary. |
| `tests/test_verdict.py` | Tests of the exporter with the checker. |
| `tests/test_properties.py` | Tests of the comparison scores. |
| `docs/img/` | The four diagrams of this document. |
