# Examples

A synthetic case that exercises the whole pipeline, plus a trimmed copy of the
output it produced. **Everything here is an example, not an official test case**
and not a benchmark result.

## Files

| file | what it is |
|-|-|
| `example-case/paper.md` | synthetic research note (invented numbers, labelled as such) |
| `example-case/case.json` | the case file the skill reads: paper, brief, output contract |
| `example-case/plan.example.json` | a hand-authored 7-page plan showing the plan schema |
| `example-output/result.example.json` | the `result.json` this case produced, paths scrubbed to `<run>` |
| `example-output/evidence_map.example.json` | first two pages of the page→source map |
| `example-output/render_report.example.json` | first two pages of the export check |
| `example-output/deviations.example.md` | the per-page deviation table |

## Reproduce

```bash
python scripts/run_case.py \
  --case examples/example-case/case.json \
  --work /tmp/example/work --out /tmp/example/out \
  --plan examples/example-case/plan.example.json
```

Expected on a machine with LibreOffice and poppler:

```
status: ok | slides: 7 | render: ok
quality.evidence.verbatim_rate: 1.0     # every bullet quote found in the paper
quality.evidence.numbers_checked.rate: 1.0
quality.inheritance.inheritance_violations: []
quality.fit.pages_missing_notes: 0
quality.rendering.text_recall_min: ~0.95
```

Without a template in the case, the run generates a 16:9 master/layout template
and records it under `result.uncertainty`; that is why
`deck.template_source` is `generated` in the example output.

## What the example does not include

`deck.pptx`, `deck.pdf` and `previews/*.png` are binary and are not committed: the
submission format is text-only. Running the command above recreates all of them.

## A minimal migration example

```bash
# a starting deck plus a target template: content is kept, layout is rebuilt
python scripts/run_case.py --case /input/case.json --work /app/work --out /app/output
cat /app/output/comparison.md        # self-measured before/after table
```

The migration path adds `comparison.md` with the self-measured before/after table
(overflow pages, stretched figures, pages under 14 pt, pages on target layouts).
