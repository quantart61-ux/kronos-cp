# T10 (Gate 0, step A): task pack

Source: real fix commits of the Tier 1 repo `paranoid-audit-infra`; judge = the tests the fix commit added.
`validate_task.sh TIER1_DIR COMMIT` keeps a task only if those tests are RED on the commit's parent and GREEN on the commit
(clean worktree, `./build.sh` first; Tier 1 is only read). Measured 2026-12-03 in the cloud container:

| commit | parent | fix | verdict |
|---|---|---|---|
| ac860e5 var_es tolerance (C++) | red | green | VALID |
| 3a8f009 welford/neumaier state checks (C++) | red | green | VALID |
| 2e4e91b fsync EIO names the unconfirmed line | red | green | VALID |
| 555a199 back-fill AUDIT_WRITE_FAILED before ACK | red | green | VALID |
| 7004722 audit head anchoring (--expect-head) | red | green | VALID |
| bff52e9 bind STATE to the anchor (T11) | red | green | VALID |

Selection rule, fixed BEFORE any model run: of the valid tasks take the 5 with the smallest code diff in
`governance/`, `runtime_shield/`, `harness/`: ac860e5 (4 lines), 3a8f009 (5), 2e4e91b (7), 555a199 (24), 7004722 (39).
bff52e9 (76) is the reserve. Known weakness (hypothesis): the repo is public, so a model may have seen the fix.
Not done yet: the slice builder (under 5K tokens, built by a script), the control arm, the runner against OmniRoute.

## Files and checks (2026-12-03)
- `validate_task.sh`: validity filter (above). `build_slice.py`: slice by script, MAX_BYTES 13200 (from the D8 measurement,
  one model); sizes: ac860e5 4713, 3a8f009 8316, 2e4e91b 9377 (cut), 555a199 12090, 7004722 5210 bytes.
- `run_task.py`: one task, one arm, up to 2 repair rounds, patch filter (diff only under governance/, runtime_shield/, harness/;
  must apply), judge = fix tests + `tests/unit`. NOT `./check.sh` (slower; hypothesis, not measured). API errors are `API_ERROR`, never `FAIL`.
- `selftest.py`: runner against a fake model server: PASS / REJECTED_PATH / DOES_NOT_APPLY / API_ERROR. Mutation (allow `tests/`
  in the path filter) makes the `tests` case fail: killed. No real model has been called yet.
- `run_all.sh`: the 5 tasks for one arm. Control arm = the SAME free model with full context (isolates slicing); a strong model is optional.
