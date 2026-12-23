"""Tests for the v2 bug fixes and features: contact numbers, heading variants,
PDF fallback, fix-and-prove, job-targeted skim, LinkedIn mode, HTML report."""
import builtins
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import blink, check_rewrite, compare, report, validate_verdict  # noqa: E402

S = ROOT / "samples"
CONTACT_RESUME = """Jordan Lee
San Jose, CA 95112 | (408) 555-1234 | jordan@example.com
Professional Summary
Computer science student who likes building things
Relevant Experience
Software Engineering Intern, Acme Corp
Built a dashboard used by the sales team and cut report time by 40%
Education
UC Irvine, B.S. Computer Science, GPA 3.8
"""


def run(script, *args, cwd=None):
    return subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / script), *map(str, args)],
                          capture_output=True, text=True, cwd=cwd)


def skim_file(path, **kw):
    return blink.analyze(blink.read_resume(Path(path)), **kw)


# ------------------------------------------------------------ bug 1: contact numbers

def test_contact_numbers_are_not_proof():
    r = blink.analyze(CONTACT_RESUME)
    proofs = [s for s in r["signals"] if s["type"] == "proof"]
    assert [p["token"] for p in proofs] == ["40%"]
    assert not any(s["line"] == 2 for s in r["signals"])
    assert r["verdict"] == "toss"           # the only real result (40%) was never seen
    assert any(f["id"] == "front-metric-7" for f in r["fix_candidates"])


@pytest.mark.parametrize("line", [
    "(408) 555-1234", "408-555-1234", "+1 408.555.1234", "call 555-1234",
    "jordan.lee99@example.com", "https://example.com/u/12345", "github.com/jordan-4821",
    "123 Main St, Apt 4B, Austin, TX 78701", "Toronto, ON M5V 2T6",
    "Jan 2020 – Mar 2021", "06/2020 - 08/2021", "2019-2021", "2024 to present",
])
def test_non_proof_numbers_masked(line):
    assert blink.metrics_in(line) == []


def test_real_metrics_still_count():
    assert blink.metrics_in("Grew revenue $12,000, 3,100 users, 2x faster, 62% fewer bugs, 12000 orders") == \
        ["$12,000", "3,100", "2x", "62%", "12000"]


# ------------------------------------------------------------ bug 2: heading variants

@pytest.mark.parametrize("line,section", [
    ("Professional Summary", "summary"), ("Relevant Experience", "experience"),
    ("Work History", "experience"), ("Projects & Leadership", "projects"),
    ("TECHNICAL SKILLS:", "skills"), ("Honors and Awards", "awards"),
    ("Summary of Qualifications", "summary"), ("EDUCATION", "education"),
])
def test_heading_variants(line, section):
    assert blink.section_of(line) == section


@pytest.mark.parametrize("line", [
    "Led the projects team", "Skills in Python", "Software Engineering", "Research Assistant",
    "Computer Science", "I have work experience in many areas of software",
])
def test_sentences_are_not_headings(line):
    assert blink.section_of(line) is None


def test_work_history_triggers_experience_up():
    # 22 short lines with numbers fill the 35-word glance before "Work History" (line 26).
    # (line 2 names a different role, so line 27's role isn't merged into it: each role counts once)
    text = "Sam Park\nSeeking an engineer role at a small and fast team\nEducation\n" + "\n".join(
        f"Scored 95% on exam {i} in class" for i in range(22)) + \
        "\nWork History\nDeveloper at Shopco, cut checkout time 30%\n"
    r = blink.analyze(text)
    assert blink.section_of("Work History") == "experience"
    assert any(f["id"] == "experience-up" for f in r["fix_candidates"])
    assert any(s["type"] == "role" and s["line"] == 27 for s in r["signals"])


def test_new_role_words_and_weak_student():
    r = blink.analyze("Ana Ruiz\nMath tutor and SWE student\nExperience\nTutor, Westside Center, 40 students\n")
    roles = [s for s in r["signals"] if s["type"] == "role"]
    assert [s["token"] for s in roles] == ["tutor"]      # same role on lines 2 and 4 counts once
    assert blink.role_in("Tutor, Westside Center, 40 students") == "Tutor"
    assert blink.section_of("Experience") == "experience"
    only_student = blink.analyze("Ana Ruiz\nComputer Science student | 3,100 users\n")
    role = [s for s in only_student["signals"] if s["type"] == "role"][0]
    assert role["token"] == "student" and role["retained"] and role["target"] is False
    assert only_student["verdict"] == "toss"     # 'student' alone isn't a target role
    assert only_student["fix_candidates"][0]["id"] == "headline-role"


# ------------------------------------------------------------ bug 3: PDF without pypdf

