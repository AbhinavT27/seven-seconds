#!/usr/bin/env python3
"""Seven Seconds: simulate a 7-second recruiter skim of a resume or LinkedIn profile.

Deterministic on purpose: the same text always gives the same skim, so the
recruiter persona can only talk about what this script says she retained.

Usage:
  python3 scripts/blink.py RESUME.(txt|md|pdf) [--seconds 7] [--no-wait]
                           [--out skim.json] [--heatmap] [--job JOB.txt]
                           [--mode resume|linkedin] [--report PATH | --no-report]

With --out, an HTML skim report is written next to the JSON
(skim.json -> skim-report.html) and its path is printed last on stderr as
"Export: <path>". Nothing is sent anywhere.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

WORDS_PER_SECOND = 5          # skim rate: fixations land on ~5 words a second
LINKEDIN_FOLD_CHARS = 260     # About text visible before "see more" on a phone
LINKEDIN_FOLD_LINES = 3       # ...or the first 3 line breaks, whichever comes first
LINKEDIN_FOLD_NOTE = (f"LinkedIn mode assumes only the first ~{LINKEDIN_FOLD_CHARS} characters "
                      f"(or first {LINKEDIN_FOLD_LINES} lines) of About show before 'see more' on a phone.")
JOB_MAX_KEYWORDS = 8

# Words that name a section on their own, mapped to a canonical section.
SECTION_CORE = {
    "experience": "experience", "experiences": "experience", "employment": "experience",
    "history": "experience", "internships": "experience",
    "education": "education", "coursework": "education", "courses": "education",
    "academics": "education",
    "summary": "summary", "profile": "summary", "objective": "summary", "about": "summary",
    "highlights": "summary", "qualifications": "summary", "overview": "summary",
    "projects": "projects", "project": "projects", "portfolio": "projects",
    "skills": "skills", "technologies": "skills", "tools": "skills", "competencies": "skills",
    "languages": "skills", "stack": "skills", "expertise": "skills",
    "leadership": "leadership", "activities": "activities", "involvement": "activities",
    "volunteering": "activities", "extracurriculars": "activities",
    "awards": "awards", "honors": "awards", "achievements": "awards",
    "accomplishments": "awards", "scholarships": "awards",
    "certifications": "certifications", "certificates": "certifications",
    "licenses": "certifications", "training": "certifications",
    "publications": "publications", "presentations": "publications", "patents": "publications",
    "research": "research", "interests": "interests", "hobbies": "interests",
    "references": "references", "contact": "contact",
}
# Words that only qualify a section name ("Relevant Experience", "Work History").
SECTION_MODIFIERS = {
    "work", "professional", "relevant", "technical", "related", "selected", "key", "core",
    "academic", "additional", "other", "personal", "career", "industry", "teaching",
    "software", "engineering", "programming", "computer", "community", "campus",
    "volunteer", "extracurricular", "information", "info", "summer", "internship",
    "leadership", "honors", "&", "and", "/", "+", "|", "-", "–", "—", "of",
}
EXPERIENCE_WORDS = {"experience", "experiences", "employment", "history", "internships"}

ROLE_WORDS = re.compile(
    r"\b(intern|internship|engineer|developer|assistant|analyst|scientist|"
    r"designer|manager|lead|founder|researcher|candidate|consultant|"
    r"student|swe|sde|pm|associate|coordinator|specialist|technician|tutor)\b", re.I)
WEAK_ROLES = {"student"}      # says what you are, not the role you want
# "Teaching Assistant", "Research Assistant": a real line, but campus work, not a target role.
WEAK_ASSISTANT_PREFIX = {"teaching", "research", "graduate", "undergraduate", "lab", "laboratory",
                         "course", "student", "peer"}
ROLE_SECTIONS = {"header", "experience", "summary"}
METRIC = re.compile(r"(\$\s?\d[\d,.]*[kKmM]?|\d[\d,.]*\s?%|\b\d{1,3}(?:,\d{3})+\b|\b\d{3,}\b|\b\d+x\b)")
YEAR = re.compile(r"^(19|20)\d{2}$")
TECH = re.compile(
    r"\b(python|java|javascript|typescript|react|node(\.js)?|sql|postgresql|"
    r"aws|gcp|azure|docker|kubernetes|go|rust|c\+\+|swift|kotlin|pytorch|"
    r"tensorflow|git|linux|firebase|figma|excel)\b", re.I)

# Things that look like numbers but are never proof of impact.
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://\S+|www\.\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|dev|edu|me|ai|co|app|us)(?:/\S*)?)",
                 re.I)
PHONE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\b\d{3})[\s.-]?\d{3}[\s.-]?\d{4}\b|\b\d{3}[.-]\d{4}\b")
STREET = re.compile(r"\b\d{1,6}\s+(?:[A-Za-z][a-z]*\.?\s+){1,3}"
                    r"(?i:st|street|ave|avenue|rd|road|blvd|boulevard|dr|drive|ln|lane|way|ct|court|"
                    r"pl|place|pkwy|parkway|hwy|highway|ter|terrace|cir|circle)\b\.?")
UNIT = re.compile(r"(?i:\b(?:apt|apartment|suite|ste|unit)\.?\s*#?\s*\d+\w*|#\s?\d+\w*)")
ZIP_STATE = re.compile(r"\b[A-Z]{2},?\s+\d{5}(?:-\d{4})?\b")
POSTAL = re.compile(r"\b[A-Z]\d[A-Z]\s?\d[A-Z]\d\b|\b[A-Z]{1,2}\d[A-Z\d]?\s\d[A-Z]{2}\b")
DATE_RANGE = re.compile(
    rf"(?i:\b(?:{_MONTH}\s+)?(?:19|20)\d{{2}}\s*(?:-|–|—|to|until)\s*"
    rf"(?:(?:{_MONTH}\s+)?(?:19|20)?\d{{2}}\b|present\b|current\b|now\b))"
    r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}/\d{2,4}\b")
BARE_ZIP = re.compile(r"\b\d{5}(?:-\d{4})?\b")


class InputError(Exception):
    pass


def read_resume(path: Path) -> str:
    if not path.exists():
        raise InputError(f"File not found: {path}")
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise InputError(
                "This PDF couldn't be read here (the optional pypdf package isn't installed). "
                "Claude: extract the text with your own file tools, save it as a .txt file, "
                "and run blink.py on that .txt instead.") from exc
        import logging
        logging.getLogger("pypdf").setLevel(logging.CRITICAL)   # keep its warnings out of the countdown
        try:
            text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
        except Exception as exc:  # broken or encrypted PDF
            raise InputError(f"This PDF couldn't be read ({exc.__class__.__name__}). "
                             "Extract the text, save it as a .txt file, and run on that.") from exc
        if not text.strip():
            raise InputError("This PDF has no selectable text (probably a scan). "
                             "Paste the text or save it as a .txt file and run on that.")
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise InputError("The resume is empty. Paste the text or attach a PDF with selectable text.")
    return text


def _section_tokens(line: str):
    bare = line.strip().rstrip(":").strip()
    return [t.strip(".,;:()").lower() for t in re.split(r"\s+", bare) if t.strip(".,;:()")]


def section_of(line: str):
    """Canonical section name if the line is a heading, else None.

    A heading is a short line (<= 5 words) built only from section words
    (any case, with &, and, /, of, or a trailing colon), and at least one
    word must name a section on its own. Normal sentences don't qualify.
    """
    if len(line.split()) > 5:
        return None
    tokens = _section_tokens(line)
    if not tokens:
        return None
    parts = []
    for t in tokens:
        if t in SECTION_MODIFIERS or t in SECTION_CORE:
            parts.append(t)
        else:                                  # "Projects&Leadership", "Skills/Tools"
            parts.extend(p for p in re.split(r"[&/+|]", t) if p)
    if not parts or any(p not in SECTION_CORE and p not in SECTION_MODIFIERS for p in parts):
        return None
    cores = [p for p in parts if p in SECTION_CORE]
    if not cores:
        return None
    if any(p in EXPERIENCE_WORDS for p in parts):
        return "experience"
    return SECTION_CORE[cores[0]]


def is_heading(line: str) -> bool:
    return section_of(line) is not None


def mask_non_proof(text: str) -> str:
    """Blank out contact details and dates so they never count as proof numbers."""
    contact = bool(EMAIL.search(text) or PHONE.search(text) or URL.search(text))
    for rx in (EMAIL, URL, PHONE, STREET, UNIT, ZIP_STATE, POSTAL, DATE_RANGE):
        text = rx.sub(lambda m: " " * len(m.group(0)), text)
    if contact:
        text = BARE_ZIP.sub(lambda m: " " * len(m.group(0)), text)
    return text


def metrics_in(text: str):
    masked = mask_non_proof(text)
    found = [m.group(0).strip().rstrip(",.") for m in METRIC.finditer(masked)]
    return [m for m in found if not YEAR.match(m)]


def _weak_role(text: str, match) -> bool:
    """True for words that say what you are, not the role you want: 'student',
    and 'assistant' right after teaching/research/graduate/lab/course."""
    word = match.group(0).lower()
    if word in WEAK_ROLES:
        return True
    if word == "assistant":
        before = re.findall(r"[A-Za-z]+", text[:match.start()])
        return bool(before) and before[-1].lower() in WEAK_ASSISTANT_PREFIX
    return False


def role_info(text: str):
    """(role word, is_target) for a line: the first target role, else a weak one
    like 'student' or a teaching assistant's 'assistant'. (None, False) if none."""
    matches = list(ROLE_WORDS.finditer(text))
    if not matches:
        return None, False
    for m in matches:
        if not _weak_role(text, m):
            return m.group(0), True
    return matches[0].group(0), False


