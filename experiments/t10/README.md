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
