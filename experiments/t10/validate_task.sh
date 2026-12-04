#!/usr/bin/env bash
# T10 task validity filter. For a fix commit C of the Tier 1 repo: the task is valid only if the tests
# added/changed by C FAIL on C's parent, PASS on C, and PASS on the parent with only C's code-dir changes. Read-only on Tier 1 (uses a temporary worktree).
# usage: validate_task.sh TIER1_DIR COMMIT
set -u
T1="$1"; C="$2"; HERE="$(cd "$(dirname "$0")" && pwd)"
W="$(mktemp -d)/wt"
cleanup() { git -C "$T1" worktree remove --force "$W" >/dev/null 2>&1; }
trap cleanup EXIT
tests=$(git -C "$T1" diff-tree --no-commit-id --name-only -r "$C" -- 'tests/*.py' | tr '\n' ' ')
[ -n "$tests" ] || { echo "$C INVALID: no python test file in the commit"; exit 3; }
run() {  # $1 = label, $2 = git rev of source, tests always taken from C; $3 = "code": also apply C's code-dir changes only
  git -C "$T1" worktree add -q --detach "$W" "$2" || return 9
  # every file C added or changed under tests/ (fixtures too), as bytes: a missing fixture must not make the parent "red"
  python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import run_task; run_task.overlay_tests(*sys.argv[2:])' \
    "$HERE" "$T1" "$C" "$W" || return 9
  if [ "${3:-}" = code ]; then
    python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import run_task; run_task.overlay_code(*sys.argv[2:])' \
      "$HERE" "$T1" "$C" "$W" || return 9
  fi
  ( cd "$W" && ln -s "$T1/.venv" .venv 2>/dev/null
    ./build.sh >/dev/null 2>&1 || exit 8   # a clean worktree has no build/*.so; tests call the real kernels
    .venv/bin/python -m pytest -q -x -p no:cacheprovider $tests >/dev/null 2>&1 ); rc=$?
  echo "$C $1 pytest_exit=$rc"
  git -C "$T1" worktree remove --force "$W"
  return $rc
}
run parent "$C^"; p=$?
run fix "$C"; f=$?
# solvable: parent + C's tests + C's changes in the editable dirs only must pass (else the task needs files the model may not edit)
run solvable "$C^" code; s=$?
if [ "$p" -eq 1 ] && [ "$f" -eq 0 ] && [ "$s" -eq 0 ]; then echo "$C VALID (red on parent, green on fix, solvable in the editable dirs) tests: $tests"
else echo "$C INVALID parent=$p fix=$f solvable=$s"; exit 1; fi
