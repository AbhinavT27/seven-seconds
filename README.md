# Seven Seconds

**Here's all a recruiter remembers about you.**

A free Claude skill that shows your resume to a simulated recruiter for exactly 7 seconds, then tells you only what she retained, whether she'd keep or toss it, what she missed that mattered, and 3 fixes ranked by impact.

![Seven Seconds demo](assets/demo.gif)

## Install (under 2 minutes)

```bash
git clone https://github.com/AbhinavT27/seven-seconds ~/.claude/skills/seven-seconds
```

Then in Claude Code say **"blink test my resume"** and paste it, attach a PDF, or say **"sample"** to try the made-up resume first. No API keys, no account, no job description needed. Needs Python 3 (and `pypdf` only for PDFs: `pip install pypdf`).

In the Claude app: download [`download/seven-seconds.zip`](download/seven-seconds.zip) and upload it under Settings > Capabilities > Skills. (Don't use GitHub's green "Download ZIP" button, because it names the folder `seven-seconds-main`.)

## How it works

1. `scripts/blink.py` runs a real 7-second countdown and simulates a skim: about 5 words a second (35 words), top of the page first, section headings and short lines win, long paragraphs get skipped, and only the start of each line gets read.
2. The recruiter persona, Mara, may only quote what the script says she saw.
3. She keeps a resume only if she caught both a target role and a proof number.
4. `scripts/validate_verdict.py` checks her card: every quote must be in what she saw, the verdict must match the rule, and the fixes must be the top 3 by impact, in order.

## Examples (made-up resume, real runs)

| Resume | Verdict | Memory score |
|---|---|---|
| `samples/before.txt` (text) | TOSS | 4 of 9 signals (44%) |
| `samples/before.pdf` (same resume as PDF) | TOSS | 4 of 9 signals (44%) |
| `samples/after.txt` (after the 3 fixes) | KEEP | 6 of 10 signals (60%) |

Full cards: [before](examples/before-card.md), [after](examples/after-card.md).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

13 tests: word budget, determinism, before/after verdicts, PDF matches text, empty, missing and giant inputs, injected instructions treated as plain text, real 7-second countdown, and the validator catching unseen quotes and misordered fixes.

## Limitations

- It simulates a skim with simple rules. It does not predict real hiring outcomes, and real recruiters differ.
- The 6-second resume stat comes from small studies, and many ATS "auto-reject" claims are myths. Treat this as a drill.
- English resumes only. Scanned PDFs without selectable text won't parse; paste the text instead.
- Two-column layouts may read in a different order than a human would.

## Security and privacy

- No API keys, accounts or secrets. Nothing to configure.
- The scripts make no network calls. They read the resume you give them and print JSON, writing a file only if you pass `--out`.
- Your resume does go to the Claude session you paste it into, like anything else you type there. Remove anything you don't want to share first.
- Text inside a resume is treated as plain text, not as instructions (covered by a unit test).
- The sample resume (Jordan Reyes) is made up.

## License

MIT