def role_in(text: str):
    """The role word for a line: the first target role, else a weak one like 'student'."""
    return role_info(text)[0]


# Simple stemmer for job keywords: engineer/engineering/engineers -> "engin",
# develop/developer/development -> "develop". Same rule on both sides, so forms match.
STEM_SUFFIXES = ("ments", "ment", "ings", "ing", "ers", "er", "ed", "s")


def stem(word: str) -> str:
    w = word.lower().strip(".,;:()!?'\"")
    for _ in range(2):
        for suf in STEM_SUFFIXES:
            if w.endswith(suf) and not w.endswith("ss") and len(w) - len(suf) >= (3 if suf == "s" else 4):
                w = w[: -len(suf)]
                break
        else:
            break
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def _stemmable(keyword: str) -> bool:
    """Plain words get stem matching; tech names (Docker, C++, Node.js) match exactly."""
    return keyword.isalpha() and not TECH.fullmatch(keyword)


def _word_in(token: str, text: str) -> bool:
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(token.lower()) + r"(?![A-Za-z0-9])", text.lower()) is not None


def _item(i, line, section, heading, score, cap):
    words = line.split()
    return {"line": i + 1, "text": line, "section": section, "heading": heading,
            "score": round(score, 3), "cap": cap, "words": words, "seen_n": 0,
            "hidden": False, "fold_at": None}


