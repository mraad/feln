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
