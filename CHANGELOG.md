# Changelog

## v0.5.0 - 2026-12-16

Attempt 4 (`165915`) submitted v0.4.0. This release improves content richness
(paper tables, distinct claims) and visual consistency (styled tables, fallback
template palette) rather than adding new risk to the control plane.

### Added

- Pipe-table extraction (`ingest.parse_pipe_tables`) for Markdown papers and DOCX
  tables whose cells are joined with ` | `. Table rows are excluded from prose
  evidence paragraphs, and `paper["tables"]` keeps the parsed rows next to the
  caption registry.
- Build mode now turns the first captioned paper table into a table page with the
  verbatim header and rows; the table header/caption is also an evidence record.
- Claim-title novelty: deterministic planning and page expansion reject titles
  that are identical or near-identical (prefix/substring) to an earlier page, so
  two content pages do not repeat the same claim.
- Table pages use the template's theme `accent1` for the header fill with white
  bold text and alternating banded rows; the generated fallback template now sets
  a restrained accent palette (`accent1`-`accent4`) so its tables and theme
  colours are coherent.
- `selftest.py` grows to 19 scenarios: `paper-table` asserts that a Markdown
  table becomes a table page with the expected header/rows and that content
  claims are pairwise distinct.

## v0.4.0 - 2026-12-16

Attempt 3 (`165908`) submitted v0.3.0 (claim-first planning, migration fidelity,
contract documents, one-page summaries). This release hardens the input surface
for hidden cases, following the second external review's G5 concerns.

### Added

- DOCX reading no longer depends on `python-docx`: `ingest._docx_text_stdlib`
  reads `word/document.xml` and tables with `zipfile` + `ElementTree`, and is
  used whenever python-docx is missing or returns nothing. A minimal DOCX fixture
  now runs through the whole pipeline.
- OCR fallback for PDFs without a text layer: if the extracted text is under 80
  characters and `pdftoppm` + `tesseract` exist, up to 12 pages are OCR'd
  (page sources become `ocr:tesseract`); if the tools are missing, the attempt
  is logged and the run still fails honestly with a `next_action` that names
  the install/scan remedy.
- `selftest.py` grows to 18 scenarios: `docx-paper` (stdlib fallback),
  `template-4x3` (stock 4:3 template), `minimal-template` (only Title Slide and
  Title and Content layouts), `textbox-deck` (starting deck made only of text
  boxes), `scanned-pdf` (image-only PDF, OCR path or honest failure).

### Fixed

- Titles for slides without a title placeholder are derived from the first body
  line or text box; that line is removed from the bullets and excluded from the
  subtitle, so the derived title is not duplicated.
- Migration completeness deduplicates reused title text when computing token
  recall, so text-box-only decks reach recall 1.0 instead of showing phantom
  content loss.
- PDF OCR is recorded in `paper.ocr_used`; when used, `result.uncertainty`
  warns that OCR may misread numbers and quotes.

## v0.3.0 - 2026-12-16

Attempt 2 (`164277`) scored 63.67/100: loading and the run chain now work. The
second retrospective (two external reviews plus source review) pointed at content
planning quality and migration fidelity. This release adds claim-first planning
and content-safe migration; rendering, template inheritance and evidence gates
are unchanged in behaviour.

### Added

- `scripts/digest.py` (also written by every `run_case` run): `digest.json` /
  `digest.md` with bounded verbatim evidence sentences (page + section ids),
  two-digit number registry, figure/table registry, template layout inventory,
  brief, contract fields and a migrated-deck outline.
- Claim-first deterministic planning: page titles are claim sentences derived
  from the strongest supporting sentence; bullets are shortened complete clauses
  whose evidence is the full verbatim source sentence; narrative order
  question -> gap -> method -> result/figure -> discussion -> limitation ->
  take-away; figure selection uses caption/section relevance as well as page
  proximity; `duration_min` can supply a page budget when `slide_count` is absent.
- Plan schema fields `claim` and `claim_support` (quotes verified by the same
  verbatim/number/figure gates); `lint_report.stats.claims` reports
  `claim_rate`, `claim_like_rate`, `bullets_avg` and flags generic titles,
  over-long bullets and unsupported claims.
