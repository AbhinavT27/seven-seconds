#!/usr/bin/env python3
"""Compare two skims (before and after a rewrite) and say what changed.

Usage: python3 scripts/compare.py BEFORE_SKIM.json AFTER_SKIM.json [--report PATH | --no-report]

Prints a before/after block: verdict, memory score, job match (when both
skims used --job), which signals now land, which fixes are cleared. Writes
compare-report.html next to the AFTER skim (the full after report with a
before/after section on top) and prints "Export: <path>" as the last line.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report  # noqa: E402

KIND = {"role": "role", "proof": "number", "skill": "skill", "job": "job keyword"}


def _load(path: str):
    p = Path(path)
    if not p.exists():
        raise ValueError(f"File not found: {p}")
    try:
        skim = json.loads(p.read_text(encoding="utf-8"))
        skim["verdict"], skim["memory_score"], skim["signals"], skim["fix_candidates"]
    except (ValueError, KeyError, TypeError):
        raise ValueError(f"{p} is not a skim JSON from blink.py --out")
    return skim


def _score(skim):
    m = skim["memory_score"]
    return f"{m['retained']} of {m['total']} ({m['percent']}%)"


def _fix_key(f):
    if "key" in f:
        return f["key"]
    if f["id"].startswith("front-metric-") and "token" in f:
        return f"metric:{f['token'].lower()}"
    return f["id"]


def _sig_key(s):
    return (s["type"], "".join(s["token"].lower().split()))


def _by_key(signals):
    """One entry per (type, token): the first retained occurrence, else the first one."""
    out = {}
    for s in signals:
        k = _sig_key(s)
        if k not in out or (s["retained"] and not out[k]["retained"]):
            out[k] = s
    return out


def diff(before, after):
    b_sigs = _by_key(before["signals"])
    a_sigs = _by_key(after["signals"])
    if before.get("job") and after.get("job"):
        for s in before["job"]["signals"]:
            b_sigs[("job", s["keyword"])] = s
        for s in after["job"]["signals"]:
            a_sigs[("job", s["keyword"])] = s

    def label(s):
        where = f"line {s['line']}" if s.get("line") else "not in resume"
        return f"{KIND.get(s['type'], s['type'])} '{s['token']}' ({where})"

    now_landing = [label(s) for k, s in a_sigs.items()
                   if s["retained"] and not (b_sigs.get(k) or {}).get("retained")]
    lost = [label(s) for k, s in a_sigs.items()
            if not s["retained"] and (b_sigs.get(k) or {}).get("retained")]
    # Counted once per fact: a number moved up and still on its old line is not "still missed".
    still_missed = [label(s) for s in _by_key(after["signals"]).values() if not s["retained"]]
    b_fix = {_fix_key(f): f for f in before["fix_candidates"]}
    a_fix = {_fix_key(f): f for f in after["fix_candidates"]}
    cleared = [f"{f['id']}: {f['fix']}" for k, f in b_fix.items() if k not in a_fix]
    new = [f"{f['id']}: {f['fix']}" for k, f in a_fix.items() if k not in b_fix]
    out = {
        "verdict": [before["verdict"], after["verdict"]],
        "memory": [_score(before), _score(after)],
        "now_landing": now_landing,
        "no_longer_landing": lost,
        "still_missed": still_missed,
        "fixes_cleared": cleared,
        "new_fixes": new,
    }
    if before.get("job_match") and after.get("job_match"):
        out["job"] = [f"{s['landed']} of {s['total']}" for s in (before["job_match"], after["job_match"])]
    return out


def render(cmp) -> str:
    def items(xs, empty="none"):
        return ", ".join(xs) if xs else empty
    lines = ["Before / after",
             f"  Verdict:        {cmp['verdict'][0].upper()} -> {cmp['verdict'][1].upper()}",
             f"  Memory score:   {cmp['memory'][0]} -> {cmp['memory'][1]}"]
    if cmp.get("job"):
        lines.append(f"  Job match:      {cmp['job'][0]} -> {cmp['job'][1]} keywords")
    lines.append(f"  Now landing:    {items(cmp['now_landing'])}")
    if cmp["no_longer_landing"]:
        lines.append(f"  No longer seen: {items(cmp['no_longer_landing'])}")
    lines.append(f"  Fixes cleared:  {items([c.split(':')[0] for c in cmp['fixes_cleared']])}")
    lines.append(f"  New fixes:      {items([c.split(':')[0] for c in cmp['new_fixes']])}")
    lines.append(f"  Still missed:   {items(cmp['still_missed'])}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before", help="skim JSON of the original resume")
    ap.add_argument("after", help="skim JSON of the rewritten resume")
    ap.add_argument("--report", help="where to write the HTML (default: compare-report.html next to AFTER)")
    ap.add_argument("--no-report", action="store_true", help="don't write the HTML report")
    ap.add_argument("--json", action="store_true", help="print the comparison as JSON instead of text")
    args = ap.parse_args(argv)
    try:
        before, after = _load(args.before), _load(args.after)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    cmp = diff(before, after)
    print(json.dumps(cmp, indent=2, ensure_ascii=False) if args.json else render(cmp))
    if not args.no_report:
        out = Path(args.report) if args.report else Path(args.after).with_name("compare-report.html")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report.build_report(after, source=f"{after.get('source') or Path(args.after).name} (after)",
                                           compare=cmp), encoding="utf-8")
        print(f"Export: {out}", file=sys.stderr if args.json else sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