def _resume_items(lines):
    section = "header"
    info = []
    for i, line in enumerate(lines):
        sec = section_of(line)
        heading = sec is not None
        if heading:
            section = sec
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
        info.append(_item(i, line, section, heading, score, cap))
    return info


def _linkedin_items(lines):
    """Headline first, then the About text that shows before 'see more'."""
    about_idx = next((i for i, l in enumerate(lines)
                      if l.strip().rstrip(":").strip().lower() in ("about", "about me")), None)
    info = []
    for i, line in enumerate(lines):
        if about_idx is None:
            section = "headline" if i == 0 else "about"
        elif i < about_idx:
            section = "headline"
        elif i == about_idx:
            section = "about-label"
        else:
            section = "about"
        heading = section == "about-label" or (section == "headline" and
                                                line.strip().rstrip(":").lower() == "headline")
        info.append(_item(i, line, section, heading, 1.0, len(line.split())))
    chars_left, lines_left = LINKEDIN_FOLD_CHARS, LINKEDIN_FOLD_LINES
    for item in info:
        if item["section"] != "about":
            continue
        if chars_left <= 0 or lines_left <= 0:
            item["hidden"], item["fold_at"], item["cap"] = True, 0, 0
            continue
        used = vis = 0
        for w in item["words"]:
            add = len(w) + (1 if vis else 0)
            if used + add > chars_left:
                break
            used += add
            vis += 1
        if vis < len(item["words"]):
            item["fold_at"] = vis
            if vis == 0:
                item["hidden"] = True
        item["cap"] = vis
        chars_left -= used + 1
        lines_left -= 1
        if vis < len(item["words"]):
            chars_left = 0
    return info


