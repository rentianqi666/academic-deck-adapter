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

## What it guarantees

| promise | how it is proven in the artefacts |
|-|-|
| the supplied template is really used | every page is created from a template layout; text lives in layout placeholders, `layout_audit.json` records which ones |
| text is never shrunk into illegibility | type ladder relative to the template's own sizes, body floor 14 pt, page split before truncation; `deviations.md` lists every step |
| figures keep their aspect ratio | contain-fit, deviation reported per page (target 0.000), upscale capped |
| every page points at its source | `evidence_map.json`: paper page, section path, quote, figure/table reference |
| the exported PDF matches the deck | page count, per-page text recall, image presence, embedded fonts, ink bounds (`render_report.json`) |
| nothing is silently dropped | migration content recall, untraceable-number list, `uncertainty[]` in `result.json` |
| the result is contract-shaped | every `output_contract` field is echoed and listed in `contract_report.json`, unmapped fields included |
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
CHANGELOG.md              v0.1.0 (5/100 attempt) -> v0.2.0 (control-plane fixes)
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

Nine scenarios: build, migrate, reflow, no-template, CJK edge, deep/nested
contract, ambiguous template-vs-deck role, empty input (must end `failed` with
`next_action`), and a CLI run from an unrelated working directory. The frontmatter
YAML gate runs first. Expected result: `RESULT: PASS`.

## Changelog

`CHANGELOG.md` records v0.2.0: valid YAML frontmatter, absolute-path runtime card,
`sys.path` bootstrap, stdlib-only emergency `result.json`, contract report,
input manifest, honest `failed` status, and the new regression scenarios.

## A note on honesty

All numbers in `SUBMISSION.md` are measured by these scripts on a synthetic deck, a
synthetic paper and one real 15-page arXiv paper. They are **not** the organizer's
whiteboard, and this repository does not claim any official benchmark score.
