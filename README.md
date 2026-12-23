# Seven Seconds

**Here's all a recruiter remembers about you.**

A free Claude skill that shows your resume to a simulated recruiter for exactly 7 seconds, then tells you only what she retained, whether she'd keep or toss it, what she missed that mattered, and 3 fixes ranked by impact. Then it can fix the top of your resume for you, using only what's already on it, and prove the new version lands.

![Seven Seconds demo](assets/demo.gif)

## Install (under 2 minutes)

```bash
git clone https://github.com/AbhinavT27/seven-seconds ~/.claude/skills/seven-seconds
```

Then in Claude Code say **"blink test my resume"** and paste it, attach a PDF, or say **"sample"** to try the made-up resume first. No API keys, no account, no job description needed. Needs Python 3. PDFs are read with `pypdf` if you have it; if not, Claude pulls the text out itself.

In the Claude app: download [`download/seven-seconds.zip`](download/seven-seconds.zip) and upload it under Settings > Capabilities > Skills. (Don't use GitHub's green "Download ZIP" button, because it names the folder `seven-seconds-main`.)

## What you get

- **The 7-second verdict.** A real countdown, an attention heatmap, what Mara remembers (word for word), KEEP or TOSS, what she missed with line numbers, 3 fixes ranked by impact, and a memory score.
- **Fix and prove.** Say yes (or ask for the fix in your first message) and Claude rewrites your top 5 lines so your role and a number land in the skim, trimming each moved-up fact from its old line so nothing is said twice. A checker fails the rewrite if it adds any number, title, skill or name that isn't already on your resume, or drops a number or skill you had; your headline can only use a title your resume already has. Then it re-skims (heatmap, no second countdown) and shows the before/after: verdict, score, what now lands, which fixes are cleared. Each fact counts once, so the two scores are comparable.
- **Job-targeted skim.** Paste a job post too and you get a job match: how many of its top 8 keywords (title words, tech skills, words it repeats) landed in the 7 seconds, plus fixes like "Put 'PostgreSQL' in your top lines; the job post names it 2 times." Word forms match, so a job's "Engineer" finds your "Engineering" and it never tells you a word is missing when a form of it is there. It never changes KEEP or TOSS.
- **LinkedIn mode.** Paste your headline and About. Mara reads the headline and only the About text that shows before "see more" on a phone (about 260 characters), then gives LinkedIn fixes: the role | proof | top skills headline, a first About sentence that says what you do, numbers moved above the fold.
- **A report you keep.** Every run saves `.seven-seconds/skim-report.html` in your folder: your text shaded by attention, what she caught and missed, the fixes and the job match. A rewrite adds `skim-after-report.html` (the re-skim) and `compare-report.html` (the before/after). Each is one file that opens offline.

## How it works

1. `scripts/blink.py` runs a real 7-second countdown and simulates a skim: about 5 words a second (35 words), top of the page first, section headings and short lines win, long paragraphs get skipped, and only the start of each line gets read.
2. The recruiter persona, Mara, may only quote what the script says she saw.
3. She keeps a resume only if she caught both a target role and a proof number. "Student" and a teaching or research assistant job count toward the memory score but not as the target role.
4. `scripts/validate_verdict.py` checks her card: every quote must be in what she saw, the verdict must match the rule, the fixes must be the top 3 by impact, in order, and a job match must match the skim.
5. Phone numbers, zip codes, street numbers, emails, links and date ranges never count as proof numbers, and headings like "Professional Summary", "Work History" or "TECHNICAL SKILLS:" are recognized.
6. `scripts/check_rewrite.py` blocks invented facts and dropped numbers or skills in a rewrite and flags a number left on its old line; `scripts/compare.py` prints the before/after and writes `compare-report.html`.

## Examples (made-up resume, real runs)

