# Lean verdicts for FELN comparison

Goal: a for-all-databases verdict (`equiv` / `subset` / `superset` / `unknown`) per
gold/pred pair, proved sound in Lean, beside the existing exact / partial / execution scores.

- [x] Step 1: `tests/test_properties.py` — metric properties over generated FELNs (all hold)
- [x] Install Lean toolchain (elan, Lean 4.36.0); `lean/` lake project builds
- [x] `lean/Feln/Syntax.lean`, `Semantics.lean` — query meaning read off `feln/sql.py`
- [x] `lean/Feln/Verdict.lean` — checker + soundness proofs, no `sorry`, standard axioms only
- [x] `scripts/verdict.py` + `lake exe feln-verdict`, `tests/test_verdict.py`
- [x] Stop rule measured on real model output (outside this repo): below the 30% bar, see below
- [x] `scripts/predict.py` adds `verdict` per row and per-group counts when `lean/` is built

## Open findings (not fixed here)

- `FELN.same` is order-dependent when two secondaries share a layer name and their distances
  differ by less than the 1 cm tolerance: the tolerance is not transitive, so greedy `pair_up`
  can miss a full matching. Reproduced by hand; never seen in generated or model output.
- The checker has no "provably different" verdict; a witness database would need a model finder.

# S2 spherical distance (behind a flag)

Goal: true spherical distance for lines and polygons, to remove the one-scale-per-pair
limits in docs/distance.md § 6 (wide latitude ranges, first-pass misses, 85°, ±180°).
Keep the current SQL as the default. Needs the user's permission to install the
community `geography` extension.

- [ ] Get permission; `INSTALL geography FROM community` in a scratch DuckDB 2.0.1 only.
- [ ] Read its function list; confirm a distance (or dwithin) for lines and polygons, and its units.
- [ ] Check `EXPLAIN`: the constant `ST_DWithin` prefilter must keep `Spatial Join` with the S2 test after it.
- [ ] Check the edge model: S2 edges are great circles, the data's edges are straight in lon/lat.
      Measure the difference on NorthSea pipelines and ERGIS fields (densified, so expected small).
- [ ] Accuracy: rerun the CodeRabbit cases (0-60° pair, 50-60° first-pass case, 86° points,
      ±180° points) and the NorthSea pipeline-well reference (2,131 / 10,210 pairs).
- [ ] Speed: NorthSea Wells/Pipelines, ERGIS leases vs largest fields, Fields×Fields, vs current SQL.
- [ ] Monotone in the distance (`dwithin_mono` in lean/): confirm, no Lean change expected.
- [ ] If it wins: `FELNToDuckDB(distance="s2")` (or similar), docs/distance.md section, tests that
      skip when the extension is missing. If not: record the numbers in docs/distance.md § 10.

# Follow-ups from PR #7

- [ ] Merge PR #7 (blocked in-session by the permission classifier; user merges).
- [ ] feln-dsl: `metric=True` in guard.py is in `git stash` on branch `fix/feln-metric` (tested against
      PR #7's head: self-check passes); after the merge, `git stash pop`, `uv lock --upgrade-package feln`,
      one commit, push, PR.
- [x] feln-dsl gold drift: 17 of 40 gold cases rewritten to the regenerated catalog's coded columns,
      same OBJECTID sets (feln-dsl cbe7d91, branch `fix/feln-metric`, not pushed).
- [ ] Rerun stored distance results in other projects (they used metres as degrees).
