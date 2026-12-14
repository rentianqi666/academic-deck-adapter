---
name: academic-deck-adapter
description: Turn a paper and a PowerPoint template (and optionally an existing deck) into an editable, template-native academic presentation: slides are built from the template's own layouts and placeholders, text is fitted with a legibility floor instead of shrunk, figures keep their aspect ratio, every page carries a paper/section/figure anchor, and the exported PDF is checked page by page. Use when a scientific talk must be migrated to a journal or institute template, when an existing deck has to be re-laid-out without losing content, or when a paper has to become a reproducible slide deck with an auditable page-to-evidence mapping.
---

# Academic deck adapter

A deterministic layout engine plus a page plan. The engine owns template fidelity,
fit and verification; the plan owns what each page claims. Everything the engine
decides is written down in `layout_audit.json` and `deviations.md`, so a reviewer
can re-run the same case and compare page by page.

## When to use it

Use it when the deliverable is a **presentation file** and the acceptance criteria
are about layout, template inheritance, figure fidelity and traceability:

* a paper (PDF/DOCX/TeX/Markdown) must become a talk in a fixed template;
* an existing deck must move onto a new master/layout set *without losing pages*;
* someone will check whether each slide's numbers and figure references match the
  source, and whether the exported PDFs match the pptx.

Do **not** use it for: free-form slide design with no source material, animation
authoring, or producing marketing copy. Every sentence it writes is either copied
verbatim from the source or migrated from the starting deck; it does not invent
scientific claims.

## Quick start

```bash
# environment check (skip when the runtime image already ships these)
python -c "import pptx, PIL; print('deps ok')" || python3 -c "import pptx, PIL; print('deps ok')"

# one command: case.json -> deck + evidence map + result.json
python scripts/run_case.py --case /input/case.json --work /app/work --out /app/output

# inspect what it found and what it will do
python scripts/ingest.py --case /input/case.json --work /app/work --print

# optional: author the page plan yourself, then rebuild with it
python scripts/autoplan.py --work /app/work          # writes plan.json to edit
python scripts/run_case.py --case /input/case.json --work /app/work --out /app/output \
    --plan /app/work/plan.json --strict
```

`python scripts/selftest.py` runs five synthetic scenarios (build, migrate, reflow,
no-template, CJK) and asserts the promises below; see `references/quality-checklist.md`
for the expected numbers.

`python` here means whichever of `python3` / `python` the runtime provides. The
scripts need the standard library plus `python-pptx` and `Pillow` (`pypdf` is
optional, used when it is installed). LibreOffice (`soffice`) and poppler
(`pdftoppm`, `pdftotext`) are optional: without them the deck and every audit are
still produced, and `render_report.json` records exactly which checks were skipped.

## Inputs

The case directory is read tolerantly, because the harness schema is not fixed:

| input | how it is found | fallback |
|-|-|-|
| paper | any `.pdf`, `.docx`, `.tex`, `.md`, `.txt`, `.html` referenced by `case.json`, else the largest nearby document | empty paper: pages come from the deck or the title only |
| template | a pptx named `*template*`/`*master*`/`*theme*`; else the pptx with the fewest content slides | a 16:9 master/layout template is **generated** and the fallback is recorded |
| starting deck | a pptx named `*deck*`/`*slides*`/`*start*`; else the pptx with the most text | a single pptx with ≥3 content slides is used as *both* template and deck (in-place reflow) |
| figures | files listed under `figures`; else images embedded in the deck; else rasters inside the paper PDF; else a page crop around the caption | a caption card is placed and `figure-missing` is recorded |
| brief | `audience`, `duration_min`, `slide_count`, `language`, `title` | neutral defaults |
| contract | `output_contract` / `outputContract` / `contract` | canonical fields only |

Recognised-but-unused keys are listed in `input_summary.json`, so an unexpected
schema is diagnosable instead of silently ignored.

## What a run produces

| file | content |
|-|-|
| `deck.pptx` | editable deck; every content page is created from a template layout |
| `deck.pdf` | LibreOffice export used for the render checks |
| `previews/page-*.png` | one raster per page, exactly as exported |
| `evidence_map.json` | page → sources (paper page, section, quote, figure refs) |
| `layout_audit.json` | chosen layout per page, placeholders filled, fallbacks, type sizes |
| `deviations.md` | every fit/split/narrow/truncate decision, page by page |
| `comparison.md` | self-measured before/after table for migration runs |
| `plan.json` | the page plan that produced the deck (editable, deterministic) |
| `lint_report.json` | the pre-build gate: quote/number/figure verification |
| `render_report.json` | per-page export checks: text, images, fonts, ink bounds |
| `result.json` | machine-readable result; contract fields echoed at top level |
| `manifest.json` | size + sha256 of every artefact |

`status` in `result.json` is `ok`, `partial` or `failed`; `partial` always comes
with a populated `uncertainty` list saying which check degraded and why.

## The page plan

`plan.json` is the only thing an author needs to touch:

```json
{
 "schema": "deck_plan/v1",
 "meta": {"title": "...", "subtitle": "...", "footer": "...", "language": "en"},
 "slides": [
  {"id": "s01", "role": "title", "title": "...", "subtitle": "..."},
  {"id": "s02", "role": "content", "title": "Methods",
   "bullets": [{"text": "verbatim sentence", "level": 0,
                "evidence": [{"page": 4, "section": "2.1 Study design",
                              "quote": "verbatim sentence"}]}],
   "figure": {"ref": "Figure 2", "caption": "...", "page": 5},
   "table": {"header": ["plot", "RMSE"], "rows": [["A", "0.027"]]},
   "columns": [{"title": "left", "bullets": []}, {"title": "right", "bullets": []}],
   "notes": "speaker script"}
 ]
}
```

