"""Fixes from a live test: job keyword word forms, facts counted once after a
rewrite, SKILL.md flow details, and teaching/research assistant roles."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import blink, check_rewrite, compare  # noqa: E402

S = ROOT / "samples"
BEFORE = (S / "before.txt").read_text(encoding="utf-8")
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")


def run(script, *args):
    return subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / script), *map(str, args)],
                          capture_output=True, text=True)


def job_sig(r, keyword):
    return next(s for s in r["job"]["signals"] if s["keyword"] == keyword)


# ------------------------------------------------------------ 1. job keywords by stem

@pytest.mark.parametrize("group", [
    ("engineer", "engineering", "engineers", "Engineer"),
    ("develop", "developer", "development", "developers", "developing"),
    ("process", "processes", "processing"),
    ("track", "tracking", "tracker"),
])
def test_stem_groups_match(group):
    assert len({blink.stem(w) for w in group}) == 1


def test_stem_keeps_different_words_apart():
    assert blink.stem("intern") != blink.stem("internal")
    assert blink.stem("design") != blink.stem("data")


def test_job_engineer_matches_resume_engineering():
    resume = ("Pat Kim\nComputer Science student | 3,100 users\nExperience\n"
              "Worked on many things for the team over two summers, including software engineering "
              "work on the internal build tools that cut build time 30% for everyone\n")
    job = "Software Engineer\nWe want an engineer who writes software.\n"
    r = blink.analyze(resume, job_text=job)
    eng = job_sig(r, "engineer")
    assert eng["in_resume"] and eng["token"] == "engineering" and not eng["retained"]
    fix = next(f for f in r["job"]["fix_candidates"] if f["keyword"] == "engineer")
    assert fix["id"] == "job-top-engineer"
    assert "never does" not in fix["fix"] and "(as 'Engineer')" in fix["fix"]
    assert not any("never does" in f["fix"] and f["keyword"] == "engineer" for f in r["job"]["fix_candidates"])


def test_job_stem_match_counts_as_retained_when_seen():
    r = blink.analyze("Pat Kim\nSoftware development intern | cut load time 40%\n",
                      job_text="Software Developer Intern\nPython developer wanted\n")
    dev = job_sig(r, "developer")
    assert dev["retained"] and dev["token"] == "development"


def test_job_keywords_dedupe_word_forms():
    job = ("Software Engineer\nEngineering team. Engineering culture. Engineering reviews. "
           "Developer tools, development speed, developers.\n")
    kws = [k["keyword"] for k in blink.extract_job_keywords(job)]
    assert kws.count("engineer") == 1 and "engineering" not in kws
    dev = [k for k in kws if blink.stem(k) == "develop"]
    assert len(dev) == 1
    eng = next(k for k in blink.extract_job_keywords(job) if k["keyword"] == "engineer")
    assert eng["count"] == 4                              # Engineer + 3x Engineering


def test_job_gap_only_when_no_form_is_in_resume():
    r = blink.analyze(BEFORE, job_text="Platform Engineer\nKubernetes and Kubernetes clusters\n")
    ids = [f["id"] for f in r["job"]["fix_candidates"]]
    assert "job-gap-kubernetes" in ids                   # truly absent: still a gap
    assert not any(i == "job-gap-engineer" for i in ids)  # 'engineering' is in the resume


def test_tech_keywords_match_exactly_not_by_stem():
    r = blink.analyze("Pat Kim\nWorked at the docking station, 40% faster\n",
                      job_text="DevOps Intern\nDocker Docker Docker\n")
    docker = job_sig(r, "docker")
    assert not docker["in_resume"]
    assert blink.find_keyword("docker", "Shipped with Docker") == "Docker"


# ------------------------------------------------------------ 2. facts counted once

MOVED = BEFORE.replace("JORDAN REYES\n", "JORDAN REYES\nEngineering intern | cut response time 62%\n", 1)


def test_moved_up_number_counts_once_and_clears_its_fix():
    before, after = blink.analyze(BEFORE), blink.analyze(MOVED)
    proofs = [s for s in after["signals"] if s["token"] == "62%"]
    assert len(proofs) == 1 and proofs[0]["retained"] and proofs[0]["line"] == 2
    interns = [s for s in after["signals"] if s["type"] == "role" and s["token"].lower() == "intern"]
    assert len(interns) == 1 and interns[0]["retained"]
    assert after["memory_score"]["total"] == before["memory_score"]["total"] == 9
    assert not any(f.get("token") == "62%" for f in after["fix_candidates"])
    assert "62%" not in [m["token"] for m in after["missed"]]


def test_compare_does_not_list_caught_facts_as_still_missed():
    cmp = compare.diff(blink.analyze(BEFORE), blink.analyze(MOVED))
    assert not any("'62%'" in x for x in cmp["still_missed"])
    assert any("'240'" in x for x in cmp["still_missed"])            # never caught: still missed
    assert any(c.startswith("front-metric-6:") for c in cmp["fixes_cleared"])
    assert any("number '62%' (line 2)" in x for x in cmp["now_landing"])


def test_compare_dedupes_old_skims_too():
    after = blink.analyze(MOVED)
    after["signals"].append({"type": "proof", "token": "62%", "line": 9, "retained": False})
    assert not any("'62%'" in x for x in compare.diff(blink.analyze(BEFORE), after)["still_missed"])


def test_number_never_caught_keeps_front_metric():
    r = blink.analyze(MOVED)
    assert any(f["id"].startswith("front-metric-") and f["token"] == "240" for f in r["fix_candidates"])


def test_sample_expectations_after_dedupe():
    assert blink.analyze(BEFORE)["memory_score"] == {"retained": 4, "total": 9, "percent": 44}
    fixed = blink.analyze((S / "before-fixed.txt").read_text(encoding="utf-8"))
    assert fixed["verdict"] == "keep"
    assert fixed["memory_score"] == {"retained": 7, "total": 9, "percent": 78}   # 'intern' on lines 2 and 5 is one role
    after = blink.analyze((S / "after.txt").read_text(encoding="utf-8"))
    assert after["memory_score"] == {"retained": 6, "total": 10, "percent": 60}


# ------------------------------------------------------------ 3. rewrite rules and SKILL.md

def test_check_rewrite_flags_repeated_number(tmp_path):
    p = tmp_path / "rw.txt"
    p.write_text(MOVED, encoding="utf-8")
    out = run("check_rewrite.py", S / "before.txt", p)
    assert out.returncode == 0, out.stdout
    assert "Repeated: '62%' is on line 2 and still on line 7; trim it from line 7" in out.stdout


def test_check_rewrite_fails_on_dropped_fact(tmp_path):
    trimmed = MOVED.replace("which cut response time by 62%.", "which made it faster.")
    trimmed = trimmed.replace("a class of 240 students", "a big class")
    p = tmp_path / "rw.txt"
    p.write_text(trimmed, encoding="utf-8")
    out = run("check_rewrite.py", S / "before.txt", p)
    assert "dropped number '62%'" not in out.stdout                          # 62% still on line 2
    assert out.returncode == 1 and "dropped number '240'" in out.stdout
    assert "Repeated" not in out.stdout                                      # 62% now shows once
    assert [d["fact"] for d in check_rewrite.dropped_facts(BEFORE, BEFORE)] == []


def test_check_rewrite_blocks_new_title_on_line_2():
    probs = check_rewrite.new_facts(BEFORE, BEFORE.replace("JORDAN REYES\n", "JORDAN REYES\nSoftware Engineer\n", 1))
    assert ("role word", "Engineer") in probs
    assert check_rewrite.new_facts(BEFORE, BEFORE.replace(
        "JORDAN REYES\n", "JORDAN REYES\nSoftware Engineering Intern\n", 1)) == []


def test_skill_md_first_message_counts_as_yes():
    assert "first message already asks you to fix" in SKILL
    assert "without asking again" in SKILL


def test_skill_md_rewrite_trim_and_title_rules():
    assert "take it out of its old line" in SKILL and "Never delete a fact entirely" in SKILL
    assert "role title already in the resume" in SKILL and "`check_rewrite.py` enforces this" in SKILL
    assert "retitle it themselves" in SKILL


def test_skill_md_names_every_report_and_saves_skims():
    for name in ("skim-report.html", "skim-after-report.html", "compare-report.html",
                 ".seven-seconds/skim.json", ".seven-seconds/skim-after.json"):
        assert name in SKILL, name


def test_skill_md_reskim_has_no_second_countdown_or_check():
    assert "no second countdown and no second check block" in SKILL
    assert "Show its heatmap" in SKILL


def test_after_report_name_matches_skill_md(tmp_path):
    out = run("blink.py", S / "before-fixed.txt", "--no-wait", "--out", tmp_path / "skim-after.json")
    assert out.returncode == 0
    assert out.stderr.strip().splitlines()[-1] == f"Export: {tmp_path / 'skim-after-report.html'}"
    assert (tmp_path / "skim-after-report.html").exists()


# ------------------------------------------------------------ 4. teaching / research assistant

@pytest.mark.parametrize("title", ["Teaching Assistant", "Research Assistant", "Graduate assistant"])
def test_campus_assistant_alone_is_not_a_target_role(title):
    r = blink.analyze(f"Ana Ruiz\n{title}, Intro to Programming | 240 students\n")
    role = next(s for s in r["signals"] if s["type"] == "role")
    assert role["token"].lower() == "assistant" and role["retained"] and role["target"] is False
    assert r["memory_score"]["retained"] == 2                   # still counts for memory
    assert r["verdict"] == "toss"                               # 240 seen, but no target role
    assert r["fix_candidates"][0]["id"] == "headline-role"


def test_other_assistant_roles_still_count():
    r = blink.analyze("Ana Ruiz\nMarketing Assistant | grew signups 40%\n")
    role = next(s for s in r["signals"] if s["type"] == "role")
    assert role["target"] is True and r["verdict"] == "keep"


def test_target_role_wins_over_teaching_assistant_on_same_line():
    assert blink.role_info("Teaching assistant and software intern") == ("intern", True)
    assert blink.role_info("Teaching assistant, CS 101") == ("assistant", False)
    assert blink.role_info("") == (None, False)


def test_teaching_assistant_plus_real_role_keeps():
    r = blink.analyze("Ana Ruiz\nSoftware Intern | cut build time 40%\nTeaching Assistant, CS 101\n")
    assert r["verdict"] == "keep"


def test_linkedin_about_with_only_ta_still_gets_first_sentence_fix(tmp_path):
    p = tmp_path / "li.txt"
    p.write_text("Software Engineering Intern | 62% | Python, React, AWS\nAbout\n"
                 "Teaching assistant for 240 students.\n", encoding="utf-8")
    r = blink.analyze(p.read_text(encoding="utf-8"), mode="linkedin")
    assert "about-first-sentence" in [f["id"] for f in r["fix_candidates"]]
