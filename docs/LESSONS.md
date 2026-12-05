# Lessons log

One entry per lesson. Each says what happened, the evidence, and what is still not verified.
Entries are only things that were run or measured in this project; guesses are marked "hypothesis".

## L1. A mutation script can lie
`scripts/mutate.sh` counted a mutant as killed on any non-zero pytest exit. A sed that matched nothing,
or a crash before tests ran, then looked like a kill. Fix: only exit 1 is "killed"; exit 0 is SURVIVED;
anything else is INVALID; the script refuses to run on a dirty `git diff -- kronos` and restores with a trap.
Consequence: commit before running `check.sh`. Tier 1 case study: `09-mutation-script-that-lied.md`.

## L2. A threshold taken from a plan must be measured on real files
Gemini's entropy thresholds for rule 101 gave 33 false positives and 0% recall on hex 40/64
(hex entropy is at most 4.0 bit/char, so `> 4.5` can never match it). Prefix regexes first, entropy only
as tier 2 and only next to a keyword. Measured on library files: tier 2 false positives 6 of 13,419 files.
An external report (prompt6) states the same hex limit; it matches, it did not replace the measurement.

## L3. "False-positive rate about 0%" was false for hidden characters
Blocking any single zero-width character would trip 0.06-0.3% of files of normal libraries
(zod, styled-jsx, CodeMirror, pip AUTHORS). Rule 103 blocks bidi controls and Unicode Tags outside a valid
emoji tag sequence; zero-width, BOM and ZWJ/ZWNJ are only counted in the log. A "4 or more Tags" rule would
have blocked the UK flags and passed 3-Tag attacks.

## L4. HTTP 200 does not mean the request ran
OmniRoute sends errors as an event inside a 200 SSE stream (`model_cooldown`, keepalive chunks).
My first note "no usage in the stream" was WRONG: the bytes were keepalives. Retracted. The proxy now
treats an error event as an upstream error and charges the estimate.

## L5. Token estimate: byte count is an upper bound, and very pessimistic (2026-12-03)
Measured on WSL through OmniRoute, one model (`openrouter/nvidia/nemotron-3.5-lightning:free`),
non-stream, `max_tokens=1`, 9 cells (english / python / vietnamese x 200 / 2000 / 8000 chars):
bytes per provider token = 5.24-5.85 (english), 2.64-3.52 (python), 7.65-7.84 (vietnamese).
Request bytes were larger than provider tokens in all 9 cells (smallest ratio 2.64), so
`estimate_tokens = len(raw)` stays a safe upper bound here; it over-counts by 2.6x to 7.8x.
Decision: no code change. A smaller factor would rest on one model and one tokenizer.
Not verified: other models/tokenizers, CJK text, the RFC's `ceil(1.15 * tiktoken)` (never run).

## L6. Usage in the stream without `stream_options` (2026-12-03)
Same model, `stream: true`, no `stream_options`: the last chunk carried `usage`
(prompt 20, completion 8, source "reported"). One model, one prompt. A cache report says direct
OpenAI-compatible APIs (OpenAI, DeepSeek, vLLM) may omit it; not measured here. The estimate fallback stays.

## L7. Restart reset the budget (2026-12-03)
The session token counter started at 0 after a restart, so a restart bypassed the cap. Now rebuilt from
`PROXY_REQUEST_DONE` records. Test failed first (0 != 818), two mutations added. Not rebuilt: the 5-minute
window (it uses a monotonic clock that does not survive a restart).

## L8. Do not change code from a paper's numbers (2026-12-03)
Three research reports were read for audit data. Numbers for Hashline (+8% average, JS-only cells,
DeepSeek V3.2 -8.3 points), Format Tax, DDBENCH and others are secondary-source claims with no Python or C++20
split in the report itself. They are labelled EXTERNAL_UNVERIFIED until a same-type measurement exists here.

