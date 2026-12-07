import Feln.Verdict

/-! What a verdict guarantees, stated as confusion-matrix cells, and where the guarantee stops.

`verdict_equiv` / `verdict_subset` / `verdict_superset` relate the full result sets of two
queries. Here they become counts over any finite list of features (a database's rows, a
sample, a page): a proved `subset` leaves the false-positive cell at 0, a proved `superset`
the false-negative cell. The last theorem shows that the guarantee is about full results
only: keep the first row of each result, as `ORDER BY … LIMIT 1` would, and a proved
`subset` can return a feature that the reference does not return. FELN has no `LIMIT`
(`sanitize_where_clause` rejects it), so its results are full results. -/
namespace Feln

variable {W : World}

open Classical in
/-- Features of `fs` that the prediction returns and the reference does not. -/
noncomputable def falsePos (W : World) (gold pred : Query) (fs : List W.Feat) : Nat :=
  fs.countP fun p => decide (pred.result W p ∧ ¬ gold.result W p)

open Classical in
/-- Features of `fs` that the reference returns and the prediction does not. -/
noncomputable def falseNeg (W : World) (gold pred : Query) (fs : List W.Feat) : Nat :=
  fs.countP fun p => decide (gold.result W p ∧ ¬ pred.result W p)

theorem subset_no_false_pos {gold pred : Query} (h : verdict gold pred = .subset)
    (fs : List W.Feat) : falsePos W gold pred fs = 0 := by
  unfold falsePos
  rw [List.countP_eq_zero]
  intro p _
  simpa using verdict_subset h p

theorem superset_no_false_neg {gold pred : Query} (h : verdict gold pred = .superset)
    (fs : List W.Feat) : falseNeg W gold pred fs = 0 := by
  unfold falseNeg
  rw [List.countP_eq_zero]
  intro p _
  simpa using verdict_superset h p

theorem equiv_no_errors {gold pred : Query} (h : verdict gold pred = .equiv)
    (fs : List W.Feat) : falsePos W gold pred fs = 0 ∧ falseNeg W gold pred fs = 0 := by
  constructor
  · unfold falsePos
    rw [List.countP_eq_zero]
    intro p _
    simpa using (verdict_equiv h p).mp
  · unfold falseNeg
    rw [List.countP_eq_zero]
    intro p _
    simpa using (verdict_equiv h p).mpr

/-! The distance example of the deck and of `docs/lean-explained.md`: the reference keeps wells
within 5 km of a field, the prediction within 3 km. Distances arrive as scaled metres. -/

def wellsNear (d : Nat) : Query :=
  { layer := "wells", filter := .tt,
    secs := [{ layer := "fields", filter := .tt, kind := .dwithin d, neg := false }] }

theorem example_3km_in_5km : verdict (wellsNear 5000) (wellsNear 3000) = .subset := by decide

/-- The first result row by `rank`: what `ORDER BY rank LIMIT 1` keeps. -/
def Query.firstRow (W : World) (rank : W.Feat → Nat) (q : Query) (p : W.Feat) : Prop :=
  q.result W p ∧ ∀ p', rank p' < rank p → ¬ q.result W p'

/-- A two-well database: well 0 lies 4 km from field 10, well 1 lies 2 km from it. -/
@[reducible] def twoWells : World where
  Feat := Nat
  Val := Int
  mem l f := (l = "wells" ∧ f < 2) ∨ (l = "fields" ∧ f = 10)
  num _ _ := none
  holds _ _ := False
  lt a b := a < b
  lit i := i
  lt_trans := Int.lt_trans
  lit_mono := id
  intersects _ _ := False
  contains _ _ := False
  within _ _ := False
  dwithin d p _ := (if p = 0 then 4000 else 2000) ≤ d
  dwithin_mono := fun hde h => Nat.le_trans h hde

/-- The verdict covers full results only. With `LIMIT 1` the proved `subset` returns well 1,
which the reference's first row (well 0) is not. -/
theorem firstRow_breaks_subset :
    verdict (wellsNear 5000) (wellsNear 3000) = .subset ∧
      (wellsNear 3000).firstRow twoWells id (1 : Nat) ∧
      ¬ (wellsNear 5000).firstRow twoWells id (1 : Nat) := by
  refine ⟨example_3km_in_5km, ?_, ?_⟩
  · refine ⟨⟨Or.inl ⟨rfl, by decide⟩, trivial, ?_⟩, ?_⟩
    · intro s hs
      simp [wellsNear] at hs
      subst hs
      exact ⟨10, Or.inr ⟨rfl, rfl⟩, trivial, by simp [Kind.sem]⟩
    · intro p' hp' ⟨_, _, hall⟩
      have h1 : (p' : Nat) < 1 := hp'
      have h0 : p' = 0 := Nat.lt_one_iff.mp h1
      subst h0
      obtain ⟨_, _, _, hd⟩ := hall _ (List.mem_singleton.mpr rfl)
      simp [Kind.sem] at hd
  · intro ⟨_, hmin⟩
    apply hmin (0 : Nat) (by simp)
    refine ⟨Or.inl ⟨rfl, by decide⟩, trivial, ?_⟩
    intro s hs
    simp [wellsNear] at hs
    subst hs
    exact ⟨10, Or.inr ⟨rfl, rfl⟩, trivial, by simp [Kind.sem]⟩

end Feln
