/-! FELN query syntax, as `scripts/export_pairs.py` writes it.

Names are already canonical when they arrive here: layer and column names lower-cased,
`inside` folded into `within`, numeric literals and distances scaled to integers by one
positive factor per pair (scaling keeps every comparison, so it keeps every result). -/
namespace Feln

/-- Comparison of a numeric column with a literal. -/
inductive Op where
  | lt | le | gt | ge
  deriving DecidableEq, Repr

/-- One test on a row. Anything that is not a numeric `<, <=, >, >=` (equality, `LIKE`,
`IN`, `NOT …`, dates) is `other`: two opaque atoms are related only when their SQL text is equal. -/
inductive Atom where
  | cmp (col : String) (op : Op) (lit : Int)
  | other (sql : String)
  deriving DecidableEq, Repr

/-- A WHERE fragment; `tt` is the empty filter. -/
inductive Where where
  | tt
  | atom (a : Atom)
  | and (a b : Where)
  | or (a b : Where)
  deriving Repr

/-- Spatial test from the primary feature to a secondary one. Distances are scaled metres. -/
inductive Kind where
  | intersects | contains | within
  | dwithin (d : Nat)
  deriving DecidableEq, Repr

/-- A secondary layer. `neg` is `notWithinDistance`: no filtered feature may satisfy `kind`. -/
structure Sec where
  layer : String
  filter : Where
  kind : Kind
  neg : Bool
  deriving Repr

structure Query where
  layer : String
  filter : Where
  secs : List Sec
  deriving Repr

end Feln
