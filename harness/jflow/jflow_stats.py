"""jflow status --stats: how well the jobs ran without a person, counted from the ledger alone.

Called by jflow.py. Jobs that are closed, stopped or have left through an exit are counted; a job
still running is listed as open and left out of the totals. Review numbers come first.
"""
import datetime
import statistics

USER_COMMANDS = ("paused", "resumed", "rebase", "feedback", "scope.changed")
ENDS = ("job.closed", "job.stopped", "pr.opened", "exported", "vault.pushed")


def when(line):
    try:
        return datetime.datetime.strptime(line["t"], "%Y-%m-%dT%H:%M:%SZ")
    except (KeyError, ValueError, TypeError):
        return None


def minutes(start, end):
    a, b = when(start), when(end)
    return round((b - a).total_seconds() / 60, 1) if a and b and b >= a else None


def first(lines, kind, **match):
    for line in lines:
        if line["kind"] == kind and all(line.get(k) == v for k, v in match.items()):
            return line
    return None


def measure(own):
    """The numbers of one job, from its ledger lines in order."""
    added = first(own, "job.added") or {}
    reviews = [line for line in own if line["kind"] == "review.done"]
    rounds, first_ok, high = {}, {}, {"work": 0, "test": 0, "plan": 0, "unknown": 0}
    for line in reviews:
        step = line.get("step")
        rounds[step] = rounds.get(step, 0) + 1
        first_ok.setdefault(step, line.get("verdict") == "approve")
        if line.get("verdict") == "changes":
            targets = ["plan"] if step == "plan-review" else (line.get("targets") or ["unknown"])
            count = line.get("high")
            for target in targets:  # without a count, one changes verdict is at least one High point
                high[target if target in high else "unknown"] += count if isinstance(count, int) and len(targets) == 1 else 1
    asked = [line for line in own if line["kind"] == "question" and line.get("to") == "user"]
    answers = [line for line in own if line["kind"] == "answer"]
    by_user = [line for line in answers if line.get("from") == "user"]
    end = next((line for line in own if line["kind"] in ENDS), None)
    closed = first(own, "job.closed")
    commands = sum(1 for line in own if line["kind"] in USER_COMMANDS) + len(by_user) \
        + (1 if closed and closed.get("reason") == "cancelled" else 0)
    stopped = sum(1 for line in own if line["kind"] == "job.stopped")
    # A vault export has left only once its push is recorded.
    left = any(line["kind"] == "pr.opened" or (line["kind"] == "exported" and "vault" not in line)
               or line["kind"] == "vault.pushed" for line in own) \
        or bool(closed and closed.get("reason") in ("done", "plan only", "merged"))
    waited = [minutes(q, a) for q in asked for a in by_user if a.get("n") == q.get("n")]
    steps = {}
    for step, result in (("plan", ("submitted", {"step": "plan"})), ("work", ("submitted", {"step": "work"})),
                         ("plan-review", ("review.done", {"step": "plan-review"})),
                         ("work-review", ("review.done", {"step": "work-review"}))):
        start, done = first(own, "step.started", step=step), None
        for line in own:  # the last result line of the step: fixes and later rounds count in
            if line["kind"] == result[0] and all(line.get(k) == v for k, v in result[1].items()):
                done = line
        if start and done and minutes(start, done) is not None:
            steps[step] = minutes(start, done)
    verify = {}
    for line in own:
        if line["kind"] == "verified":
            verify[line.get("status")] = verify.get(line.get("status"), 0) + 1
    return {
        "flow": added.get("flow", "?"), "type": added.get("type", "?"),
        "state": (f"closed ({closed.get('reason')})" if closed else "stopped" if own[-1]["kind"] == "job.stopped"
                  else "PR open" if first(own, "pr.opened") else "open"),
        "counted": bool(end), "rounds": rounds, "first_ok": first_ok, "high": high,
        "alone": left and not commands and not stopped, "left": left,
        "questions": len(asked), "stopped": stopped, "commands": commands,
        "assumed": sum(1 for line in answers if line.get("from") == "chief"),
        "submit_failed": sum(1 for line in own if line["kind"] == "submit.failed"),
        "restarts": sum(1 for line in own if line["kind"] == "session.restarted"),
        "returned": sum(1 for line in own if line["kind"] == "plan.returned"),
        "objections": sum(1 for line in own if line["kind"] == "question" and line.get("to") == "test"),
        "total": minutes(first(own, "job.added"), end) if end else None, "steps": steps,
        "waited": sum(w for w in waited if w is not None),
        "exit_failed": sum(1 for line in own if line["kind"] == "exit.failed"), "verify": verify,
        "ci_failed": sum(1 for line in own if line["kind"] == "ci" and line.get("result") == "fail"),
        "ci_reruns": sum(1 for line in own if line["kind"] == "ci.rerun"),
        "ci_fixes": sum(1 for line in own if line["kind"] == "ci.fix"),
        "feedback": sum(1 for line in own if line["kind"] == "feedback"),
        "comments": sum(line.get("comments") or 0 for line in own if line["kind"] == "feedback"),
        "pushes": sum(1 for line in own if line["kind"] == "pr.updated"),
    }


