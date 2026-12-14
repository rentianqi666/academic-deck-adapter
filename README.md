# academic-deck-adapter

A skill that turns a paper plus a PowerPoint template (and optionally an existing
deck) into an **editable, template-native academic presentation** — with a
page-level evidence map and a render-checked PDF export.

Built for the Playground task *学术 PPT 模板与格式适配* (`ppt-710fbc72`), but the
engine is template-agnostic and case-schema tolerant.

```bash
python scripts/run_case.py --case /input/case.json --work /app/work --out /app/output
```

## What it guarantees

| promise | how it is proven in the artefacts |
|-|-|
| the supplied template is really used | every page is created from a template layout; text lives in layout placeholders, `layout_audit.json` records which ones |
| text is never shrunk into illegibility | type ladder relative to the template's own sizes, body floor 14 pt, page split before truncation; `deviations.md` lists every step |
| figures keep their aspect ratio | contain-fit, deviation reported per page (target 0.000), upscale capped |
| every page points at its source | `evidence_map.json`: paper page, section path, quote, figure/table reference |
| the exported PDF matches the deck | page count, per-page text recall, image presence, embedded fonts, ink bounds (`render_report.json`) |
| nothing is silently dropped | migration content recall, untraceable-number list, `uncertainty[]` in `result.json` |

## Repository layout

```
SKILL.md                  the skill contract (read this first)
scripts/                  pipeline (stdlib + python-pptx; no network)
references/               contract, layout engine, figures, evidence, render checks,
                          troubleshooting, quality checklist
examples/                 synthetic case, example plan, trimmed example output
SUBMISSION.md             task write-up: problem, design, measured results
```

## Requirements

* Python 3.9+ with `python-pptx`, `Pillow` (PDF support optional: `pypdf`)
* optional but recommended: `soffice` (LibreOffice) for export verification,
  `pdftoppm`/`pdftotext` (poppler) for page previews and vector-figure crops

Missing optional tools degrade to a recorded partial check; they never abort the
run.

## Tests

```bash
python scripts/selftest.py --base /tmp/deck_selftest
```

Five scenarios (build, migrate, reflow, no-template, CJK) each assert template
inheritance, the legibility floor, aspect-true figures, evidence anchors, contract
echo and render status. Expected result: `RESULT: PASS`.

## A note on honesty

All numbers in `SUBMISSION.md` are measured by these scripts on a synthetic deck, a
synthetic paper and one real 15-page arXiv paper. They are **not** the organizer's
whiteboard, and this repository does not claim any official benchmark score.
