import Lean.Data.Json
import Feln

open Lean Feln

deriving instance FromJson, ToJson for Op, Atom, Where, Kind, Sec, Query

structure Pair where
  gold : Query
  pred : Query
  deriving FromJson, ToJson

def Feln.Verdict.name : Verdict → String
  | .equiv => "equiv" | .subset => "subset" | .superset => "superset" | .unknown => "unknown"

/-- One verdict per line of the JSONL file given as the only argument. -/
def main (args : List String) : IO UInt32 := do
  let [path] := args | IO.eprintln "usage: feln-verdict pairs.jsonl"; return 2
  for line in (← IO.FS.lines path) do
    match Json.parse line >>= fromJson? (α := Pair) with
    | .ok pair => IO.println (verdict pair.gold pair.pred).name
    | .error err => IO.eprintln s!"bad pair: {err}"; return 1
  return 0
