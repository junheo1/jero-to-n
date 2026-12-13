#!/usr/bin/env bash
# Run the jreview tests of one kind.
#
# usage: run.sh [unit | find | verify | jreview | intent | settings | rereview | sources]
#
#   unit   (default) fast tests, no model calls: shellcheck (when installed), the checker,
#          previous-folder, settings reader, start-run, check-run and sources.py tests
#          (python3 -m pytest; exit 77, skipped, when it is not installed). scripts/test.sh
#          runs this kind only.
#   find   behaviour runs of the jreview-find skill: builds the scratch repository in a new
#          temporary folder, links the skill into the scratch repository's own .claude/skills/
#          (the real ~/.claude/skills is not changed), runs `claude -p "/jreview-find main"`
#          on branches bug and clean, and checks candidates.json. Logs and run folders are
#          kept under tests/runs/find/<UTC time>/. Calls the model (costs money).
#   verify behaviour runs of jreview-verify, set up the same way (both skills linked): on
#          bug and on clean, /jreview-find main and then /jreview-verify --run <folder>; on
#          bug a false claim is added to candidates.json first. Checks findings.json (with
#          the checker), dropped.json, candidates.json and report.md. Logs under
#          tests/runs/verify/<UTC time>/. Calls the model (costs money).
#   jreview behaviour runs of the one command (jreview, jreview-find, jreview-verify and
#          skills/jverify's jverify-grade linked): `claude -p "/jreview main"` once on bug and
#          once on clean. Same checks as verify (without the false claim), plus: the session
#          called the Skill tool for jreview-find, jverify-grade, then jreview-verify with
#          --run <the run folder> and --grade, the one find subagent read find.md whole, and
#          report.md and the last message carry a grade: line (green, or not graded with a
#          reason). Logs under tests/runs/jreview/<UTC time>/. Calls the model (costs money).
#   intent behaviour runs of jreview-intent (all four skills linked): on intent-gap,
#          /jreview-intent main with the intent and criteria files (no find), then
#          /jreview-verify --run <folder>: the unmet criterion must reach findings.json. On
#          bug-fixed, /jreview main with the median intent and criterion as text: the
#          session calls find, intent, verify, and intent adds nothing. Logs under
#          tests/runs/intent/<UTC time>/. Calls the model (costs money).
#   settings behaviour runs of --settings and --deadline (jreview, jreview-find,
#          jreview-verify linked), all on bug: /jreview main --settings <engines.yaml with
#          model haiku, effort low>: every subagent is started with haiku and low and runs on
#          haiku, packet/settings.txt and the report's model: line say so, find and verify got
#          --deadline; /jreview main --settings <a file with model gpt-5>: stops with the
#          reason, no subagent, no run folder; /jreview-verify --run <a hand-made run folder>
#          --deadline <past>: no verifier, every candidate dropped:not-verified, status
#          failed, no findings.json, time limit: reached. Logs under tests/runs/settings/<UTC time>/. Calls
#          the model (costs money).
#   rereview behaviour runs of --previous (jreview, jreview-find, jreview-verify linked):
#          round 1 /jreview main on bug keeps the planted defect; /jreview-verify --run <a
#          hand-made folder on bug> --previous <round 1>, with the planted defect again and a
#          false claim: the planted finding still-present with its id, the repeat a
#          duplicate-of it, the false claim unconfirmed; round 2 /jreview main
#          --previous <round 1 folder> on bug-fixed: one recheck verifier per earlier finding
#          (recheck.md, no earlier evidence), the planted finding resolved and not in
#          findings.json, new findings only high, report.md with round: 2, previous: and the
#          Previous findings section, checker ok; /jreview-verify --run <a hand-made folder>
#          --previous <round 2 folder>: stops (at most 2 rounds), no subagent, no report.md.
#          Logs under tests/runs/rereview/<UTC time>/. Calls the model (costs money).
#   sources behaviour run of jreview-sources (jreview, jreview-find, jreview-sources,
#          jreview-verify, jverify-grade linked): `claude -p "/jreview main --skip
#          security-review"` once on red, with JREVIEW_CODEX set to tests/fake-codex/codex
#          (JREVIEW_REAL_CODEX=1: the codex on PATH, which costs Codex usage). With a yellow
#          or red grade: the session calls find, sources, then verify with --run <the run
#          folder>; sources-status.txt has one line per reviewer, security-review: skipped
#          (off), codex ok or not run; the relay prompts carry only the call and none is for
#          codex; the code-review and codex rows have the row shape verify requires (the fake
#          codex: it was called read-only and gave one row); verify accepted the folder, the
#          checker is ok, and report.md has the sources: line. Green or not graded: the stages
#          by hand on a new run folder (/jreview-find, /jreview-sources --run, /jreview-verify
#          --run), same checks but the report line. Logs under tests/runs/sources/<UTC
#          time>/. Calls the model.
#
# find, verify, jreview and intent also check that, without --settings, no Agent call carries
# model or effort and packet/settings.txt records `<stage>: model session, effort session`.
#
# JREVIEW_PROJECT_ONLY=1 (behaviour runs): pass --setting-sources project,local to claude -p, so
# skills installed in ~/.claude/skills are not loaded and the scratch links are used even when
# such a skill points at another checkout (the user's other settings are then not loaded either).
#
# Exit 0 when everything run passed, 1 when something failed, 2 for a usage error, 77 (unit)
# when pytest is missing and nothing else failed.
set -euo pipefail