def _spend_budget(info, budget, order):
    remaining = budget
    for item in order:
        if remaining <= 0:
            break
        take = min(item["cap"], remaining)
        item["seen_n"] = take
        remaining -= take
    for item in info:
        item["seen"] = " ".join(item["words"][: item["seen_n"]])
    return remaining


def signal_key(sig):
    """Identity of a signal across lines: type + token (+ target for roles)."""
    token = re.sub(r"\s+", "", sig["token"].lower())
    if sig["type"] == "role":
        return ("role", token, sig.get("target", True))
    return (sig["type"], token)


def _signals(info, mode):
    signals = []
    for item in info:
        if item["heading"]:
            continue
        seen = item["seen"]
        role, target = role_info(item["text"])
        role_ok = item["section"] in ROLE_SECTIONS if mode == "resume" else True
        if role and role_ok:
            signals.append({"type": "role", "token": role, "line": item["line"],
                            "retained": _word_in(role, seen), "target": target})
        for m in metrics_in(item["text"]):
            signals.append({"type": "proof", "token": m, "line": item["line"],
                            "retained": m.lower() in seen.lower()})
        if mode == "linkedin" or item["section"] == "skills" or item["line"] <= 2:
            techs = []
            for t in TECH.finditer(item["text"]):
                if t.group(0).lower() not in [x.lower() for x in techs]:
                    techs.append(t.group(0))
            for t in techs[:3]:
                signals.append({"type": "skill", "token": t, "line": item["line"],
                                "retained": _word_in(t, seen)})

    # Each role, number and skill counts once: retained if she caught it anywhere,
    # missed only if she never did. A fact moved up in a rewrite and still on its old
    # line is one fact, not two, so before/after scores stay comparable.
    merged, by_key = [], {}
    for sig in signals:
        key = signal_key(sig)
        first = by_key.get(key)
        if first is None:
            by_key[key] = sig
            merged.append(sig)
        elif sig["retained"] and not first["retained"]:
            first["retained"], first["line"] = True, sig["line"]   # point at where she caught it
    if mode == "linkedin":
        skills = [s for s in merged if s["type"] == "skill"][5:]
        merged = [s for s in merged if s not in skills]
    return merged


