# Troubleshooting: symptom → cause → action

Every entry below corresponds to a real failure mode the engine handles; the log
name in parentheses is where the evidence lives.

## The harness ignores the skill (loader logs `invalid YAML frontmatter`)

**Cause** `SKILL.md` frontmatter is not valid YAML — most often an unquoted
`description` containing `: ` (a colon followed by a space). The DeepSeek
Harness skill loader catches the parse error, logs
`skill file ... ignored: invalid YAML frontmatter` and returns, so the skill never
registers.

**Check** `python3 scripts/preflight.py --dir . --expect-skill <name>`; the
frontmatter section must pass, with a real YAML parser.

**Action** wrap the description in quotes or use a folded block scalar:

```yaml
description: >-
  Turn a paper ... into ... an academic presentation: slides use ...
```

A plain, unquoted scalar may not contain `: `. Never leave a continuation line
outside the block.

## `status: failed` with `next_action`

**Cause** the run had no readable source material (no paper, no starting deck and
no external plan), a required package is missing (`python-pptx`, `Pillow`), or a
critical stage failed.

**Check** `result.json.errors[]`, `result.json.next_action`, and
`/app/work/run_log.jsonl` (stage events with timing).

**Action** follow `next_action`: fix `/input/case.json` paths, make the paper
readable, or install the packages listed in `requirements.txt`. A failed result is
honest; do not hand-edit it into `ok`.

## Script not found / cannot import sibling modules

**Cause** the caller assumed a working directory or passed a relative script path.

**Action** use the absolute entry path (`/skills/weekly-skill/scripts/run_case.py`);
the script inserts its own directory into `sys.path`, so sibling imports work from
any CWD. `preflight.py` asserts this with a `--help` run from a temporary CWD.

## The deck has pages but no text

**Cause** a placeholder was resized by writing a single dimension, which
materialises an `<a:xfrm>` with the other dimensions at zero.

**Check** `layout_audit.slides[].body_box.height` — a zero height is the tell.

**Action** all placeholder geometry writes go through `deck_build.set_box()`, which
writes left/top/width/height together. If you extend the engine, use it.

## Text overflows the box in the exported PDF but the audit says it fits

**Cause** the audit measures with the theme font's metrics and a 1.08 safety factor;
a substituted font with much wider metrics can still overflow.

**Action** read `render_report.checks.ink_issues` and `text_recall_min`, then either
lower `--min-body-pt` (if the page is genuinely crowded) or split the page. The
`body-box-grown` / `body-split` entries in `deviations.md` show what was already
tried.

## Every content page fell back to free shapes

**Cause** the template's layouts have no title/body placeholders (a "blank only"
template), or the layout part could not be resolved.

**Check** `layout_audit.template.chosen_parts` and
`template.decision_reasons`.

**Action** if the template really is blank-only, this is correct behaviour and
`fallback_shapes` documents it; a reviewer sees geometry still came from the
template's boxes. If the parts are missing, the template file is damaged.

## The title sits at a different height on the picture page

**Cause** the picture layout's title box differs from the content layout's, so the
consistency rule rejected it and the figure moved into a derived column.

**Check** `template.decision_reasons` contains
`picture layout title box differs …`.

**Action** nothing needed — this is the deliberate choice. If you prefer the
picture layout, adjust the plan to give that page no body text.

## A figure is missing from the deck

**Check** `layout_audit.slides[].figure` method:

| method | meaning |
|-|-|
| `missing` | no asset found; a caption card was placed and `figure-missing` recorded |
| `page-render-crop` | vector figure rasterised from the page (needs poppler) |
| `case-asset` | an image the case supplied |
| `pdf-embedded` | a raster inside the paper PDF |

**Action** provide `figure.path` in the plan, or install poppler so the page crop
works.

## "figure-aspect:0.417" in the audit

**Cause** a figure was inserted with a box whose ratio differs from the image's, so
it is visibly stretched.

