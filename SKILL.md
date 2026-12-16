---
name: academic-deck-adapter
description: >-
  Adapt a research paper and a PowerPoint template (and optionally an existing
  deck) into an editable, template-native academic presentation. Slides are built
  from the template's own layouts and placeholders, text keeps a legibility floor,
  figures keep their aspect ratio, every page carries a claim and a
  paper/section/figure anchor, and the exported PDF is checked page by page. Use
  when a paper must become a talk, when an existing deck must be migrated to a
  target template without losing content, or when a slide deck needs an auditable
  page-to-evidence mapping.
---

# Academic deck adapter

A deterministic layout engine plus a page plan. The engine owns template fidelity,
fit and verification; the plan owns what each page claims. Every decision is
written down in `layout_audit.json`, `deviations.md` and `result.json`, so a
reviewer can re-run the same case and compare page by page.

## Runtime card — follow this path first

- Skill root (installed): `/skills/weekly-skill` (the directory of this file).
- Active case input: `/input/case.json` and `/input/task.md`.
- Work directory: `/app/work`. Final artifacts: `/app/output`.
- The active case is the only source of content. **Never use files from
  `examples/` as answers for the active case**; they are synthetic fixtures.
- Do not assume the current working directory is the skill root. Use the
  absolute entry path below; the entry script resolves its own module directory.

### Step 1 — always: run the baseline once

```sh
if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
"$PY" "/skills/weekly-skill/scripts/run_case.py" \
  --case "/input/case.json" --work "/app/work" --out "/app/output"
```

This writes a valid `/app/output` (baseline plan, deck, evidence, result) and
`/app/work/digest.json` + `/app/work/plan.json` (a claim-first draft plan).
Missing LibreOffice or poppler only degrades the export check; it never blocks
the deck.

### Step 2 — optional but recommended: improve the claim-first plan

The baseline draft is deterministic. If you have budget left, read
`/app/work/digest.json` (or `digest.md`) and rewrite `/app/work/plan.json`
before rebuilding:

1. One page = one claim. Write the title as a short claim sentence or a sharp
   question; do not use bare section names (Background, Methods, Results).
2. 2–4 bullets per page. Every bullet is a verbatim source sentence or a
   verbatim clause; attach `evidence`: `{page, section, quote}` where `quote` is
   the full source sentence, and `claim_support.quotes` for the page claim.
3. Numbers, units, sample sizes and figure/table ids must come from the digest
   verbatim; never round, convert or invent them.
4. Order pages as a story: question → gap → method → evidence/result →
   limitation → take-away. Skip a step only if the paper has no such evidence.
5. Speaker notes: 2–4 spoken sentences that explain the claim and the evidence;
   no new facts.
6. Rebuild with the verification gate:

```sh
if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
"$PY" "/skills/weekly-skill/scripts/run_case.py" \
  --case "/input/case.json" --work "/app/work" --out "/app/output" \
  --plan "/app/work/plan.json" --strict
```

The strict gate blocks on **any** unverified quote, untraceable number, unknown
figure reference or migrated content loss: the command exits non-zero and does
not modify `/app/output`. If it fails, read `/app/work/lint_report.json`, fix or
drop the offending bullet/quote, and re-run. If you run out of time, **the
step-1 baseline in `/app/output` remains valid** — do not delete it.

The plan schema and the verification rules are in `references/contract.md` and
`references/evidence.md`.

### Completion gate (check before you finish)

1. `/app/output/result.json` exists and parses as JSON.
2. `result.json.case_id` equals the active case id.
3. `result.json.status` is `ok`, or `partial`/`failed` with a non-empty
   `uncertainty`/`next_action` saying why.
4. The editable `.pptx` named by `result.json` exists and is non-empty.
5. `/app/output/evidence_map.json`, `/app/output/contract_report.json`,
   `/app/output/quality_summary.json`, `/app/output/SUMMARY.md` and
   `/app/output/manifest.json` exist.