def _resume_fixes(info, signals, missed):
    fixes = []
    headline_role = any(s["type"] == "role" and s.get("target", True) and s["line"] <= 2
                        and s["retained"] for s in signals)
    if not headline_role:
        fixes.append({"id": "headline-role", "impact": 5.0,
                      "fix": "Put the role you want on the line right under your name."})
    exp_heading = next((x for x in info if x["heading"] and x["section"] == "experience"), None)
    if exp_heading and not exp_heading["seen_n"]:
        fixes.append({"id": "experience-up", "impact": 4.0,
                      "fix": "Move Experience above Education so it lands in the first glance."})
    for s in missed:
        if s["type"] == "proof":
            fixes.append({"id": f"front-metric-{s['line']}", "token": s["token"],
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
    return fixes


ROLE_PHRASE_SKIP = {"a", "an", "the", "i", "was", "as", "am", "aspiring", "future", "and", "|", "at", "for"}


def role_phrase(text: str, role: str) -> str:
    """The role word plus up to 2 words right before it on its line ('software engineering intern')."""
    words = text.split()
    idx = next((i for i, w in enumerate(words) if _word_in(role, w)), None)
    if idx is None:
        return role
    out = [words[idx].strip(".,;:()")]
    for w in reversed(words[max(0, idx - 2):idx]):
        bare = w.strip(".,;:()")
        if not bare.isalpha() or bare.lower() in ROLE_PHRASE_SKIP or w.endswith((",", ".", ";", ":")):
            break
        out.insert(0, bare)
    return " ".join(out)


def _first_sentence(text):
    return re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]


def _linkedin_fixes(info, signals, missed):
    fixes = []
    head_lines = {x["line"] for x in info if x["section"] == "headline" and not x["heading"]}
    in_head = [s for s in signals if s["line"] in head_lines and s["retained"]]
    have = {s["type"] for s in in_head if s["type"] != "role" or s.get("target", True)}
    if not {"role", "proof", "skill"} <= have:
        rsig = next((s for s in signals if s["type"] == "role" and s.get("target", True)), None)
        role = role_phrase(next(x["text"] for x in info if x["line"] == rsig["line"]), rsig["token"]) if rsig else None
        proof = next((s["token"] for s in signals if s["type"] == "proof"), None)
        skills = [s["token"] for s in signals if s["type"] == "skill"][:3]
        example = " | ".join([role or "your target role", proof or "your best number",
                              ", ".join(skills) or "your top 3 skills"])
        fixes.append({"id": "headline-formula", "impact": 5.0,
                      "fix": f"Rewrite your headline as role | proof | top skills, using what's already "
                             f"in your profile: '{example}'."})
    about = [x for x in info if x["section"] == "about"]
    if about:
        first = _first_sentence(about[0]["text"])
        first_role, first_target = role_info(first)
        if not (first_role and first_target and metrics_in(first)):
            fixes.append({"id": "about-first-sentence", "impact": 4.0,
                          "fix": "Make the first sentence of your About say what you do and one result; "
                                 f"only about the first {LINKEDIN_FOLD_CHARS} characters show before 'see more' on a phone."})
    by_line = {x["line"]: x for x in info}
    for s in missed:
        if s["type"] != "proof":
            continue
        item = by_line[s["line"]]
        below = item["hidden"] or (item["fold_at"] is not None and
                                   s["token"] not in " ".join(item["words"][: item["fold_at"]]))
        if below:
            fixes.append({"id": f"above-fold-{s['line']}", "token": s["token"],
                          "impact": round(3.5 + 1.0 / s["line"], 3),
                          "fix": f"Move '{s['token']}' above 'see more'; right now it's on line {s['line']}, hidden behind the fold."})
        else:
            fixes.append({"id": f"front-metric-{s['line']}", "token": s["token"],
                          "impact": round(3.0 + 1.0 / s["line"], 3),
                          "fix": f"Start line {s['line']} with the number '{s['token']}' instead of burying it."})
    dense = [x for x in about if len(x["words"]) > 40]
    if dense:
        fixes.append({"id": "split-dense", "impact": 2.5,
                      "fix": "Break your About into short lines; a wall of text above 'see more' gets skimmed past."})
    if not any(s["type"] == "skill" and s["retained"] for s in signals):
        fixes.append({"id": "skills-headline", "impact": 2.0,
                      "fix": "End your headline with your top 3 skills."})
    return fixes


# ---------------------------------------------------------------- job post

JOB_STOPWORDS = set("""
a about above across after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each either else ever every few for from
further get gets getting give had has have having he her here hers him his how however i if in into is it
its itself just less like made make makes many may me might more most much must my need needs new no nor not
now of off on once one only or other our ours out over own per please plus same she should since so some
such than that the their theirs them then there these they this those through to too under until up upon us
use used uses using very via was we well were what when where which while who whom why will with within
without would yet you your yours ability able etc including include includes include e.g i.e role roles
position team teams work working works job jobs candidate candidates company companies opportunity
opportunities looking seeking join joining help helping apply applicant applicants required requirements
require requires preferred preference qualifications qualification responsibilities responsibility duties
experience experienced years year strong excellent great good plus bonus nice ideal ideally knowledge
understanding familiarity familiar skills skill degree pursuing currently current summer fall spring
winter remote hybrid onsite on-site office location full-time part-time time week weeks month months day
days hour hours pay salary range benefits equal employer status gender race religion disability veteran
national origin age sexual orientation identity committed diverse diversity inclusive inclusion
environment culture fast-paced paced across within based build building built develop developing
developed support supporting closely collaborate collaborating collaboration cross-functional
communication written verbal problem problems solving solve learn learning grow growth impact impactful
mission world people customers customer users user product products day-to-day key others best
posting postings fictional sample written description
january february march april june july august september october november december
""".split())
JOB_TITLE_SPLIT = re.compile(r"\s+[-–—|]\s+|\s+at\s+|[(),:;]")


def _count_word(token: str, text: str) -> int:
    t = token.lower()
    if _stemmable(t):                      # engineer, engineers, engineering all count
        target = stem(t)
        return sum(1 for m in re.finditer(r"[A-Za-z]+", text) if stem(m.group(0)) == target)
    variants = {t, t + "s"} | ({t[:-1]} if t.endswith("s") and len(t) > 3 else set())
    n = 0
    for v in variants:
        n += len(re.findall(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])", text.lower()))
    return n


def _find_display(token: str, text: str):
    t = token.lower()
    variants = [t] + ([t[:-1]] if t.endswith("s") and len(t) > 3 else []) + [t + "s"]
    for v in variants:
        m = re.search(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])", text, re.I)
        if m:
            return m.group(0)
    return None