`role` is one of `title`, `section`, `content`, `two`, `picture`. `**bold**`
inside a bullet becomes a bold run. Two-column pages use `columns`; table pages use
`table`; a page may carry bullets *and* a figure (the body narrows and the figure
takes the derived right column).

Authoring rules the gate enforces before anything is rendered:

1. every bullet carries an anchor (`page` + `section` + `quote`);
2. every anchor quote must exist in the paper (space/punctuation-insensitive) or in
   the starting deck — otherwise it is listed as `unverified`, never silently used;
3. every number of two or more digits must be traceable to the paper or the deck;
4. every `Figure N` / `图 N` / `Table N` mention must exist in the paper's caption
   registry (when the paper has one);
5. a migrated page must retain ≥95% of its source tokens (recall is reported).

`--strict` turns (1)–(5) into build blockers. The default mode records them and
lets the deck build, because a partially verified deck with a precise defect list
is more useful than no deck.

## Non-negotiables

* **Template inheritance is structural, not cosmetic.** Text is written into the
  layout placeholders that `add_slide(layout)` produces; placeholders stay
  placeholders (`is_placeholder == True`) and keep their `p:ph` binding. Free
  shapes appear only where the template has no suitable placeholder, always on
  geometry derived from the template's own boxes, and are counted in the audit.
* **Type is never shrunk into illegibility.** The ladder is
  `1.00 → 0.94 → 0.88 → 0.82 → 0.76 → 0.70` of the template's own size, floored at
  `--min-body-pt` (default 14 pt) and 24 pt for titles. When the floor is reached
  the box grows inside the template's safe area; only then does the page split into
  a continuation page. Truncation is possible but always recorded.
* **Figures are never stretched.** Contain-fit inside the container, aspect
  deviation reported (target 0.000), upscale capped at 2× native pixels, DPI
  recorded per page.
* **Nothing is invented.** Wording comes from the paper or the deck; the engine
  adds only structural text (page numbers, footer, continuation labels).
* **Every decision is written down.** If it is not in `layout_audit.json`,
  `deviations.md` or `result.json`, it did not happen.

## Reading the reports

```bash
# what layouts were used, what fell back, what was split
python -c "import json;d=json.load(open('/app/output/layout_audit.json'));print(d['summary'])"

# page-level fidelity
python -c "import json;d=json.load(open('/app/output/render_report.json'));print(d['status'],d['checks'])"

# which page rests on which evidence
python -c "import json;d=json.load(open('/app/output/evidence_map.json'));[print(p['page'],p['title'],len(p['sources'])) for p in d['pages']]"
```

Key numbers to look at: `summary.inheritance_violations` must be `[]`,
`summary.distinct_title_boxes` should be 1 for content pages, `summary.min_body_pt`
must be ≥ the floor, `checks.text_recall_min` ≥ 0.85, `checks.images_present` true,
`checks.ink_within_page` true.

## Failure handling

| situation | behaviour |
|-|-|
| no pptx template | generate a 16:9 master/layout template, mark `template_source: generated`, add an uncertainty entry |
| template cannot be opened | same as above; the failing path is kept in `run_log.jsonl` |
| no paper text | build from the deck plan; anchors become `deck`-sourced; `uncertainty` says so |
| PDF has no embedded figure raster | crop the band above the figure caption with poppler; if poppler is absent, place a caption card and record `figure-missing` |
| LibreOffice missing | skip rendering, `render.status: degraded`, everything else still produced |
| poppler missing | no previews, `ink_within_page: null`, recorded |
| title-less layout | title goes to a geometry-derived text box, counted in `fallback_shapes` |
| template slides contain sample content | they are removed before building; the count is recorded |
| CJK text with no East-Asian theme font | a CJK fallback typeface is set on runs and recorded |
| a page cannot fit at the floor | split into `(cont.)` pages, counted in `summary.splits` |

Every stage is wrapped: a crash records `stage.error` in `run_log.jsonl` and
`errors[]` in `result.json`, and the remaining stages still try to produce the
best artefact. The pipeline never exits non-zero when a `result.json` was written.

## Limits

* It does not design a visual identity; it adapts to one that already exists.
* It does not paraphrase science: if the source sentence is awkward, the slide is
  awkward — fix the plan, not the engine.
* Table styling beyond native tables, SmartArt, and animations are out of scope.
* Vector figures are rasterised (≈200 dpi crop); check `evidence_map.figure.method`
  if print quality matters.
* Font substitution is *detected and reported*, not fixed: the runtime image's
  fonts are the runtime image's business.

## Files

```
SKILL.md                     this file
scripts/run_case.py          one-command pipeline
scripts/ingest.py            case resolution, paper reading, figure extraction
scripts/autoplan.py          plan drafting (migration / paper outline) + notes
scripts/plan_lint.py         the pre-build verification gate
scripts/deck_build.py        layout engine: placeholders, fit ladder, figures, chrome
scripts/render_check.py      pptx -> pdf -> png verification
scripts/finalize.py          result.json, evidence map, deviations, manifest
scripts/selftest.py          five synthetic scenarios with assertions
scripts/pptx_io.py           theme/layout/placeholder introspection
scripts/common.py            text metrics, normalisation, subprocess helpers
references/                  contract, layout engine, figures, evidence, render checks,
                             troubleshooting, quality checklist
examples/                    a synthetic case, a plan, and a trimmed example output
```
