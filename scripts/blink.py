#!/usr/bin/env python3
"""Seven Seconds: simulate a 7-second recruiter skim of a resume.

Deterministic on purpose: the same resume always gives the same skim, so the
recruiter persona can only talk about what this script says she retained.

Usage:
  python3 scripts/blink.py RESUME.(txt|md|pdf) [--seconds 7] [--no-wait]
                           [--out skim.json] [--heatmap]
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

WORDS_PER_SECOND = 5          # skim rate: fixations land on ~5 words a second
SECTION_NAMES = {
    "education", "experience", "work experience", "projects", "skills",
    "summary", "profile", "leadership", "activities", "awards",
    "technical skills", "professional experience", "certifications",
}
ROLE_WORDS = re.compile(
    r"\b(intern|internship|engineer|developer|assistant|analyst|scientist|"
    r"designer|manager|lead|founder|researcher|candidate|consultant)\b", re.I)
METRIC = re.compile(r"(\$\s?\d[\d,.]*[kKmM]?|\d[\d,.]*\s?%|\b\d{1,3}(?:,\d{3})+\b|\b\d{3,}\b|\b\d+x\b)")
YEAR = re.compile(r"^(19|20)\d{2}$")
TECH = re.compile(
    r"\b(python|java|javascript|typescript|react|node(\.js)?|sql|postgresql|"
    r"aws|gcp|azure|docker|kubernetes|go|rust|c\+\+|swift|kotlin|pytorch|"
    r"tensorflow|git|linux|firebase|figma|excel)\b", re.I)


class InputError(Exception):
    pass


def read_resume(path: Path) -> str:
    if not path.exists():
        raise InputError(f"File not found: {path}")
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # pragma: no cover
            raise InputError("Reading a PDF needs the pypdf package: pip install pypdf") from exc
        text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise InputError("The resume is empty. Paste the text or attach a PDF with selectable text.")
    return text


def is_heading(line: str) -> bool:
    bare = line.strip().strip(":").strip()
    if bare.lower() in SECTION_NAMES:
        return True
    return False


def metrics_in(text: str):
    return [m.group(0).strip() for m in METRIC.finditer(text) if not YEAR.match(m.group(0).strip())]


def analyze(text: str, seconds: float = 7.0):
    raw_lines = [l.rstrip() for l in text.splitlines()]
    lines = [l.strip() for l in raw_lines if l.strip()]
    if not lines:
        raise InputError("The resume is empty.")

    section = "header"
    info = []
    for i, line in enumerate(lines):
        heading = is_heading(line)
        if heading:
            section = line.strip().strip(":").lower()
        words = line.split()
        score = 1.0 / (1 + 0.25 * i)                 # top of the page gets the eyes
        if i == 0:
            score += 0.6                              # name
        if i == 1:
            score += 0.4                              # headline
        if heading:
            score += 0.5                              # eyes jump to section labels
        if metrics_in(line):
            score += 0.3
        if len(words) <= 10:
            score += 0.2                              # short lines are scannable
        if len(words) > 20:
            score -= 0.3                              # dense paragraphs get skipped
        cap = len(words) if heading else min(len(words), 8 if i < 2 else 5)   # F-pattern: line starts
        info.append({"line": i + 1, "text": line, "section": section,
                     "heading": heading, "score": round(score, 3), "cap": cap,
                     "words": words, "seen_n": 0})

    budget = int(round(seconds * WORDS_PER_SECOND))
    remaining = budget
    for item in sorted(info, key=lambda x: (-x["score"], x["line"])):
        if remaining <= 0:
            break
        take = min(item["cap"], remaining)
        item["seen_n"] = take
        remaining -= take

    retained = []
    for item in info:
        if item["seen_n"]:
            seen = " ".join(item["words"][: item["seen_n"]])
            item["seen"] = seen
            retained.append({"line": item["line"], "section": item["section"],
                             "seen": seen, "full": item["seen_n"] >= len(item["words"])})
        else:
            item["seen"] = ""

    # Signals a recruiter needs: what role, proof of impact, relevant skills.
    signals = []
    for item in info:
        if item["heading"]:
            continue
        seen = item["seen"].lower()
        role = ROLE_WORDS.search(item["text"])
        if role and item["section"] in ("header", "experience", "work experience",
                                         "professional experience", "summary", "profile"):
            signals.append({"type": "role", "token": role.group(0), "line": item["line"],
                            "retained": role.group(0).lower() in seen.split() or
                            role.group(0).lower() in seen})
        for m in metrics_in(item["text"]):
            signals.append({"type": "proof", "token": m, "line": item["line"],
                            "retained": m.lower() in seen})
        if item["section"] in ("skills", "technical skills") or item["line"] <= 2:
            techs = []
            for t in TECH.finditer(item["text"]):
                if t.group(0).lower() not in [x.lower() for x in techs]:
                    techs.append(t.group(0))
            for t in techs[:3]:
                signals.append({"type": "skill", "token": t, "line": item["line"],
                                "retained": t.lower() in seen})

    # One skill counts once: retained if she caught it anywhere.
    merged, seen_skill = [], {}
    for sig in signals:
        if sig["type"] != "skill":
            merged.append(sig)
            continue
        key = sig["token"].lower()
        if key in seen_skill:
            seen_skill[key]["retained"] = seen_skill[key]["retained"] or sig["retained"]
        else:
            seen_skill[key] = sig
            merged.append(sig)
    signals = merged

    got = {s["type"] for s in signals if s["retained"]}
    verdict = "keep" if {"role", "proof"} <= got else "toss"
    missed = [s for s in signals if not s["retained"]]

    # Fix candidates with an impact score; the persona must pick the top 3 in order.
    fixes = []
    headline_role = any(s["type"] == "role" and s["line"] <= 2 and s["retained"] for s in signals)
    if not headline_role:
        fixes.append({"id": "headline-role", "impact": 5.0,
                      "fix": "Put the role you want on the line right under your name."})
    exp_heading = next((x for x in info if x["heading"] and "experience" in x["section"]), None)
    if exp_heading and not exp_heading["seen_n"]:
        fixes.append({"id": "experience-up", "impact": 4.0,
                      "fix": "Move Experience above Education so it lands in the first glance."})
    for s in missed:
        if s["type"] == "proof":
            fixes.append({"id": f"front-metric-{s['line']}",
                          "impact": round(3.0 + 1.0 / s["line"], 3),
                          "fix": f"Start line {s['line']} with the number '{s['token']}' instead of burying it."})
    dense = [x for x in info if len(x["words"]) > 20]
    if dense:
        fixes.append({"id": "split-dense", "impact": round(2.0 + 0.5 * min(len(dense), 3), 3),
                      "fix": f"Break {len(dense)} long paragraph line(s) into short bullets of 12 words or fewer."})
    if any(s["type"] == "skill" for s in missed) and not any(
            s["type"] == "skill" and s["retained"] for s in signals):
        fixes.append({"id": "skills-headline", "impact": 2.0,
                      "fix": "Name your top 3 skills in the headline."})
    fixes.sort(key=lambda f: (-f["impact"], f["id"]))

    total = len(signals)
    kept = sum(1 for s in signals if s["retained"])
    return {
        "seconds": seconds,
        "word_budget": budget,
        "words_seen": budget - remaining,
        "total_words": sum(len(x["words"]) for x in info),
        "retained": retained,
        "signals": signals,
        "missed": [{"type": s["type"], "token": s["token"], "line": s["line"]} for s in missed],
        "memory_score": {"retained": kept, "total": total,
                         "percent": round(100 * kept / total) if total else 0},
        "verdict": verdict,
        "verdict_rule": "keep only if she retained both a target role and a proof number",
        "fix_candidates": fixes,
        "heatmap": [{"line": x["line"], "level": heat(x), "text": x["text"]} for x in info],
    }


def heat(item):
    if not item["seen_n"]:
        return 0
    frac = item["seen_n"] / max(1, len(item["words"]))
    return 3 if frac >= 0.99 else (2 if frac >= 0.4 else 1)


def render_heatmap(result) -> str:
    marks = {0: "   ", 1: "░░ ", 2: "▓▓ ", 3: "██ "}
    return "\n".join(marks[h["level"]] + h["text"] for h in result["heatmap"])


def countdown(seconds: float, wait: bool) -> float:
    start = time.monotonic()
    n = int(round(seconds))
    for i in range(n, 0, -1):
        print(f"  ⏱  {i}...", file=sys.stderr, flush=True)
        if wait:
            time.sleep(1)
    print("  ⏱  Time. She looks away.", file=sys.stderr, flush=True)
    return round(time.monotonic() - start, 2)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("resume")
    ap.add_argument("--seconds", type=float, default=7.0)
    ap.add_argument("--no-wait", action="store_true", help="skip the real-time countdown (tests)")
    ap.add_argument("--out", help="write the skim JSON here")
    ap.add_argument("--heatmap", action="store_true", help="print the attention heatmap")
    args = ap.parse_args(argv)
    if not 1 <= args.seconds <= 60:
        print("--seconds must be between 1 and 60", file=sys.stderr)
        return 2
    try:
        text = read_resume(Path(args.resume))
        result = analyze(text, args.seconds)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    result["countdown_elapsed"] = countdown(args.seconds, not args.no_wait)
    out = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
    else:
        print(out)
    if args.heatmap:
        print(render_heatmap(result), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
