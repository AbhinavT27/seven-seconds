#!/usr/bin/env python3
"""Check the recruiter's verdict against the skim, so she can't "remember" more
than the 7 seconds allowed.

Usage: python3 scripts/validate_verdict.py skim.json verdict.json

verdict.json shape (the skill prints it at the end of every run):
{
  "verdict": "keep" | "toss",
  "retained_mentions": ["exact words she says she saw", ...],
  "missed": ["62%", "intern", ...],
  "fixes": ["headline-role", "split-dense", "front-metric-6"],
  "job_match": "3 of 8",              # required only when the skim used --job
  "job_fixes": ["job-top-tracking"]   # optional: top job fixes, in order
}
Works with skims from every version (resume, LinkedIn, with or without --job).
"""
import json
import sys


def check(skim, verdict):
    errors = []
    seen_text = " ".join(r["seen"] for r in skim["retained"]).lower()
    missed_tokens = {m["token"].lower() for m in skim["missed"]}

    if verdict.get("verdict") != skim["verdict"]:
        errors.append(f"verdict is {verdict.get('verdict')!r} but the skim rule gives {skim['verdict']!r}")

    mentions = verdict.get("retained_mentions") or []
    if not mentions:
        errors.append("no retained_mentions: the verdict must name what she actually saw")
    for m in mentions:
        if m.lower().strip() not in seen_text:
            errors.append(f"retained mention {m!r} is not in what she saw in {skim['seconds']}s")

    missed = verdict.get("missed") or []
    for m in missed:
        if m.lower() not in missed_tokens:
            errors.append(f"missed item {m!r} is not in the skim's missed list")
    if skim["missed"] and not missed:
        errors.append("the skim missed things that mattered but the verdict lists none")

    fixes = verdict.get("fixes") or []
    ranked = [f["id"] for f in skim["fix_candidates"]]
    want = min(3, len(ranked))
    if len(fixes) != want:
        errors.append(f"expected {want} fixes, got {len(fixes)}")
    if fixes != ranked[:want]:
        errors.append(f"fixes must be the top {want} by impact in order: {ranked[:want]}, got {fixes}")

    job = skim.get("job_match")
    if job:
        claimed = verdict.get("job_match")
        if claimed is None:
            errors.append("the skim used a job post, so the card must report job_match (\"x of y\")")
        else:
            if isinstance(claimed, dict):
                claimed = f"{claimed.get('landed')} of {claimed.get('total')}"
            if str(claimed).strip() != f"{job['landed']} of {job['total']}":
                errors.append(f"job_match is {claimed!r} but the skim gives '{job['landed']} of {job['total']}'")
        job_fixes = verdict.get("job_fixes") or []
        job_ranked = [f["id"] for f in skim["job"]["fix_candidates"]]
        if job_fixes and job_fixes != job_ranked[:len(job_fixes)]:
            errors.append(f"job_fixes must be the top job fixes in order: {job_ranked[:len(job_fixes)]}, got {job_fixes}")
    elif verdict.get("job_match") or verdict.get("job_fixes"):
        errors.append("the card reports a job match but the skim had no job post (run blink.py with --job)")
    return errors


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as fh:
            skim = json.load(fh)
        with open(argv[2], encoding="utf-8") as fh:
            verdict = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"error: couldn't read the JSON files ({exc.__class__.__name__}: {exc})", file=sys.stderr)
        return 2
    errors = check(skim, verdict)
    if errors:
        for e in errors:
            print("FAIL:", e)
        return 1
    print(f"PASS: verdict '{verdict['verdict']}', {len(verdict['retained_mentions'])} retained mentions, "
          f"{len(verdict.get('missed', []))} missed items, fixes in impact order")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
