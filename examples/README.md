# Examples — synthetic fixtures only

Everything under `examples/` is a **synthetic fixture** for testing and
documentation. It is **not** an official case, not a submitted answer, and the
skill never reads it when an active case exists (`/input/case.json` is the only
content source). No real paper is bundled here and no binary artefacts are
committed.

| file | what it is |
|-|-|
| `example-case/paper.md` | invented research note (invented numbers, labelled as synthetic) |
| `example-case/case.json` | the case file the skill reads: paper, brief, output contract |
| `example-case/plan.example.json` | a hand-authored 7-page claim-first plan (shows `claim` / `claim_support`) |
| `example-output/result.example.json` | `result.json` produced by this case, paths scrubbed to `<run>` |
| `example-output/evidence_map.example.json` | first two pages of the page→source map |
| `example-output/render_report.example.json` | first two pages of the export check |
| `example-output/contract_report.example.json` | every contract field, its mapping, and the unmapped list |
| `example-output/quality_summary.example.json` | flat quality metrics (claims, fit, evidence, render, contract) |
| `example-output/evidence_summary.example.json` | per-page claim/source summary (first three pages) |
| `example-output/digest.example.json` | trimmed evidence digest (12 evidence rows, 10 numbers) |
| `example-output/SUMMARY.example.md` | one-page human-readable summary of the run |
| `example-output/speaker_notes.example.md` | speaker notes for every page |
| `example-output/deviations.example.md` | the per-page deviation table |

## Reproduce

```bash
python3 scripts/run_case.py \
  --case examples/example-case/case.json \
  --work /tmp/example/work --out /tmp/example/out \
  --plan examples/example-case/plan.example.json --strict
```

Expected on a machine with LibreOffice and poppler:

```
status: ok | slides: 7 | render: ok
quality.evidence.verbatim_rate: 1.0     # every bullet quote found in the paper
quality.evidence.numbers_checked.rate: 1.0
quality.inheritance.inheritance_violations: []
quality.fit.pages_missing_notes: 0
quality.rendering.text_recall_min: ~0.95
quality_summary.claim_like_rate: 1.0    # every content page has a claim title
quality_summary.contract_mapped: 6/6
```

The example run has no template, so the engine generates a 16:9 master/layout
template and records that fallback in `result.uncertainty`; that is why
`deck.template_source` is `generated` in the example output.

## What the example does not include

`deck.pptx`, `deck.pdf` and `previews/*.png` are binary and are not committed: the
submission format is text-only. Running the command above recreates all of them.

## A minimal migration example

```bash
# a starting deck plus a target template: content is kept, layout is rebuilt
python3 /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json --work /app/work --out /app/output
cat /app/output/comparison.md        # self-measured before/after table
```

The migration path adds `comparison.md` with the self-measured before/after table
(overflow pages, stretched figures, pages under 14 pt, pages on target layouts).
