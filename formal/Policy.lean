/-
  Reference semantics for maintainers of the L0 action evaluator.
  Run scripts/check_formal.py with the pinned Lean compiler. The checker
  inspects every theorem's dependencies and compares executable results
  with devgov.l0 on a finite domain. This file needs only Lean's prelude.

  An effect pair records whether at least one permit and at least one deny
  matched a single path. Matching, identity and the truth of external
  evidence are inputs to this model. They are not proved here.
-/
namespace XDG

def resolveEffects (permit deny : Bool) : Bool :=
  permit && !deny

def resolvePaths (effects : List (Bool × Bool)) : Bool :=
  !effects.isEmpty && effects.all (fun e => resolveEffects e.1 e.2)

def authorize (existingGrant independentChecks : Bool)
    (effects : List (Bool × Bool)) : Bool :=
  existingGrant && independentChecks && resolvePaths effects

theorem defaultDeny (deny : Bool) :
    resolveEffects false deny = false := by
  rfl

theorem denyOverrides (permit : Bool) :
    resolveEffects permit true = false := by
  cases permit <;> rfl

theorem denyMonotone (permit deny added : Bool) :
    resolveEffects permit (deny || added) = true →
    resolveEffects permit deny = true := by
  cases permit <;> cases deny <;> cases added <;> decide

theorem emptyDenied :
    resolvePaths [] = false := by
  rfl

theorem allPaths (effects : List (Bool × Bool)) :
    resolvePaths effects = true ↔
    effects ≠ [] ∧ ∀ e ∈ effects, e.1 = true ∧ e.2 = false := by
  simp [resolvePaths, resolveEffects, List.all_eq_true]

theorem pathOrder (xs ys : List (Bool × Bool)) (perm : xs.Perm ys) :
    resolvePaths xs = resolvePaths ys := by
  have transfer : ∀ {a b : List (Bool × Bool)}, a.Perm b →
      resolvePaths a = true → resolvePaths b = true := by
    intro a b p
    rw [allPaths, allPaths]
    rintro ⟨nonempty, every⟩
    exact ⟨fun h => nonempty ((h ▸ p : a.Perm []).eq_nil),
           fun e he => every e (p.mem_iff.mpr he)⟩
  exact Bool.eq_iff_iff.mpr ⟨transfer perm, transfer perm.symm⟩

-- Each path can receive a different additional denial.
theorem denyPathsMonotone (updates : List (Bool × Bool × Bool)) :
    resolvePaths (updates.map fun e => (e.1, e.2.1 || e.2.2)) = true →
    resolvePaths (updates.map fun e => (e.1, e.2.1)) = true := by
  rw [allPaths, allPaths]
  rintro ⟨nonempty, every⟩
  refine ⟨by simpa using nonempty, ?_⟩
  intro e he
  obtain ⟨x, hx, rfl⟩ := List.mem_map.mp he
  have h := every _ (List.mem_map_of_mem (f := fun x => (x.1, x.2.1 || x.2.2)) hx)
  simp at h
  exact ⟨h.1, h.2.1⟩

theorem noAmplification (grant independent : Bool) (effects : List (Bool × Bool)) :
    authorize grant independent effects = true →
    grant = true ∧ independent = true ∧ resolvePaths effects = true := by
  simp [authorize, and_assoc]

-- Time points represent integer ticks on the same, already normalized clock.
def overlapStart (ls le rs re : Int) : Option Int :=
  if max ls rs < min le re then some (max ls rs) else none

theorem overlapWitness (ls le rs re witness : Int)
    (found : overlapStart ls le rs re = some witness) :
    ls ≤ witness ∧ witness < le ∧ rs ≤ witness ∧ witness < re ∧
    ∀ t : Int, ls ≤ t → rs ≤ t → witness ≤ t := by
  unfold overlapStart at found
  split at found
  · have eq := Option.some.inj found
    refine ⟨by omega, by omega, by omega, by omega, ?_⟩
    intro t hl hr
    omega
  · contradiction

theorem overlapComplete (ls le rs re : Int) :
    (overlapStart ls le rs re).isSome = true ↔
    ∃ t : Int, ls ≤ t ∧ t < le ∧ rs ≤ t ∧ t < re := by
  unfold overlapStart
  split
  · exact ⟨fun _ => ⟨max ls rs, by omega⟩, fun _ => rfl⟩
  · constructor
    · intro h
      contradiction
    · rintro ⟨t, h⟩
      omega

end XDG
