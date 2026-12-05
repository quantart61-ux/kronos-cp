# kronos-cp: Step B (Gate 1), kronos-proxy

Plane 1 (fail-closed proxy) + Plane 5 (breaker, audit ledger) of KRONOS-CP RFC v1.1, SPEC-05.
Planes 2-4 (SPEC-02/03/04) stay locked: Gate 0-R ended NO-GO under its pre-registered rule (docs/LESSONS.md L45, confirmed L46).

```
client -> 127.0.0.1:18080 kronos-proxy -> 127.0.0.1:20128 OmniRoute
          1 breaker  2 zone header  3 DLP (101)  4 budget (502/507)  5 audit record  6 forward bytes as is
```
No audit record, no egress: every request is written to the log (fsync) before it is forwarded.

## Decisions taken (KRONOS_REVIEW.md section 6, "as recommended")
- D1: the log is Tier 1 audit_v2 unchanged (`governance/audit.py` at `TIER1_COMMIT`): seq_id from 0,
  NaN/Inf as `{"$nf": ...}`, hash over raw line bytes. The RFC's seq-from-1 and `"NaN"` strings are not used.
- D2/D4: own pure breaker (`kronos/breaker.py`); Tier 1 `breaker.py` is not touched. HUMAN_ACK must name the
  `entry_hash` of the record that logged the trip and give a reason of 12+ characters (else 506).
- D3: K = 3 clean requests to leave RECOVERY_PENDING (and DEGRADED).
- D5: Tier 0 codes 3 and 7 appear only as `layer0_code` labels in the log.
- D6: rule 103 hidden characters only (`kronos/hidden.py`): block bidi controls and any Unicode Tag
  outside a valid emoji tag sequence; zero-width/BOM/ZWJ/ZWNJ are counted in the log, never blocked.
  Scanned on decoded JSON strings (\u escapes included). `X-Kronos-Override-Hash: <sha256 of the body>` lets
  exactly that body through (logged). It is a confirmation, not authorization: any client can compute it.
  Injection signatures ("ignore the system prompt", `curl | sh`): not done.
- Rule 101 tier 2 thresholds were measured, not taken from the RFC: hex >= 32 chars entropy > 3.3; other tokens
  entropy > 3.8 with at least one digit and one letter. DB URLs with a password are allowed only for
  `db_allow_hosts` (default localhost, 127.0.0.1, ::1) AND only when every token of the password (split on - _ .)
  is a dev word (local, ci, only, test, dev, changeme, ...) or the user name. `acp-local-only` passes;
  `Hunter2!` on localhost is blocked. `window_seconds` (default 300) sets the budget window.
- D8: token estimate = request byte count (`LOCAL_UPPER_BOUND_EST`), not tiktoken x 1.15; see `kronos/usage.py`. Measured (1 model, 9 cells): bytes/token 2.64-7.84, so it stays an upper bound; see `docs/LESSONS.md` L5.

## Run
```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export KRONOS_TIER1=~/projects/paranoid-audit-infra     # checkout at TIER1_COMMIT
bash scripts/check.sh                                  # tests + 17 mutations
PYTHONPATH=. .venv/bin/python -m kronos serve --config .kronos/proxy_policy.toml
curl -s 127.0.0.1:18080/kronos/health
PYTHONPATH=. .venv/bin/python -m kronos verify-chain .kronos/audit_zone_b.jsonl
PYTHONPATH=. .venv/bin/python -m kronos ack --hash <trip_event_hash> --reason "what was fixed"
```
`.kronos/proxy_policy.toml` keys: `upstream`, `zone_id`, `audit_path`, `max_session_tokens`,
`max_tokens_per_5m`, `k_clean`, `upstream_api_key`, `custom_terms`. The upstream must be loopback http.

## Tests (RFC section 7)
| Test | File | Note |
|---|---|---|
| P5-T1 byte-for-byte | test_p5_proxy.py | 2000 messages, odd whitespace, unsorted keys; 50 SSE chunks |
| P5-T2 DLP | test_p5_proxy.py | AKIA, PEM, API_KEY= high entropy; 0 upstream bytes; secret not in log |
| P5-T3 fail-closed | test_p5_proxy.py | fsync ENOSPC, and log path turned into a directory (chmod 0444 does not stop root) |
| P5-T4 chain + NaN | test_p5_ledger_breaker.py | seq_id 46 / 89 instead of the RFC's 47 / 90 (D1: seq from 0) |
| P5-T5 breaker | test_p5_ledger_breaker.py | hypothesis, 300 sequences |
| P5-T6 budget | test_p5_proxy.py | caps 10,000 / 5,000; usage reported and hidden |
| P5-T7 8 writers | test_p5_ledger_breaker.py | 8 processes x 50 records |
| P5-T8 corrupt log | test_p5_proxy.py | TRIPPED at start, log not appended to |

## Known limits (not hidden)
- OmniRoute answers HTTP 200 and sends errors as an event inside the stream (`model_cooldown`, measured on WSL).
  The proxy passes the bytes through unchanged, but treats such a request as an upstream error (not a clean request,
  charged at the estimate, logged `upstream_error: true`). Whether the same happens on `/v1/messages`: not measured.
- The budget is checked before a request; the answer's size is unknown then, so one request can overshoot
  the cap (P5-T6 shows 12,000 of 10,000). Enforcing `max_tokens` in the body would change the body (T4).
- DLP is a heuristic. Measured false positives of tier 2: 6 of 13,419 library files, 1 of 10,950. A docker
  service host such as `@db:` is blocked unless added to `db_allow_hosts`. Hex shorter than 32 is not caught.
- A trip caused by a corrupt or unreadable log has no trip record, so no ACK can clear it: fix or move
  the log, then restart.
- Deleting the whole log resets the state (no off-machine anchor here; Tier 1 has `--anchor-push`).
- Budget counters are per process: a restart starts them at 0 (the RFC asks to rebuild them from the log).
- Audit writes (fsync) run on the event loop; latency not measured. Not run on WSL or against OmniRoute.