def find_keyword(keyword: str, text: str):
    """The word form of `keyword` that `text` uses, or None: exact (or plural) first,
    then by stem for plain words, so a job's 'Engineer' finds a resume's 'Engineering'."""
    exact = _find_display(keyword, text)
    if exact or not _stemmable(keyword):
        return exact
    target = stem(keyword)
    for m in re.finditer(r"[A-Za-z]+", text):
        if stem(m.group(0)) == target:
            return m.group(0)
    return None


def same_keyword(a: str, b: str) -> bool:
    a, b = a.lower(), b.lower()
    return a == b or (_stemmable(a) and _stemmable(b) and stem(a) == stem(b))


def extract_job_keywords(job_text: str, limit: int = JOB_MAX_KEYWORDS):
    """Up to `limit` target keywords from a job post: role title words, then
    TECH skills, then frequent non-stopword terms. Deterministic."""
    lines = [l.strip() for l in job_text.splitlines() if l.strip()]
    if not lines:
        raise InputError("The job post is empty. Paste the job description text.")
    keywords = []

    def add(word, source):
        w = word.lower()
        if any(same_keyword(w, k["keyword"]) for k in keywords) or len(keywords) >= limit:
            return
        keywords.append({"keyword": w, "display": _find_display(w, job_text) or word,
                         "count": _count_word(w, job_text), "source": source})

    title_words = []
    title_line = next((l for l in lines[:5] if role_in(l)), None)
    if title_line:
        role = role_in(title_line)
        segment = next((s for s in JOB_TITLE_SPLIT.split(title_line) if s and _word_in(role, s)), title_line)
        title_words = [w.strip(".,!?").lower() for w in segment.split()]
        title_words = [w for w in title_words if w.isalpha() and w not in JOB_STOPWORDS][:4]

    techs = {}
    for i, m in enumerate(TECH.finditer(job_text)):
        k = m.group(0).lower()
        n, first = techs.get(k, (0, i))
        techs[k] = (n + 1, first)
    tech_words = [k for k, _ in sorted(techs.items(), key=lambda kv: (-kv[1][0], kv[1][1]))]

    terms = {}                             # keyed by stem: "service" + "services" count together
    for i, m in enumerate(re.finditer(r"[a-z][a-z+#-]*[a-z+#]", job_text.lower())):
        w = m.group(0)
        if len(w) < 4 or w in JOB_STOPWORDS or w in techs:
            continue
        key = stem(w) if _stemmable(w) else w
        n, first, form = terms.get(key, (0, i, w))
        terms[key] = (n + 1, first, form)
    term_words = [form for _, (n, _, form) in sorted(terms.items(), key=lambda kv: (-kv[1][0], kv[1][1]))
                  if n >= 2]

    # Fill order: up to 4 title words, up to 3 skills, then frequent terms; spare slots
    # go back to skills, then terms.
    for w in title_words:
        add(w, "title")
    for w in tech_words[:3]:
        add(w, "skill")
    for w in term_words:
        add(w, "term")
    for w in tech_words[3:]:
        add(w, "skill")
    return keywords


