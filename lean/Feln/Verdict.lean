import Feln.Semantics

/-! A checker for query containment, and the proof that its answers hold on every modeled database. -/
namespace Feln

variable {W : World}

theorem World.lt_lit_of_le {v : W.Val} {i j : Int} (h : W.lt v (W.lit i)) (hij : i ≤ j) :
    W.lt v (W.lit j) := by
  by_cases e : i = j
  · exact e ▸ h
  · exact W.lt_trans h (W.lit_mono (by omega))

theorem World.lit_lt_of_le {v : W.Val} {i j : Int} (h : W.lt (W.lit i) v) (hij : j ≤ i) :
    W.lt (W.lit j) v := by
  by_cases e : j = i
  · exact e ▸ h
  · exact W.lt_trans (W.lit_mono (by omega)) h

/-- `a` TRUE forces `b` TRUE. -/
def Atom.imp : Atom → Atom → Bool
  | .cmp c op l, .cmp c' op' l' =>
    c == c' && match op, op' with
      | .lt, .lt | .lt, .le | .le, .le => decide (l ≤ l')
      | .le, .lt => decide (l < l')
      | .gt, .gt | .gt, .ge | .ge, .ge => decide (l' ≤ l)
      | .ge, .gt => decide (l' < l)
      | _, _ => false
  | .other s, .other s' => s == s'
  | _, _ => false

theorem Atom.imp_sound {a b : Atom} (h : a.imp b = true) (x : W.Feat) :
    a.eval W x → b.eval W x := by
  cases a with
  | other s =>
    cases b with
    | other s' => simp [Atom.imp] at h; subst h; exact id
    | cmp => simp [Atom.imp] at h
  | cmp c op l =>
    cases b with
    | other => simp [Atom.imp] at h
    | cmp c' op' l' =>
      simp only [Atom.imp, Bool.and_eq_true, beq_iff_eq] at h
      obtain ⟨rfl, hop⟩ := h
      rintro ⟨v, hv, hs⟩
      refine ⟨v, hv, ?_⟩
      cases op <;> cases op' <;> simp [Op.sem] at hop hs ⊢
      · exact W.lt_lit_of_le hs hop
      · exact Or.inl (W.lt_lit_of_le hs hop)
      · rcases hs with hs | rfl
        · exact W.lt_trans hs (W.lit_mono hop)
        · exact W.lit_mono hop
      · rcases hs with hs | rfl
        · exact Or.inl (W.lt_lit_of_le hs hop)
        · by_cases e : l = l'
          · exact Or.inr (e ▸ rfl)
          · exact Or.inl (W.lit_mono (by omega))
      · exact W.lit_lt_of_le hs hop
      · exact Or.inl (W.lit_lt_of_le hs hop)
      · rcases hs with hs | rfl
        · exact W.lt_trans (W.lit_mono hop) hs
        · exact W.lit_mono hop
      · rcases hs with hs | rfl
        · exact Or.inl (W.lit_lt_of_le hs hop)
        · by_cases e : l' = l
          · exact Or.inr (e ▸ rfl)
          · exact Or.inl (W.lit_mono (by omega))

/-- Disjunctive normal form: an OR of AND-groups of atoms. -/
def Where.dnf : Where → List (List Atom)
  | .tt => [[]]
  | .atom a => [[a]]
  | .or a b => a.dnf ++ b.dnf
  | .and a b => a.dnf.flatMap fun g => b.dnf.map fun h => g ++ h

def evalDnf (W : World) (x : W.Feat) (d : List (List Atom)) : Prop :=
  ∃ g ∈ d, ∀ a ∈ g, Atom.eval W x a

theorem Where.dnf_eval (x : W.Feat) (w : Where) : evalDnf W x w.dnf ↔ w.eval W x := by
  induction w with
  | tt => simp [evalDnf, Where.dnf, Where.eval]
  | atom a => simp [evalDnf, Where.dnf, Where.eval]
  | or a b iha ihb =>
    simp only [Where.eval, ← iha, ← ihb, evalDnf, Where.dnf, List.mem_append]
    constructor
    · rintro ⟨g, hg | hg, h⟩
      · exact Or.inl ⟨g, hg, h⟩
      · exact Or.inr ⟨g, hg, h⟩
    · rintro (⟨g, hg, h⟩ | ⟨g, hg, h⟩)
      · exact ⟨g, Or.inl hg, h⟩
      · exact ⟨g, Or.inr hg, h⟩
  | and a b iha ihb =>
    simp only [Where.eval, ← iha, ← ihb, evalDnf, Where.dnf, List.mem_flatMap, List.mem_map]
    constructor
    · rintro ⟨_, ⟨g, hg, h, hh, rfl⟩, hall⟩
      exact ⟨⟨g, hg, fun a ha => hall a (List.mem_append_left _ ha)⟩,
        ⟨h, hh, fun a ha => hall a (List.mem_append_right _ ha)⟩⟩
    · rintro ⟨⟨g, hg, hga⟩, ⟨h, hh, hha⟩⟩
      refine ⟨g ++ h, ⟨g, hg, h, hh, rfl⟩, fun a ha => ?_⟩
      rcases List.mem_append.mp ha with ha | ha
      · exact hga a ha
      · exact hha a ha

/-- Every AND-group of `a` forces some AND-group of `b`. -/
def Where.imp (a b : Where) : Bool :=
  a.dnf.all fun g => b.dnf.any fun h => h.all fun y => g.any fun z => z.imp y

theorem Where.imp_sound {a b : Where} (h : a.imp b = true) (x : W.Feat) :
    a.eval W x → b.eval W x := by
  rw [← Where.dnf_eval, ← Where.dnf_eval]
  rintro ⟨g, hg, hall⟩
  simp only [Where.imp, List.all_eq_true, List.any_eq_true] at h
  obtain ⟨k, hk, hk'⟩ := h g hg
  refine ⟨k, hk, fun y hy => ?_⟩
  obtain ⟨z, hz, hzy⟩ := hk' y hy
  exact Atom.imp_sound hzy x (hall z hz)

def Kind.imp : Kind → Kind → Bool
  | .intersects, .intersects | .contains, .contains | .within, .within => true
  | .dwithin d, .dwithin e => decide (d ≤ e)
  | _, _ => false

theorem Kind.imp_sound {k k' : Kind} (h : k.imp k' = true) (p x : W.Feat) :
    k.sem W p x → k'.sem W p x := by
  cases k <;> cases k' <;> simp [Kind.imp, Kind.sem] at h ⊢
  exact W.dwithin_mono h

theorem Sec.hit_mono {s t : Sec} (hl : s.layer = t.layer) (hk : s.kind.imp t.kind = true)
    (hf : s.filter.imp t.filter = true) (p : W.Feat) : s.hit W p → t.hit W p := by
  rintro ⟨x, hm, hw, hr⟩
  exact ⟨x, hl ▸ hm, Where.imp_sound hf x hw, Kind.imp_sound hk p x hr⟩

/-- `s` satisfied forces `t` satisfied. Under `neg` the direction of both tests flips. -/
def Sec.imp (s t : Sec) : Bool :=
  s.layer == t.layer && s.neg == t.neg &&
    if s.neg then t.kind.imp s.kind && t.filter.imp s.filter
    else s.kind.imp t.kind && s.filter.imp t.filter

theorem Sec.imp_sound {s t : Sec} (h : s.imp t = true) (p : W.Feat) :
    s.sat W p → t.sat W p := by
  simp only [Sec.imp, Bool.and_eq_true, beq_iff_eq] at h
  obtain ⟨⟨hl, hn⟩, h⟩ := h
  unfold Sec.sat
  rw [← hn]
  cases hs : s.neg <;> simp [hs] at h ⊢
  · exact Sec.hit_mono hl h.1 h.2 p
  · exact fun hns ht => hns (Sec.hit_mono hl.symm h.1 h.2 p ht)

/-- Sufficient test for `q ⊆ r`: same primary, tighter filter, and every secondary
of `r` is forced by some secondary of `q`. -/
def Query.sub (q r : Query) : Bool :=
  q.layer == r.layer && q.filter.imp r.filter &&
    r.secs.all fun t => q.secs.any fun s => s.imp t

theorem Query.sub_sound {q r : Query} (h : q.sub r = true) (p : W.Feat) :
    q.result W p → r.result W p := by
  simp only [Query.sub, Bool.and_eq_true, beq_iff_eq, List.all_eq_true, List.any_eq_true] at h
  obtain ⟨⟨hl, hf⟩, hs⟩ := h
  rintro ⟨hm, hw, hall⟩
  refine ⟨hl ▸ hm, Where.imp_sound hf p hw, fun t ht => ?_⟩
  obtain ⟨s, hsq, hst⟩ := hs t ht
  exact Sec.imp_sound hst p (hall s hsq)

inductive Verdict where
  | equiv | subset | superset | unknown
  deriving DecidableEq, Repr

/-- How the prediction's result relates to the reference's, on every modeled database. -/
def verdict (gold pred : Query) : Verdict :=
  match pred.sub gold, gold.sub pred with
  | true, true => .equiv
  | true, false => .subset
  | false, true => .superset
  | false, false => .unknown

/-- `equiv`: same result on every modeled database, so both error counts are zero. -/
theorem verdict_equiv {gold pred : Query} (h : verdict gold pred = .equiv) (p : W.Feat) :
    pred.result W p ↔ gold.result W p := by
  unfold verdict at h
  split at h <;> simp at h
  next h1 h2 => exact ⟨Query.sub_sound h1 p, Query.sub_sound h2 p⟩

/-- `subset`: no false positive on any modeled database (precision 1 wherever it is defined). -/
theorem verdict_subset {gold pred : Query} (h : verdict gold pred = .subset) (p : W.Feat) :
    pred.result W p → gold.result W p := by
  unfold verdict at h
  split at h <;> simp at h
  next h1 _ => exact Query.sub_sound h1 p

/-- `superset`: no false negative on any modeled database (recall 1 wherever it is defined). -/
theorem verdict_superset {gold pred : Query} (h : verdict gold pred = .superset) (p : W.Feat) :
    gold.result W p → pred.result W p := by
  unfold verdict at h
  split at h <;> simp at h
  next _ h2 => exact Query.sub_sound h2 p

end Feln