**Action** nothing to fix by hand — `fit_box` prevents this in the current code; if
it appears, the asset reports wrong intrinsic dimensions (a corrupt image). Check
`figure.intrinsic`.

## `template_source: generated`

**Cause** the case supplied no readable pptx. A 16:9 master/layout template was
generated from scratch.

**Action** none — the fallback is recorded in `result.uncertainty`. Supply a real
template if template fidelity is the point of the case.

## `render.status: unavailable`

**Cause** LibreOffice is not on `PATH` (`soffice`), or the conversion failed. The
reason is in `render_report.reason`, the attempt in `render_log.jsonl`.

**Action** install LibreOffice, or accept a deck without render verification — but
then say so, which the result already does.

## Quote marked `unverified`

**Cause** the text is neither in the paper nor in the starting deck: it was
paraphrased, generated, or the PDF's text layer is broken (scanned document).

**Action** check `lint_report.warnings` for the page and quote. For a scanned PDF,
OCR the document first; the engine will not invent text to fill the gap. Since
v0.4.0, if the PDF has under 80 characters of text and `pdftoppm` + `tesseract`
are installed, up to 12 pages are OCR'd automatically (page source
`ocr:tesseract`, `paper.ocr_used: true`).

## A page split into a continuation page

**Cause** the content did not fit at the legibility floor, and the box could not
grow inside the safe area.

**Action** either accept it (it is recorded in `summary.splits` and
`deviations.md`), or shorten the bullets in `plan.json`. The engine will not shrink
below 14 pt to avoid it.

## Chinese text renders in a Latin font

**Cause** the template theme declares no East-Asian typeface.

**Action** the engine sets a CJK fallback (`--cjk-fallback`, default
Microsoft YaHei on Windows / Noto Sans CJK SC elsewhere) and logs
`fonts.cjk_fallback`. If the fallback font does not exist in the runtime, the PDF
will substitute — check `render_report.checks.font_substitutions`.

## Stage error in `result.errors`

Each entry has `stage`, `error` and a 2 KB `traceback`. Stages are independent:
`ingest` failing means the plan comes from defaults; `build` failing means no deck
(`status: failed`); `render` failing only degrades verification. Fix the earliest
failing stage first.

## A scanned PDF ends `status: failed`

**Cause** the PDF has no text layer and the OCR fallback could not run.
`run_log.jsonl` contains `paper.ocr.unavailable` with `pdftoppm`/`tesseract`
availability, or `paper.ocr` with zero usable pages.

**Action** install poppler and tesseract and re-run, or supply a text-based copy.
The failure is honest: no deck is invented from empty text. If OCR did run, check
`result.uncertainty` and re-verify every number against the original PDF — OCR
can misread symbols.

## A DOCX is not read

**Cause** `python-docx` is optional. The reader first tries it, then falls back to
`zipfile` + `ElementTree` on `word/document.xml` (paragraphs and tables).

**Action** check `run_log.jsonl` for `paper.text` engine (`python-docx` or
`zipfile+ElementTree`) and `paper.docx.stdlib_error`. A DOCX that is really a PDF
or an empty archive still has no text and should be treated as unreadable.

## A source slide had no title placeholder

**Cause** text-box-only decks have no `title` placeholder. The planner derives a
title from the first body line or text box, removes that line from the bullets,
and records `title_source: derived-from-textbox` / `derived-from-body` in
`plan.json`.

**Action** none unless the derived title is weak; edit that page's `claim`/`title`
in `plan.json` and rebuild.

## A 4:3 or minimal-layout template

**Cause** the engine reads slide size and layout geometry from the supplied
template, so 4:3 and templates exposing only Title Slide + Title and Content are
supported.

**Action** if a layout is missing, the engine falls back to the available content
layout or free shapes at the template's safe area; check `layout_audit.json` for
`fallback_shapes` and `deviations.md` for the per-page decision.