## L9. A test that only works from one directory (2026-12-03)
`experiments/t10/selftest.py` called `run_task.py` by a relative path. It passed in the cloud (I always ran it from
`experiments/t10`) and crashed on the owner's WSL run from the repo root (`can't open file .../run_task.py`).
My first guess, "PATH too small on WSL", was wrong; the evidence was in the stderr that the selftest did not print.
Fix: paths relative to the script file, stderr printed when the runner prints nothing; checked by running from `/home/claude`.
Rule: run a new test from a different working directory before calling it done.

## L10. The first real T10 run measured nothing (2026-12-03)
Owner WSL run, nemotron free model: `t10_slice.jsonl` empty, `t10_full.jsonl` one line (555a199, FAIL, 3x REJECTED_PATH);
4 tasks wrote no record. Reproduced with a fake server returning `content: null`: `extract_diff(None)` raised TypeError and the
runner died without a record (hypothesis for the real run: a reasoning model spent its tokens and returned no content; the real
replies were not stored, so this is NOT confirmed). The run says nothing about slicing. Fixes: empty reply = `EMPTY_REPLY` (a
model failure, retried), reply head + `finish_reason` + usage stored per turn, unexpected exception = `RUNNER_ERROR` record,
`KRONOS_MAX_TOKENS` env. Mutation (remove the EMPTY_REPLY branch) turns the `none` selftest case red.
Rule: a run that loses tasks silently is worse than one that fails loudly; keep the raw evidence of every turn.
Not covered by a test: the RUNNER_ERROR branch itself.

## L11. T10 attempt 1 was invalid: the reasoning model used all its tokens (2026-12-03)
Task ac860e5, slice arm, `openrouter/nvidia/nemotron-3.5-lightning:free`, `KRONOS_MAX_TOKENS=8000`, 10:18:26-10:21:32 UTC:
3 turns, each `completion_tokens=8000`, `finish_reason=length`, reply empty (measured, from the owner's `t10_slice.jsonl`).
Confirms the hypothesis of L10. This is a configuration failure, not a verdict on slicing; the run was stopped.
Side measurement: the 4714-byte slice was 2051 prompt tokens (system prompt included), 2.30 bytes/token,
below the 2.64 minimum of L5, so MAX_BYTES 13200 means about 5,700 tokens, not 5,000. Bytes remain an upper bound of tokens.
Protocol note: any change of model or parameters after this run is recorded here, with the reason, before the next run.

## L12. Decision before T10 attempt 2: same model, reasoning disabled (2026-12-03)
Probe on the owner's WSL, `openrouter/nvidia/nemotron-3.5-lightning:free`, prompt "Reply with exactly: ok", max_tokens 300, one sample each:
no extra = 146 completion tokens; `{"reasoning":{"enabled":false}}` = 2 tokens; `{"reasoning":{"effort":"low"}}` = 161 tokens.
`reasoning_tokens` is absent from the response, so this rests on `completion_tokens` only.
Decision, made AFTER seeing attempt 1 fail: keep the model, run with `KRONOS_EXTRA='{"reasoning":{"enabled":false}}'`
and `KRONOS_MAX_TOKENS=4000`, for both arms. Attempt 1 (reasoning on) is invalid and is not mixed into the results.
Risk (hypothesis): without reasoning the model may be weaker, which lowers the pass rate for BOTH arms; the comparison slice vs full stays fair.

## L13. T10 attempt 2 (unified diff) applied 0 of 5; the edit format changes to SEARCH/REPLACE (2026-12-03)
Attempt 2, slice arm, same model, `KRONOS_EXTRA={"reasoning":{"enabled":false}}`, max_tokens 4000, 10:58-11:03 UTC (owner's `t10_slice.jsonl`):
ac860e5 DOES_NOT_APPLY x3; 3a8f009 DOES_NOT_APPLY x3; 2e4e91b REJECTED_PATH (no ---/+++ lines), DOES_NOT_APPLY x2;
555a199 REJECTED_PATH (the model edited a TEST file, correctly blocked), DOES_NOT_APPLY x2; 7004722 DOES_NOT_APPLY, then HTTP 429 (API_ERROR).
No patch reached the tests, so nothing was measured about slicing. The old runner did not store the `git apply` error, so the cause is a
hypothesis: the whole-file slice has no line numbers and the model guessed the `@@` ranges. Two external reports (unverified here) say
SEARCH/REPLACE beats unified diff for mid-tier models; that matches, it is not a measurement of ours.
Decision, taken after seeing the failure and before any new run: the edit format becomes SEARCH/REPLACE blocks (exact text, each SEARCH
must occur exactly once in an allowed file, all-or-nothing), for BOTH arms. Also: 429 is retried (3 times, 30 s), full replies and the
apply detail are stored, the cut-mode slice no longer prints line numbers. Selftest first red (4 of 9 cases), then green; three runner
mutations (allow tests/, accept ambiguous matches, no 429 retry) turn it red.
Size note: slice 555a199 is 12,090 bytes; at the 2.30 bytes/token seen in L11 that is about 5,250 tokens, slightly above the 5K target.
Not verified: that SEARCH/REPLACE raises the apply rate for this model (that is what the next run measures).

## L14. Audit of the prompt-caching report: one real gap in the token budget (2026-12-03)
The report (docx "Cơ chế kỹ thuật và cơ chế định giá Prompt Caching") says that on Anthropic `input_tokens` excludes the cached part, so the
input total is `input_tokens + cache_creation_input_tokens + cache_read_input_tokens`; on OpenAI-style APIs `prompt_tokens` already includes it.
`SideTap` read only `input_tokens`, so with caching the provider-reported total undercounted (the unsafe direction for a cap).
Fix: add the two cache fields only when the usage is Anthropic-style (`input_tokens` present, `prompt_tokens` absent), so OmniRoute's
OpenAI-style usage (which also carries a `cache_creation_input_tokens` key, measured on nemotron: 0) is not double counted.
Tests first (3 of 5 red), 3 mutations killed, check.sh 54/54. NOT verified: a live Anthropic stream (only synthetic SSE);
the size of the undercount in practice (Gemini's "90-95%" assumes a high hit rate and is arithmetic, not a measurement).
Also from the same audit, matches my own numbers: the T10 slices were 1515-3703 tokens on the first turn, below the report's Gemini 4 floor
of 4,096 (the floor itself is the report's claim, not checked). Not acted on: cache_write multipliers and Gemini/DeepSeek billing
exceptions (no billing in this proxy, and no measurement of ours).

## L15. T10 attempt 3 did not reach the model: HTTP 401 on all 10 tasks (2026-12-03)
Owner WSL, new terminal window: every task `API_ERROR ... HTTP Error 401: Unauthorized`, 11:42-11:46 UTC, no model call succeeded.
Hypothesis (not confirmed): `OMNIROUTE_API_KEY` was not exported in the new window; earlier windows had it. The runner did not check
before spending ~5 minutes on 10 doomed tasks. Fix: `run_both.sh` checks that the key is set and that `/v1/models` answers 200, and stops
with exit 2 otherwise; checked by hand on three cases (no key, dead endpoint, 401 endpoint). Attempt 3 is void; nothing was measured.
Rule: a long experiment starts with a cheap preflight of every external dependency.

## L16. The key lives in a file, not in each terminal window (2026-12-03)
`run_both.sh` stopped (exit 2) because `OMNIROUTE_API_KEY` was empty in a new WSL window (`key length: 0`); having to export it in every window was
the owner's complaint. Now the script uses the environment variable if set, else reads `~/.config/kronos/omniroute_key` (or `KRONOS_KEY_FILE`),
refusing the file unless its mode is 600. The file is created once by the owner (hidden prompt, `umask 077`); the key is never printed or sent to Claude.
Checked by hand: mode 644 refused; mode 600 with CRLF line end sent `Bearer <key>` to a fake endpoint (it answered 200); no key and no file prints the
creation command. Found while testing: the help text had an unquoted `$k` and crashed under `set -u`; fixed.

## L17. T10 attempt 4: 14 requests in a row got HTTP 429; the free daily quota is the likely cause (2026-12-03)
Owner WSL, valid key (file mode 600), `~/t10_run4`, 13:11-13:33 UTC: slice 5 tasks and full 5 tasks all `HTTP 429 Too Many Requests` after 3 retries of
30 s each; no model call succeeded, nothing was measured. 4 extra `401` records at the top of the slice file overlap in time with the 429 records
(probably a second process writing the same file; not explained), so they are discarded.
Cited limit: OpenRouter free (`:free`) models with fewer than 10 credits purchased allow 20 requests/minute and 50 requests/day
(https://openrouter.ai/docs/api/reference/limits, fetched 2026-12-03). Hypothesis: today's earlier probes and attempts used up the 50.
Not confirmed: the 429 body was not stored. Not known: when the daily window resets, and whether OmniRoute routes this model through a key of its own.
Planning fact: one attempt costs up to 3 requests x 5 tasks x 2 arms = 30 (retries may count too), so on this tier only about one attempt fits per day.
Fixes: the 429 body is stored in `api_error`; `run_all.sh` stops after 2 tasks in a row ending in 429 (exit 3) and `run_both.sh` then skips the other
arm and prints the summary; selftest cases `quota` and `breaker` (red first; mutation `-ge 99` turns `breaker` red).

## L18. Four attempts, four different harness faults; the preflight itself was wrong (2026-12-03)
After the 401 in attempt 3 I added a preflight that called `/v1/models`. In attempt 4 it passed, yet chat answered 401 for some tasks: that
endpoint accepted a key that chat refused, so the check proved nothing (my mistake). The owner's paste also mixed rows from two overlapping
processes (start times 13:11:27 and 13:11:31, same output files) and it was not possible to tell which run a row came from.
Hypothesis (not confirmed): two terminal windows with different keys (an old exported variable vs the key file).
Fixes: the key file wins over the environment and the source and key length are printed; the preflight POSTs an empty body to the chat endpoint
(401/403 = key refused; 400 = accepted, no model quota used); `flock` on the output directory refuses a second run; every run writes to its own
`run_<timestamp>` directory; `report.py` prints the file modification time and the current time.
`experiments/t10/test_run_both.sh` (5 cases, red first); mutations (env wins, no lock, 401 accepted) each make it red.
A test of mine hung once because it waited for a fake server that never exited; fixed by killing it. Not in `check.sh` (needs the Tier 1 checkout).

## L19. Which HTTP statuses make the Anthropic SDK retry (measured, no code change) (2026-12-03)
A research summary (Gemini, from the owner's reports) said policy blocks must not use 503/429 because clients retry. Measured with the Anthropic Python SDK
2.16.0 (default `max_retries = 2`) against a fake server that always answers one status, in a scratch venv:
400 -> 1 request; 403 -> 1; 429 -> 3 (1.2 s); 500 -> 3; 502 -> 3; 503 -> 3 (1.3 s). After the retries the SDK raises; it does not hang.
Not measured: Claude Code CLI (the claim "up to 10 retries" is unverified), other SDKs.
Our proxy: DLP/hidden-char/zone/redirect blocks use 403 (no retry); a bad ACK uses 400; velocity and hard budget cap use 429; `TRIPPED` and an audit write
failure use 503. Decision: no change. A velocity 429 is a rate signal where a client back-off is right; the hard cap trips the breaker so later requests get 503 anyway,
and every retry is rejected locally without upstream cost. Open question for later: whether 3 audit records per blocked call is acceptable noise.

## L20. T10 attempt 5: the harness behaved; the model is still in cool-down (2026-12-03)
Owner WSL, `~/t10_runs/run_20261203_153452`, 15:34:52-15:39:49 UTC: `key source: file (length 35)`; slice tasks ac860e5 and 3a8f009 each ended in
`HTTP 429 ... All credentials for model nvidia/nemotron-3.5-lightning:free ...` after 3 retries of 30 s; the circuit breaker stopped the run after 2 tasks
(5 minutes, not 25), the full arm was not started, the report shows its file time and the current time. No model call succeeded; nothing measured about slicing.
Same state as the single probe at about 15:09 UTC (`model_cooldown`, `reset_seconds 24`, `credentials_cooling 1`): cool-down re-arms about 24 s after each
refusal from upstream, for at least 30 minutes. Cause still a hypothesis (the cited 50 requests/day cap of OpenRouter free models with < 10 credits, or an upstream outage
of this one model); the full 429 body was cut by the report at 110 characters. Next: one run after the UTC day changes (00:00 UTC = 07:00 in Vietnam).
If it is still cooling then, the cause is not the daily cap, and a second free model with its own provider becomes the fallback (to be recorded here before use).

## L21. After two failures of the same dependency, switch approach (owner's lesson, 2026-12-03)
Five runs through OmniRoute produced no model answer (L15-L20). The owner said to use another model earlier; he was also testing how long I would hold on to one route.
Rule from now on: the same dependency fails twice with no new information -> change the route the same hour, and say so. Here: Haiku through sub-agents (each reads one
prompt file, one reply, no repo access intended), replies applied unchanged by `experiments/t10/manual.py`.

## L22. The judge missed test fixtures; one task was unwinnable for every model (2026-12-04)
Task 555a199: the fix commit adds 12 non-`.py` files under `tests/fixtures/audit_v2/` that its test reads. `manual.py prepare` overlaid only `tests/*.py`, so the test
failed with "missing manifest.json" whatever the model wrote. Slice and full both showed FAIL after 3 turns. A Haiku agent named the cause itself in its turn-3 note;
I confirmed it from the judge output (`tests/unit/test_audit_v2_golden.py:14`, missing `.../wt/tests/fixtures/audit_v2/manifest.json`), the Tier 1 tree at the fix commit, and
`ls` of both worktrees. `validate_task.sh` did not catch it: it checks the fix out whole, so the files exist on the "green" side, and the "red on the parent" side was red for the wrong reason.
Fix: overlay every file the fix commit adds or changes under `tests/` as bytes (pytest still runs only the `.py` files). Test first: two new checks in
`test_manual.sh` were red (`got 'no'`, `got 'CONTINUE'`), then green. Only 555a199 of the six candidates has non-`.py` files under `tests/` (counted with `git diff-tree`).
Replay: fresh worktrees, `prompt_0.txt` byte-identical to the old one (`cmp`), the model's original turn-1 reply applied unchanged -> PASS in both arms. The turn-2 and
turn-3 replies of the old runs were written against wrong feedback and are not scored. Open: `validate_task.sh` still has the same blind spot (not changed here).

## L23. T10 with Haiku, 5 tasks, two arms: results (slice started 2026-12-03T16:49:01Z, full started 2026-12-03T17:25:15Z)
Model: Haiku (alias `haiku`) through sub-agents, not the free model of the plan. Up to 3 turns per task. Slice arm context 12 KB for 555a199 (first prompt sizes of the other
slice prompts are in each `state.json`); full arm prompts 24.6-81.6 KB. Judge: tests of the fix commit + `tests/unit` after `./build.sh`, not `./check.sh`.
| task | slice | full |
|---|---|---|
| ac860e5 | PASS turn 1 | PASS turn 1 |
| 2e4e91b | PASS turn 1 | PASS turn 1 |
| 7004722 | PASS turn 1 | PASS turn 1 |
| 3a8f009 | PASS turn 3 (turn 1 wrong path prefix, turn 2 test red) | PASS turn 2 |
| 555a199 | PASS turn 1 (after L22 fix) | PASS turn 1 (after L22 fix) |
So 5/5 in both arms within 2 repair rounds. This does NOT decide Gate 0 of the plan. Differences from the plan: model (Haiku, not a free model), no `kronos-proxy` in the path,
judge not `./check.sh`, slice cut by bytes (no tree-sitter/PPR), SEARCH/REPLACE not Hashline, full arm is Haiku too (not a top-tier baseline). The Tier 1 repo is public, so a
remembered fix is possible (not tested). Sub-agents had tools; most used 1 call, full-arm 2e4e91b used 2 (what the second call was is not known). The slice arm showing no loss
against full is 5 samples of one model. Token counts were not measured (bytes only).

## L24. Budget blocks now return 403, reversing the "no change" of L19 (2026-12-04)
Owner's latest plan (phase 0, item 1) says policy and rate blocks must not use a status the SDKs retry. L19 had kept 429 for hard cap (502) and 5-minute velocity (507) with
the argument that a client back-off is right and retries are rejected cheaply. The owner chose to follow the plan, so the decision is changed: `kronos/proxy.py` returns 403 for both.
Still 503 for `TRIPPED` and audit-write failure. Evidence: 4 assertions in `tests/test_p5_proxy.py` changed first and were red (2 + 2 failures), then one line of code, 92 passed;
`scripts/mutate.sh` got a mutation that puts 429 back (55/55 killed); `scripts/check.sh` exit 0. Not measured: how Claude Code CLI reacts to 403 (the plan's "up to 10 retries"
is still unverified), and the effect on a real client session.

## L25. The plan's DLP thresholds (hex > 3.5, alnum > 4.3) lose recall; the code keeps its measured ones (2026-12-04)
Plan phase 0 item 2 proposed hex >= 32 chars: H > 3.5 and base64/alnum >= 24 chars: H > 4.3. `kronos/dlp.py` already has tiers (hex >= 32: 3.3; alnum with digit and letter: 3.8; keyword context;
`\u` decoding; DB host allow-list). `experiments/dlp/threshold_recall.py` (seed 12345, 10000 uniformly random samples per class) printed:
hex32 98.35% (current) vs 80.88% (plan); hex40 99.84% vs 95.05%; alnum24 99.73% vs 39.63%; alnum40 100.00% vs 99.96%. The plan's 4.3 for 24-char alnum would miss about 60% of random keys
(mean entropy of that class is 4.24). Decision: no change to thresholds. Not measured: false positives on real repositories, real key formats with fixed prefixes, the plan's lockfile/bcrypt/commit-SHA
exemptions (not implemented; they matter only if a keyword-less scan is added).

## L26. Owner's WSL host, measured by the owner and pasted (2026-12-04 about 10:30 UTC+7)
Source: output the owner pasted from his Ubuntu terminal (host `DESKTOP-T7J760V`); I did not run these commands. Values:
`uname -r` = 6.18.58.1-microsoft-standard-WSL2; `bwrap --version` = bubblewrap 0.9.0; `bwrap --help | grep -c -- --overlay-src` = 0 (this help has no `--overlay-src`);
PID 1 = systemd; `/sys/fs/cgroup/cgroup.controllers` = cpuset cpu io memory hugetlb pids rdma; the user service `user@<uid>.service/cgroup.controllers` = cpu memory pids;
`ulimit -u` = 71912; RAM 17 GiB, swap 4 GiB (second run: free/available about 16 GiB).
Reading against the plan: kernel is above 6.6, not 5.15, so the plan's `--tmp-overlay` branch would apply; bwrap 0.9.0 lacks overlay options (the plan wants a newer build, not yet done);
systemd is PID 1 and the delegated controllers are exactly cpu, memory, pids.
Not measured: whether `--tmp-overlay` works on this kernel after a newer bwrap is built; fork-bomb and memory-leak behaviour under `systemd-run --user --scope`; whether `.git` can be renamed inside a sandbox.
Not determined: the third command (OmniRoute SSE, H2) printed nothing at all; `curl -s` hides errors, so it is unknown whether OmniRoute was down, refused the request, or sent an empty body.

## L27. SEARCH/REPLACE: whitespace-tolerant fallback, exact match first (2026-12-04)
Plan phase 0 item 4 asks for a whitespace fallback for SEARCH/REPLACE. `apply_blocks` in `experiments/t10/run_task.py` now tries the exact text first (unchanged); only when it is absent does it compare whole lines
with surrounding whitespace removed, requires exactly one match (else `AMBIGUOUS_MATCH` / `NO_MATCH`), and shifts the replacement by the indentation difference; tabs against spaces are not guessed.
Evidence: `tests/test_t10_apply_ws.py`, 6 tests, 4 red before the code and 6 green after; two new mutations killed (57/57); `scripts/check.sh` exit 0.
Not measured: how often a model's SEARCH text differs only by whitespace (in the 10 T10 runs of 2026-12-03 every reply that applied matched exactly, so this fallback was not needed there;
this is from the run notes, not a new count). NOT done from item 4: Hashline (line-hash anchored edits). I have no specification of its format in this repo and no measurement of its benefit
(the "+8%" figure in the reports is JS-only, see L-notes above); I will not invent a format. Also not done: dropping the JSON wrapper elsewhere, and model-family routing.

## L28. Correction of L27: a leftover mutant was committed and one mutation was a false kill (2026-12-04)
CI on PR 27 failed (`test_fallback_refuses_when_two_places_match`, 97 passed 1 failed). Cause, found in the CI log and then in `git diff`: `scripts/mutate.sh` restored and guarded only `kronos/`; the new mutation on
`experiments/t10/run_task.py` was never restored, and my `git add -A` committed the mutant (`len(hits) < 1`). The L27 claim "57/57 killed" was therefore wrong: the second new mutation was a no-op
(`[len(si):]` is a bracket expression in sed) and was reported "killed" only because the leftover first mutant made the tests fail. Local `check.sh` passed before the commit because it ran on the clean file.
Fix, test first: with the old script and `run_task.py` dirtied by hand it did not refuse (exit 0, no REFUSE line: red); with the new one it prints REFUSE and exits 2 (green). The guard and `restore` now cover every
mutated file; the bracket is escaped; the corrected source is `!= 1`. After the fix: `scripts/check.sh` exit 0, 57 mutations killed, 0 INVALID or SURVIVED, working tree clean afterwards.
Lesson: check `git status` and `git diff` before `git add -A` when a mutation run has happened; a green summary line is not evidence (judge the exit code and the tree).

## L29. Reserve task bff52e9 (76-line code diff): slice fails, full passes (2026-12-04, started 04:26:46Z)
Same protocol as L23 (Haiku, sub-agent per turn, replies applied unchanged by `manual.py`, up to 3 turns; `apply` resets the source directories before every non-passing turn, so each turn is a fresh attempt from the original file).
Slice arm (prompt 18651 bytes, context 18364): 3 turns, all `NO_BLOCKS`. Each reply said the excerpt cuts out `_guard_anchor`, `_engine`, `_Locked`, `parse_losses` and the `--anchor` argparse setup and asked for the full
`governance/risk_cli.py`; verdict FAIL. Full arm (prompt 71352 bytes): turn 1 applied, build 0, task tests 0, suite 1 (a failure in `tests/unit`); turn 2 PASS (build 0, task 0, suite 0). So on the one task whose diff is larger than
the other five, the byte-cut slice lost what the model needed and the model said so by name.
Not shown: that a lookup channel (plan phase 0 item 5) would fix it (not built, not tried); one task, one model; the full-arm agents used 2 tool calls instead of 1 (what the second call read is not known, so a
second read of repository files cannot be excluded for that arm; the slice agents used 1). With bff52e9 the T10 count is: full 6/6, slice 5/6.

## L30. T10 "lookup" arm added; one mutant was killed only by a random property test (2026-12-04)
Plan phase 0 item 5, measured form: a third arm `lookup` = the slice prompt plus a note that the model may reply with lines `NEED: <path>` (max 3, only existing files under `governance/`, `runtime_shield/`, `harness/`, each cut at
40000 characters); `manual.py apply` answers with those files and the NEED reply uses one of the 3 turns. Code: `parse_needs`, `read_needed`, `NEED_NOTE` in `experiments/t10/run_task.py`. Tests first: `tests/test_t10_need.py`
(5, all red before) and two checks in `test_manual.sh`; the `slice` prompt of ac860e5 is byte-identical to the one used on 2026-12-03 (`cmp`). Two new mutations. No model run of this arm is reported here.
Side finding while running `scripts/check.sh`: the breaker mutation "any fault in the recovery window trips again" SURVIVED twice in full mutate runs and in one plain pytest run (103 passed), yet it was killed in all of 12 runs of the breaker test file alone and in 5 of 5
later full runs. Only the Hypothesis property test `test_p5_t5_breaker_properties` catches it, and it does not always find the counterexample. Fix, test first: `test_every_fault_during_recovery_trips_again` (deterministic, all fault kinds):
green on the original code, red in 5 of 5 runs under the mutant. After it: `scripts/check.sh` exit 0, 59 of 59 mutations killed, 0 INVALID or SURVIVED, tree clean.
Not measured: how many other mutations depend on a single random property test; I have not looked.

## L31. bff52e9 with the lookup arm: PASS at turn 2 (started 2026-12-04T05:01:52Z)
Same protocol as L23/L29 (Haiku, one sub-agent per turn that reads one prompt file, replies applied unchanged, 3 turns max). Turn 1 prompt 18869 bytes (slice + the NEED note); the reply was exactly
`NEED: governance/risk_cli.py` and `NEED: governance/audit.py`; the harness returned both files whole (turn 2 prompt 48534 bytes). Turn 2 reply applied: build 0, task tests 0, `tests/unit` 0: PASS.
On this one task: slice FAIL (3 turns, 18364 bytes of context, L29), full PASS at turn 2 (71352-byte prompt), lookup PASS at turn 2 (48534-byte prompt at its last turn). Bytes only; tokens were not counted.
What this supports: the model named the missing files by itself and a whole-file request closed the gap that the byte cut left. What it does not support: any claim about other tasks or other models (one task, one model, one sample); that
the lookup arm is cheaper in tokens (not measured); that `NEED` is safe against a hostile model (only the path filter and the size cap are tested). The sub-agent of this arm used 1 tool call per turn.
The plan's separate item (ripgrep and stack traces) is not built.

## L32. Audit pass of 2026-12-04 (all values from commands run in this pass)
Main at `32f6192`: `scripts/check.sh` exit 0, 104 tests passed, 59 of 59 mutations killed, 0 INVALID or SURVIVED, tree clean afterwards; CI of that head was still running when read (earlier heads: success).
Closes a caveat of L23 and L29: the sub-agents that used 2 tool calls (full 2e4e91b, reserve full bff52e9 turns 1 and 2) made a second `Read` of the SAME prompt file with an `offset` (the file was longer than one read); the tool-call lists of those agents
and of full 555a199 and lookup bff52e9 show no other file. The rule "read one file only" was still an instruction, not an enforcement (CLAUDE.md principle 0).
DLP on real files: 219 text files scanned in `paranoid-audit-infra` and `kronos-cp` (excluding `.git`, `.venv`, `build`, caches): 3 had findings, all of them planted fake secrets in `tests/test_dlp_usage.py`, one in `tests/test_p5_proxy.py`, and test names in
`.pytest_cache`; no finding in any source file. This is the first false-positive measurement on real files; it covers two small repositories and no real key formats.
Coverage facts: mutations exist for every `kronos/*.py` except `__main__.py` and `tier1.py`. Not tested: `read_needed` with a symlink inside `governance/` that points outside (`os.path.isfile` follows links); `validate_task.sh` blind spot for non-`.py` test files (L22).

## L33. Loopback forwarder and review of an external plan reply (2026-12-04)
Built `kronos/forwarder.py` (about 60 lines, `kronos forward --port 18081`, aiohttp, no new dependency): the only process that leaves loopback. Reads `KRONOS_FWD_TARGET` and `KRONOS_FWD_KEY` from the environment (refuses to start without a key or with credentials in the URL), drops the client's `Authorization` and `x-api-key`, sets `Bearer <key>`, forwards the body bytes and streams the answer unchanged, does not follow redirects (a redirect gives 502 so the key cannot reach another host), and returns only the exception class on a connection error.
Evidence: 6 tests in `tests/test_forwarder.py` failed first (ModuleNotFoundError); 5 new mutations; the first run left 1 SURVIVED (error text with the exception message) because the test only checked that the key was absent; the test now compares the whole error body and `scripts/mutate.sh` reports 64 of 64 killed; `scripts/check.sh` exit 0, `=== ALL_CHECKS_PASSED ===`.
Not run: any real provider (the cloud workspace cannot reach one and has no key); `kronos serve` pointed at the forwarder on WSL; the streaming of a real SSE answer; timeouts (none set, a hung provider hangs the request).
Review of the external reply that proposed this: `credentials_cooling` as the cause of the OmniRoute block is a hypothesis (our own record says 429 `model_cooldown`, L15 to L20); the "$0.05 for 5 tasks" figure is not measured; the RFC bundle (`RFC.docx` in the notebook) still lists 429 for codes 502 and 507, a 4.5 entropy threshold, `3 = CIRCUIT_TRIPPED` against the reserved codes of the Tier 1 CLAUDE.md, and has no Hashline or ripgrep item; its sandbox tier 3 (staging copy) needs no `--overlay-src`.
Open from that reply and not done: fixing `validate_task.sh` (it lives in the Tier 1 repo, a protected path there); "Plane 2 framing A and B against SPEC-02 section 6" (not found in the material I have, Plane 2 is locked); the 5 mid-size multi-file tasks (only 1 of the 6 found so far, bff52e9, is multi-file with a 76-line diff).

## L34. First real-model T10 through the proxy (2026-12-04, owner's WSL), and a harness fault it exposed
Setup (parameters recorded while running, from the owner's pasted output): chain `run_task.py -> kronos-proxy :18080 -> forwarder :18081 -> https://openrouter.ai/api`; model `anthropic/claude-haiku-5.5` (paid key, list price in the OpenRouter model list 1e-7 and 5e-7 USD per token, not verified elsewhere); `KRONOS_EXTRA={"reasoning":{"enabled":false}}`, `max_tokens` 4000; 5 pre-registered tasks, arms slice and full, up to 3 turns; judge = the fix commit's tests + `tests/unit` after `./build.sh`; Tier 1 at `d8c8b29`, 602 unit tests passed on that machine before the run. Run window 2026-12-04T08:04:39Z to about 08:07:31Z (about 3 minutes).
Result: slice 3/5 (PASS ac860e5, 2e4e91b, 7004722; FAIL 3a8f009, 555a199), full 3/5 (same pass/fail set). No API_ERROR, `retries=0` on every turn. Tokens from `usage`: slice 45673 prompt + 6697 completion over 9 turns, full 179608 + 6842 over 10 turns; first-turn prompt tokens slice 2409 to 5660, full 11213 to 33764.
Proxy accounting: health after the run `session_tokens` 238844, 20 forwarded requests, chain OK with 42 entries, breaker NORMAL; the sum of the log's usage is 238820, difference 24 (hypothesis: the empty-body preflight of `run_both.sh`, not checked). A first single request earlier returned `usage` 18 + 4 and the proxy counted 22.
Fault found by reading the replies (3a8f009, slice): at turn 0 the model wrote the two correct saturation edits; the harness reverts the source before a non-passing turn and asked for "new edit blocks against the ORIGINAL files"; at turn 1 the model sent only the new `m2` edit and dropped the earlier two, so the task could not pass. This is a harness wording fault, not evidence about slicing. Fix: `repair_message` (shared by `run_task.py` and `manual.py`) says the edits were reverted and asks for ALL edits; test first red (`tests/test_t10_repair.py`), 2 new mutations, 66/66 killed, `scripts/check.sh` exit 0.
Caveats: the wording fix was made AFTER seeing results, applies to both arms, and the 3/5 results above are attempt 1 and must be reported as such; I read only the 3a8f009 slice replies, not 555a199 (NO_BLOCKS in 4 of 6 turns, cause unknown) or the full-arm 3a8f009 replies; n = 5, one model, one run; reasoning was off (the earlier sub-agent 5/5 of L23 may have had it on: hypothesis); no verdict for Gate 0 follows from this run.

## L35. Run 2 of the real-model T10 (2026-12-04) and the judge fault behind 555a199
Run 2 (same setup as L34 after the repair-message fix; start 2026-12-04T09:07:25Z, about 3 minutes): slice 4/5 (FAIL 555a199), full 4/5 (FAIL 555a199). 3a8f009 passes at turn 1 in both arms. Run-to-run variation exists: ac860e5 in the full arm needed 2 turns in run 1 (build failed at turn 0) and 1 turn in run 2.
Cause of the 555a199 failure, read from the model's own replies (slice arm, run 2, owner pasted them): at turn 2 the model says `test_manifest_lists_exactly_the_fixture_files` fails because `tests/fixtures/audit_v2/manifest.json` does not exist. `run_task.py` copied only `tests/*.py` from the fix commit; `manual.py` had the fixture overlay since L22. So 555a199 could not pass in `run_task.py`: its 4/5 and 3/5 results count that task as a model failure when the judge was wrong (same blind spot as L22, left in the second runner). At turn 0 the slice model also refused to edit because `governance/audit.py` and `breaker.py` were not in the slice; whether it would pass with a working judge is not known.
Fix: `overlay_tests` in `run_task.py` (every added or modified file under `tests/`, bytes), used by both runners; `tests/test_t10_overlay.py` red first (AttributeError); 2 new mutations (filter `AM` to `M`, path `tests/` to `tests/*.py`), 68 of 68 killed; `experiments/t10/test_manual.sh` and `selftest.py` run against a local Tier 1 `d8c8b29`: all ok.
What this does not show: a Gate 0 verdict. The runs 1 and 2 are one model (`anthropic/claude-haiku-5.5`, reasoning off), 5 small tasks, public repo, no multi-file mid-size tasks, no lookup arm. Runs 1 and 2 are the same experiment before and after two harness fixes made after seeing results; only a run with the final harness counts, and it has not been made.

## L36. Run 3 of the real-model T10 with the fixed judge (2026-12-04) and a misleading feedback message
Run 3 (same setup as L34, harness after the L34 and L35 fixes; start 2026-12-04T10:25:35Z, about 3 minutes): slice 5/5 (ac860e5 at turn 1, the others at turn 0; 555a199 passes at turn 0 now that the judge has the fixtures), full 3/5 (FAIL 555a199: NO_BLOCKS in all 3 turns; FAIL 7004722: NO_MATCH in all 3 turns).
Replies read (owner pasted turn 0 of both full failures): 555a199 full, the model refused to edit, saying the fixtures and their generator are not in its context (a model judgement; the fixtures were in the worktree but not in the prompt; counted as a model failure). 7004722 full, the model wrote the path line as `governance/audit.py:` (trailing colon); the harness answered "no such file ... Copy the SEARCH text exactly from the file", which points at the wrong line, and the model repeated the same path line three times. In runs 1 and 2 the same task passed at turn 0 in the full arm.
Fix: the missing-file message now names the path with repr and says the path line must be the bare path (no colon, no backticks). The accepted format is unchanged (strict; a test checks nothing is applied). `tests/test_t10_nofile.py` red first; 1 new mutation.
Status against the pre-registered rule (slice arm passes at least 4 of 5 within 2 repair rounds): met by run 3 (5/5). Deviations from the plan that the owner must weigh before calling it Gate 0: paid model instead of a free one; judge = fix tests + `tests/unit`, not `./check.sh`; 5 smallest tasks of a public repo (possible memorisation); one run per arm with the final harness (run-to-run variation seen: ac860e5 turn 0 or turn 1); three harness faults fixed after seeing results (L34, L35, this one), all applied to both arms; no multi-file mid-size tasks and no lookup arm in `run_task.py`. Not decided by me.

## L37. Second T10 task set (pre-registered), lookup arm and full judge in run_task.py; a correction
Correction of L33: `validate_task.sh` is in this repo (`experiments/t10/`), not in the Tier 1 repo, so it is not a protected path; I said otherwise and was wrong. It had the L22 blind spot: on the parent it copied only `tests/*.py`, so a commit could look "red on the parent" only because a fixture was missing. Now it uses `overlay_tests`; `tests/test_t10_validate.py` builds a tiny repo where the commit adds a test and its fixture and changes no code: the old script said VALID (red shown), the new one says INVALID; a real fix stays VALID. The 6 earlier tasks are still VALID with the fixed script (rerun 2026-12-04 against Tier 1 `d8c8b29`).
Task set 2, rule fixed BEFORE any model run on it: every commit of Tier 1 up to `d8c8b29` with one parent, at least one added or changed `tests/*.py`, code changes ONLY to existing files under `governance/`, `runtime_shield/`, `harness/` (SEARCH/REPLACE cannot create files), and at least 75 changed code lines. Result: bff52e9 (76 lines, 1 file), b184524 (151, 1), 0e1030e (166, 1), 046457f (209, 3 files), da080c9 (219, 1). All 5 VALID with the fixed script. Only ONE of them (046457f) changes more than one file: Tier 1 history has no other multi-file modify-only commit of that size, so "5 multi-file mid-size tasks" (the external reply's request) is not available as stated; the set is "the 5 largest modify-only tasks" instead.
`run_task.py` now has the `lookup` arm (`initial_messages`, `need_feedback`; same NEED rules as `manual.py`; after a NEED turn the model gets the files without the "edits were reverted" text, because nothing was reverted) and `KRONOS_JUDGE=check` (after the fix tests, run Tier 1 `./check.sh` instead of `tests/unit`; judged by exit code; recorded as `judge`). `run_all.sh` takes `KRONOS_TASKS`, `run_both.sh` takes `KRONOS_ARMS`; defaults unchanged. Tests red first for each part; mutations 69 -> 76, all 76 killed; `scripts/check.sh` exit 0 with 124 tests.
Measured: Tier 1 `./check.sh` in a clean worktree in the cloud container: exit 0, 83 s. End-to-end with a fake model (turn 0 `NEED`, turn 1 the true fix of 3a8f009), arm lookup, judge check: PASS, patches NEED then APPLIED, suite_rc 0.
Not run: any real model on task set 2.

## L38. Task set 2, first run (2026-12-04, owner's WSL): slice 0/5, then the key ran out of credit
Setup: as L34, plus `KRONOS_JUDGE=check` (Tier 1 `./check.sh` took 52 s on the owner's WSL, exit 0), arms slice, lookup, full, tasks of L37, `max_tokens` 4000. Start 2026-12-04T11:32:58Z.
Result: slice 0/5. From 11:34:58Z every request got HTTP 402 ("would exceed your available credits"): lookup 3 of 5 and full 5 of 5 are not model results (the runner recorded them as API_ERROR). Lookup on the 2 tasks it ran: both FAIL.
Why the slice arm failed, from the turn-0 replies (owner pasted them): on bff52e9, b184524 and 046457f the model refused to edit because the slice omitted the code it needed ("the middle section is omitted") and asked for the whole file. On da080c9 it began rewriting the whole of `audit.py` and stopped at the 4000-token limit (`length`), so no complete block existed. On 0e1030e it applied edits that did not pass. The lookup arm asked for `governance/risk_cli.py` on bff52e9 as designed, then both repair turns stopped at the 4000-token limit.
Two confounds: (1) `max_tokens` 4000 truncates answers on tasks of 76 to 219 changed lines; (2) the set-2 slices are 7928 to 17065 prompt tokens at turn 0, above the plan's "under 5K tokens" (the byte cut of `build_slice.py` plus whole test files).
What it supports (hypothesis, one model, one run): a byte-cut slice without a lookup channel is not enough on the larger tasks; the model says so itself. What it does not show: anything about lookup or full (no valid data), or Gate 0.
Change: `run_both.sh` no longer forces `KRONOS_MAX_TOKENS=4000`; it keeps 4000 as the default and takes the environment value (test red first, 1 mutation). The value for the rerun must be fixed before it runs and be the same for all arms.

## L39. Task set 2, second attempt (2026-12-04): no credit again; 402 now stops the run
Setup as L38 with `KRONOS_MAX_TOKENS=16000` (agreed before the run, all arms). Start 2026-12-04T12:32:07Z. HTTP 402 from the 6th request on: lookup and full have no model result; slice has 2 model results (bff52e9 and b184524 FAIL, NO_BLOCKS in all 3 turns, every turn ended with `stop`, not `length`) and 0e1030e cut by 402 at turn 2.
This repeats L38 on the same two tasks with the token limit removed as a cause: the slice lacks code and the model does not edit. Still one model.
Harness fault: the stop rule of `run_all.sh` counted only HTTP 429, so after the credit ran out it sent all remaining requests (each refused). Now 429 or 402 count; test red first, 1 mutation.

## L40. Claude Code CLI as the T10 model (owner's subscription), no tools
The OpenRouter account is on the free tier (key info via the forwarder 2026-12-04: limit 50, usage 0.1376547 USD, `is_free_tier` true), so paid models are refused with 402. The owner already pays for Claude Code, so `run_task.py` gets `KRONOS_BACKEND=claude-cli`: each turn is one `claude -p --model <MODEL> --tools "" --system-prompt-file <SYS> --output-format json --max-turns 1 --no-session-persistence --strict-mcp-config`, prompt on stdin, working directory an EMPTY temporary directory. With no tools and nothing in the directory the model sees only the prompt, so a slice stays a slice. Flags from the official CLI reference (https://code.claude.com/docs/en/cli-reference, read 2026-12-04). The conversation is flattened as in `manual.py` (earlier reply, feedback). Usage is read from the JSON result (`usage`, `total_cost_usd`, `stop_reason`, `is_error`); those field names are a hypothesis until the first real run shows them. `run_all.sh` also stops after two tasks in a row that end in a CLI error.
Tests with a fake `claude` on PATH (red first): argv (no tools, model, json, 1 turn), empty cwd, system prompt from the file, flattened order, usage mapping, error and crash raise. Mutations added for the no-tools flag, the empty cwd and the error check.
Not verified: the real JSON fields, whether user-level `~/.claude` settings or memory still reach the model in this mode, the subscription's rate limits, and that `--model haiku` is the same model as `anthropic/claude-haiku-5.5` on OpenRouter. This path does not go through kronos-proxy.

## L41. Task set 2 with Claude Code `haiku` (owner's WSL, 2026-12-04): slice 1/5, lookup 3/5, full 3/5
Setup (from the owner's pasted output): `KRONOS_BACKEND=claude-cli`, model alias `haiku`, Claude Code 2.1.326, no tools, empty working directory; judge `KRONOS_JUDGE=check` (fix tests, then Tier 1 `./check.sh`); up to 3 turns; tasks of L37; one run; start 2026-12-04T13:59:40Z, end 14:45:14Z. A smoke call before the run showed the model has thinking ON (149 thinking tokens in a 153-token answer), unlike the OpenRouter runs (reasoning off). Not through kronos-proxy.
Result: slice 1/5 (bff52e9 at turn 2), lookup 3/5 (bff52e9, b184524, 046457f, each at turn 1 after one NEED turn), full 3/5 (the same three tasks). 0e1030e and da080c9 fail in all arms.
Tokens from `usage` (input = input + cache creation + cache read): slice 220574 in / 179481 out over 15 turns; lookup 193348 in / 188704 out over 12 turns; full 331754 in / 245886 out over 11 turns. Lookup used 58% of the full arm's input tokens and 77% of its output tokens for the same pass set. Output is large in every arm because of thinking.
Reading against the pre-registered rule (the slice arm passes at least 4 of 5): set 1 met it (L36), set 2 does not (1/5). On set 2 no arm reaches 4/5; lookup equals full in passes at lower token cost. One model, one run per arm, a public repo, thinking on; no Gate 0 verdict from me.
Model errors seen (not harness faults): edits to a bare `risk_cli.py` path and to `docs/GOVERNANCE_POLICY.md`, both refused by the scope rule.

## L42. Set 2: real cost by arm, Sonnet ceiling, one task that cannot be solved, and the oracle leak
Cost (from the per-turn `raw_usage` and `cost_usd` already in the L41 result files; `cost_usd` is Claude Code's own estimate, not a bill): slice 0.1339 USD, lookup 0.1330 USD, full 0.1893 USD. Lookup cost 70% of full. Input went entirely to cache WRITES (cache_creation 220544 / 193324 / 331732; uncached 30 / 24 / 22; cache_read 0 in every turn): each `claude -p` call is a new session and the whole conversation is one user message that grows each turn, so nothing was read back from cache (hypothesis for why: a cached prefix must match up to a cache breakpoint and the grown message is a different block). Thinking was 80% of output in every arm (144310 / 153886 / 203300 of 179481 / 188704 / 245886).
Sonnet as a ceiling (claude-cli, `--model sonnet`, full arm, judge `./check.sh`, 2026-12-04T17:24:04Z to 17:28:36Z): 0e1030e FAIL (task tests fail in all 3 turns), da080c9 FAIL.
da080c9 cannot be solved inside the harness: its new test `tests/unit/test_audit_review_fixes.py` reads `docs/GOVERNANCE_POLICY.md` (line 126) and the fix commit changes that file, while the harness allows edits only under `governance/`, `runtime_shield/`, `harness/`. Haiku and Sonnet both tried to edit that file and were refused. The L37 selection rule checked only the code directories, not whether the tests depend on other files the commit changes. This is my packaging fault; da080c9 counts as invalid, so on set 2 the valid tasks are 4: slice 1/4, lookup 3/4, full 3/4.
0e1030e: no packaging defect found (changes `harness/audit_gate.py` plus test fixtures that the judge receives); Haiku and Sonnet both fail it with full context: treated as a hard task.
Oracle leak (found while answering the external review): `build_slice.py` picks the code files that the FIX COMMIT changes, so slice and lookup are told which files to edit; full is not. Every slice and lookup number so far (sets 1 and 2) is therefore an optimistic bound. No Gate 0 verdict follows; the next round must select context from what exists before the fix (failing test output, the tree), with a test that the slicer gets no fix-commit input, and rules written before the run on tasks not used in sets 1 and 2.

## L43. Preparation for Gate 0-R while the owner slept (2026-12-05): solvability check, holdout tasks, slicer without the fix commit
Done without a model run (none possible from the cloud container). The owner asked for no questions during this time.
Solvability (PR #43): `validate_task.sh` now also runs the fix tests on the parent with ONLY the fix commit's changes under `governance/`, `runtime_shield/`, `harness/` applied (`overlay_code`). Red test first (a synthetic task whose test reads a docs file the fix changes). On Tier 1 `d8c8b29`: da080c9 INVALID (`solvable=1`), the other 9 tasks of sets 1 and 2 VALID.
Holdout: a scan of every one-parent commit of Tier 1 (`origin/main` = `d8c8b29`, no newer commits) with a changed test and modify-only code changes found 4 unused tasks; all 4 VALID with the new check: 0830e3e (4 changed code lines), 5061dd3 (18), e21d818 (37), c71aca4 (314). With the 9 earlier ones, Tier 1 has 13 valid tasks in total.
The oracle leak is larger than L42 says: `build_slice.py` takes the files the fix changes AND, when cutting, keeps the lines around the fix's own hunks.
`rslice.py` (no fix-commit input; signature `make_slice(wt, test_files, fail_output, max_bytes)`, test that it has no other input): files from traceback frames, test imports, and C/C++ files whose stem occurs in the tests or the output; Python cut by AST (first line of every top-level def; whole bodies by priority: traceback line, name in the output, name in the tests) within the budget; tests and the last 3000 bytes of the failing output always whole; code gets at least 6000 bytes. Measured against the fix (scoring only), first version: a changed file was shown in 3 of 9 tasks; final version: 7 of 9 (missing: 3a8f009 two C++ files, 555a199 file over budget, 046457f partly), and in the holdout 4 of 4 (whole changed function in 3). Slice sizes: 4135 to 27808 bytes on the 9, 4973 to 43482 on the holdout (c71aca4: the test files alone exceed the budget).
Arms `rslice` and `rlookup` in `run_task.py` (`slice_for`: builds, runs the task tests on the parent, feeds the output to rslice; fixture `.py` files are not run as tests). `paired_stats.py`: paired table and exact two-sided McNemar p (stdlib), API errors not counted. End-to-end with a fake model: 3a8f009 rlookup PASS (NEED, then the true fix). The same e2e found a bug the unit tests missed: under `python -I` the script directory is not on `sys.path`, so `import rslice` failed; test red first in isolated mode, fixed.
Two faults of mine on the way: (1) a manual mutation check (write mutant, run, copy back) left a stale `.pyc` of the mutant (same size, same second), so `scripts/check.sh` failed on correct source; cleared the cache and reran. `mutate.sh` itself sets `PYTHONDONTWRITEBYTECODE` and a private pycache prefix; my manual loop did not. (2) The fake-model generator `fixblocks.py` could not rebuild matching blocks for 7004722: two changes close together gave overlapping blocks (SEARCH not found, same in the old lookup arm). Fixed: one block per group of nearby changes (test red first); the e2e of 7004722 with rlookup then PASSED. A first mutation for it (context 3 to 0) was equivalent and was replaced.
Also caught by `scripts/check.sh`: an old lookup mutation no longer matched the changed line (INVALID) and the new 'rlookup gets NEED' mutation SURVIVED (my manual check had said killed: stale bytecode again); a test for rlookup receiving the files was added.
`docs/GATE0R_DRAFT.md`: the proposed pre-registration (13 tasks, rlookup vs full, haiku via Claude Code, check judge, k = 3, GO if passes(rlookup) >= 0.9 x passes(full) and cost(rlookup) <= 0.7 x cost(full)). DRAFT: not in force until the owner approves it; nothing run.
Two more stale mutations (L37 lookup lines that this change edited) were reported INVALID by `scripts/check.sh`; updated, and every mutation's sed was dry-checked to change its file before the next run (92 of 92). Final: `scripts/check.sh` exit 0, 147 tests, 92 of 92 mutations killed.
Rule for myself from these: after editing a line, grep `scripts/mutate.sh` for it; never trust a manual mutation check without `-B`/`PYTHONDONTWRITEBYTECODE`.

## L44. Gate 0-R run 1 of 3 (owner's WSL, 2026-12-05 about 09:59 to 11:15 local)
Setup: `docs/GATE0R_DRAFT.md` as written (the owner ran it without changing the thresholds); 13 tasks; arms rlookup, full, rslice; Claude Code `haiku`, no tools; judge `./check.sh`; up to 3 turns. An earlier attempt the night before stopped when the machine was turned off; this run started fresh. A `ps` during the run showed a single `claude -p` call on c71aca4 running more than 2 minutes: normal, not a hang.
Result (per task, P/F and turns used):
- rlookup 8/13, cost 0.1640 USD, 316157 input tokens, 28 turns: 0830e3e P1, 5061dd3 F3, e21d818 P2, c71aca4 F3, ac860e5 P2, 3a8f009 F3, 2e4e91b P1, 555a199 P2, 7004722 P1, bff52e9 P2, b184524 P2, 0e1030e F3, 046457f F3.
- full 11/13, cost 0.2934 USD, 542803 input tokens, 21 turns (fails 5061dd3, 0e1030e).
- rslice 4/13, cost 0.0780 USD, 263102 input tokens, 31 turns.
- Paired rlookup vs full: both pass 8, only rlookup 0, only full 3 (c71aca4, 3a8f009, 046457f), both fail 2; exact McNemar p = 0.25 (UNDERPOWERED).
- Holdout only (0830e3e, 5061dd3, e21d818, c71aca4): rlookup 2/4, full 3/4, rslice 1/4.
Against the draft rule after run 1 (the rule pools 3 runs, so this is not the verdict): (a) passes(rlookup) 8 < 0.9 x 11 = 9.9, not met; (b) cost(rlookup) = 56% of full, met.
Known reasons for two of the three losses (from L43 measurements, not from the model replies yet): 3a8f009's changed files are C++ that the slicer did not find; c71aca4's tests alone exceed the budget. 046457f not yet read.

## L45. Gate 0-R runs 2 and 3, and the result under the pre-registered rule (2026-12-05)
Runs 2 and 3 (same setup as L44, run back to back on the owner's WSL, output pasted 13:08 local):
- run 2: rlookup 9/13, full 11/13, rslice 4/13; only full: 3a8f009, 046457f; only rlookup: none; McNemar p = 0.5.
- run 3: rlookup 9/13, full 11/13, rslice 4/13; only full: c71aca4, 3a8f009; only rlookup: none; McNemar p = 0.5.
Pooled over 3 runs (39 task-runs per arm): rlookup 26, full 33, rslice 12. Discordant pairs: only full 7, only rlookup 0 (an exact test on 0 vs 7 gives p = 0.0156, but the 3 runs reuse the same 13 tasks, so the pairs are not independent; reported, not used). Every task-run where the two arms differed went to full. 3a8f009 was lost by rlookup in all 3 runs (its changed files are C++ that the slicer does not find, L43).
Rule in `docs/GATE0R_DRAFT.md` (run as written): GO needs (a) passes(rlookup) >= 0.9 x passes(full) AND (b) cost(rlookup) <= 0.7 x cost(full). (a): 26 < 0.9 x 33 = 29.7, NOT met. (b): run 1 measured 56%; runs 2 and 3 costs not read yet (they cannot change the outcome because (a) failed).
Result under the rule: NO-GO. Planes 2 to 4 stay locked; the product is kronos-proxy (Plane 1+5). The owner confirms or overrides; an override must be recorded here as a departure from the pre-registered rule.
What the data does and does not say: with this model (Haiku via Claude Code, thinking on), this repo and this slicer, a slice-plus-NEED context lost about 1 task in 5 of those the full context solved, at about half the cost (run 1). It does not show that no slicer could do better (the slicer misses C++ files and long tests); it is one model on one public repo.

## L46. Owner confirms NO-GO (2026-12-05 13:29 local)
The owner chose option 1: accept the Gate 0-R result of L45. Planes 2 to 4 stay locked; the T10 / Gate 0 line of work is closed. Work from here: make kronos-proxy (Plane 1+5) a usable product. The experiment code under `experiments/t10/` stays as evidence and is not extended.

## L47. Forwarder pass-through of the client's own auth (for Claude Code with its subscription)
`kronos forward --passthrough-auth` (no `KRONOS_FWD_KEY`): the client's `Authorization` and `x-api-key` go to the target unchanged; a key and pass-through cannot be combined, and one of them is required. Everything else is as L33 (loopback only, bytes unchanged, redirects refused). kronos-proxy already passes the client's auth headers when `upstream_api_key` is not set. Purpose: chain Claude Code -> kronos-proxy :18080 -> forwarder :18081 -> https://api.anthropic.com, to measure live SSE, `/v1/messages` usage and Claude Code's reaction to a 403 block.
Tests red first (3); 2 mutations replace 1 that no longer matched. Found while checking a mutation by hand: with the key check removed, the old CLI test would call the real `web.run_app` and serve forever; the test now stubs `run_app` so such a mutant fails instead of hanging.
Not verified: whether Claude Code with a subscription login accepts `ANTHROPIC_BASE_URL` pointing at a local proxy, and which endpoints it calls (kronos-proxy serves only POST `/v1/messages`, POST `/v1/chat/completions`, `/kronos/*`; anything else gets 404).

## L48. Claude Code (subscription login) through kronos-proxy, live (owner's WSL, 2026-12-05 15:29 local)
Chain: `ANTHROPIC_BASE_URL=http://127.0.0.1:18080 claude -p ... --model haiku --tools ""` -> kronos-proxy :18080 -> `kronos forward --passthrough-auth` :18081 -> https://api.anthropic.com. Claude Code 2.1.326.
Measured: `claude_exit=0`, result `pong`, `is_error` false; proxy health `forwarded` 1, `dlp_blocks` 0, breaker NORMAL; `verify-chain` OK (226 entries). The audit record of the request: path `/v1/messages`, status 200, 12232 response bytes, `tokens` 3516, `usage_source` PROVIDER_REPORTED; Claude Code's own usage was input 2 + cache creation 3510 + output 4 = 3516, equal. So: a subscription login works with a local base URL (was a hypothesis), Claude Code's system prompt did not trip DLP or rule 103 on this request, and usage on a live Anthropic `/v1/messages` answer is read correctly (was on the unverified list).
Found: `session_tokens` was 2029355 right after a restart with 1 request: the proxy rebuilds the session total from the WHOLE audit file at start (`ledger.session_tokens`), so every test since 2026-12-03 still counts. With the default `max_session_tokens` 2000000 the proxy would now refuse every request; it passed only because the owner's config sets 5000000. For daily use the budget needs a reset rule (owner's decision; proposed: per UTC day).
Not measured: whether Claude Code calls other endpoints (the proxy keeps no access log; `requests` counts only served routes); the response was not checked to be SSE (bytes and usage only); one request only.
