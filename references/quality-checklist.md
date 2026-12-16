# Quality checklist

Two lists: what a reviewer should be able to verify in ten minutes, and what the
self-test asserts mechanically.

## 1. Reviewer walk-through (ten minutes, no code reading)

| # | check | where |
|-|-|-|
| 1 | the deck opens and is editable | `deck.pptx` |
| 2 | every content page uses a layout from the supplied template | `layout_audit.slides[].layout_part`, `summary.pages_on_template_layout` |
| 3 | text sits in placeholders, not loose text boxes | `layout_audit.slides[].placeholder_count` vs `fallback_count` |
| 4 | one title geometry across content pages | `summary.distinct_title_boxes` (1–2, one per layout family) |
| 5 | no page shrank below the legibility floor | `summary.min_body_pt` |
| 6 | no figure is stretched | `summary.max_figure_aspect_deviation` (0.0) |
| 7 | every page has speaker notes | `summary.pages_missing_notes` (0) |
| 8 | every page points at paper pages/sections/figures | `evidence_map.pages[].sources` |
| 9 | claims that could not be anchored are listed | `evidence_map.counts.unverified_anchors`, `result.uncertainty` |
| 10 | numbers on slides exist in the source | `lint_report.stats.numbers` |
| 11 | migrated content was not dropped | `stats.completeness.recall` (≥0.95) |
| 12 | the PDF matches the pptx page for page | `render_report.checks.pdf_page_count_matches`, `text_recall_min` |
| 13 | figures survived export | `render_report.checks.images_missing_pages` (`[]`) |
| 14 | nothing bleeds off the page | `render_report.checks.ink_within_page` (true) |
| 15 | font substitution, if any, is named | `render_report.checks.font_substitutions` |
| 16 | every deviation is listed page by page | `deviations.md` |
| 17 | the result echoes the case's own contract | `result.contract`, `result.contract_echo` |
| 18 | the whole thing can be re-run | `manifest.json` + `README.md` commands |
| 19 | the SKILL.md frontmatter is valid YAML | `scripts/preflight.py` frontmatter section |
| 20 | the run proves which input files it used | `result.input_manifest` (roles + sha256) |
| 21 | content pages make claims, not bare section labels | `quality_summary.claim_like_rate`, `lint_report.stats.claims` |
| 22 | migrated pictures/tables/charts and extra text boxes survived | `stats.completeness.object_counts`, `dropped_objects`, `extra_texts` bullets |
| 23 | contract documents in `/input` were honored | `contract_report.documents`, `field_sources`, `contract_tree` |
| 24 | a human can read the result in one page | `SUMMARY.md`, `quality_summary.json`, `evidence_summary.json` |
| 25 | paper tables become table pages with verbatim header/rows | `plan.json` table pages, `layout_audit.slides[].table` |
| 26 | table header uses the template's accent colour | `layout_audit.slides[].table.style` |

## 2. Self-test expectations (`scripts/selftest.py`)

The frontmatter YAML gate runs first. Nineteen scenarios, each in a temporary
directory, each with the same assertions plus scenario-specific ones.

| scenario | what it proves | extra assertion |
|-|-|-|
| `build` | paper + template → deck | paper-verbatim anchors ≥ 0.8 |
| `migrate` | bad deck (9 pt overflow text, stretched picture) + template | content recall ≥ 0.9, min body ≥ 14 pt, aspect deviation ≤ 0.005 |
| `reflow` | one pptx used as both template and deck | same as migrate |
| `no-template` | no pptx at all | a template is generated and recorded |
| `cjk-edge` | Chinese paper, 150-character title, long bullets | page count ≥ 4, no crash, notes present |
| `deep-contract` | nested `required`/`properties` contract | unmapped fields listed, keys kept |
| `ambiguous` | two pptx without role names | role decision flagged `ambiguous` |
| `empty-input` | no paper, no deck | `status: failed`, `next_action`, no deck invented |
| `cli-cwd` | entry run as a subprocess from an unrelated CWD | rc=0, `run_context` records entry and cwd |
| `migrate-fidelity` | rich bad deck: text boxes, two tables, two pictures, native chart, two-line title | recall ≥ 0.9, `dropped_objects` empty, extra text/tables/chart/title assertions |
| `claim-plan` | hand-authored claim-first plan with `--strict` | strict lint has no errors, claim titles reach the ledger |
| `strict-block` | hallucinated quote + `--strict` | run is `blocked`, lint names the failing check, baseline `result.json` hash unchanged |
| `contract-doc` | `execution-contract.md` + `interface-example.json` beside the case | both discovered, doc-declared fields mapped, field source recorded |
| `docx-paper` | DOCX written with the standard library | stdlib DOCX fallback reads the body; title extracted |
| `template-4x3` | stock 4:3 template | deck slide size equals template; every page uses its layout |
| `minimal-template` | template with only Title Slide + Title and Content | only those two layouts are used |
| `textbox-deck` | starting deck made only of free text boxes | titles derived, content recall complete, no dropped objects |
| `scanned-pdf` | image-only PDF | OCR path entered; OCR unavailable → honest failure with remedy |
| `paper-table` | Markdown paper with a pipe table | table page header/rows from the paper; content claims pairwise distinct |

