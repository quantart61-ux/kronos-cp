#!/usr/bin/env python3 -I
"""Compact T10 summary of one or more result files. Counts a task as PASS only when verdict == PASS;
API_ERROR / RUNNER_ERROR / EMPTY_REPLY-only tasks are listed separately (not a model result).
usage: report.py FILE.jsonl [FILE.jsonl ...]"""
import json
import os
import sys
import time

for path in sys.argv[1:]:
    try:
        mt = time.strftime("%FT%TZ", time.gmtime(os.path.getmtime(path)))
    except OSError:
        mt = "?"
    print(f"=== {path} (file modified {mt}, now {time.strftime('%FT%TZ', time.gmtime())})")
    n = ok = bad = 0
    try:
        lines = open(path).read().splitlines()
    except OSError as e:
        print("  cannot read:", e); continue
    for l in lines:
        r = json.loads(l)
        n += 1
        ok += r["verdict"] == "PASS"
        bad += r["verdict"] in ("API_ERROR", "RUNNER_ERROR")
        print(f"{r['task']} {r['arm']} {r['verdict']} start={r['start']} end={r['end']} ctx={r.get('context_bytes')}")
        for t in r["turns"]:
            u = t.get("usage", {})
            print(f"   t{t['n']} {t.get('patch')} build={t.get('build_rc')} task={t.get('task_rc')} suite={t.get('suite_rc')} "
                  f"tok={u.get('prompt_tokens')}/{u.get('completion_tokens')} {u.get('finish_reason')} retries={t.get('retries')} "
                  f"{(t.get('api_error') or t.get('detail') or '')[:110]}")
        if r.get("runner_error"):
            print("   runner_error:", r["runner_error"][:200])
    print(f"  tasks={n} PASS={ok} not_a_model_result={bad}")