def share(part, whole):
    return f"{part}/{whole}" + (f" ({round(100 * part / whole)}%)" if whole else "")


def middle(values):
    values = [v for v in values if v is not None]
    return f"{statistics.median(values):g}" if values else "-"


def table(title, groups, out):
    """One row of review and involvement numbers per group (a flow, or a flow and type)."""
    out.append(f"\n{title}")
    out.append(f"  {'group':<22}{'jobs':>5}{'plan 1st ok':>13}{'work 1st ok':>13}{'plan rounds':>12}"
               f"{'work rounds':>12}{'no person':>11}{'minutes':>9}")
    for name, jobs in sorted(groups.items()):
        plan = [j for j in jobs if "plan-review" in j["rounds"]]
        work = [j for j in jobs if "work-review" in j["rounds"]]
        out.append(f"  {name:<22}{len(jobs):>5}"
                   f"{share(sum(j['first_ok']['plan-review'] for j in plan), len(plan)):>13}"
                   f"{share(sum(j['first_ok']['work-review'] for j in work), len(work)):>13}"
                   f"{middle([j['rounds']['plan-review'] for j in plan]):>12}"
                   f"{middle([j['rounds']['work-review'] for j in work]):>12}"
                   f"{share(sum(j['alone'] for j in jobs), len(jobs)):>11}{middle([j['total'] for j in jobs]):>9}")


def report(lines, bad, only=None):
    names = [line["job"] for line in lines if line["kind"] == "job.added"]
    names = [name for n, name in enumerate(names) if name not in names[:n] and only in (None, name)]
    jobs = {name: measure([line for line in lines if line["job"] == name]) for name in names}
    done = [j for j in jobs.values() if j["counted"]]
    total = lambda key: sum(j[key] for j in done)  # noqa: E731
    out = [f"jobs: {len(jobs)} in the ledger, {len(done)} counted, {len(jobs) - len(done)} still open"]
    by_flow, by_type = {}, {}
    for job in done:
        by_flow.setdefault(job["flow"], []).append(job)
        by_type.setdefault(f"{job['flow']} / {job['type']}", []).append(job)
    if done:
        table("Reviews by flow (1st ok: approved in round 1; rounds, minutes: median)", by_flow, out)
        table("Reviews by flow and type", by_type, out)
        high = {key: sum(j["high"][key] for j in done) for key in ("plan", "work", "test", "unknown")}
        out.append("\nReview rounds that asked for changes, by who had to fix: "
                   + ", ".join(f"{key} {value}" for key, value in high.items()))
        out.append(f"\nPeople: {share(sum(j['alone'] for j in done), len(done))} jobs reached their exit with no "
                   f"person after registration; questions to the user {total('questions')}, stops at a limit "
                   f"{total('stopped')}, user commands on the way {total('commands')}, minutes waiting for "
                   f"answers {total('waited'):g}")
        out.append(f"Assumed by chief: {total('assumed')} answers")
        out.append(f"Wasted loops: failed submits {total('submit_failed')}, restarts {total('restarts')}, "
                   f"returns to the plan {total('returned')}, objections to tests {total('objections')}")
        steps = {step: middle([j["steps"].get(step) for j in done])
                 for step in ("plan", "plan-review", "work", "work-review")}
        out.append("Minutes (median): whole job " + middle([j["total"] for j in done]) + "; "
                   + ", ".join(f"{step} {value}" for step, value in steps.items()))
        verify = {}
        for job in done:
            for key, value in job["verify"].items():
                verify[key] = verify.get(key, 0) + value
        out.append(f"Gates: failed submits {total('submit_failed')}, failed exits {total('exit_failed')}; verify "
                   + (", ".join(f"{key} {value}" for key, value in sorted(verify.items(), key=str)) or "-")
                   + " (a push the hook refused is not in the ledger)")
        out.append(f"After the pull request: CI failures {total('ci_failed')}, reruns {total('ci_reruns')}, CI fixes "
                   f"{total('ci_fixes')}, feedback {total('feedback')} ({total('comments')} comments), pushes again "
                   f"{total('pushes')}")
    out.append("\nJobs:")
    for name, job in jobs.items():
        rounds = ", ".join(f"{step} {count}" for step, count in job["rounds"].items()) or "no review yet"
        out.append(f"  {name}: {job['flow']}/{job['type']}, {job['state']}, {rounds}, "
                   + (f"{job['total']:g} min" if job["total"] is not None else "running"))
    if bad:
        out.append(f"\n{bad} ledger line(s) could not be read")
    return "\n".join(out)