- `quality_summary.json` + `result.quality_summary` (flat metrics),
  `evidence_summary.json`, `SUMMARY.md`, `speaker_notes.md`, and
  `result.contract_tree` (nested contract echo).
- Contract discovery for `/input` documents named like `execution-contract`,
  `schema`, `interface-example`, `deliverables`, `output`: fields are merged
  with per-field provenance (`contract_report.field_sources`), source files are
  listed under `contract_report.documents`, and extra field aliases
  (`editable_pptx`, `exported_pdf`, `speaker_notes`, `render_status`,
  `number_of_slides`, `sources`, ...) are mapped.
- `selftest.py` grows to 13 scenarios: `migrate-fidelity` (non-placeholder text
  boxes, two tables, two pictures, native chart, two-line title),
  `claim-plan` (agent-authored plan accepted under `--strict`), `strict-block`
  (a hallucinated plan is blocked and the baseline output stays untouched),
  `contract-doc` (contract document discovery and doc-declared fields).

### Fixed

- Migration no longer drops non-placeholder text boxes: `extra_texts` on content
  pages become bullets (deduped against body text and figure captions).
- Migration keeps all tables, pictures and native charts: additional objects
  become explicit continuation pages; native charts are rasterised from the
  source deck (LibreOffice + poppler) or, if unavailable, kept as an explicit
  caption card. Chart handling is recorded as `raster` / `caption-card`.
- A title placeholder with several paragraphs now keeps every line.
- A chart-only source slide keeps its chart on the same page instead of leaving
  an empty title page.
- Markdown papers with a leading blockquote disclaimer now use the first real
  `#` heading as title and an explicit `Authors:` line when present.
- Migration completeness now counts pictures/tables/charts and reports
  `dropped_objects`; status becomes `partial` when any object is dropped or a
  stage error was recorded.
- Figure/table/chart evidence records are no longer treated as failed verbatim
  quotes (they are marked `structural`).
- `--strict` now blocks on any unverified quote, untraceable number, unknown
  figure reference, or migrated content loss. A failed strict run exits non-zero
  and leaves the existing `/app/output` baseline unchanged instead of
  overwriting it with an unverified plan.

## v0.2.0 - 2026-12-15

Attempt 1 (`161868`) scored 5/100. The retrospective found a blocking packaging
defect and several robustness gaps. This release fixes the control plane; the
layout engine is unchanged.

### Fixed

- `SKILL.md` frontmatter is now a valid YAML block scalar. Attempt 1 had an
  unquoted `description` containing `: ` which made the DeepSeek Harness skill
  loader ignore the skill (`invalid YAML frontmatter` warning, skill skipped).
- `scripts/run_case.py` adds its own directory to `sys.path`, so sibling
  imports work regardless of the caller's working directory.
- `run_case.py` guards module import and `finalize` with a stdlib-only emergency
  result writer: a fatal failure still writes a valid `result.json`.
- `run_case.py` records the run context (entry script, cwd, interpreter,
  dependency and tool availability) in `run_log.jsonl`, `result.json` and
  `input_summary.json`.
- `RunLog` no longer truncates a shared log file created by another stage.

### Added

- `SKILL.md` runtime card at the top: install root, inputs, single absolute
  entry command, completion gate, failure behaviour; long detail moved to
  `references/`.
- `requirements.txt`, `LICENSE`, `scripts/preflight.py` (frontmatter YAML parse,
  package limits, entry smoke test, dependency declaration).
- Input role decisions now follow explicit case field -> `task.md` mention ->
  filename hint -> content heuristic, record the decision source, and flag
  ambiguity instead of silently guessing.
- `input_manifest` (path, role, size, sha256) and `plan_provenance` (case /
  paper / template hashes, plan origin) in `result.json`.
- `contract_report.json`: every declared contract field, its mapping and the
  unmapped list; nested object/array contracts are flattened for field names.
- Honest failure: with no readable paper, no starting deck and no external plan
  the run ends `failed` with `next_action` instead of building an empty deck.
- `selftest.py` gates on frontmatter YAML, runs the entry from an unrelated CWD
  as a subprocess, and covers the empty-input and nested-contract cases.

## v0.1.0 - 2026-12-14

First attempt (`161868`, score 5/100). The skill package, layout engine,
evidence gate, render verification and self-test suite. Broken YAML frontmatter
made the harness ignore the skill, so no case output was produced.
