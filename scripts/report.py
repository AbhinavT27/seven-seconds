#!/usr/bin/env python3
"""Build the keepable HTML skim report from a skim JSON (and an optional
before/after comparison). One self-contained file: inline CSS, no scripts,
no network. Every string from the resume or job post is escaped.

Usage: python3 scripts/report.py SKIM.json [--out skim-report.html]
"""
import argparse
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

MYTH = ("The famous 6-second stat comes from small studies, and many ATS 'auto-reject' claims are myths. "
        "Treat this as a drill for a human skim, not a prediction of any real outcome.")

CSS = """
body{font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
max-width:860px;margin:2rem auto;padding:0 1rem;color:#1d1d1f;background:#fafafa}
h1{font-size:1.6rem;margin:0 0 .2rem}h2{font-size:1.15rem;margin:1.8rem 0 .6rem;border-bottom:1px solid #ddd;padding-bottom:.2rem}
.sub{color:#666;margin:0 0 1rem}.cards{display:flex;gap:.8rem;flex-wrap:wrap}
.card{background:#fff;border:1px solid #ddd;border-radius:10px;padding:.7rem 1rem;min-width:150px}
.card b{display:block;font-size:1.35rem}.keep{color:#0a7a33}.toss{color:#b3261e}
.heat{background:#fff;border:1px solid #ddd;border-radius:10px;padding:.4rem 0;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px}
.row{display:flex;gap:.6rem;padding:.15rem .8rem;white-space:pre-wrap;word-break:break-word}
.row .n{color:#999;min-width:2.2rem;text-align:right;flex-shrink:0}
.l0{background:#fff;color:#888}.l1{background:#fff4d6}.l2{background:#ffd79a}.l3{background:#ffb15c}
.row mark{background:transparent;font-weight:700;color:#000}
.hidden{color:#bbb;text-decoration:line-through}.fold{color:#777;font-style:italic;padding:.15rem .8rem;border-top:1px dashed #bbb;border-bottom:1px dashed #bbb}
.legend span{display:inline-block;padding:0 .5rem;margin-right:.3rem;border-radius:4px;font-size:12px}
ul{padding-left:1.2rem}li{margin:.2rem 0}.muted{color:#777}.tag{font-size:12px;color:#555;background:#eee;border-radius:4px;padding:0 .35rem}
table{border-collapse:collapse;width:100%;background:#fff}td,th{border:1px solid #ddd;padding:.3rem .5rem;text-align:left;font-size:14px}
.ok{color:#0a7a33;font-weight:600}.no{color:#b3261e;font-weight:600}.note{font-size:13px;color:#666;margin-top:2rem}
"""


def e(value) -> str:
    return html.escape(str(value), quote=True)


def _score(skim):
    m = skim["memory_score"]
    return f"{m['retained']} of {m['total']} ({m['percent']}%)"


def _job(skim):
    j = skim.get("job_match")
    return f"{j['landed']} of {j['total']}" if j else None


def _heatmap(skim):
    rows, folded = [], False
    for h in skim["heatmap"]:
        words = h["text"].split()
        n = h.get("seen_words")
        if h.get("hidden"):
            if not folded:
                rows.append('<div class="fold">··· see more ··· (hidden on a phone)</div>')
                folded = True
            rows.append(f'<div class="row l0 hidden"><span class="n">{h["line"]}</span><span>{e(h["text"])}</span></div>')
            continue
        if n:
            body = f"<mark>{e(' '.join(words[:n]))}</mark>" + (" " + e(" ".join(words[n:])) if n < len(words) else "")
        else:
            body = e(h["text"])
        rows.append(f'<div class="row l{int(h["level"])}"><span class="n">{h["line"]}</span><span>{body}</span></div>')
        if h.get("fold_at") is not None and not folded:
            rows.append('<div class="fold">··· see more ··· (hidden on a phone)</div>')
            folded = True
    return "\n".join(rows)


def _compare_section(cmp):
    def lst(items, empty):
        if not items:
            return f'<p class="muted">{e(empty)}</p>'
        return "<ul>" + "".join(f"<li>{e(i)}</li>" for i in items) + "</ul>"
    rows = [("Verdict", cmp["verdict"][0].upper(), cmp["verdict"][1].upper()),
            ("Memory score", cmp["memory"][0], cmp["memory"][1])]
    if cmp.get("job"):
        rows.append(("Job match", cmp["job"][0], cmp["job"][1]))
    table = "".join(f"<tr><th>{e(a)}</th><td>{e(b)}</td><td>{e(c)}</td></tr>" for a, b, c in rows)
    return (f"<h2>Before / after</h2><table><tr><th></th><th>Before</th><th>After</th></tr>{table}</table>"
            f"<h3>Now landing</h3>{lst(cmp['now_landing'], 'No new signals landed.')}"
            f"<h3>Fixes cleared</h3>{lst(cmp['fixes_cleared'], 'No fixes cleared yet.')}"
            f"<h3>Still missed</h3>{lst(cmp['still_missed'], 'Nothing that mattered was missed.')}"
            f"<h3>New fixes</h3>{lst(cmp['new_fixes'], 'No new fixes.')}")