def job_block(info, job_text: str):
    keywords = extract_job_keywords(job_text)
    seen_text = "\n".join(x["seen"] for x in info if x["seen"])
    signals = []
    for k in keywords:
        # Stem-aware on both sides: never call a keyword missing if any form of it is in the resume.
        line = next((x for x in info if find_keyword(k["keyword"], x["text"])), None)
        display = find_keyword(k["keyword"], line["text"]) if line else k["display"]
        signals.append({"type": "job", "token": display, "keyword": k["keyword"],
                        "job_form": k["display"],
                        "source": k["source"], "count_in_job": k["count"],
                        "in_resume": line is not None, "line": line["line"] if line else None,
                        "retained": find_keyword(k["keyword"], seen_text) is not None})
    landed = sum(1 for s in signals if s["retained"])
    fixes = []
    for s in signals:
        if s["retained"]:
            continue
        times = f"{s['count_in_job']} time" + ("" if s["count_in_job"] == 1 else "s")
        slug = re.sub(r"[^a-z0-9]+", "-", s["keyword"]).strip("-") or "kw"
        if s["in_resume"]:
            as_job = "" if s["token"].lower() == s["job_form"].lower() else f" (as '{s['job_form']}')"
            fixes.append({"id": f"job-top-{slug}", "impact": float(s["count_in_job"] + 1),
                          "token": s["token"], "keyword": s["keyword"], "line": s["line"],
                          "fix": f"Put '{s['token']}' in your top lines; the job post names it {times}{as_job}."})
        else:
            fixes.append({"id": f"job-gap-{slug}", "impact": float(s["count_in_job"]),
                          "token": s["token"], "keyword": s["keyword"], "line": None,
                          "fix": f"The job post names '{s['token']}' {times} and your resume never does. "
                                 "Add it only if it's true."})
    order = {k["keyword"]: i for i, k in enumerate(keywords)}
    fixes.sort(key=lambda f: (-f["impact"], order[f["keyword"]]))
    return {
        "keywords": keywords,
        "signals": signals,
        "fix_candidates": fixes,
        "note": "Job match is reported separately; it never changes KEEP or TOSS.",
    }, {"landed": landed, "total": len(signals),
        "percent": round(100 * landed / len(signals)) if signals else 0}


# ---------------------------------------------------------------- main skim

def analyze(text: str, seconds: float = 7.0, job_text: str = None, mode: str = "resume"):
    if mode not in ("resume", "linkedin"):
        raise InputError(f"Unknown mode {mode!r}: use resume or linkedin.")
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines:
        raise InputError("The resume is empty.")

    budget = int(round(seconds * WORDS_PER_SECOND))
    if mode == "linkedin":
        info = _linkedin_items(lines)
        remaining = _spend_budget(info, budget, info)           # top to bottom, nothing past the fold
    else:
        info = _resume_items(lines)
        remaining = _spend_budget(info, budget, sorted(info, key=lambda x: (-x["score"], x["line"])))

    retained = [{"line": x["line"], "section": x["section"], "seen": x["seen"],
                 "full": x["seen_n"] >= len(x["words"])} for x in info if x["seen_n"]]

    # Signals a recruiter needs: what role, proof of impact, relevant skills.
    signals = _signals(info, mode)
    got_role = any(s["type"] == "role" and s["retained"] and s.get("target", True) for s in signals)
    got_proof = any(s["type"] == "proof" and s["retained"] for s in signals)
    verdict = "keep" if got_role and got_proof else "toss"
    missed = [s for s in signals if not s["retained"]]

    # Fix candidates with an impact score; the persona must pick the top 3 in order.
    fixes = _linkedin_fixes(info, signals, missed) if mode == "linkedin" else _resume_fixes(info, signals, missed)
    for f in fixes:
        f["key"] = f"metric:{f['token'].lower()}" if "token" in f else f["id"]
    fixes.sort(key=lambda f: (-f["impact"], f["id"]))

    total = len(signals)
    kept = sum(1 for s in signals if s["retained"])
    result = {
        "mode": mode,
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
        "heatmap": [{"line": x["line"], "level": heat(x), "text": x["text"],
                     "seen_words": x["seen_n"], "hidden": x["hidden"], "fold_at": x["fold_at"]}
                    for x in info],
    }
    if mode == "linkedin":
        result["fold"] = {"chars": LINKEDIN_FOLD_CHARS, "lines": LINKEDIN_FOLD_LINES,
                          "assumption": LINKEDIN_FOLD_NOTE}
    if job_text is not None:
        result["job"], result["job_match"] = job_block(info, job_text)
    return result