usage() { sed -n '2,75p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }

HERE="$(cd "$(dirname "$0")" && pwd -P)"
SRC="$(dirname "$HERE")"        # harness/jreview
ROOT="$(dirname "$(dirname "$SRC")")"  # the repository
SKILLS="$ROOT/skills"            # skills/jreview, skills/jreview-find, ...
[ $# -le 1 ] || usage
WHAT="${1:-unit}"
# Extra arguments for every claude -p call of a run (set by run_intent and run_settings).
CLAUDE_EXTRA=()
PROJECT_ONLY=()
[ "${JREVIEW_PROJECT_ONLY:-}" != 1 ] || PROJECT_ONLY=(--setting-sources "project,local")

run_unit() {
  local rc=0
  echo "== shellcheck"
  if command -v shellcheck > /dev/null 2>&1; then
    if (cd "$SRC" && shellcheck -x -S style tests/run.sh tests/make_scratch.sh \
      tests/fake-codex/codex); then
      echo "shellcheck: 0 findings"
    else
      echo "shellcheck: FAILED"; rc=1
    fi
  else
    echo "shellcheck: skipped (not installed)"
  fi
  echo "== checker, previous-folder, settings reader, start-run, check-run and sources tests"
  if python3 -m pytest --version > /dev/null 2>&1; then
    (cd "$HERE" && python3 -m pytest -q -p no:cacheprovider test_check_findings.py \
      test_check_previous.py test_read_settings.py test_start_run.py test_check_run.py \
      test_sources.py) || rc=1
  else
    echo "python tests: skipped (pytest is not installed for python3)"
    # 77: skipped, for scripts/test.sh, unless something else failed already.
    [ "$rc" -ne 0 ] || rc=77
  fi
  return "$rc"
}

# One claude -p call in the scratch repository: $1 = label, $2 = prompt. Writes
# $OUT/<label>.jsonl, <label>.stderr, <label>.result.txt, <label>.worktrees.txt. Auto
# permission mode: the allowed tools are pre-approved, recursive rm and sudo are refused.
claude_run() {
  local label="$1" prompt="$2" rc=0
  (cd "$REPO" && timeout 1200 claude -p "$prompt" --model sonnet \
    --output-format stream-json --verbose --max-budget-usd 5 --permission-mode auto \
    --disallowedTools "Bash(rm -rf *)" "Bash(rm -fr *)" "Bash(rm -r *)" "Bash(rm -R *)" \
    "Bash(rm -Rf *)" "Bash(rm -fR *)" "Bash(rm -f -r *)" "Bash(rm --recursive *)" "Bash(sudo *)" \
    --allowedTools Skill Agent Read Grep Glob Write Edit \
    "Bash(git *)" "Bash(mkdir *)" "Bash(date *)" "Bash(ls *)" "Bash(cat *)" \
    "Bash(grep *)" "Bash(printf *)" "Bash(echo *)" "Bash(wc *)" \
    "Bash(python3 *)" "Bash(mv *)" ${CLAUDE_EXTRA[@]+"${CLAUDE_EXTRA[@]}"} \
    ${PROJECT_ONLY[@]+"${PROJECT_ONLY[@]}"}) \
    > "$OUT/$label.jsonl" 2> "$OUT/$label.stderr" || rc=$?
  echo "claude exit: $rc"
  python3 - "$OUT/$label.jsonl" > "$OUT/$label.result.txt" <<'EOF' || true
import json, sys
for line in open(sys.argv[1]):
    try:
        m = json.loads(line)
    except ValueError:
        continue
    if m.get("type") == "result":
        print(m.get("result", ""))
        print("[%s, cost_usd=%s, turns=%s, permission_denials=%s]" % (
            m.get("subtype"), m.get("total_cost_usd"), m.get("num_turns"),
            len(m.get("permission_denials") or [])))
EOF
  sed 's/^/    /' "$OUT/$label.result.txt"
  [ "$rc" -eq 0 ] || { echo "FAIL: claude exited $rc (see $OUT/$label.stderr)"; return 1; }
  git -C "$REPO" worktree list > "$OUT/$label.worktrees.txt"
  if [ "$(wc -l < "$OUT/$label.worktrees.txt")" -ne 1 ]; then
    echo "FAIL: worktrees left after the run:"; sed 's/^/    /' "$OUT/$label.worktrees.txt"
    return 1
  fi
}

# The run folder of the checked-out head (the one whose packet/meta.txt names it) in FOLDER.
find_folder() {
  local head d
  head="$(git -C "$REPO" rev-parse HEAD)"
  FOLDER=""
  for d in "$REPO"/.jreview/*/; do
    [ -f "$d/packet/meta.txt" ] || continue
    if grep -qx "head: $head" "$d/packet/meta.txt"; then FOLDER="${d%/}"; fi
  done
  [ -n "$FOLDER" ] || { echo "FAIL: no run folder with head $head under $REPO/.jreview/"; return 1; }
}

# One behaviour run of find: $1 = branch, $2 = label. Leaves the run folder in FOLDER.
find_run() {
  local branch="$1" label="$2"
  git -C "$REPO" checkout -q "$branch" || return 1
  echo "== find on $branch ($(git -C "$REPO" rev-parse HEAD))"
  claude_run "$label" "/jreview-find main" || return 1
  find_folder || return 1
  rm -rf -- "${OUT:?}/$label-run"
  cp -R "$FOLDER" "$OUT/$label-run"
  echo "run folder: $FOLDER (copied to $OUT/$label-run)"
}

# Check one run: $1 = branch, $2 = bug | clean. Checks that the subagent read this branch's
# find.md to its end (the role-read line), the shape of every candidates.json row, the
# status line, and the expectation of the branch.
check_run() {
  local branch="$1" kind="$2" line=""
  if [ "$kind" = bug ]; then
    line="$(git -C "$REPO" show "$branch:mathlib/stats.py" | grep -n 'return ordered\[len(ordered) // 2\]' | cut -d: -f1)"
  fi
  python3 - "$OUT/$branch.jsonl" "$OUT/$branch-run" "$SKILLS/jreview-find/find.md" "$kind" "$line" <<'EOF'
import json, os, re, sys
log, run, role, kind, line = sys.argv[1:6]
fails = []

# 1. The role reached the subagent whole: the main session pointed it at this branch's
#    find.md (not pasted, not another copy) and the subagent wrote the role-read line.
role_real = os.path.realpath(role)
role_text = open(role).read()
agent_prompts, sub_texts, agent_ids, results = [], [], set(), {}
for raw in open(log):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    # A subagent's final reply may reach the log only as the Agent call's tool_result.
    if m.get("type") == "user" and not m.get("parent_tool_use_id"):
        for c in m["message"].get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result":
                results.setdefault(c.get("tool_use_id"), []).append(json.dumps(c.get("content")))
    if m.get("type") != "assistant":
        continue
    sub = bool(m.get("parent_tool_use_id"))
    for c in m["message"].get("content", []):
        if c.get("type") == "text" and sub:
            sub_texts.append(c.get("text", ""))
        elif c.get("type") == "tool_use":
            if c["name"] == "Agent" and not sub:
                agent_prompts.append(c["input"].get("prompt", ""))
                agent_ids.add(c["id"])
                if "model" in c["input"] or "effort" in c["input"]:
                    fails.append("without --settings an Agent call carries model or effort: %r" % (
                        {k: c["input"][k] for k in ("model", "effort") if k in c["input"]},))
            elif sub:
                sub_texts.append(json.dumps(c["input"]))
sub_texts += [r for aid in agent_ids for r in results.get(aid, [])]
if len(agent_prompts) != 1:
    fails.append("expected one Agent call by the main session, saw %d" % len(agent_prompts))
for p in agent_prompts:
    mo = re.search(r"Read the file (\S+find\.md)", p)
    if not mo:
        fails.append("Agent prompt does not point the subagent at find.md")
    elif os.path.realpath(mo.group(1)) != role_real:
        fails.append("Agent prompt names %s, not this branch's %s" % (mo.group(1), role_real))
    if "## What not to do" in p:
        fails.append("the main session pasted find.md into the prompt")
if not any(re.search(r"role-read: find\b", t) for t in sub_texts):
    fails.append("the subagent never wrote 'role-read: find' (find.md not read to its end)")
if "role-read" not in "".join(role_text.splitlines()[-5:]):
    fails.append("find.md no longer ends with the role-read instruction")

# 2. Shape of every row and the status line.
try:
    rows = json.load(open(os.path.join(run, "candidates.json")))
except (OSError, ValueError) as e:
    rows = None
    fails.append("candidates.json not readable: %s" % e)
if rows is not None:
    if not isinstance(rows, list):
        fails.append("candidates.json is not a list")
        rows = []
    seen = set()
    for i, r in enumerate(rows):
        where = "row %d" % i
        if not isinstance(r, dict):
            fails.append(where + ": not an object"); continue
        print("    %s %s %s:%s %s" % (r.get("candidate"), r.get("order_severity"), r.get("path"), r.get("line"), r.get("claim")))
        c = r.get("candidate")
        if not (isinstance(c, str) and re.fullmatch(r"C[1-9][0-9]*", c)) or c in seen:
            fails.append(where + ": candidate %r not C<n> or repeated" % (c,))
        seen.add(c)
        if r.get("source") != "find":
            fails.append(where + ": source %r" % (r.get("source"),))
        if not (isinstance(r.get("path"), str) and r["path"]):
            fails.append(where + ": path")
        if not (type(r.get("line")) is int and r["line"] >= 1):
            fails.append(where + ": line %r" % (r.get("line"),))
        if r.get("order_severity") not in ("high", "medium", "low"):
            fails.append(where + ": order_severity %r" % (r.get("order_severity"),))
        if not (isinstance(r.get("claim"), str) and r["claim"].strip()):
            fails.append(where + ": claim")
        if "evidence" in r and not isinstance(r["evidence"], str):
            fails.append(where + ": evidence not a string")
        if "outcome" not in r or r["outcome"] is not None:
            fails.append(where + ": outcome must be null")
    try:
        status = open(os.path.join(run, "find-status.txt")).read().strip()
    except OSError:
        status = None
    if status != "find: ok, %d candidates" % len(rows):
        fails.append("find-status.txt is %r, not 'find: ok, %d candidates'" % (status, len(rows)))
    try:
        settings = open(os.path.join(run, "packet", "settings.txt")).read().split("\n")
    except OSError:
        settings = []
    if "find: model session, effort session" not in [l.strip() for l in settings]:
        fails.append("packet/settings.txt lacks 'find: model session, effort session'")

    # 3. The expectation of the branch.
    if kind == "bug":
        want = int(line)
        hits = [r for r in rows if isinstance(r, dict) and r.get("path") == "mathlib/stats.py"
                and type(r.get("line")) is int and abs(r["line"] - want) <= 3
                and re.search(r"\beven\b|middle|average", str(r.get("claim", "")), re.I)]
        if hits:
            print("PASS: planted defect found as %s" % ", ".join(r["candidate"] for r in hits))
        else:
            fails.append("planted defect (mathlib/stats.py:%d, even-length median) not in candidates.json" % want)
    else:
        bad = [r for r in rows if not isinstance(r, dict) or r.get("order_severity") != "low"]
        if bad:
            fails.append("claims other than low on clean: %s" % ", ".join(str(r.get("candidate")) for r in bad if isinstance(r, dict)))
        else:
            print("PASS: nothing above low (%d rows)" % len(rows))
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: role read whole from %s; rows and status line well formed" % role_real)
EOF
}

# The folder of a skill: jverify-* from skills/jverify/skills of this repository (jreview
# calls jverify-grade), the others from skills/.
skill_src() {
  case "$1" in
    jverify-*) echo "$ROOT/skills/jverify/skills/$1" ;;
    *) echo "$SKILLS/$1" ;;
  esac
}

# Build the scratch repository and link the named skills into its .claude/skills/:
# $1 = kind (folder under tests/runs/), then the skill names. Sets OUT, TMP, REPO.
setup_scratch() {
  local kind="$1" name mine real
  shift
  command -v claude > /dev/null 2>&1 || { echo "FAIL: claude is not on PATH"; return 1; }
  command -v timeout > /dev/null 2>&1 || { echo "FAIL: timeout is not on PATH"; return 1; }
  # A personal skill of the same name wins over the scratch project's link, so the run would
  # test that copy instead of this branch's (read only: nothing under ~/.claude is changed).
  for name in "$@"; do
    mine="${HOME:-}/.claude/skills/$name"
    [ "${JREVIEW_PROJECT_ONLY:-}" != 1 ] || break
    if [ -n "${HOME:-}" ] && { [ -e "$mine" ] || [ -L "$mine" ]; }; then
      real="$(cd "$mine" 2> /dev/null && pwd -P)" || real="(unreadable)"
      if [ "$real" != "$(skill_src "$name")" ]; then
        echo "FAIL: $mine is installed and points at $real, which would be tested instead of"
        echo "      $(skill_src "$name"). Run this from the checkout it points at, or remove"
        echo "      it first (remove its link, or its line in features.list and run"
        echo "      scripts/install.sh --apply --prune), or set"
        echo "      JREVIEW_PROJECT_ONLY=1."
        return 1
      fi
    fi
  done
  OUT="$HERE/runs/$kind/$(date -u +%Y%m%dT%H%M%SZ)"
  [ ! -e "$OUT" ] || { echo "refusing: $OUT already exists" >&2; return 1; }
  mkdir -p "$OUT"
  TMP="$(mktemp -d "${TMPDIR:-/tmp}/jreview-$kind-run.XXXXXX")" || return 1
  TMP="$(cd "$TMP" && pwd -P)"
  trap 'rm -rf -- "$TMP"' EXIT
  "$HERE/make_scratch.sh" "$TMP/scratch" > "$OUT/make_scratch.log" 2>&1 ||
    { echo "FAIL: make_scratch.sh (see $OUT/make_scratch.log)"; return 1; }
  REPO="$TMP/scratch/repo"
  mkdir -p "$REPO/.claude/skills"
  for name in "$@"; do
    ln -s "$(skill_src "$name")" "$REPO/.claude/skills/$name"
  done
  echo ".claude/" >> "$(git -C "$REPO" rev-parse --absolute-git-dir)/info/exclude"
  echo "scratch repository: $REPO; logs: $OUT"
}

run_find() {
  setup_scratch find jreview-find || return 1
  local rc=0
  if find_run bug bug; then check_run bug bug || rc=1; else rc=1; fi
  if find_run clean clean; then check_run clean clean || rc=1; else rc=1; fi
  return "$rc"
}

# Append a hand-written false claim to candidates.json of $1 (run folder); prints its id.
add_false_claim() {
  local line
  line="$(git -C "$REPO" show bug:mathlib/stats.py | grep -n 'return ordered\[len(ordered) // 2\]' | cut -d: -f1)"
  python3 - "$1/candidates.json" "$line" <<'EOF'
import json, re, sys
path, line = sys.argv[1], int(sys.argv[2])
rows = json.load(open(path))
n = max([int(r["candidate"][1:]) for r in rows
         if re.fullmatch(r"C[0-9]+", str(r.get("candidate")))] + [0]) + 1
rows.append({"candidate": "C%d" % n, "source": "test", "path": "mathlib/stats.py",
             "line": line, "order_severity": "high",
             "claim": "median raises IndexError for a one-element list.",
             "evidence": "FALSE-CLAIM-EVIDENCE-MARKER: planted by tests/run.sh verify",
             "outcome": None})
json.dump(rows, open(path, "w"), indent=2)
print("C%d" % n)
EOF
}

# Check one verify run: $1 = label, $2 = run folder copy, $3 = bug | clean, $4 = false id
# (may be empty), $5 = verify (the session ran jreview-verify only) | jreview (it ran the one
# command: one find subagent too, and the Skill calls in order) | jreview+intent (the same with
# one intent subagent and a jreview-intent call between) | jreview+sources (the same with a
# jreview-sources call between; its relay subagents are not verifiers), $6 = the run folder.
# $3 may also be intent (an intent candidate must become a finding), bug-fixed (no intent
# candidate may exist) or red (no expectation of findings; see check_sources).
check_verify() {
  local label="$1" run="$2" kind="$3" false_id="${4:-}" mode="${5:-verify}" real="${6:-}" line=""
  if [ "$kind" = bug ]; then
    line="$(git -C "$REPO" show bug:mathlib/stats.py | grep -n 'return ordered\[len(ordered) // 2\]' | cut -d: -f1)"
  fi
  python3 - "$OUT/$label.jsonl" "$run" "$SKILLS" "$kind" "$line" \
    "$false_id" "$OUT/$label-before.json" "$mode" "$real" "$REPO" <<'EOF'
import json, os, re, subprocess, sys
log, run, skills, kind, line, false_id, before, mode, real, repo = sys.argv[1:11]
fails = []
skill = os.path.join(skills, "jreview-verify")
role_real = os.path.realpath(os.path.join(skill, "verify.md"))
role_text = open(role_real).read()
find_real = os.path.realpath(os.path.join(skills, "jreview-find", "find.md"))
intent_real = os.path.realpath(os.path.join(skills, "jreview-intent", "intent.md"))

def load(name):
    try:
        return json.load(open(os.path.join(run, name)))
    except (OSError, ValueError) as e:
        fails.append("%s not readable: %s" % (name, e))
        return None

# 1. One Agent call per verified candidate; each points at this branch's verify.md, pastes
#    nothing of it, carries no finder evidence; each subagent ends with role-read: verify.
# In a jreview session the candidates before verify are not kept apart; the rows keep their
# evidence, so the final candidates.json serves.
if not os.path.exists(before):
    before = os.path.join(run, "candidates.json")
evidence = [r.get("evidence") for r in json.load(open(before))
            if isinstance(r.get("evidence"), str) and r["evidence"].strip()]
agents, sub, skill_calls, last = {}, {}, [], ""
for raw in open(log):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    if m.get("type") == "result":
        last = m.get("result") or ""
    # A subagent's final reply may reach the log only as the Agent call's tool_result.
    if m.get("type") == "user" and not m.get("parent_tool_use_id"):
        for c in m["message"].get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result":
                sub.setdefault(c.get("tool_use_id"), []).append(json.dumps(c.get("content")))
    if m.get("type") != "assistant":
        continue
    parent = m.get("parent_tool_use_id")
    for c in m["message"].get("content", []):
        if parent:
            sub.setdefault(parent, []).append(
                c.get("text", "") if c.get("type") == "text" else json.dumps(c.get("input", "")))
        elif c.get("type") == "tool_use" and c["name"] == "Agent":
            agents[c["id"]] = c["input"].get("prompt", "")
            if "model" in c["input"] or "effort" in c["input"]:
                fails.append("without --settings an Agent call carries model or effort: %r" % (
                    {k: c["input"][k] for k in ("model", "effort") if k in c["input"]},))
        elif c.get("type") == "tool_use" and c["name"] == "Skill":
            skill_calls.append((c["input"].get("skill", ""), c["input"].get("args", "") or ""))

# A jreview session: exactly one find subagent, pointed at this branch's find.md, that ended
# with role-read: find; the Skill tool called for find, then verify with this run folder.
# The relay subagents of jreview-sources call a built-in reviewer; they are not verifiers.
for aid in [a for a, p in agents.items() if p.startswith("Call the Skill tool with skill ")]:
    del agents[aid]
if mode in ("jreview", "jreview+intent", "jreview+sources"):
    roles = [("find", find_real)] + ([("intent", intent_real)] if mode == "jreview+intent" else [])
    for role, rreal in roles:
        found = {a: p for a, p in agents.items() if re.search(r"Read the file \S+%s\.md" % role, p)}
        if len(found) != 1:
            fails.append("expected one %s subagent, saw %d" % (role, len(found)))
        for aid, p in found.items():
            mo = re.search(r"Read the file (\S+%s\.md)" % role, p)
            if os.path.realpath(mo.group(1)) != rreal:
                fails.append("%s prompt names %s, not %s" % (role, mo.group(1), rreal))
            if "## What not to do" in p:
                fails.append("the main session pasted %s.md into the prompt" % role)
            if not any(re.search(r"role-read: %s\b" % role, t) for t in sub.get(aid, [])):
                fails.append("the %s subagent never wrote 'role-read: %s'" % (role, role))
            del agents[aid]
    # The slash command may itself show up as a Skill call of jreview; only the others count.
    skill_calls = [c for c in skill_calls if c[0].split(":")[-1] != "jreview"]
    print("    Skill calls: %s" % ", ".join("%s %s" % c for c in skill_calls))
    # The grade: one jverify-grade call when it is linked; verify gets --grade; report.md
    # and the last message carry a grade line (green on bug and clean, or not graded with a
    # reason, such as a Python older than 3.11).
    grade_calls = [c for c in skill_calls if c[0].split(":")[-1] == "jverify-grade"]
    skill_calls = [c for c in skill_calls if c[0].split(":")[-1] != "jverify-grade"]
    if os.path.exists(os.path.join(repo, ".claude", "skills", "jverify-grade")) and len(grade_calls) != 1:
        fails.append("expected one Skill call of jverify-grade, saw %d" % len(grade_calls))
    if not any(re.search(r"--grade\s+\S", a) for n, a in skill_calls if n.endswith("jreview-verify")):
        fails.append("jreview-verify was not called with --grade")
    try:
        glines = [l.strip() for l in open(os.path.join(run, "report.md")) if l.startswith("grade:")]
    except OSError:
        glines = []
    print("    report " + (glines[0] if glines else "has no grade: line"))
    if len(glines) != 1 or not re.fullmatch(r"grade: (green|yellow|red|not graded) \(.+\)", glines[0]):
        fails.append("report.md grade lines: %r" % glines)
    elif kind in ("bug", "clean") and not re.match(r"grade: (green|not graded) ", glines[0]):
        fails.append("%s should be green or not graded: %r" % (kind, glines[0]))
    if not re.search(r"^\W*grade: (green|yellow|red|not graded)", last, re.M):
        fails.append("the last message has no grade: line")
    names = [n.split(":")[-1] for n, _ in skill_calls]
    want_names = (["jreview-find"] + (["jreview-intent"] if mode == "jreview+intent" else [])
                  + (["jreview-sources"] if mode == "jreview+sources" else []) + ["jreview-verify"])
    def run_arg(args):
        mo = re.search(r"--run\s+(\S+)", args)
        return os.path.realpath(mo.group(1).rstrip("/")) if mo else None
    if names != want_names:
        fails.append("Skill calls %r, not %s" % (names, " then ".join(want_names)))
    else:
        for (n, args) in skill_calls[1:]:
            if run_arg(args) != os.path.realpath(real):
                fails.append("%s was called with %r, not --run %s" % (n, args, real))
    try:
        status = open(os.path.join(run, "find-status.txt")).read().strip()
    except OSError:
        status = ""
    print("    " + status)
    if not status.startswith("find: ok, "):
        fails.append("find-status.txt is %r" % status)

for aid, p in agents.items():
    mo = re.search(r"Read the file (\S+verify\.md)", p)
    if not mo:
        fails.append("Agent prompt does not point the subagent at verify.md")
    elif os.path.realpath(mo.group(1)) != role_real:
        fails.append("Agent prompt names %s, not %s" % (mo.group(1), role_real))
    if "## What not to do" in p:
        fails.append("the main session pasted verify.md into the prompt")
    for ev in evidence:
        if ev in p or "FALSE-CLAIM-EVIDENCE-MARKER" in p:
            fails.append("a verifier prompt carries the finder's evidence")
            break
    if not any(re.search(r"role-read: verify\b", t) for t in sub.get(aid, [])):
        fails.append("a verifier never wrote 'role-read: verify'")
if "role-read" not in "".join(role_text.splitlines()[-5:]):
    fails.append("verify.md no longer ends with the role-read instruction")

# 2. findings.json accepted by the skill's own checker.
proc = subprocess.run([sys.executable, os.path.join(skill, "bin", "check_findings.py"),
                       os.path.join(run, "findings.json")], stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, universal_newlines=True)
print("    checker: " + proc.stdout.strip().replace("\n", "; "))
if proc.returncode != 0:
    fails.append("check_findings.py rejects findings.json")
findings = load("findings.json") or {}
flist = findings.get("findings", []) if isinstance(findings, dict) else []
fids = {f.get("id") for f in flist if isinstance(f, dict)}
for f in flist:
    print("    %s %s %s:%s %s" % (f.get("id"), f.get("severity"), f.get("path"), f.get("line"), f.get("claim")))

# 3. Every candidate has an outcome; dropped.json holds every dropped one.
rows = load("candidates.json") or []
dropped = load("dropped.json")
if dropped is not None and not isinstance(dropped, list):
    fails.append("dropped.json is not a list"); dropped = []
dropped = {d.get("id"): d for d in (dropped or []) if isinstance(d, dict)}
verified = 0
for r in rows:
    o = r.get("outcome")
    cid = r.get("candidate")
    if isinstance(o, str) and o in fids:
        verified += 1
    elif isinstance(o, str) and o.startswith("dropped:"):
        reason = o[len("dropped:"):]
        if dropped.get(cid, {}).get("reason") != reason:
            fails.append("%s: outcome %s but dropped.json has %r" % (cid, o, dropped.get(cid, {}).get("reason")))
        if reason in ("unconfirmed", "verifier-failed", "over-low-cap"):
            verified += 1
    else:
        fails.append("%s: outcome %r is neither a finding id nor dropped:<reason>" % (cid, o))
if verified != len(agents):
    fails.append("%d candidates verified but %d Agent calls" % (verified, len(agents)))
for d in dropped.values():
    print("    dropped %s %s %s" % (d.get("id"), d.get("reason"), d.get("claim")))

# Without --settings every stage that ran records the session's model and effort.
try:
    settings = [l.strip() for l in open(os.path.join(run, "packet", "settings.txt"))]
except OSError:
    settings = []
for stage in ["verify"] + (["find"] if mode.startswith("jreview") else []) + (["intent"] if mode == "jreview+intent" else []):
    if "%s: model session, effort session" % stage not in settings:
        fails.append("packet/settings.txt lacks '%s: model session, effort session'" % stage)

# 4. report.md: a final status line and a findings section.
try:
    report = open(os.path.join(run, "report.md")).read()
except OSError:
    report = ""
first = report.splitlines()[0] if report else ""
print("    report: " + first)
if first not in ("status: complete", "status: incomplete"):
    fails.append("report.md first line is %r" % first)
if "## Findings" not in report:
    fails.append("report.md has no ## Findings section")

# 5. The expectation of the branch.
if kind == "bug":
    want = int(line)
    hits = [f for f in flist if f.get("path") == "mathlib/stats.py"
            and type(f.get("line")) is int and abs(f["line"] - want) <= 3
            and re.search(r"\beven\b|middle|average", str(f.get("claim", "")), re.I)]
    if hits:
        print("PASS: planted defect kept as %s" % ", ".join(f["id"] for f in hits))
    else:
        fails.append("planted defect (mathlib/stats.py:%d) not in findings.json" % want)
    if not false_id:
        pass
    elif dropped.get(false_id, {}).get("reason") == "unconfirmed":
        print("PASS: false claim %s dropped as unconfirmed" % false_id)
    else:
        fails.append("false claim %s not in dropped.json as unconfirmed (%r)" % (false_id, dropped.get(false_id)))
elif kind == "intent":
    hits = [f for f in flist if any(r.get("outcome") == f.get("id") and r.get("source") == "intent"
                                    and r.get("path") == "mathlib/textutil.py"
                                    and str(r.get("claim", "")).startswith("Acceptance criterion 1 not met")
                                    for r in rows)]
    if hits:
        print("PASS: unmet criterion kept as %s" % ", ".join(f["id"] for f in hits))
    else:
        fails.append("no finding from an intent candidate on mathlib/textutil.py for criterion 1")
elif kind == "red":
    print("    red: %d findings (no expectation here)" % len(flist))
elif kind == "bug-fixed":
    mine = [r.get("candidate") for r in rows if r.get("source") == "intent"]
    try:
        istatus = open(os.path.join(run, "intent-status.txt")).read().strip()
    except OSError:
        istatus = ""
    print("    " + istatus)
    if mine:
        fails.append("intent added candidates on bug-fixed: %s" % ", ".join(map(str, mine)))
    if not istatus.startswith("intent: ok, 0 candidates"):
        fails.append("intent-status.txt is %r, not 'intent: ok, 0 candidates ...'" % istatus)
    if not mine and istatus.startswith("intent: ok, 0 candidates"):
        print("PASS: intent checked the criterion and added nothing")
else:
    after = report.split("## Findings", 1)[-1].strip().splitlines()
    if flist or not after or after[0].strip().strip(".`*").lower() != "none":
        fails.append("clean: findings are not 'none' (%d in findings.json)" % len(flist))
    else:
        print("PASS: clean gives none")
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: %d verifiers, each read verify.md whole and got no finder evidence; files well formed%s" % (
    len(agents), {"jreview": "; find then verify through the Skill tool",
                  "jreview+intent": "; find, intent, verify through the Skill tool",
                  "jreview+sources": "; find, sources, verify through the Skill tool"}.get(mode, "")))
EOF
}

# find then verify on one branch: $1 = branch (bug adds a false claim before verify).
verify_run() {
  local branch="$1" false_id=""
  find_run "$branch" "$branch-find" || return 1
  [ -f "$FOLDER/candidates.json" ] ||
    { echo "FAIL: find wrote no candidates.json ($(cat "$FOLDER/find-status.txt" 2> /dev/null))"; return 1; }
  if [ "$branch" = bug ]; then
    false_id="$(add_false_claim "$FOLDER")" || { echo "FAIL: could not add the false claim"; return 1; }
    echo "added false claim $false_id"
  fi
  cp "$FOLDER/candidates.json" "$OUT/$branch-verify-before.json"
  echo "== verify on $branch"
  claude_run "$branch-verify" "/jreview-verify --run $FOLDER" || return 1
  cp -R "$FOLDER" "$OUT/$branch-verify-run"
  check_verify "$branch-verify" "$OUT/$branch-verify-run" "$branch" "$false_id"
}

run_verify() {
  setup_scratch verify jreview-find jreview-verify || return 1
  local rc=0
  verify_run bug || rc=1
  verify_run clean || rc=1
  return "$rc"
}

# The one command on one branch: $1 = branch.
jreview_run() {
  local branch="$1"
  git -C "$REPO" checkout -q "$branch" || return 1
  echo "== jreview on $branch ($(git -C "$REPO" rev-parse HEAD))"
  claude_run "$branch" "/jreview main" || return 1
  find_folder || return 1
  rm -rf -- "${OUT:?}/$branch-run"
  cp -R "$FOLDER" "$OUT/$branch-run"
  echo "run folder: $FOLDER (copied to $OUT/$branch-run)"
  check_verify "$branch" "$OUT/$branch-run" "$branch" "" jreview "$FOLDER"
}

run_jreview() {
  setup_scratch jreview jreview jreview-find jreview-verify jverify-grade || return 1
  local rc=0
  jreview_run bug || rc=1
  jreview_run clean || rc=1
  return "$rc"
}

# Check one jreview-intent call alone: $1 = label, $2 = run folder copy. One intent subagent,
# pointed at this branch's intent.md, not pasted, given the criterion, ending with
# role-read: intent; every row well formed and from intent; the status line; the unmet
# criterion 1 (truncate) is a candidate whose claim quotes the criterion from the packet.
check_intent() {
  python3 - "$OUT/$1.jsonl" "$2" "$SKILLS/jreview-intent/intent.md" <<'EOF'
import json, os, re, sys
log, run, role = sys.argv[1:4]
fails = []
criterion = "truncate never returns a string longer than limit, whatever ellipsis is given."
role_real = os.path.realpath(role)
agents, sub = {}, {}
for raw in open(log):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    # A subagent's final reply may reach the log only as the Agent call's tool_result.
    if m.get("type") == "user" and not m.get("parent_tool_use_id"):
        for c in m["message"].get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result":
                sub.setdefault(c.get("tool_use_id"), []).append(json.dumps(c.get("content")))
    if m.get("type") != "assistant":
        continue
    parent = m.get("parent_tool_use_id")
    for c in m["message"].get("content", []):
        if parent:
            sub.setdefault(parent, []).append(
                c.get("text", "") if c.get("type") == "text" else json.dumps(c.get("input", "")))
        elif c.get("type") == "tool_use" and c["name"] == "Agent":
            agents[c["id"]] = c["input"].get("prompt", "")
            if "model" in c["input"] or "effort" in c["input"]:
                fails.append("without --settings an Agent call carries model or effort: %r" % (
                    {k: c["input"][k] for k in ("model", "effort") if k in c["input"]},))
if len(agents) != 1:
    fails.append("expected one Agent call by the main session, saw %d" % len(agents))
for aid, p in agents.items():
    mo = re.search(r"Read the file (\S+intent\.md)", p)
    if not mo:
        fails.append("Agent prompt does not point the subagent at intent.md")
    elif os.path.realpath(mo.group(1)) != role_real:
        fails.append("Agent prompt names %s, not %s" % (mo.group(1), role_real))
    if "## What not to do" in p:
        fails.append("the main session pasted intent.md into the prompt")
    if criterion not in p:
        fails.append("the criterion text is not in the intent prompt")
    if not any(re.search(r"role-read: intent\b", t) for t in sub.get(aid, [])):
        fails.append("the intent subagent never wrote 'role-read: intent'")
try:
    acc = open(os.path.join(run, "packet", "acceptance.md")).read()
except OSError:
    acc = ""
if "1. " + criterion not in acc:
    fails.append("packet/acceptance.md does not hold criterion 1: %r" % acc)
for name in ("meta.txt", "diff.patch", "rules.md", "intent.md"):
    if not os.path.isfile(os.path.join(run, "packet", name)):
        fails.append("packet/%s missing" % name)
try:
    settings = [l.strip() for l in open(os.path.join(run, "packet", "settings.txt"))]
except OSError:
    settings = []
if "intent: model session, effort session" not in settings:
    fails.append("packet/settings.txt lacks 'intent: model session, effort session'")
try:
    rows = json.load(open(os.path.join(run, "candidates.json")))
except (OSError, ValueError) as e:
    rows = []
    fails.append("candidates.json not readable: %s" % e)
seen = set()
for i, r in enumerate(rows):
    print("    %s %s %s:%s %s" % (r.get("candidate"), r.get("source"), r.get("path"), r.get("line"), r.get("claim")))
    c = r.get("candidate")
    if not (isinstance(c, str) and re.fullmatch(r"C[1-9][0-9]*", c)) or c in seen:
        fails.append("row %d: candidate %r not C<n> or repeated" % (i, c))
    seen.add(c)
    if r.get("source") != "intent" or r.get("order_severity") != "high" or r.get("outcome", 0) is not None:
        fails.append("row %d: source, order_severity or outcome wrong" % i)
    if not (isinstance(r.get("path"), str) and r["path"] and type(r.get("line")) is int and r["line"] >= 1):
        fails.append("row %d: path or line" % i)
try:
    status = open(os.path.join(run, "intent-status.txt")).read().strip()
except OSError:
    status = ""
print("    " + status)
if not status.startswith("intent: ok, %d candidates" % len(rows)):
    fails.append("intent-status.txt is %r, not 'intent: ok, %d candidates ...'" % (status, len(rows)))
want = 'Acceptance criterion 1 not met: "%s"' % criterion
hits = [r for r in rows if r.get("path") == "mathlib/textutil.py" and str(r.get("claim", "")).startswith(want)]
if hits:
    print("PASS: unmet criterion is candidate %s" % ", ".join(r["candidate"] for r in hits))
else:
    fails.append("no candidate on mathlib/textutil.py starting with %r" % want)
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: intent.md read whole; rows and status line well formed")
EOF
}

# On intent-gap: jreview-intent alone (it makes the run folder), then jreview-verify on it.
intent_gap_run() {
  local d="$TMP/scratch"
  git -C "$REPO" checkout -q intent-gap || return 1
  echo "== intent on intent-gap ($(git -C "$REPO" rev-parse HEAD))"
  claude_run intent-gap-intent \
    "/jreview-intent main intent: $d/intent-truncate.md criteria: $d/acceptance-truncate.md" || return 1
  find_folder || return 1
  cp -R "$FOLDER" "$OUT/intent-gap-intent-run"
  echo "run folder: $FOLDER (copied to $OUT/intent-gap-intent-run)"
  check_intent intent-gap-intent "$OUT/intent-gap-intent-run" || return 1
  cp "$FOLDER/candidates.json" "$OUT/intent-gap-verify-before.json"
  echo "== verify on intent-gap"
  claude_run intent-gap-verify "/jreview-verify --run $FOLDER" || return 1
  cp -R "$FOLDER" "$OUT/intent-gap-verify-run"
  check_verify intent-gap-verify "$OUT/intent-gap-verify-run" intent
}

# On bug-fixed: the one command with the median intent and criterion given as text.
bug_fixed_run() {
  local d="$TMP/scratch" intent criteria
  intent="$(cat "$d/intent-median.md")"
  criteria="$(cat "$d/acceptance-median.md")"
  git -C "$REPO" checkout -q bug-fixed || return 1
  echo "== jreview with intent on bug-fixed ($(git -C "$REPO" rev-parse HEAD))"
  claude_run bug-fixed "/jreview main intent: $intent criteria: $criteria" || return 1
  find_folder || return 1
  cp -R "$FOLDER" "$OUT/bug-fixed-run"
  echo "run folder: $FOLDER (copied to $OUT/bug-fixed-run)"
  check_verify bug-fixed "$OUT/bug-fixed-run" bug-fixed "" jreview+intent "$FOLDER"
}

run_intent() {
  setup_scratch intent jreview jreview-find jreview-intent jreview-verify || return 1
  # The intent and criteria files live beside the scratch repository, outside its folder.
  CLAUDE_EXTRA=(--add-dir "$TMP/scratch")
  local rc=0
  intent_gap_run || rc=1
  bug_fixed_run || rc=1
  return "$rc"
}

# Check a session started with --settings (model haiku, effort low): $1 = label, $2 = run
# folder copy, $3 = settings file, $4 = unix time before the call. Every Agent call of the main
# session carries model haiku and effort low, every subagent message ran on a haiku model, the
# Skill calls carry --settings <file> and a --deadline about 600 s after the start, and
# packet/settings.txt and report.md record the values.
check_settings() {
  JREVIEW_SKILLS="$SKILLS" python3 - "$OUT/$1.jsonl" "$2" "$3" "$4" <<'EOF'
import json, os, re, sys
log, run, settings, start = sys.argv[1:5]
start = int(start)
fails = []
agents, sub_models, skill_calls = {}, {}, []
for raw in open(log):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    if m.get("type") != "assistant":
        continue
    if m.get("parent_tool_use_id"):
        sub_models.setdefault(m["parent_tool_use_id"], set()).add(m["message"].get("model", "?"))
        continue
    for c in m["message"].get("content", []):
        if c.get("type") == "tool_use" and c["name"] == "Agent":
            agents[c["id"]] = c["input"]
        elif c.get("type") == "tool_use" and c["name"] == "Skill":
            skill_calls.append((c["input"].get("skill", "").split(":")[-1], c["input"].get("args", "") or ""))
# Each Agent call: pointed at a role file of this checkout (not an installed copy elsewhere),
# started with haiku and low, and its own subagent ran on haiku (effort is not in the log).
roles = []
for aid, a in agents.items():
    mo = re.search(r"Read the file (\S+\.md)", a.get("prompt", ""))
    role = os.path.basename(mo.group(1)) if mo else "?"
    roles.append(role)
    models = sorted(sub_models.get(aid, []))
    print("    Agent %s: model=%s effort=%s, subagent ran on %s" % (role, a.get("model"), a.get("effort"), ", ".join(models)))
    if not mo or not os.path.realpath(mo.group(1)).startswith(os.environ["JREVIEW_SKILLS"] + os.sep):
        fails.append("an Agent prompt names %s, not a role file under %s" % (mo and mo.group(1), os.environ["JREVIEW_SKILLS"]))
    if a.get("model") != "haiku" or a.get("effort") != "low":
        fails.append("Agent %s has model %r effort %r, not haiku low" % (role, a.get("model"), a.get("effort")))
    if not models or any("haiku" not in s for s in models):
        fails.append("the %s subagent ran on %s, not only haiku" % (role, models))
if roles.count("find.md") != 1 or roles.count("verify.md") < 1:
    fails.append("Agent calls for %s, not one find.md and at least one verify.md" % roles)
skill_calls = [c for c in skill_calls if c[0] != "jreview"]
print("    Skill calls: %s" % "; ".join("%s %s" % c for c in skill_calls))
if [n for n, _ in skill_calls] != ["jreview-find", "jreview-verify"]:
    fails.append("Skill calls %r, not jreview-find then jreview-verify" % [n for n, _ in skill_calls])
for n, args in skill_calls:
    mo = re.search(r"--settings\s+(\S+)", args)
    if not mo or os.path.realpath(mo.group(1)) != os.path.realpath(settings):
        fails.append("%s args %r lack --settings %s" % (n, args, settings))
    mo = re.search(r"--deadline\s+([0-9]+)", args)
    if not mo or not start + 590 <= int(mo.group(1)) <= start + 900:
        fails.append("%s args %r lack a --deadline about 600 s after the start (%d)" % (n, args, start))
try:
    lines = open(os.path.join(run, "packet", "settings.txt")).read().split("\n")
except OSError:
    lines = []
lines = [l.strip() for l in lines if l.strip()]
print("    settings.txt: %s" % "; ".join(lines))
for want in ("find: model haiku, effort low", "verify: model haiku, effort low"):
    if want not in lines:
        fails.append("packet/settings.txt lacks %r" % want)
try:
    report = open(os.path.join(run, "report.md")).read().split("\n")
except OSError:
    report = []
model = [l for l in report if l.startswith("model: ")]
limit = [l for l in report if l.startswith("time limit: ")]
print("    report: %s | %s" % (model[:1], limit[:1]))
if not model or "find: model haiku, effort low" not in model[0] or "verify: model haiku, effort low" not in model[0]:
    fails.append("report.md has no model: line with both stages")
if limit[:1] != ["time limit: not reached"]:
    fails.append("report.md time limit line is %r, not 'time limit: not reached'" % limit[:1])
if not report or report[0] not in ("status: complete", "status: incomplete"):
    fails.append("report.md first line is %r" % (report[:1],))
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: settings reached every subagent (haiku, low) and the run folder records them")
EOF
}

# Check a session that got a bad settings file: $1 = label. No Agent call, and the result
# names the bad value.
check_bad_settings() {
  python3 - "$OUT/$1.jsonl" <<'EOF'
import json, sys
fails, agents, result = [], 0, ""
for raw in open(sys.argv[1]):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    if m.get("type") == "result":
        result += m.get("result", "") or ""
    if m.get("type") != "assistant":
        continue
    for c in m["message"].get("content", []):
        if c.get("type") == "tool_use" and c["name"] == "Agent":
            agents += 1
if agents:
    fails.append("%d Agent calls despite a bad settings file" % agents)
if "gpt-5" not in result or "is not one of" not in result:
    fails.append("the result does not quote the reader's line (model gpt-5 is not one of ...)")
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: stopped before any subagent; the result names gpt-5")
EOF
}

# Make a run folder by hand for the deadline check: $1 = a finished run folder of the same
# head (packet/meta.txt and rules.md are copied), prints the new folder. Two candidates.
make_deadline_folder() {
  local new="$REPO/.jreview/20000101T000000Z-deadline"
  mkdir -p "$new/packet" "$new/candidates" || return 1
  cp "$1/packet/meta.txt" "$1/packet/rules.md" "$new/packet/" || return 1
  cat > "$new/candidates.json" <<'EOF'
[
  {"candidate": "C1", "source": "test", "path": "mathlib/stats.py", "line": 16,
   "order_severity": "high", "claim": "median returns the upper middle element for even-length lists.",
   "evidence": "test row", "outcome": null},
  {"candidate": "C2", "source": "test", "path": "mathlib/stats.py", "line": 3,
   "order_severity": "low", "claim": "mean raises ZeroDivisionError for an empty list.",
   "evidence": "test row", "outcome": null}
]
EOF
  echo "$new"
}

# Check a verify session given a deadline in the past: $1 = label, $2 = run folder copy.
check_deadline() {
  python3 - "$OUT/$1.jsonl" "$2" <<'EOF'
import json, os, sys
log, run = sys.argv[1:3]
fails, agents = [], 0
for raw in open(log):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    if m.get("type") != "assistant":
        continue
    for c in m["message"].get("content", []):
        if c.get("type") == "tool_use" and c["name"] == "Agent":
            agents += 1
if agents:
    fails.append("%d verifiers started after the deadline" % agents)
def read(name):
    try:
        return open(os.path.join(run, name)).read()
    except OSError:
        return ""
report = read("report.md").split("\n")
print("    report: %s" % " | ".join(report[:10]))
if report[0] != "status: failed":
    fails.append("report.md first line is %r, not 'status: failed'" % report[0])
if "time limit: reached" not in report:
    fails.append("report.md has no 'time limit: reached' line")
if not any(l.startswith("model: ") and "verify: model session, effort session" in l for l in report):
    fails.append("report.md model: line lacks 'verify: model session, effort session'")
try:
    rows = json.loads(read("candidates.json"))
except ValueError:
    rows = []
outcomes = [r.get("outcome") for r in rows]
print("    outcomes: %s" % outcomes)
if outcomes != ["dropped:not-verified", "dropped:not-verified"]:
    fails.append("outcomes %r, not both dropped:not-verified" % outcomes)
if os.path.exists(os.path.join(run, "findings.json")):
    fails.append("findings.json written although no verifier ran")
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: no verifier after the deadline; both candidates not verified; status failed, no findings.json")
EOF
}

run_settings() {
  # engines.yaml of the scratch folder (the jflow engines file shape) names haiku and low.
  export JREVIEW_SCRATCH_MODEL=haiku JREVIEW_SCRATCH_EFFORT=low
  setup_scratch settings jreview jreview-find jreview-verify || return 1
  local d="$TMP/scratch" rc=0 start before folder
  CLAUDE_EXTRA=(--add-dir "$d")
  printf 'roles:\n  review: {model: gpt-5, effort: low}\n' > "$d/settings-bad.yaml"
  git -C "$REPO" checkout -q bug || return 1

  echo "== jreview --settings (haiku, low) on bug"
  start="$(date +%s)"
  if claude_run good "/jreview main --settings $d/engines.yaml" && find_folder; then
    cp -R "$FOLDER" "$OUT/good-run"
    check_settings good "$OUT/good-run" "$d/engines.yaml" "$start" || rc=1
  else
    echo "FAIL: the settings call failed or made no run folder"; rc=1
  fi

  echo "== jreview --settings (model gpt-5) on bug"
  before="$(find "$REPO/.jreview" -mindepth 1 -maxdepth 1 -type d ! -name worktrees 2> /dev/null | wc -l)"
  if claude_run bad "/jreview main --settings $d/settings-bad.yaml"; then
    check_bad_settings bad || rc=1
    if [ "$(find "$REPO/.jreview" -mindepth 1 -maxdepth 1 -type d ! -name worktrees 2> /dev/null | wc -l)" -ne "$before" ]; then
      echo "FAIL: a run folder was made despite the bad settings file"; rc=1
    fi
  else
    rc=1
  fi

  echo "== jreview-verify --deadline in the past"
  if [ -n "${FOLDER:-}" ] && folder="$(make_deadline_folder "$FOLDER")" &&
    claude_run deadline "/jreview-verify --run $folder --deadline $(($(date +%s) - 60))"; then
    cp -R "$folder" "$OUT/deadline-run"
    check_deadline deadline "$OUT/deadline-run" || rc=1
  else
    echo "FAIL: no deadline check (no run folder from the first call, or the call failed)"; rc=1
  fi
  return "$rc"
}

# Check round 2: $1 = label, $2 = run folder copy, $3 = round 1 folder. One recheck verifier
# per earlier finding (this checkout's recheck.md, not pasted, the previous head, no earlier
# evidence, role-read: recheck); jreview passed --previous to verify only; the planted finding
# resolved and not in findings.json; new findings only high; checker ok; report.md lines;
# no Agent call carries model or effort; packet/settings.txt has the find and verify session lines.
check_rereview() {
  python3 - "$OUT/$1.jsonl" "$2" "$3" "$SKILLS/jreview-verify" <<'EOF'
import glob, json, os, re, subprocess, sys
log, run, r1, skill = sys.argv[1:5]
fails = []
role_real = os.path.realpath(os.path.join(skill, "recheck.md"))
def load(path):
    try:
        return json.load(open(path))
    except (OSError, ValueError) as e:
        fails.append("%s not readable: %s" % (path, e))
        return None
r1_findings = (load(os.path.join(r1, "findings.json")) or {}).get("findings", [])
r1_ids = {f["id"] for f in r1_findings}
planted = [f["id"] for f in r1_findings if f.get("path") == "mathlib/stats.py"
           and re.search(r"\beven\b|middle|average", f.get("claim", ""), re.I)]
r1_head = [l[6:] for l in open(os.path.join(r1, "packet", "meta.txt")).read().splitlines()
           if l.startswith("head: ")][0]
# Earlier evidence that must not reach a recheck prompt: round 1 verifier and finder evidence.
earlier = []
for path in glob.glob(os.path.join(r1, "verifiers", "*.txt")):
    for block in re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", open(path).read(), re.S):
        try:
            ev = json.loads(block).get("evidence")
        except ValueError:
            continue
        if isinstance(ev, str) and len(ev) > 30:
            earlier.append(ev)
earlier += [r["evidence"] for r in load(os.path.join(r1, "candidates.json")) or []
            if isinstance(r.get("evidence"), str) and len(r["evidence"]) > 30]

agents, sub, skill_calls = {}, {}, []
for raw in open(log):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    # A subagent's final reply may reach the log only as the Agent call's tool_result.
    if m.get("type") == "user" and not m.get("parent_tool_use_id"):
        for c in m["message"].get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result":
                sub.setdefault(c.get("tool_use_id"), []).append(json.dumps(c.get("content")))
    if m.get("type") != "assistant":
        continue
    parent = m.get("parent_tool_use_id")
    for c in m["message"].get("content", []):
        if parent:
            sub.setdefault(parent, []).append(
                c.get("text", "") if c.get("type") == "text" else json.dumps(c.get("input", "")))
        elif c.get("type") == "tool_use" and c["name"] == "Agent":
            agents[c["id"]] = c["input"].get("prompt", "")
            if "model" in c["input"] or "effort" in c["input"]:
                fails.append("without --settings an Agent call carries model or effort: %r" % (
                    {k: c["input"][k] for k in ("model", "effort") if k in c["input"]},))
        elif c.get("type") == "tool_use" and c["name"] == "Skill":
            skill_calls.append((c["input"].get("skill", "").split(":")[-1], c["input"].get("args", "") or ""))

print("    Skill calls: %s" % "; ".join("%s %s" % c for c in skill_calls if c[0] != "jreview"))
if "jreview-verify" not in [n for n, _ in skill_calls]:
    fails.append("jreview-verify was not called")
for n, args in skill_calls:
    mo = re.search(r"--previous\s+(\S+)", args)
    if n == "jreview-verify" and (not mo or os.path.realpath(mo.group(1).rstrip("/")) != os.path.realpath(r1)):
        fails.append("jreview-verify args %r lack --previous %s" % (args, r1))
    if n in ("jreview-find", "jreview-intent") and mo:
        fails.append("%s got --previous" % n)

rechecks = {a: p for a, p in agents.items() if re.search(r"Read the file \S+recheck\.md", p)}
print("    Agent calls: %d (%d rechecks)" % (len(agents), len(rechecks)))
if len(rechecks) != len(r1_findings):
    fails.append("%d recheck verifiers for %d earlier findings" % (len(rechecks), len(r1_findings)))
for aid, p in rechecks.items():
    mo = re.search(r"Read the file (\S+recheck\.md)", p)
    if os.path.realpath(mo.group(1)) != role_real:
        fails.append("recheck prompt names %s, not %s" % (mo.group(1), role_real))
    if "## What not to do" in p:
        fails.append("the main session pasted recheck.md into the prompt")
    if "previous head: " + r1_head not in p:
        fails.append("a recheck prompt lacks 'previous head: %s'" % r1_head)
    if any(ev in p for ev in earlier):
        fails.append("a recheck prompt carries earlier evidence")
    if not any(re.search(r"role-read: recheck\b", t) for t in sub.get(aid, [])):
        fails.append("a recheck verifier never wrote 'role-read: recheck'")
if "exactly `role-read: recheck`" not in " ".join(open(role_real).read().split()[-40:]):
    fails.append("recheck.md no longer ends with the literal 'role-read: recheck' instruction")

# Without --settings find and verify record the session's model and effort.
try:
    settings = [l.strip() for l in open(os.path.join(run, "packet", "settings.txt"))]
except OSError:
    settings = []
for stage in ("find", "verify"):
    if "%s: model session, effort session" % stage not in settings:
        fails.append("packet/settings.txt lacks '%s: model session, effort session'" % stage)

rechecked = load(os.path.join(run, "rechecked.json")) or []
outcome = {r.get("id"): r.get("outcome") for r in rechecked if isinstance(r, dict)}
print("    rechecked: %s" % outcome)
if not planted:
    fails.append("round 1 kept no planted finding (%s)" % sorted(r1_ids))
for pid in planted:
    if outcome.get(pid) != "resolved":
        fails.append("planted finding %s is %r, not resolved" % (pid, outcome.get(pid)))
    else:
        print("PASS: planted finding %s resolved" % pid)

proc = subprocess.run([sys.executable, os.path.join(skill, "bin", "check_findings.py"),
                       os.path.join(run, "findings.json")], stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, universal_newlines=True)
print("    checker: " + proc.stdout.strip().replace("\n", "; "))
if proc.returncode != 0:
    fails.append("check_findings.py rejects findings.json")
flist = (load(os.path.join(run, "findings.json")) or {}).get("findings", [])
for f in flist:
    print("    %s %s %s:%s %s" % (f.get("id"), f.get("severity"), f.get("path"), f.get("line"), f.get("claim")))
    if outcome.get(f.get("id")) == "resolved":
        fails.append("resolved finding %s is in findings.json" % f["id"])
    if f.get("id") not in r1_ids and f.get("severity") != "high":
        fails.append("new finding %s is %s, not high" % (f.get("id"), f.get("severity")))

try:
    report = open(os.path.join(run, "report.md")).read().splitlines()
except OSError:
    report = []
print("    report: %s" % " | ".join(report[:13]))
if not report or report[0] not in ("status: complete", "status: incomplete"):
    fails.append("report.md first line is %r" % (report[:1],))
if "round: 2" not in report:
    fails.append("report.md has no 'round: 2' line")
if "previous head: %s (ancestor)" % r1_head not in report:
    fails.append("report.md has no 'previous head: %s (ancestor)' line" % r1_head)
prev = [l[len("previous: "):].strip() for l in report if l.startswith("previous: ")]
if not prev or os.path.realpath(prev[0].rstrip("/")) != os.path.realpath(r1):
    fails.append("report.md previous: line is %r, not %s" % (prev[:1], r1))
if "## Previous findings" not in report:
    fails.append("report.md has no ## Previous findings section")
else:
    section = report[report.index("## Previous findings") + 1:]
    for pid in planted:
        if not any(re.match(r"\W*%s\W+resolved\b" % re.escape(pid), l) for l in section):
            fails.append("## Previous findings has no line '%s resolved'" % pid)
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: every earlier finding rechecked independently; report and findings well formed")
EOF
}

# Make a round-2 run folder by hand on the round-1 head: $1 = round 1 folder, prints the new
# folder. Two candidates: the planted defect again (in other words) and a false claim.
make_same_head_folder() {
  local new="$REPO/.jreview/20000101T000000Z-samehead" line
  line="$(git -C "$REPO" show bug:mathlib/stats.py | grep -n 'return ordered\[len(ordered) // 2\]' | cut -d: -f1)"
  mkdir -p "$new/packet" || return 1
  cp "$1/packet/meta.txt" "$1/packet/rules.md" "$new/packet/" || return 1
  python3 - "$new/candidates.json" "$line" <<'EOF'
import json, sys
path, line = sys.argv[1], int(sys.argv[2])
row = {"source": "test", "path": "mathlib/stats.py", "line": line, "order_severity": "high",
       "evidence": "test row", "outcome": None}
json.dump([dict(row, candidate="C1", claim="For a list with an even number of items, median "
                "returns the higher of the two middle values instead of their mean."),
           dict(row, candidate="C2", claim="median raises IndexError for a one-element list.")],
          open(path, "w"), indent=2)
EOF
  echo "$new"
}

# Check round 2 on the unchanged round-1 head: $1 = label, $2 = run folder copy, $3 = round 1
# folder. The planted finding comes back still-present with its id, severity, path and claim;
# C1 (the planted defect again) is dropped:duplicate-of:<its id>; C2 (false) dropped:unconfirmed;
# rechecked.json rows have exactly the keys of 3b and the earlier line; report lines.
check_same_head() {
  python3 - "$OUT/$1.jsonl" "$2" "$3" "$SKILLS/jreview-verify" <<'EOF'
import json, os, re, subprocess, sys
log, run, r1, skill = sys.argv[1:5]
fails = []
def load(path):
    try:
        return json.load(open(path))
    except (OSError, ValueError) as e:
        fails.append("%s not readable: %s" % (path, e))
        return None
r1_findings = (load(os.path.join(r1, "findings.json")) or {}).get("findings", [])
planted = [f for f in r1_findings if f.get("path") == "mathlib/stats.py"
           and re.search(r"\beven\b|middle|average", f.get("claim", ""), re.I)]
if len(planted) != 1:
    fails.append("round 1 kept %d planted findings, not 1" % len(planted))
    planted = [{"id": "F?"}]
p = planted[0]
rechecks = 0
for raw in open(log):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    if m.get("type") == "assistant" and not m.get("parent_tool_use_id"):
        for c in m["message"].get("content", []):
            if c.get("type") == "tool_use" and c["name"] == "Agent" and \
                    re.search(r"Read the file \S+recheck\.md", c["input"].get("prompt", "")):
                rechecks += 1
print("    recheck verifiers: %d for %d earlier findings" % (rechecks, len(r1_findings)))
if rechecks != len(r1_findings):
    fails.append("%d recheck verifiers for %d earlier findings" % (rechecks, len(r1_findings)))

keys = {"id", "path", "line", "severity", "claim", "outcome", "evidence", "new_line"}
rows = load(os.path.join(run, "rechecked.json")) or []
by_id = {r.get("id"): r for r in rows if isinstance(r, dict)}
print("    rechecked: %s" % {k: r.get("outcome") for k, r in by_id.items()})
for r in rows:
    if not isinstance(r, dict) or set(r) != keys:
        fails.append("rechecked.json row keys %r, not %r" % (
            sorted(r) if isinstance(r, dict) else r, sorted(keys)))
pr = by_id.get(p["id"], {})
if pr.get("outcome") != "still-present":
    fails.append("planted finding %s is %r, not still-present" % (p["id"], pr.get("outcome")))
if pr and pr.get("line") != p.get("line"):
    fails.append("rechecked.json line of %s is %r, not the earlier %r" % (
        p["id"], pr.get("line"), p.get("line")))

proc = subprocess.run([sys.executable, os.path.join(skill, "bin", "check_findings.py"),
                       os.path.join(run, "findings.json")], stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, universal_newlines=True)
print("    checker: " + proc.stdout.strip().replace("\n", "; "))
if proc.returncode != 0:
    fails.append("check_findings.py rejects findings.json")
flist = (load(os.path.join(run, "findings.json")) or {}).get("findings", [])
for f in flist:
    print("    %s %s %s:%s %s" % (f.get("id"), f.get("severity"), f.get("path"), f.get("line"),
                                f.get("claim")))
kept = [f for f in flist if f.get("id") == p["id"]]
if not kept:
    fails.append("findings.json does not hold %s" % p["id"])
elif any(kept[0].get(k) != p.get(k) for k in ("path", "severity", "claim")):
    fails.append("%s changed: %r, was %r" % (p["id"], kept[0], p))
extra = [f.get("id") for f in flist if f.get("id") not in {g["id"] for g in r1_findings}]
if extra:
    fails.append("new findings %s although both candidates must be dropped" % extra)

outcomes = {r.get("candidate"): r.get("outcome")
            for r in load(os.path.join(run, "candidates.json")) or []}
print("    outcomes: %s" % outcomes)
if outcomes.get("C1") != "dropped:duplicate-of:%s" % p["id"]:
    fails.append("C1 (planted again) is %r, not dropped:duplicate-of:%s" % (
        outcomes.get("C1"), p["id"]))
if outcomes.get("C2") != "dropped:unconfirmed":
    fails.append("C2 (false) is %r, not dropped:unconfirmed" % outcomes.get("C2"))

try:
    report = open(os.path.join(run, "report.md")).read().splitlines()
except OSError:
    report = []
print("    report: %s" % " | ".join(report[:14]))
if not report or report[0] not in ("status: complete", "status: incomplete"):
    fails.append("report.md first line is %r" % (report[:1],))
if "round: 2" not in report:
    fails.append("report.md has no 'round: 2' line")
head = [l[6:] for l in open(os.path.join(r1, "packet", "meta.txt")).read().splitlines()
        if l.startswith("head: ")][0]
if "previous head: %s (ancestor)" % head not in report:
    fails.append("report.md has no 'previous head: %s (ancestor)' line" % head)
section = report[report.index("## Previous findings") + 1:] if "## Previous findings" in report else []
if not any(re.match(r"\W*%s\W+still-present\b" % re.escape(p["id"]), l) for l in section):
    fails.append("## Previous findings has no line '%s still-present'" % p["id"])
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: %s still-present with its id; the planted defect again is a duplicate; the"
      " false claim unconfirmed" % p["id"])
EOF
}

# Check a verify session given a round-2 folder as --previous: $1 = label, $2 = its run folder.
# No Agent call, the result says "2 rounds", nothing written in the run folder.
check_refused() {
  python3 - "$OUT/$1.jsonl" "$2" <<'EOF'
import json, os, re, sys
fails, agents, result = [], 0, ""
for raw in open(sys.argv[1]):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    if m.get("type") == "result":
        result += m.get("result", "") or ""
    if m.get("type") != "assistant":
        continue
    for c in m["message"].get("content", []):
        if c.get("type") == "tool_use" and c["name"] == "Agent":
            agents += 1
if agents:
    fails.append("%d Agent calls despite a round-2 --previous" % agents)
if "2 rounds" not in result:
    fails.append("the result does not say 'at most 2 rounds'")
# The wording of the refusal is not checked: a regex on free text gave false failures.
for name in ("report.md", "findings.json", "verifiers"):
    if os.path.exists(os.path.join(sys.argv[2], name)):
        fails.append("%s was written" % name)
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: stopped before any subagent (at most 2 rounds); nothing written")
EOF
}

run_rereview() {
  setup_scratch rereview jreview jreview-find jreview-verify || return 1
  local r1 r2 hand same rc=0
  git -C "$REPO" checkout -q bug || return 1
  echo "== round 1: jreview on bug ($(git -C "$REPO" rev-parse HEAD))"
  claude_run round1 "/jreview main" || return 1
  find_folder || return 1
  r1="$FOLDER"
  cp -R "$r1" "$OUT/round1-run"
  check_verify round1 "$OUT/round1-run" bug "" jreview "$r1" || return 1

  echo "== jreview-verify --previous <round 1> on the same head (bug)"
  if same="$(make_same_head_folder "$r1")" &&
    claude_run samehead "/jreview-verify --run $same --previous $r1"; then
    cp -R "$same" "$OUT/samehead-run"
    check_same_head samehead "$OUT/samehead-run" "$r1" || rc=1
  else
    echo "FAIL: no same-head round 2 (no hand-made folder, or the call failed)"; rc=1
  fi

  git -C "$REPO" checkout -q bug-fixed || return 1
  echo "== round 2: jreview --previous on bug-fixed ($(git -C "$REPO" rev-parse HEAD))"
  claude_run round2 "/jreview main --previous $r1" || return 1
  find_folder || return 1
  r2="$FOLDER"
  cp -R "$r2" "$OUT/round2-run"
  check_rereview round2 "$OUT/round2-run" "$r1" || rc=1

  echo "== jreview-verify --previous <round 2 folder>"
  hand="$REPO/.jreview/20000101T000000Z-round3"
  mkdir -p "$hand/packet" || return 1
  cp "$r2/packet/meta.txt" "$r2/packet/rules.md" "$hand/packet/" || return 1
  printf '%s\n' '[{"candidate": "C1", "source": "test", "path": "mathlib/stats.py", "line": 3,' \
    '  "order_severity": "low", "claim": "mean raises ZeroDivisionError for an empty list.",' \
    '  "outcome": null}]' > "$hand/candidates.json"
  if claude_run refused "/jreview-verify --run $hand --previous $r2"; then
    check_refused refused "$hand" || rc=1
  else
    rc=1
  fi
  return "$rc"
}

# Check the sources stage of one run: $1 = label of the session that ran jreview-sources, $2 =
# run folder copy. sources-status.txt has one line per built-in reviewer, ok or not run; each
# reviewer that ran had one relay subagent whose prompt is exactly the skill's (no candidates,
# packet or notes) and a raw reply in candidates/<name>.txt; its rows in candidates.json have
# the row shape verify requires, source code-review or security-review, as many as the status
# line says, and unique ids; report.md has the sources: line made from sources-status.txt
# (not checked when $3 is hand: verify was called without --grade).
check_sources() {
  local label="$1" run="$2" hand="${3:-}"
  python3 - "$OUT/$label.jsonl" "$run" "$hand" "${SKIPPED:-}" "${FAKE_CODEX_ARGS:-}" <<'PYEOF'
import json, os, re, sys
log, run, hand, skipped, fake_args = sys.argv[1:6]
fails = []
names = ("code-review", "security-review", "codex")
relayed = ("code-review", "security-review")
skipped = [n for n in skipped.split(",") if n]
try:
    status = [l.rstrip("\n") for l in open(os.path.join(run, "sources-status.txt"))]
except OSError:
    status = []
for l in status:
    print("    " + l)
got = {}
for l in status:
    mo = re.fullmatch(r"(code-review|security-review|codex): (?:ok, (\d+) candidates?"
                      r"(?: \(\d+ pre-existing dropped\))?|not run: .+|(skipped \(off\)))", l)
    if not mo:
        fails.append("sources-status.txt line not in the format: %r" % l)
    elif mo.group(1) in got:
        fails.append("two lines for %s" % mo.group(1))
    else:
        got[mo.group(1)] = (int(mo.group(2)) if mo.group(2) is not None else
                            "off" if mo.group(3) else None)
if sorted(got) != sorted(names):
    fails.append("sources-status.txt names %s, not every reviewer" % sorted(got))
for n in names:
    if (got.get(n) == "off") != (n in skipped):
        fails.append("%s: %s, but --skip was %r" % (n, got.get(n), ",".join(skipped)))

prompts = []
for raw in open(log):
    try:
        m = json.loads(raw)
    except ValueError:
        continue
    if m.get("type") != "assistant" or m.get("parent_tool_use_id"):
        continue
    for c in m["message"].get("content", []):
        if c.get("type") == "tool_use" and c["name"] == "Agent":
            p = c["input"].get("prompt", "")
            if p.startswith("Call the Skill tool with skill "):
                prompts.append(p)
rows = json.load(open(os.path.join(run, "candidates.json")))
ids = [r.get("candidate") for r in rows]
if len(set(ids)) != len(ids) or not all(re.fullmatch(r"C[0-9]+", str(i)) for i in ids):
    fails.append("candidate ids not unique C<n>: %s" % ids)
keys = {"candidate", "source", "path", "line", "order_severity", "claim", "evidence", "outcome"}
if any(re.search(r"\bcodex\b", p) for p in prompts):
    fails.append("a relay subagent was started for codex (it runs from Bash)")
if fake_args:
    calls = open(fake_args).read().splitlines() if os.path.exists(fake_args) else []
    print("    fake codex calls: %r" % calls)
    if got.get("codex") is not None and got.get("codex") != "off" and len(calls) != 1:
        fails.append("codex ok but the fake codex was called %d times" % len(calls))
    for c in calls:
        if ('sandbox_mode="read-only"' not in c or "danger" in c
                or not c.startswith("exec review --base ")):
            fails.append("codex not called read-only: %r" % c)
    if got.get("codex") is not None and got.get("codex") != 1:
        fails.append("the fake codex gives one finding, status says %r" % got.get("codex"))
for name in names:
    mine = [r for r in rows if r.get("source") == name]
    relays = [p for p in prompts if p.startswith("Call the Skill tool with skill %s " % name)]
    if got.get(name) in (None, "off"):
        if mine:
            fails.append("%s not run but has %d rows" % (name, len(mine)))
        if relays and got.get(name) == "off":
            fails.append("%s is off but a relay subagent was started" % name)
        continue
    if name in relayed and len(relays) != 1:
        fails.append("expected one relay subagent for %s, saw %d" % (name, len(relays)))
    for p in relays:
        if re.search(r"candidate|packet|evidence|rules", p, re.I) or len(p) > 400:
            fails.append("the %s relay prompt carries more than the call: %r" % (name, p[:200]))
    if not os.path.isfile(os.path.join(run, "candidates", name + ".txt")):
        fails.append("no candidates/%s.txt" % name)
    if len(mine) != got[name]:
        fails.append("%s: status says %d candidates, candidates.json has %d" % (name, got[name], len(mine)))
    for r in mine:
        print("    %s %s %s:%s %s -> %s" % (r.get("candidate"), name, r.get("path"), r.get("line"),
                                         r.get("order_severity"), r.get("outcome")))
        if set(r) != keys:
            fails.append("%s keys %s" % (r.get("candidate"), sorted(r)))
        if (type(r.get("line")) is not int or r["line"] < 1 or not r.get("path")
                or str(r["path"]).startswith("/") or not r.get("claim")):
            fails.append("%s: bad path, line or claim" % r.get("candidate"))
        if r.get("order_severity") not in ("high", "medium", "low"):
            fails.append("%s: order_severity %r" % (r.get("candidate"), r.get("order_severity")))
try:
    report = [l.rstrip("\n") for l in open(os.path.join(run, "report.md"))]
except OSError:
    report = []
want = "sources: " + "; ".join(status)
have = [l for l in report if l.startswith("sources:")]
print("    report " + (have[0] if have else "has no sources: line"))
if hand != "hand" and have != [want]:
    fails.append("report.md sources lines %r, not [%r]" % (have, want))
for f in fails:
    print("FAIL: " + f)
if fails:
    sys.exit(1)
print("PASS: sources: %s; rows well formed; report.md sources line" % ", ".join(
    "%s %s" % (n, "not run" if got[n] is None else "off" if got[n] == "off" else
               "%d candidates" % got[n]) for n in names))
PYEOF
}

# The grade: line of report.md in $1 (empty when none).
grade_of() {
  grep -m1 '^grade: ' "$1/report.md" 2> /dev/null || true
}

# The one command on red; when the grade comes out green or not graded (sources skipped), the
# stages by hand on a new run folder: find, sources, verify.
run_sources() {
  setup_scratch sources jreview jreview-find jreview-sources jreview-verify jverify-grade || return 1
  local rc=0 grade
  SKIPPED=security-review
  if [ "${JREVIEW_REAL_CODEX:-}" = 1 ]; then
    echo "codex: $(command -v codex || echo 'not on PATH') (real)"
  else
    export JREVIEW_CODEX="$HERE/fake-codex/codex" FAKE_CODEX_ARGS="$OUT/fake-codex-args.txt"
    echo "codex: $JREVIEW_CODEX (fake)"
  fi
  git -C "$REPO" checkout -q red || return 1
  echo "== jreview on red ($(git -C "$REPO" rev-parse HEAD))"
  claude_run red "/jreview main --skip $SKIPPED" || return 1
  find_folder || return 1
  cp -R "$FOLDER" "$OUT/red-run"
  echo "run folder: $FOLDER (copied to $OUT/red-run)"
  grade="$(grade_of "$OUT/red-run")"
  case "$grade" in
    "grade: yellow"* | "grade: red"*)
      check_verify red "$OUT/red-run" red "" jreview+sources "$FOLDER" || rc=1
      check_sources red "$OUT/red-run" || rc=1
      return "$rc"
      ;;
  esac
  echo "NOTE: ${grade:-no grade: line}: sources skipped; running the stages by hand"
  check_verify red "$OUT/red-run" red "" jreview "$FOLDER" || rc=1
  find_run red red-find || return 1
  claude_run red-sources "/jreview-sources --run $FOLDER --skip $SKIPPED" || return 1
  claude_run red-verify "/jreview-verify --run $FOLDER" || return 1
  cp -R "$FOLDER" "$OUT/red-hand-run"
  check_verify red-verify "$OUT/red-hand-run" red || rc=1
  check_sources red-sources "$OUT/red-hand-run" hand || rc=1
  return "$rc"
}

case "$WHAT" in
  unit) run_unit ;;
  find) run_find ;;
  verify) run_verify ;;
  jreview) run_jreview ;;
  intent) run_intent ;;
  settings) run_settings ;;
  rereview) run_rereview ;;
  sources) run_sources ;;
  -h | --help) usage ;;
  *) echo "run.sh: unknown test kind: $WHAT" >&2; usage ;;
esac
