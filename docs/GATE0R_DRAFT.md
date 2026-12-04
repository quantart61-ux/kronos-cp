# Gate 0-R: pre-registration DRAFT (not in force until the owner approves it)

Written 2026-12-05 by the working AI while the owner was away. Nothing here has been run. Every number marked
"hypothesis" is an estimate. Once approved, the rules below are fixed BEFORE the run and are not changed after seeing
results; a harness fault found during the run voids the whole run (recorded in LESSONS), it is fixed with a red test,
and the run restarts from zero.

## 1. Question
Can a cheap model with a slice built WITHOUT knowing the fix (arm `rlookup` = `rslice` + NEED channel) reach nearly the
pass rate of the same model with the whole code (`full`), at a clearly lower cost?
Earlier slice/lookup numbers (sets 1 and 2) are optimistic bounds: `build_slice.py` reads the fix commit (L42).

## 2. Tasks
- Valid Tier 1 tasks at `d8c8b29` under the L43 rule (red on parent, green on fix, solvable with edits in
  `governance/`, `runtime_shield/`, `harness/` only): 13.
  - Holdout, never used in any run: 0830e3e, 5061dd3, e21d818, c71aca4.
  - Used before with the oracle slicer (model never saw an r-slice of them): ac860e5, 3a8f009, 2e4e91b, 555a199,
    7004722, bff52e9, b184524, 0e1030e, 046457f.
  - Excluded: da080c9 (not solvable inside the editable dirs, L42).
- The rslice design was tuned while looking at the 9 used tasks (sizes and coverage only, no model run). The holdout
  result is reported separately for that reason.

## 3. Arms and configuration (same for every arm)
- Arms: `rlookup` (primary), `full` (reference), `rslice` (secondary, no NEED).
- Model: Claude Code CLI `--model haiku`, default thinking, no tools, empty working directory (`KRONOS_BACKEND=claude-cli`).
- Up to 3 turns per task (1 answer + 2 repairs), judge `KRONOS_JUDGE=check` (fix tests, then Tier 1 `./check.sh`).
- k = 3 independent runs of all arms. Results stored per run; the Claude Code version is recorded.

## 4. Decision rule (proposal; the owner fixes the numbers before the run)
Pooled over 13 tasks x 3 runs (39 task-runs per arm), counting only model results (API errors listed, not counted):
- GO for a reduced Plane 2 (rslice + NEED only; no CPG/PPR/SQLite) if BOTH:
  (a) passes(rlookup) >= 0.9 x passes(full), and
  (b) cost_usd(rlookup) <= 0.7 x cost_usd(full) (Claude Code's own estimate, summed over all turns).
- NO-GO otherwise: Planes 2 to 4 stay locked; the product is kronos-proxy (Plane 1+5).
- Also reported, not deciding: exact McNemar per run (`paired_stats.py`), holdout-only numbers, rslice numbers.
- Power: with 13 tasks only large effects can be told apart from noise (a paired test needs at least 6 discordant pairs
  all in one direction for p < 0.05). The rule above is a practical product rule, not a significance claim.

## 5. Cost and time (hypotheses)
- Set 2 measured about 0.13 to 0.19 USD (Claude Code estimate) and about 45 minutes for 5 tasks x 3 arms.
  13 tasks x 3 arms x 3 runs: roughly 5 USD estimated usage and 5 to 6 hours on the owner's WSL.

## 6. Known limits of this design
- One model, one public repo (memorisation possible; commit SHAs and repo name are not in the prompt, the code is).
- Test files alone can exceed the 13200-byte budget (c71aca4: 43 KB slice), so "under 5K tokens" does not hold for
  every task; slice size is reported per task.
- Self-test note: `fixblocks.py` (fake model) gave overlapping blocks for close changes; fixed 2026-12-05 (L43).
