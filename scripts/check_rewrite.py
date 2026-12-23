#!/usr/bin/env python3
"""Check that a rewritten resume invents nothing: every number, role word,
skill and capitalized name in the rewrite must already be in the original.

Usage: python3 scripts/check_rewrite.py ORIGINAL REWRITTEN [--top 5]

Exit 0: no new facts (also lists which facts moved up into the top lines, and
        "Repeated:" notes for a number that moved up but is still on its old line).
Exit 1: lists every new number, role word, skill or name it found, and every
        proof number or skill from the original that the rewrite dropped
        (trim a repeat, never delete a fact).
Exit 2: bad input (missing or empty file).

Role words in the rewrite must already be in the original, so a headline can
only use a title the resume already has (a resume that says "Engineering"
can't be retitled "Engineer" here; the user can retitle it themselves).
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import blink  # noqa: E402

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
WORD_NUMBERS = {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
                "twelve", "fifteen", "twenty", "thirty", "fifty", "hundred", "hundreds", "thousand",
                "thousands", "million", "millions", "billion", "dozen", "dozens", "double", "doubled",
                "triple", "tripled", "twice", "half", "halved"}
# Capitalized words that carry no fact (sentence starts, connectors, section labels).
FREE_CAPS = {"i", "a", "an", "the", "and", "or", "for", "with", "to", "of", "in", "on", "at", "by",
             "from", "as", "my", "me", "who", "that", "this", "plus", "into", "over", "using", "via",
             "now", "also", "while", "after", "before", "than"}
TOKEN_SPLIT = re.compile(r"[\s,;:|/()\[\]{}\"“”‘’!?–—-]+")


class InputError(Exception):
    pass


def read(path: str) -> str:
    p = Path(path)
    if not p.exists():
        raise InputError(f"File not found: {p}")
    if p.suffix.lower() == ".pdf":
        text = blink.read_resume(p)
    else:
        text = p.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise InputError(f"{p} is empty.")
    return text


def tokens(text: str):
    out = []
    for t in TOKEN_SPLIT.split(text):
        t = t.strip(".'*•·")
        if t:
            out.append(t)
    return out


def numbers(text: str):
    return {n.replace(",", "").rstrip(".") for n in NUMBER.findall(text)}


def new_facts(original: str, rewritten: str):
    """List of (kind, token) found in the rewrite but not in the original."""
    orig_low = original.lower()
    orig_words = {t.lower() for t in tokens(original)}
    problems = []

    def flag(kind, tok):
        if (kind, tok) not in problems:
            problems.append((kind, tok))

    orig_nums = numbers(original)
    for m in NUMBER.finditer(rewritten):
        if m.group(0).replace(",", "").rstrip(".") not in orig_nums:
            flag("number", m.group(0).rstrip(".,"))
    for t in tokens(rewritten):
        if t.lower() in WORD_NUMBERS and t.lower() not in orig_words:
            flag("number", t)
    for m in blink.ROLE_WORDS.finditer(rewritten):
        if not blink._word_in(m.group(0), orig_low):
            flag("role word", m.group(0))
    for m in blink.TECH.finditer(rewritten):
        if not blink._word_in(m.group(0), orig_low):
            flag("skill", m.group(0))
    section_words = set(blink.SECTION_CORE) | set(blink.SECTION_MODIFIERS)
    for t in tokens(rewritten):
        if not t[0].isupper():
            continue
        low = t.lower()
        if low in orig_words or low in FREE_CAPS or low in section_words or any(c.isdigit() for c in t):
            continue
        if any(v.lower() == low for _, v in problems):      # already flagged as a number, role or skill
            continue
        flag("name or capitalized word", t)
    return problems


def facts_in(line: str):
    found = [m for m in blink.metrics_in(line)]
    found += [m.group(0) for m in blink.ROLE_WORDS.finditer(line)]
    found += [m.group(0) for m in blink.TECH.finditer(line)]
    return found


def moved_up(original: str, rewritten: str, top: int = 5):
    """Facts now in the rewrite's top lines that sat lower in the original."""
    o_lines = [l.strip() for l in original.splitlines() if l.strip()]
    r_lines = [l.strip() for l in rewritten.splitlines() if l.strip()]
    moves, done = [], set()
    for r_no, line in enumerate(r_lines[:top], 1):
        for fact in facts_in(line):
            key = fact.lower()
            if key in done:
                continue
            o_no = next((i for i, l in enumerate(o_lines, 1) if blink._word_in(fact, l)), None)
            if o_no and o_no > top:
                moves.append({"fact": fact, "was_line": o_no, "now_line": r_no})
                done.add(key)
    return moves


def dropped_facts(original: str, rewritten: str):
    """Proof numbers and skills in the original that appear nowhere in the rewrite."""
    o_lines = [l.strip() for l in original.splitlines() if l.strip()]
    r_low, r_nums = rewritten.lower(), numbers(rewritten)
    out, done = [], set()
    for no, line in enumerate(o_lines, 1):
        for m in blink.metrics_in(line):
            digits = numbers(m)
            if m.lower() not in done and digits and not digits <= r_nums:
                out.append({"kind": "number", "fact": m, "was_line": no})
                done.add(m.lower())
        for t in blink.TECH.finditer(line):
            tok = t.group(0)
            if tok.lower() not in done and not blink._word_in(tok, r_low):
                out.append({"kind": "skill", "fact": tok, "was_line": no})
                done.add(tok.lower())
    return out


def repeated_numbers(moves, rewritten: str, top: int = 5):
    """Numbers that moved into the top lines and still sit on a line below them."""
    r_lines = [l.strip() for l in rewritten.splitlines() if l.strip()]
    out = []
    for m in moves:
        if not blink.METRIC.fullmatch(m["fact"]):
            continue                    # titles and skills may stay in their entry / Skills section
        again = next((i for i, l in enumerate(r_lines, 1)
                      if i > top and m["fact"].lower() in [x.lower() for x in blink.metrics_in(l)]), None)
        if again:
            out.append({"fact": m["fact"], "now_line": m["now_line"], "also_line": again})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("original")
    ap.add_argument("rewritten")
    ap.add_argument("--top", type=int, default=5, help="how many top lines count as the skim zone (default 5)")
    args = ap.parse_args(argv)
    if args.top < 1:
        print("error: --top must be 1 or more", file=sys.stderr)
        return 2
    try:
        original, rewritten = read(args.original), read(args.rewritten)
    except (InputError, blink.InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    problems = new_facts(original, rewritten)
    moves = moved_up(original, rewritten, args.top)
    dropped = dropped_facts(original, rewritten)
    for m in moves:
        print(f"Moved up: '{m['fact']}' (was line {m['was_line']}, now line {m['now_line']})")
    for r in repeated_numbers(moves, rewritten, args.top):
        print(f"Repeated: '{r['fact']}' is on line {r['now_line']} and still on line {r['also_line']}; "
              f"trim it from line {r['also_line']} so it shows once (keep the rest of that line).")
    if problems or dropped:
        for kind, tok in problems:
            print(f"FAIL: new {kind} '{tok}' is not in the original resume")
        for d in dropped:
            print(f"FAIL: dropped {d['kind']} '{d['fact']}' (was line {d['was_line']}); "
                  "trim a repeat, but never delete a fact")
        if problems:
            print(f"FAIL: {len(problems)} invented fact(s). Use only what the resume already says.")
        if dropped:
            print(f"FAIL: {len(dropped)} dropped fact(s). Put them back.")
        return 1
    print("PASS: no new numbers, role words, skills or names; every fact was already in the resume.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