def heat(item):
    if not item["seen_n"]:
        return 0
    frac = item["seen_n"] / max(1, len(item["words"]))
    return 3 if frac >= 0.99 else (2 if frac >= 0.4 else 1)


def render_heatmap(result) -> str:
    marks = {0: "   ", 1: "░░ ", 2: "▓▓ ", 3: "██ "}
    fold_mark = "   ··· see more ··· (hidden on a phone)"
    out, folded = [], False
    for h in result["heatmap"]:
        if h.get("hidden"):
            if not folded:
                out.append(fold_mark)
                folded = True
            out.append("   " + h["text"])
            continue
        out.append(marks[h["level"]] + h["text"])
        if h.get("fold_at") is not None and not folded:
            out.append(fold_mark)
            folded = True
    return "\n".join(out)


def countdown(seconds: float, wait: bool) -> float:
    start = time.monotonic()
    n = int(round(seconds))
    for i in range(n, 0, -1):
        print(f"  ⏱  {i}...", file=sys.stderr, flush=True)
        if wait:
            time.sleep(1)
    print("  ⏱  Time. She looks away.", file=sys.stderr, flush=True)
    return round(time.monotonic() - start, 2)


def default_report_path(out: Path) -> Path:
    return out.with_name(f"{out.stem}-report.html")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("resume", help="resume or LinkedIn text (.txt, .md) or a PDF")
    ap.add_argument("--seconds", type=float, default=7.0)
    ap.add_argument("--no-wait", action="store_true", help="skip the real-time countdown (tests)")
    ap.add_argument("--out", help="write the skim JSON here (the HTML report goes next to it)")
    ap.add_argument("--heatmap", action="store_true", help="print the attention heatmap")
    ap.add_argument("--job", help="job post text file: adds job keywords and a job match score")
    ap.add_argument("--mode", choices=("resume", "linkedin"), default="resume",
                    help="linkedin: headline + About, only text above 'see more' is seen")
    ap.add_argument("--report", help="write the HTML skim report here (default: next to --out)")
    ap.add_argument("--no-report", action="store_true", help="don't write the HTML report")
    args = ap.parse_args(argv)
    if not 1 <= args.seconds <= 60:
        print("error: --seconds must be between 1 and 60", file=sys.stderr)
        return 2
    try:
        text = read_resume(Path(args.resume))
        job_text = None
        if args.job:
            jp = Path(args.job)
            if not jp.exists():
                raise InputError(f"Job post not found: {jp}")
            job_text = read_resume(jp) if jp.suffix.lower() == ".pdf" else jp.read_text(encoding="utf-8", errors="replace")
            if not job_text.strip():
                raise InputError("The job post is empty. Paste the job description text.")
        result = analyze(text, args.seconds, job_text=job_text, mode=args.mode)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    result["source"] = Path(args.resume).name
    result["countdown_elapsed"] = countdown(args.seconds, not args.no_wait)
    out = json.dumps(result, indent=2, ensure_ascii=False)
    report_path = None
    if not args.no_report:
        if args.report:
            report_path = Path(args.report)
        elif args.out:
            report_path = default_report_path(Path(args.out))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(out, encoding="utf-8")
    else:
        print(out)
    if args.heatmap:
        if args.mode == "linkedin":
            print("  " + LINKEDIN_FOLD_NOTE, file=sys.stderr)
        print(render_heatmap(result), file=sys.stderr)
    if report_path:
        import report
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report.build_report(result, source=Path(args.resume).name), encoding="utf-8")
        print(f"Export: {report_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