Common assertions on every scenario:

* `result.json` exists and `status ∈ {ok, partial}`;
* the deck opens with python-pptx and has ≥ 4 pages;
* every slide's layout part belongs to the template's own layouts;
* ≥ 80% of pages contain at least one placeholder shape;
* `summary.inheritance_violations == []`;
* `summary.distinct_title_boxes ≤ 3`;
* `summary.min_body_pt ≥ 14`;
* `summary.max_figure_aspect_deviation ≤ 0.005`;
* `summary.pages_missing_notes == 0`;
* `evidence_map.counts.anchors ≥ pages`;
* every declared contract field is echoed and no field is unmapped.
* `contract_report.json` exists and lists every requested field;
* `input_manifest`, `plan_provenance`, `run_context` are present and `next_action` is a list;
* `digest.json`, `SUMMARY.md`, `quality_summary.json`, `evidence_summary.json`,
  `speaker_notes.md` exist; every content page has a `claim`;
* migration scenarios have no `dropped_objects`; build scenarios have
  `claim_like_rate ≥ 0.5`.

Expected full run on a laptop without LibreOffice: all nineteen scenarios PASS, with
`render.status: degraded` (the reason is recorded, not hidden). On an image with
LibreOffice and poppler, `render.status` becomes `ok` and `previews/` is populated.

## 2.1 Pre-submission gate (`scripts/preflight.py`)

```bash
python3 scripts/preflight.py --dir . --expect-skill academic-deck-adapter
```

Fails when: the frontmatter is not valid YAML or `name`/`description` is missing;
the package exceeds 50 text files / 500 KB per file / 2 MB total, contains
binaries, symlinks or `__pycache__`, or credential-looking strings; the entry
script does not compile, does not bootstrap `sys.path` or cannot answer `--help`
from an unrelated CWD; `requirements.txt` is missing.

## 3. Rubric map (why each dimension is covered)

| dimension | mechanism |
|-|-|
| task completion (15) | a deck, a PDF, an evidence map, a per-page audit and a plan are always produced, even in degraded mode |
| correctness (15) | placeholders inherited from layouts; numbers and quotes verified against the source; figure aspect preserved; PDF text compared with pptx text |
| completeness (5) | coverage check for page types; migration recall plus picture/table/chart object counts; extra text boxes; notes on every page |
| verifiability (5) | `SUMMARY.md`, `quality_summary.json`, `evidence_summary.json`, `layout_audit.json`, `evidence_map.json`, `lint_report.json`, `render_report.json`, `contract_report.json`, `deviations.md`, `manifest.json` |
| quality gain (15) | the before/after table: source deck overflow / stretched / tiny-text counts vs the rebuilt deck's zeros |
| efficiency gain (5) | one command from case to verified artefacts; page count and fallback counts are measurable, so rework is a number |
| verifiability of gain (5) | both sides are measured by the same scripts (`audit_source_deck`, `deck_audit`) |
| new capability (5) | placeholder-bound rebuilding with a recorded inheritance audit; caption-bbox vector figure crop; claim-first plan gate with verbatim evidence |
| method improvement (5) | font-metric fit ladder with a hard floor, split-before-truncate; anchor verification as a build gate; migration object-fidelity accounting |
| innovation evidence (5) | `deviations.md` + `lint_report` show what was rejected and why, not just what was produced |
| callability (3) | `run_case.py` one-liner, documented I/O, contract echo |
| stability (4) | nineteen scenarios, deterministic plan/audit, guarded imports and finalize, stdlib emergency result, no network |
| error handling (3) | missing template/paper (failed + next_action), corrupt file, no paper text, missing packages (failed), missing LibreOffice/poppler (partial), missing figure, CJK without fonts |
| documentation (3) | `SKILL.md` + seven references + examples |
| reusability (4) | scripts are stdlib+python-pptx only; the plan is plain JSON; the engine is template-agnostic |
| sharing value (3) | the synthetic case and the selftest double as a regression suite for anyone adapting the engine |
