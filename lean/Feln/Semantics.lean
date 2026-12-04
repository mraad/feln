import Feln.Syntax

/-! What a FELN query returns, for every possible database. Mirrors `feln/sql.py`:
primary rows passing their WHERE, each secondary an `EXISTS` (or `NOT EXISTS`) over
its filtered rows. -/
namespace Feln

/-- A database. Nothing is assumed about geometry beyond `dwithin` growing with distance,
and nothing about values beyond a transitive `<` that literals respect. A world with fewer
assumptions has more databases, so a theorem over all worlds covers every real one. -/
structure World where
  Feat : Type
  Val : Type
  /-- feature belongs to layer -/
  mem : String → Feat → Prop
  /-- numeric column value; `none` is SQL NULL -/
  num : Feat → String → Option Val
  /-- the opaque SQL test evaluates to TRUE (not FALSE, not NULL) on the feature -/
  holds : Feat → String → Prop
  lt : Val → Val → Prop
  lit : Int → Val
  lt_trans : ∀ {a b c}, lt a b → lt b c → lt a c
  lit_mono : ∀ {i j : Int}, i < j → lt (lit i) (lit j)
  intersects : Feat → Feat → Prop
  contains : Feat → Feat → Prop
  within : Feat → Feat → Prop
  dwithin : Nat → Feat → Feat → Prop
  dwithin_mono : ∀ {d e p x}, d ≤ e → dwithin d p x → dwithin e p x

variable (W : World)

def Op.sem : Op → W.Val → W.Val → Prop
  | .lt, v, l => W.lt v l
  | .le, v, l => W.lt v l ∨ v = l
  | .gt, v, l => W.lt l v
  | .ge, v, l => W.lt l v ∨ v = l

/-- TRUE-ness of an atom. A NULL column makes a comparison not TRUE, as in SQL. -/
def Atom.eval (x : W.Feat) : Atom → Prop
  | .cmp col op lit => ∃ v, W.num x col = some v ∧ op.sem W v (W.lit lit)
  | .other sql => W.holds x sql

/-- TRUE-ness of a WHERE. `AND`/`OR` of TRUE-ness is exact under three-valued logic;
`NOT` is not, which is why negations stay inside opaque atoms. -/
def Where.eval (x : W.Feat) : Where → Prop
  | .tt => True
  | .atom a => a.eval W x
  | .and a b => a.eval x ∧ b.eval x
  | .or a b => a.eval x ∨ b.eval x

def Kind.sem : Kind → W.Feat → W.Feat → Prop
  | .intersects, p, x => W.intersects p x
  | .contains, p, x => W.contains p x
  | .within, p, x => W.within p x
  | .dwithin d, p, x => W.dwithin d p x

/-- Some filtered feature of the secondary layer is related to `p`. -/
def Sec.hit (p : W.Feat) (s : Sec) : Prop :=
  ∃ x, W.mem s.layer x ∧ s.filter.eval W x ∧ s.kind.sem W p x

def Sec.sat (p : W.Feat) (s : Sec) : Prop :=
  if s.neg then ¬ s.hit W p else s.hit W p

/-- `p` is in the result of `q`. -/
def Query.result (q : Query) (p : W.Feat) : Prop :=
  W.mem q.layer p ∧ q.filter.eval W p ∧ ∀ s ∈ q.secs, s.sat W p

end Feln