6. Every field declared by the case's `output_contract` (or by an
   `execution-contract` / `interface-example` document found in `/input`)
   appears in `result.json` (top level or `contract_echo`); any unmapped field
   is listed in `contract_report.json`.
7. `quality_summary.claim_like_rate` shows that content pages have claim titles
   (the deterministic draft already does; keep it when you edit).
8. No critical stage error is hidden: `result.json.errors[]` and
   `/app/work/run_log.jsonl` agree with `status`.

If the case has no readable source material (no paper and no starting deck), the
correct outcome is `failed` with a concrete `next_action` — **never an invented
or empty deck**.

If the required Python packages are missing, `result.json` says so and
`next_action` names the install line; the fix is:

```sh
python3 -m pip install -r "/skills/weekly-skill/requirements.txt" \
  || python -m pip install -r "/skills/weekly-skill/requirements.txt"
```

## Reading the result

```sh
python3 -c "import json;d=json.load(open('/app/output/result.json'));print(d['status'],d['case_id']);print(d.get('uncertainty'));print(d.get('next_action'))"
python3 -c "import json;d=json.load(open('/app/output/quality_summary.json'));print(d['claim_like_rate'],d['completeness_recall'],d['render_status'])"
python3 -c "import json;d=json.load(open('/app/output/layout_audit.json'));print(d['summary'])"
python3 -c "import json;d=json.load(open('/app/output/render_report.json'));print(d['status'],d['checks'])"
cat /app/output/SUMMARY.md
```

Key numbers: `summary.inheritance_violations` must be `[]`,
`summary.min_body_pt` at or above the floor, `summary.max_figure_aspect_deviation`
near 0, `checks.text_recall_min` ≥ 0.85, `checks.images_present` true,
`checks.ink_within_page` true, `quality_summary.claim_like_rate` high on content
pages, and migration `completeness_recall` near 1 with no `dropped_objects`.

## Inputs

| input | how it is found | fallback |
|-|-|-|
| paper | files referenced by `case.json`, else the largest nearby document (`.pdf`, `.docx`, `.tex`, `.md`, `.txt`, `.html`) | no paper + no deck → `failed`; deck only → `partial` |
| template | an explicit case field, or the pptx whose role is `template` in `task.md`, else name hints, else fewest content slides | 16:9 master/layout template is generated and recorded |
| starting deck | an explicit case field, `task.md` mention, name hints, else most text | single pptx with ≥3 content slides is used as both template and deck (reflow) |
| figures | `figure.path` / `figures[]`, images in the deck, rasters inside the paper PDF, chart rasters from the source deck, or a page crop around the caption | a caption card is placed and `figure-missing` recorded |
| tables | pipe tables in Markdown / DOCX (rows joined with ` | `) joined to the `Table N` caption registry; deck tables are migrated verbatim | no table page is invented; `plan_lint` records table counts |
| charts (starting deck) | native charts are rasterised from the source deck; if that tool is absent an explicit caption card is placed | recorded per page, never silently dropped |
| contract | `output_contract` / `outputContract` / `contract` (object, array or nesting) plus fields found in `/input` documents named like `execution-contract`, `schema`, `interface-example`, `deliverables` | canonical fields only |

Role decisions, candidate paths, source hashes, contract document sources and any
ambiguity are recorded in `input_summary.json`, `contract_report.json` and
`result.json.input_manifest`. Nothing is guessed silently: an ambiguous role is
flagged, not hidden.

## Outputs (`/app/output`)

| file | content |
|-|-|
| `deck.pptx` | editable deck; every content page comes from a template layout |
| `deck.pdf` · `previews/page-*.png` | LibreOffice export and one raster per page |
| `result.json` | machine-readable result; contract fields echoed; `status`, `errors`, `next_action` |
| `SUMMARY.md` | one-page human-readable overview of this run |
| `quality_summary.json` | flat quality metrics: inheritance, fit, figures, render, evidence, claims, contract |
| `evidence_summary.json` | per-page claim, source count, figure/table and notes summary |
| `evidence_map.json` | page → paper page, section path, quote, figure/table reference |
| `contract_report.json` | every declared contract field, its mapping, field sources, documents, nested tree |
| `layout_audit.json` | layout per page, placeholders filled, fallbacks, type sizes |
| `deviations.md` · `comparison.md` | per-page decisions; self-measured before/after table |
| `digest.json` · `digest.md` | evidence-only index used for claim-first planning |
| `speaker_notes.md` | speaker notes for every page |
| `plan.json` · `lint_report.json` · `render_report.json` · `manifest.json` | plan, pre-build gate, export check, hashes |