def test_pdf_without_pypdf_says_extract_text(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name == "pypdf":
            raise ImportError("no pypdf")
        return real_import(name, *a, **kw)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(blink.InputError) as err:
        blink.read_resume(S / "before.pdf")
    msg = str(err.value)
    assert "couldn't be read here" in msg and ".txt" in msg and "own file tools" in msg


def test_unreadable_pdf_exits_2(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not really a pdf")
    out = run("blink.py", bad, "--no-wait")
    assert out.returncode == 2 and out.stderr.startswith("error:")


# ------------------------------------------------------------ feature 1: fix and prove

def test_check_rewrite_passes_and_reports_moves():
    out = run("check_rewrite.py", S / "before.txt", S / "before-fixed.txt")
    assert out.returncode == 0, out.stdout
    assert "PASS" in out.stdout and "Moved up: '62%' (was line 6, now line 3)" in out.stdout


def test_check_rewrite_catches_invented_facts(tmp_path):
    fake = tmp_path / "fake.txt"
    fake.write_text("JORDAN REYES\nSenior Engineer at Google | Kubernetes | cut latency 85%\n", encoding="utf-8")
    out = run("check_rewrite.py", S / "before.txt", fake)
    assert out.returncode == 1
    for bit in ("number '85'", "role word 'Engineer'", "skill 'Kubernetes'", "'Google'", "'Senior'"):
        assert bit in out.stdout, bit


def test_check_rewrite_word_numbers_and_bad_input(tmp_path):
    assert check_rewrite.new_facts("Built an app", "Doubled signups with an app") == [("number", "Doubled")]
    assert check_rewrite.new_facts("Cut time 62%", "Cut time 62 percent") == []
    assert run("check_rewrite.py", tmp_path / "nope.txt", S / "before.txt").returncode == 2
    empty = tmp_path / "e.txt"
    empty.write_text("  \n", encoding="utf-8")
    assert run("check_rewrite.py", S / "before.txt", empty).returncode == 2


def test_fixed_sample_flips_to_keep_and_compare(tmp_path):
    b, a = tmp_path / "before.json", tmp_path / "after.json"
    assert run("blink.py", S / "before.txt", "--no-wait", "--out", b).returncode == 0
    assert run("blink.py", S / "before-fixed.txt", "--no-wait", "--out", a).returncode == 0
    out = run("compare.py", b, a)
    assert out.returncode == 0
    assert "Verdict:        TOSS -> KEEP" in out.stdout
    assert "headline-role" in out.stdout.split("Fixes cleared:")[1].splitlines()[0]
    assert "number '62%'" in out.stdout
    assert out.stdout.strip().splitlines()[-1] == f"Export: {tmp_path / 'compare-report.html'}"
    html = (tmp_path / "compare-report.html").read_text(encoding="utf-8")
    assert "Before / after" in html and "TOSS" in html and "KEEP" in html


def test_compare_same_skim_and_bad_input(tmp_path):
    r = skim_file(S / "after.txt")
    cmp = compare.diff(r, r)
    assert cmp["now_landing"] == [] and cmp["fixes_cleared"] == [] and cmp["new_fixes"] == []
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert run("compare.py", bad, bad, "--no-report").returncode == 2


# ------------------------------------------------------------ feature 2: job-targeted skim

def test_job_keywords_and_match():
    job = (S / "job.txt").read_text(encoding="utf-8")
    plain, targeted = skim_file(S / "before.txt"), skim_file(S / "before.txt", job_text=job)
    assert targeted["verdict"] == plain["verdict"]                    # rule unchanged
    assert targeted["memory_score"] == plain["memory_score"]
    assert targeted["fix_candidates"] == plain["fix_candidates"]
    kws = [k["keyword"] for k in targeted["job"]["keywords"]]
    assert kws == ["backend", "software", "engineer", "intern", "python", "typescript", "postgresql", "tracking"]
    # 'Engineer' in the job matches 'engineering' in the resume (stem match), which she saw
    # on line 6, so it lands: 4 of 8 (was 3 of 8 before stem matching, a false "never does").
    assert targeted["job_match"] == {"landed": 4, "total": 8, "percent": 50}
    fixes = targeted["job"]["fix_candidates"]
    assert fixes[0]["fix"] == "Put 'tracking' in your top lines; the job post names it 4 times."
    eng = next(s for s in targeted["job"]["signals"] if s["keyword"] == "engineer")
    assert eng["in_resume"] and eng["retained"] and eng["token"] == "engineering"
    assert not any(f["keyword"] == "engineer" for f in fixes)
    assert blink.extract_job_keywords(job) == blink.extract_job_keywords(job)


def test_job_keyword_limit_and_empty(tmp_path):
    job = "Data Analyst\n" + " ".join(f"python sql excel aws gcp azure docker git tableau{i} " for i in range(3))
    assert len(blink.extract_job_keywords(job)) <= 8
    with pytest.raises(blink.InputError):
        blink.extract_job_keywords("   ")
    empty = tmp_path / "job.txt"
    empty.write_text("\n", encoding="utf-8")
    assert run("blink.py", S / "before.txt", "--no-wait", "--job", empty).returncode == 2


def test_validator_requires_job_match():
    job = (S / "job.txt").read_text(encoding="utf-8")
    r = skim_file(S / "before.txt", job_text=job)
    card = {"verdict": "toss", "retained_mentions": ["JORDAN REYES"], "missed": ["62%"],
            "fixes": [f["id"] for f in r["fix_candidates"][:3]]}
    assert any("job_match" in e for e in validate_verdict.check(r, card))
    card["job_match"] = "4 of 8"
    card["job_fixes"] = [r["job"]["fix_candidates"][0]["id"]]
    assert validate_verdict.check(r, card) == []
    card["job_match"] = "5 of 8"
    assert validate_verdict.check(r, card)


# ------------------------------------------------------------ feature 3: LinkedIn mode

def test_linkedin_fold_hides_text():
    r = skim_file(S / "linkedin.txt", mode="linkedin")
    assert r["mode"] == "linkedin" and r["fold"]["chars"] == 260
    seen = " ".join(x["seen"] for x in r["retained"])
    assert "3,100" not in seen and "Skills:" not in seen
    hidden = [h for h in r["heatmap"] if h["hidden"]]
    assert hidden and all(h["level"] == 0 for h in hidden)
    ids = [f["id"] for f in r["fix_candidates"]]
    assert ids[:2] == ["headline-formula", "about-first-sentence"]
    assert "above-fold-4" in ids
    assert "software engineer | 62% | React, Firebase, Python" in r["fix_candidates"][0]["fix"]
    assert "see more" in blink.render_heatmap(r)


def test_linkedin_strong_headline_keeps(tmp_path):
    p = tmp_path / "li.txt"
    p.write_text("Software Engineering Intern | cut API time 62% | Python, React, AWS\n"
                 "I build fast backends.\n", encoding="utf-8")      # no About label: line 1 is the headline
    r = skim_file(p, mode="linkedin")
    assert r["verdict"] == "keep"
    assert "headline-formula" not in [f["id"] for f in r["fix_candidates"]]
    card = {"verdict": "keep", "retained_mentions": ["Software Engineering Intern"], "missed": [],
            "fixes": [f["id"] for f in r["fix_candidates"][:3]]}
    assert validate_verdict.check(r, card) == []


def test_linkedin_cli_mode(tmp_path):
    out = run("blink.py", S / "linkedin.txt", "--mode", "linkedin", "--no-wait", "--heatmap",
              "--out", tmp_path / "li.json")
    assert out.returncode == 0 and "260 characters" in out.stderr
    assert json.loads((tmp_path / "li.json").read_text(encoding="utf-8"))["mode"] == "linkedin"
    assert run("blink.py", S / "linkedin.txt", "--mode", "tiktok", "--no-wait").returncode == 2


# ------------------------------------------------------------ feature 4: HTML report

def test_report_next_to_out_and_export_last(tmp_path):
    out = run("blink.py", S / "before.txt", "--no-wait", "--heatmap", "--job", S / "job.txt",
              "--out", tmp_path / "skim.json")
    assert out.returncode == 0 and out.stdout == ""
    rp = tmp_path / "skim-report.html"
    assert out.stderr.strip().splitlines()[-1] == f"Export: {rp}"
    html = rp.read_text(encoding="utf-8")
    for bit in ("TOSS", "4 of 9 (44%)", "What she caught", "What she missed", "line 6", "For this job",
                "4 of 8", "Attention heatmap", "<mark>JORDAN REYES</mark>"):
        assert bit in html, bit
    assert "http://" not in html and "https://" not in html and "<script" not in html


def test_report_escapes_resume_html(tmp_path):
    p = tmp_path / "evil.txt"
    p.write_text('<script>alert("x")</script> Engineer\nIntern <img src=x onerror=alert(1)> 40%\n', encoding="utf-8")
    assert run("blink.py", p, "--no-wait", "--out", tmp_path / "s.json").returncode == 0
    html = (tmp_path / "s-report.html").read_text(encoding="utf-8")
    assert "<script>" not in html and "<img" not in html
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in html


def test_stdout_json_intact_with_report_and_no_report(tmp_path):
    out = run("blink.py", S / "before.txt", "--no-wait", "--report", tmp_path / "r.html")
    assert json.loads(out.stdout)["verdict"] == "toss"
    assert out.stderr.strip().splitlines()[-1].startswith("Export: ")
    out2 = run("blink.py", S / "before.txt", "--no-wait", "--no-report", "--out", tmp_path / "x.json")
    assert "Export" not in out2.stderr and not (tmp_path / "x-report.html").exists()


def test_report_builds_from_old_skim_shape():
    old = skim_file(S / "before.txt")
    for h in old["heatmap"]:
        h.pop("seen_words"), h.pop("hidden"), h.pop("fold_at")
    old.pop("mode")
    assert "Seven Seconds skim report" in report.build_report(old)
