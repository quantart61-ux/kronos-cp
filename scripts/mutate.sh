#!/usr/bin/env bash
# Mutation check: each mutation must make the suite FAIL with pytest exit 1 (tests ran and failed).
# Exit 0 = survived, any other code = the mutant did not run: both are failures of this check.
# Refuses to start if kronos/ differs from git (a leftover mutant after SIGKILL); a trap restores files.
set -u
cd "$(dirname "$0")/.."
PY="${PYTHON:-.venv/bin/python}"
MUTATIONS=(
  'kronos/proxy.py|s/"hidden_chars_logged": soft}) is None:/"hidden_chars_logged": soft}) is False:/'
  'kronos/proxy.py|s/            if findings:/            if False:/'
  'kronos/proxy.py|s/            if to == TRIPPED:/            if False:/'
  'kronos/proxy.py|s/        if not ok:      # P5-T8.*/        if False:/'
  'experiments/t10/run_task.py|s/ or ".." in p or not os.path.isfile(full)/ or not os.path.isfile(full)/'
  'experiments/t10/run_task.py|s/return NEED.findall(text)\[:3\]/return NEED.findall(text)[:9]/'
  'experiments/t10/run_task.py|s/    if len(hits) != 1:/    if len(hits) < 1:/'
  'experiments/t10/run_task.py|s/        add = fi\[len(si):\]/        add = ""/'
  'kronos/proxy.py|s/return _err(403, code, self.snap.state)/return _err(429, code, self.snap.state)/'
  'kronos/proxy.py|s/u.hostname not in LOOPBACK/False/'
  'kronos/proxy.py|s/if 300 <= up.status < 400:/if False:/'
  'kronos/proxy.py|s/data=raw, headers=headers/data=raw + b" ", headers=headers/'
  'kronos/proxy.py|s/state == TRIPPED or (state == RECOVERY_PENDING and self.recovery_busy)/False/'
  'kronos/breaker.py|s/ok = (s.trip_event_hash is not None and e.trip_event_hash == s.trip_event_hash/ok = (True/'
  'kronos/breaker.py|s/return _trip(s, e.kind, now_ns), 0     # any fault/return s, 0     #/'
  'kronos/breaker.py|s/DLP_DEGRADE, DLP_TRIP = 3, 5/DLP_DEGRADE, DLP_TRIP = 4, 5/'
  'kronos/breaker.py|s/k_clean: int = 3/k_clean: int = 1/'
  'kronos/usage.py|s/return est_input + len(self._buf), "LOCAL_UPPER_BOUND_EST"/return 0, "LOCAL_UPPER_BOUND_EST"/'
  'kronos/usage.py|s/self.max_session_tokens \* 8/self.max_session_tokens * 9/'
  'kronos/usage.py|s/if self.session_total + est > self.max_session_tokens:/if self.session_total > self.max_session_tokens:/'
  'kronos/dlp.py|s/return has_digit and has_alpha and shannon(tok) > TOKEN_THRESHOLD/return has_alpha and shannon(tok) > TOKEN_THRESHOLD/'
  'kronos/dlp.py|s/HEX_MIN_LEN, HEX_THRESHOLD = 32, 3.3/HEX_MIN_LEN, HEX_THRESHOLD = 32, 4.5/'
  'kronos/dlp.py|s/    if tok.startswith(b"DUMMY_TEST_KEY_") or _UUID.fullmatch(tok):/    if tok.startswith(b"DUMMY_TEST_KEY_") or _UUID.fullmatch(tok) or len(tok) in (40, 64):/'
  'kronos/dlp.py|s/    if dec is not None:/    if False:/'
  'kronos/dlp.py|s/lower() in allow_hosts/lower() in allow_hosts or True/'
  'kronos/proxy.py|s/block and request.headers.get("X-Kronos-Override-Hash") == m\["req_body_sha256"\]/block and request.headers.get("X-Kronos-Override-Hash")/'
  'kronos/hidden.py|s/rest = _EMOJI_TAG.sub("", t)/rest = t/'
  'kronos/hidden.py|s/\\U000E0061-\\U000E007A\]{2,6}/\\U000E0020-\\U000E007E]{1,30}/'
  'kronos/hidden.py|s/        texts = list(_strings(json.loads(raw)))/        texts = [raw.decode()]/'
  'kronos/proxy.py|s/            if block:/            if False:/'
  'kronos/dlp.py|s/        if not (host_ok and dev_pw):/        if not host_ok:/'
  'kronos/dlp.py|s/        if not (host_ok and dev_pw):/        if not dev_pw:/'
  'kronos/dlp.py|s/all(t == user or/any(t == user or/'
  'kronos/usage.py|s/if now_ns - t < self.window_ns\]/if True]/'
  'kronos/proxy.py|s/window_ns=int(cfg.window_seconds \* 10\*\*9)/window_ns=300 * 10**9/'
  'kronos/usage.py|s/        if isinstance(obj.get("error"), (dict, str)):/        if False:/'
  'kronos/proxy.py|s/                if tap.error_seen:      # the provider/                if False:      # the provider/'
  'kronos/proxy.py|s/"upstream_error": tap.error_seen}/"upstream_error": False}/'
  'kronos/ledger.py|s/except OSError as e:     # unreadable/except ZeroDivisionError as e:  #/'
  'kronos/ledger.py|s/total += n$/total += 0/'
  'kronos/proxy.py|s/self.budget.session_total = ledger.session_tokens(self.cfg.audit_path)/self.budget.session_total = 0/'
  'kronos/merkle.py|s/return str(len(b)).encode("ascii") + b":" + b/return b/'
  'kronos/merkle.py|s/rows = sorted(files, key=lambda r: r\[0\].encode("utf-8"))/rows = list(files)/'
  'kronos/merkle.py|s/if candidate == self.base or candidate in self.visited:/if candidate in self.visited:/'
  'kronos/merkle.py|s/if candidate == self.base or candidate in self.visited:/if candidate == self.base:/'
  'kronos/merkle.py|s/if self.last_tier == tier and self.last_sig == error_signature:/if self.last_sig == error_signature:/'
  'kronos/merkle.py|s/if self.last_tier == tier and self.last_sig == error_signature:/if self.last_tier == tier:/'
  'kronos/merkle.py|s/return _sha(b"KRONOS_STATE_V1" + /return _sha(b"" + /'
  'kronos/merkle.py|s/rows = sorted(decisions, key=lambda r: r\[0\])/rows = list(decisions)/'
  'kronos/prefix.py|s/return hashlib.sha256(str(len(a)).encode() + b":" + a + str(len(b)).encode() + b":" + b).hexdigest()/return hashlib.sha256(a + b).hexdigest()/'
  'kronos/prefix.py|s/for i, g, s, t in sorted(decisions, key=lambda r: r\[0\])\]/for i, g, s, t in decisions]/'
  'kronos/prefix.py|s/for p, u, t in sorted(skeleton, key=_key)\]/for p, u, t in skeleton]/'
  'kronos/prefix.py|s/for p, u, t in sorted(bodies, key=_key)\]/for p, u, t in bodies]/'
  'kronos/prefix.py|s/return Prompt(sa, sb, sc, prefix_hash(sa, sb))/return Prompt(sa, sb, sc, prefix_hash(sa, sb + sc))/'
  'kronos/prefix.py|s/    if abi:/    if True:/'
  'kronos/prefix.py|s/return (row\[0\].encode("utf-8"), row\[1\].encode("utf-8"))/return (row[1].encode("utf-8"), row[0].encode("utf-8"))/'
  'kronos/usage.py|s/extra = self.cache_creation + self.cache_read if self._anthropic else 0/extra = 0/'
  'kronos/usage.py|s/if "input_tokens" in u and "prompt_tokens" not in u:/if "input_tokens" in u or "cache_creation_input_tokens" in u:/'
  'kronos/usage.py|s/("cache_read_input_tokens", "cache_read")/("cache_read_input_tokens", "cache_zzz")/'
  'kronos/forwarder.py|s/        headers\["Authorization"\] = f"Bearer {self._key}"/        headers["Authorization"] = request.headers.get("Authorization", "")/'
  'kronos/forwarder.py|s/allow_redirects=False) as up:/allow_redirects=True) as up:/'
  'kronos/forwarder.py|s/data=await request.read(),/data=(await request.read()) + b" ",/'
  'kronos/forwarder.py|s/{type(exc).__name__}"}, status=502)/{exc}"}, status=502)/'
  'kronos/forwarder.py|s/        if passthrough == bool(key):/        if False:/'
  'kronos/forwarder.py|s/        drop = _HOP - {"authorization", "x-api-key"} if self.passthrough else _HOP/        drop = _HOP/'
  'experiments/t10/run_task.py|s/that contain ALL edits needed/that contain the edits needed/'
  'experiments/t10/run_task.py|s/    return feedback + "\\n" + REPAIR/    return feedback/'
  'experiments/t10/run_task.py|s/--diff-filter=AM", "-r", c, "--", "tests\/"\]/--diff-filter=M", "-r", c, "--", "tests\/"]/'
  'experiments/t10/run_task.py|s/--diff-filter=AM", "-r", c, "--", "tests\/"\]/--diff-filter=AM", "-r", c, "--", "tests\/*.py"]/'
  'experiments/t10/run_task.py|s/must be the bare file path/must be a path/'
  'experiments/t10/validate_task.sh|s/run_task.overlay_tests(\*sys.argv\[2:\])/[open(sys.argv[4]+"\/"+t,"wb") for t in []]/'
  'experiments/t10/run_task.py|s/    ctx = slice_ if arm in ("slice", "lookup", "rslice", "rlookup") else/    ctx = slice_ if arm in ("slice", "rslice", "rlookup") else/'
  'experiments/t10/run_task.py|s/SYS + (NEED_NOTE if arm in ("lookup", "rlookup") else "")/SYS + NEED_NOTE/'
  'experiments/t10/run_task.py|s/    needs = parse_needs(reply) if arm in ("lookup", "rlookup") and status == "NO_BLOCKS" else \[\]/    needs = parse_needs(reply) if arm in ("lookup", "rlookup") else []/'
  'experiments/t10/run_task.py|s/        return \["\.\/check\.sh"\]/        return [".venv\/bin\/python", "-m", "pytest", "-q", "tests\/unit"]/'
  'experiments/t10/run_both.sh|s/ARMS="\${KRONOS_ARMS:-slice full}"/ARMS="slice full"/'
  'experiments/t10/run_all.sh|s/for c in \${KRONOS_TASKS:-/for c in ${UNSET_X:-/'
  'experiments/t10/run_both.sh|s/KRONOS_MAX_TOKENS="\${KRONOS_MAX_TOKENS:-4000}"/KRONOS_MAX_TOKENS=4000/'
  'experiments/t10/run_all.sh|s/grep -qE .HTTP (429|402)|claude (exit|error)./grep -qE "HTTP 429|claude (exit|error)"/'
  'experiments/t10/run_all.sh|s/grep -qE .HTTP (429|402)|claude (exit|error)./grep -qE "HTTP (429|402)"/'
  'experiments/t10/run_task.py|s/"--model", model, "--tools", "", "--system-prompt-file"/"--model", model, "--system-prompt-file"/'
  'experiments/t10/run_task.py|s/capture_output=True, text=True, cwd=empty, timeout=600)/capture_output=True, text=True, timeout=600)/'
  'experiments/t10/run_task.py|s/    if j.get("is_error"):/    if False:/'
  'experiments/t10/validate_task.sh|s/^run solvable "\$C^" code; s=\$?/run solvable "$C^"; s=$?/'
  'experiments/t10/validate_task.sh|s/\[ "\$f" -eq 0 \] \&\& \[ "\$s" -eq 0 \]/[ "$f" -eq 0 ]/'
  'experiments/t10/run_task.py|s/    if arm in ("rslice", "rlookup"):/    if arm in ("rlookup",):/'
  'experiments/t10/run_task.py|s/        real = \[t for t in tests if "\/fixtures\/" not in t\]/        real = tests/'
  'experiments/t10/run_task.py|s/parse_needs(reply) if arm in ("lookup", "rlookup") and/parse_needs(reply) if arm in ("lookup",) and/'
  'experiments/t10/rslice.py|s/        return 0 if lines_hit \& set(range(a, b + 1)) else/        return 9 if lines_hit \& set(range(a, b + 1)) else/'
  'experiments/t10/rslice.py|s/if ext in (".c", ".cc", ".cpp", ".h", ".hpp") and stem in words:/if False:/'
  'experiments/t10/paired_stats.py|s/    k = min(b, c)/    k = max(b, c)/'
  'experiments/t10/run_task.py|s/        if HERE not in sys.path:        # `python -I` does not add the script.s directory/        if False:/'
  'experiments/t10/fixblocks.py|s/i1, i2, j1, j2 = g\[0\]\[1\], g\[-1\]\[2\], g\[0\]\[3\], g\[-1\]\[4\]/i1, i2, j1, j2 = g[-1][1], g[-1][2], g[-1][3], g[-1][4]/'
)
FILES=(); for entry in "${MUTATIONS[@]}"; do FILES+=("${entry%%|*}"); done
mapfile -t FILES < <(printf '%s\n' "${FILES[@]}" | sort -u)
if ! git diff --quiet -- "${FILES[@]}"; then
  echo "REFUSE: a mutated file differs from git (leftover mutant?). Inspect: git diff -- ${FILES[*]}"; exit 2
fi
restore() { git checkout -q -- "${FILES[@]}"; }
trap restore EXIT
export PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX="$(mktemp -d)"
fail=0
for entry in "${MUTATIONS[@]}"; do
  f="${entry%%|*}"; m="${entry#*|}"
  sed -i -e "$m" "$f"
  if git diff --quiet -- "$f"; then
    echo "INVALID (sed changed nothing): $f $m"; fail=1
  else
    "$PY" -m pytest -q -x -p no:cacheprovider tests >/dev/null 2>&1; rc=$?
    if [ "$rc" -eq 1 ]; then echo "killed:   $f $m"
    elif [ "$rc" -eq 0 ]; then echo "SURVIVED: $f $m"; fail=1
    else echo "INVALID (pytest exit $rc, mutant did not run): $f $m"; fail=1
    fi
  fi
  restore
done
[ "$fail" -eq 0 ] && echo "mutate: all ${#MUTATIONS[@]} mutations killed"
exit "$fail"
