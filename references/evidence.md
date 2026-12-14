# Evidence: page-level mapping that survives review

The grading question is not "does the deck look nice" but "can I check every page
against the paper". This is how.

## 1. Anchors

Every content bullet carries one or more anchors:

```json
{"kind": "quote", "page": 4, "section": "2 Methods > 2.1 Study design",
 "quote": "two calibration samples per plot", "verification": "exact"}
```

`kind` is `quote` (found verbatim in the paper), `deck` (migrated from the starting
deck, which is itself the source of truth for that page), `figure`, or `table`.
`page` is a PDF page number; `section` is the heading path with its ancestors,
which is what a reader actually navigates by.

## 2. Verification semantics

Quotes are compared **space- and punctuation-insensitive** (`compact()` keeps only
alphanumerics and CJK). PDF extraction inserts line breaks, soft hyphens and
ligatures, so a byte comparison would fail on correct quotes and encourage
paraphrase — the opposite of what we want.

| result | meaning |
|-|-|
| `exact` | the quote is a substring of one page's text |
| `prefix60` | the first 60 compacted characters matched (long quotes with a broken tail) |
| `deck-only` | not in the paper, but present in the starting deck — legitimate for migration |
| `unverified` | found in neither: the page makes a claim it cannot support |
| `too-short` | <18 compacted characters, not worth quoting |

`unverified` anchors are counted per page and reported in
`result.quality.evidence.unverified_anchors`, `evidence_map.counts` and the
`uncertainty` list. With `--strict` a paper-verbatim rate below 0.6 blocks the
build. Page numbers are corrected automatically when the quote is found on another
page (`evidence-page-corrected` in `lint_report.repairs`).

## 3. Numbers

Every numeric token of ≥2 digits (`0.031`, `38%`, `240`, `p < 0.01`) is taken from
the slide text and searched in the compacted paper text plus the compacted starting
deck. `number_traceability` reports `numbers/traceable/rate` and lists the
untraceable ones with their context:

```json
{"code": "number-untraceable", "count": 1,
 "detail": [{"slide": "s06", "number": "99.9%", "context": "…reached 99.9%…"}]}
```

This is the cheapest defence against hallucinated results, and it is the check that
catches a language model "rounding" a number between the paper and the slide.

## 4. Completeness (migration mode)

For each source slide, the tokens of its title and body are compared with the
tokens of the mapped plan slide. Anything below 95% recall is listed in
`completeness.dropped` with the source slide number:

```json
{"applicable": true, "slides": 12, "mapped": 12, "recall": 1.0, "dropped": []}
```

That is the mechanical answer to "did you only fix the first three pages".

## 5. Coverage

`verify_coverage` checks the page *types* a talk needs: a cover, at least one
content page, at least one figure or table page, and a closing page. Missing types
are reported as `coverage-missing`, and the deck is still built — a deck without a
figure page is incomplete, not invalid.

## 6. Speaker notes

Every page gets notes, either migrated or generated deterministically:

```
Page 4: Methods. Points: two calibration samples per plot; a linear model maps NDVI
and surface temperature to water content. Evidence: source p.6 §2 Methods; Figure 1 p.3.
```

Notes are part of the evidence story: they name the page and section a talker should
be able to open during questions. `pages_missing_notes` must be 0.

## 7. Uncertainty is a first-class output

`result.uncertainty` collects, with no interpretation:

* a generated template (no pptx supplied);
* no readable paper text;
* unverified quotes, unmatched figure references, untraceable numbers;
* render checks that could not run or degraded;
* split pages and truncations.

A reviewer should be able to read that list and know exactly which claims to double
check, without reading the whole deck.