| Resume | Verdict | Memory score |
|---|---|---|
| `samples/before.txt` (text) | TOSS | 4 of 9 signals (44%) |
| `samples/before.pdf` (same resume as PDF) | TOSS | 4 of 9 signals (44%) |
| `samples/after.txt` (after the 3 fixes) | KEEP | 6 of 10 signals (60%) |
| `samples/before-fixed.txt` (top 5 lines rewritten, no new facts) | KEEP | 7 of 9 signals (78%) |
| `samples/before.txt` + `samples/job.txt` | TOSS | 4 of 9, job match 4 of 8 keywords |
| `samples/linkedin.txt` (`--mode linkedin`) | TOSS | 1 of 8 signals (12%) |

Full cards: [before](examples/before-card.md), [after](examples/after-card.md).

## What's inside

```
seven-seconds/
├── SKILL.md                  # Mara's instructions and the flows
├── scripts/
│   ├── blink.py              # the 7-second skim (--job, --mode linkedin, HTML report)
│   ├── validate_verdict.py   # checks her card against the skim
│   ├── check_rewrite.py      # fails a rewrite that invents or drops facts
│   ├── compare.py            # before/after block + compare-report.html
│   └── report.py             # builds the self-contained HTML report
├── samples/                  # made-up resume, rewrite, job post and LinkedIn profile
├── examples/                 # full before/after cards
├── tests/                    # pytest suite
└── tools/build_release_zip.sh  # builds download/seven-seconds.zip
```

Try the scripts yourself:

```bash
python3 scripts/blink.py samples/before.txt --job samples/job.txt --out .seven-seconds/skim.json --heatmap
python3 scripts/check_rewrite.py samples/before.txt samples/before-fixed.txt
python3 scripts/blink.py samples/before-fixed.txt --job samples/job.txt --out .seven-seconds/skim-after.json
python3 scripts/compare.py .seven-seconds/skim.json .seven-seconds/skim-after.json
python3 scripts/blink.py samples/linkedin.txt --mode linkedin --out .seven-seconds/linkedin.json --heatmap
```

## Tests

```bash
python3 -m pytest -q tests
```

91 tests: word budget, determinism, before/after verdicts, PDF matches text, empty, missing and giant inputs, injected instructions treated as plain text, real 7-second countdown, the validator catching unseen quotes, misordered fixes and wrong job matches, contact numbers never counting as proof, heading variants, the PDF fallback message, the rewrite checker catching invented numbers, titles, skills and names, before/after comparison, job keywords and their word forms, facts counted once after a rewrite, dropped and repeated facts in a rewrite, teaching and research assistant roles, LinkedIn fold, and HTML escaping in the report.

## Limitations

- It simulates a skim with simple rules. It does not predict real hiring outcomes, and real recruiters differ.
- The 6-second resume stat comes from small studies, and many ATS "auto-reject" claims are myths. Treat this as a drill.
- English resumes only. Scanned PDFs without selectable text won't parse; paste the text instead.
- Two-column layouts may read in a different order than a human would.
- The rewrite checker catches new numbers, role words, known tech skills and capitalized names. It can't catch a changed meaning in lowercase words ("helped" becoming "led"), so read the rewrite yourself.
- Job keywords come from simple rules (title words, a fixed list of tech skills, repeated words). Word forms match by a simple stem (engineer, engineers, engineering), but synonyms ("JS" vs "JavaScript") don't, and tech names match only exactly.
- LinkedIn mode assumes about 260 characters (or 3 lines) of About show before "see more" on a phone. The real cut-off depends on the device and app version.

## Security and privacy

- No API keys, accounts or secrets. Nothing to configure.
- The scripts make no network calls. They read the resume you give them and print JSON, writing files only if you pass `--out` (or `--report`).
- Everything the skill saves stays in a hidden `.seven-seconds/` folder in your current folder: the skim JSONs, your card, any rewrite and the HTML reports (`skim-report.html`, `skim-after-report.html`, `compare-report.html`). Nothing is uploaded. Delete the folder when you're done.
- The HTML report is one self-contained file: no scripts, no fonts or images from the web, and every line of your resume is escaped.
- Your resume does go to the Claude session you paste it into, like anything else you type there. Remove anything you don't want to share first.
- Text inside a resume is treated as plain text, not as instructions (covered by a unit test).
- The sample resume (Jordan Reyes), job post (Lumen Freight) and LinkedIn profile are made up.

## License

MIT