## Operating principles

- **Template inheritance is structural**: text goes into the layout's own
  placeholders and stays placeholder-bound; free shapes only where the template
  has no suitable placeholder, always on geometry taken from the template.
- **Type is never shrunk into illegibility**: ladder relative to the template's
  own sizes, body floor 14 pt, pages grow then split before any truncation, and
  every step is recorded.
- **Figures keep their aspect ratio**: contain-fit, 2× upscale cap, DPI recorded.
  Extra pictures/tables/charts from a starting deck become explicit pages; none
  are dropped silently.
- **Nothing is invented**: bullet wording is copied from the paper or the
  starting deck; quotes are verified verbatim and numbers must be traceable.
  Claim titles are editorial summaries supported by the page's evidence; they
  must not add facts, comparisons or numbers not present in the evidence.
- **Honest status**: missing required input or dependency yields `failed` with a
  `next_action`; degraded checks yield `partial`; `ok` means the gates passed.

## Dependencies

Required: Python 3.9+, `python-pptx`, `Pillow`. Optional: `pypdf` (PDF text when
poppler is absent), `python-docx` (DOCX reading; a standard-library fallback uses
`zipfile` + `ElementTree` when it is absent), LibreOffice (`soffice`), poppler
(`pdftotext`, `pdftoppm`), tesseract (OCR fallback for image-only PDFs), PyYAML
(only for the package self-check). `requirements.txt` lists the Python packages.
Missing optional tools only degrade checks; missing required packages produce
an explicit `failed` result.

## Limits

- No visual design: it adapts to a template that already exists.
- Bullet sentences are verbatim or verbatim clauses; awkward source sentences stay
  awkward. Claim titles are the only editorial text and stay evidence-bound.
- No SmartArt or animation editing. Native charts are rasterised into a picture or
  kept as an explicit caption card; they are not re-editable chart objects.
- Vector figures are rasterised (~200 dpi crop); check `evidence_map.figure.method`.
- Scanned PDFs need poppler + tesseract for the OCR fallback; when they are absent
  the run fails with a `next_action` rather than inventing content. OCR text is
  flagged in `result.uncertainty`.
- Templates may be 4:3 or expose only a couple of layouts; slide size and the
  available layouts are read from the template, and no layout is assumed to exist.

## Files

```
SKILL.md                     runtime card and contract (read this first)
requirements.txt             python-pptx, Pillow
scripts/run_case.py          one-command pipeline, absolute-path safe
scripts/preflight.py         package + frontmatter + entry self-check
scripts/ingest.py            case resolution, role decisions, paper reading, figures, contract docs
scripts/digest.py            evidence digest CLI (also written by run_case)
scripts/autoplan.py          claim-first plan drafting (migration / paper outline) + notes
scripts/plan_lint.py         pre-build verification gate (quotes, numbers, figures, claims, recall)
scripts/deck_build.py        layout engine: placeholders, fit ladder, figures, chrome
scripts/render_check.py      pptx -> pdf -> png verification
scripts/finalize.py          result.json, summaries, contract report, evidence map, manifest
scripts/selftest.py          synthetic regression scenarios (19)
scripts/pptx_io.py           theme/layout/placeholder introspection, deck reading
scripts/common.py            text metrics, normalisation, subprocess helpers
references/                  contract, layout engine, figures, evidence, render checks,
                             troubleshooting, quality checklist
examples/                    synthetic fixtures and a synthetic example output
```