def build_report(skim, source="resume", compare=None) -> str:
    mode = skim.get("mode", "resume")
    verdict = skim["verdict"]
    cards = [f'<div class="card">Verdict<b class="{e(verdict)}">{e(verdict.upper())}</b></div>',
             f'<div class="card">Memory score<b>{e(_score(skim))}</b></div>',
             f'<div class="card">Words seen<b>{e(skim["words_seen"])} of {e(skim["total_words"])}</b></div>']
    if skim.get("job_match"):
        cards.append(f'<div class="card">Job match<b>{e(_job(skim))}</b></div>')
    caught = "".join(f'<li><span class="tag">line {r["line"]}</span> “{e(r["seen"])}”</li>' for r in skim["retained"])
    missed = "".join(f'<li><span class="tag">line {m["line"]}</span> {e(m["token"])} <span class="muted">({e(m["type"])})</span></li>'
                     for m in skim["missed"]) or '<li class="muted">Nothing that mattered was missed.</li>'
    fixes = skim["fix_candidates"]
    top = "".join(f"<li>{e(f['fix'])} <span class=\"muted\">[{e(f['id'])}]</span></li>" for f in fixes[:3])
    more = "".join(f"<li class=\"muted\">{e(f['fix'])}</li>" for f in fixes[3:])
    fix_html = (f"<ol>{top}</ol>" if top else '<p class="muted">No fixes: the skim was clean.</p>') + \
               (f"<p class=\"muted\">Also worth doing:</p><ul>{more}</ul>" if more else "")
    parts = [
        "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>Seven Seconds skim report: {e(source)}</title><style>{CSS}</style></head><body>",
        f"<h1>Seven Seconds skim report</h1><p class=\"sub\">{e(source)} · "
        f"{'LinkedIn profile' if mode == 'linkedin' else 'resume'} · {e(skim['seconds'])}-second skim · "
        f"{e(skim['verdict_rule'])}</p>",
        f'<div class="cards">{"".join(cards)}</div>',
    ]
    if compare:
        parts.append(_compare_section(compare))
    parts += [
        "<h2>What she caught</h2>", f"<ul>{caught}</ul>",
        "<h2>What she missed that mattered</h2>", f"<ul>{missed}</ul>",
        "<h2>Fixes, biggest first</h2>", fix_html,
    ]
    if skim.get("job"):
        job = skim["job"]
        rows = "".join(
            f"<tr><td>{e(s['token'])}</td><td>{e(s['count_in_job'])}</td>"
            f"<td>{'line ' + e(s['line']) if s['line'] else '<span class=\"muted\">not in resume</span>'}</td>"
            f"<td class=\"{'ok' if s['retained'] else 'no'}\">{'landed' if s['retained'] else 'missed'}</td></tr>"
            for s in job["signals"])
        jf = "".join(f"<li>{e(f['fix'])}</li>" for f in job["fix_candidates"][:5])
        parts += ["<h2>For this job</h2>",
                  f"<p>{e(_job(skim))} job keywords landed in the {e(skim['seconds'])} seconds. {e(job['note'])}</p>",
                  f"<table><tr><th>Keyword</th><th>Times in job post</th><th>Where</th><th>In the skim</th></tr>{rows}</table>",
                  (f"<ol>{jf}</ol>" if jf else '<p class="muted">Every job keyword landed.</p>')]
    legend = ('<p class="legend"><span class="l3">read</span><span class="l2">partly read</span>'
              '<span class="l1">barely touched</span><span class="l0">not seen</span> '
              '<span class="muted">Bold = the exact words she saw.</span></p>')
    parts += ["<h2>Attention heatmap</h2>", legend, f'<div class="heat">{_heatmap(skim)}</div>']
    if mode == "linkedin" and skim.get("fold"):
        parts.append(f'<p class="muted">{e(skim["fold"]["assumption"])}</p>')
    parts += [f'<p class="note">{e(MYTH)}</p>',
              '<p class="note">Made locally by Seven Seconds. Nothing in this file was sent anywhere.</p>',
              "</body></html>"]
    return "\n".join(parts) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("skim", help="skim JSON written by blink.py --out")
    ap.add_argument("--out", help="where to write the HTML (default: next to the skim JSON)")
    args = ap.parse_args(argv)
    try:
        skim = json.loads(Path(args.skim).read_text(encoding="utf-8"))
        skim["memory_score"], skim["heatmap"]
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: couldn't read a skim JSON from {args.skim} ({exc.__class__.__name__})", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else Path(args.skim).with_name(f"{Path(args.skim).stem}-report.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_report(skim, source=skim.get("source") or Path(args.skim).name), encoding="utf-8")
    print(f"Export: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
