# academic-deck-adapter

A skill that turns a paper plus a PowerPoint template (and optionally an existing
deck) into an **editable, template-native academic presentation** — with a
page-level evidence map and a render-checked PDF export.

Built for the Playground task *学术 PPT 模板与格式适配* (`ppt-710fbc72`), but the
engine is template-agnostic and case-schema tolerant.

## Quick start

The skill is installed at `/skills/weekly-skill` and reads the active case from
`/input/case.json` + `/input/task.md`:

```bash
if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
"$PY" "/skills/weekly-skill/scripts/run_case.py" \
  --case "/input/case.json" --work "/app/work" --out "/app/output"
```

For a local checkout, replace `/skills/weekly-skill` with this repository path.
The entry script resolves its own directory, so the working directory is
irrelevant.

The baseline run is already a claim-first draft: it writes `/app/work/digest.json`
and `/app/work/plan.json`. An agent may rewrite the plan from the digest (one
claim per page, 2–4 verbatim-evidence bullets) and rebuild with
`--plan /app/work/plan.json --strict`; the `--strict` gate verifies every
quote/number/figure before building.

## What it guarantees

| promise | how it is proven in the artefacts |
|-|-|
| the supplied template is really used | every page is created from a template layout; text lives in layout placeholders, `layout_audit.json` records which ones |
| text is never shrunk into illegibility | type ladder relative to the template's own sizes, body floor 14 pt, page split before truncation; `deviations.md` lists every step |
| figures keep their aspect ratio | contain-fit, deviation reported per page (target 0.000), upscale capped |
| pages make an argument | every content page has a `claim`; `claim_support` quotes and bullet quotes pass the verbatim gate; `claim_like_rate` in `quality_summary.json` |
| every page points at its source | `evidence_map.json`: paper page, section path, quote, figure/table reference |
| the exported PDF matches the deck | page count, per-page text recall, image presence, embedded fonts, ink bounds (`render_report.json`) |
| nothing is silently dropped | migration content recall plus picture/table/chart object counts; extra text boxes become bullets; extra objects become pages; `uncertainty[]` in `result.json` |
| the result is contract-shaped | every `output_contract` field is echoed and listed in `contract_report.json`, unmapped fields included |
| contract documents are honored | `/input` files named `execution-contract` / `schema` / `interface-example` are parsed for fields and listed with provenance |
| input formats are not blocked by optional packages | DOCX is read with python-docx when available and with a stdlib zipfile/ElementTree fallback otherwise |
| unusual templates and decks still work | 4:3 templates, templates with only two layouts, and text-box-only starting decks are handled and tested |
| scanned PDFs have an honest path | if poppler + tesseract exist, pages are OCR'd; if not, the run fails with a `next_action` and never invents a deck |
| paper tables are not ignored | Markdown/DOCX pipe tables become a table page with verbatim header and rows; header/caption is anchored as evidence |
| every page claim is distinct | deterministic planning rejects near-duplicate claim titles across pages |
| tables look like part of the template | header uses theme `accent1` with white bold text, rows are banded |
| failure is honest | no source material / missing dependency → `status: failed` with `next_action`, never an empty deck |

## Repository layout

```
SKILL.md                  the skill contract and runtime card (read this first)
requirements.txt          python-pptx, Pillow
scripts/                  pipeline (stdlib + python-pptx; no network) + preflight + selftest
references/               contract, layout engine, figures, evidence, render checks,
                          troubleshooting, quality checklist
examples/                 synthetic fixtures, an example plan and a trimmed example output
SUBMISSION.md             task write-up: problem, design, measured results
CHANGELOG.md              v0.1.0 (5/100) -> v0.2.0 (63.67/100) -> v0.3.0 (claim-first + migration fidelity)
```

## Requirements

* Python 3.9+ with `python-pptx`, `Pillow` (PDF support optional: `pypdf`)
* optional but recommended: `soffice` (LibreOffice) for export verification,
  `pdftoppm`/`pdftotext` (poppler) for page previews and vector-figure crops
* optional: `PyYAML` (only `scripts/preflight.py` uses it to certify the
  SKILL.md frontmatter)

Missing optional tools degrade to a recorded partial check; they never abort the
run.

## Preflight (run before every submission)

```bash
python scripts/preflight.py --dir . --expect-skill academic-deck-adapter
```

Validates the SKILL.md frontmatter with a real YAML parser, the package limits
(≤50 text files, ≤500 KB each, ≤2 MB total, no symlinks/binaries/`__pycache__`),
the entry script (compiles, bootstraps `sys.path`, answers `--help` from an
unrelated working directory) and the dependency declaration. `RESULT: PASS` is
required by this project's submission checklist.

## Tests

```bash
python scripts/selftest.py --base /tmp/deck_selftest
```

Nineteen scenarios: build, migrate, reflow, no-template, CJK edge, deep/nested
contract, ambiguous template-vs-deck role, empty input (must end `failed` with
`next_action`), a CLI run from an unrelated working directory, migration
fidelity (text boxes, two tables, two pictures, native chart, two-line title),
an agent-authored claim-first plan accepted under `--strict`, a blocked
hallucinated plan that leaves the baseline untouched, and contract document
discovery, plus DOCX paper, 4:3 template, minimal-layout template,
text-box-only deck, scanned-PDF and paper-table scenarios. The frontmatter YAML
gate runs first. Expected result: `RESULT: PASS`.

## Changelog

`CHANGELOG.md` records v0.2.0 (valid YAML frontmatter, absolute-path runtime card,
`sys.path` bootstrap, emergency `result.json`, contract report, input manifest,
honest `failed`), v0.3.0 (evidence digest, claim-first planning,
migration-fidelity fixes, contract document discovery, one-page summary) and
v0.4.0 (DOCX fallback, OCR fallback, 4:3/minimal/textbox-only inputs), and
v0.5.0 (paper tables, distinct claims, styled tables, fallback palette).

## A note on honesty

All numbers in `SUBMISSION.md` are measured by these scripts on a synthetic deck, a
synthetic paper and one real 15-page arXiv paper. They are **not** the organizer's
whiteboard, and this repository does not claim any official benchmark score.
