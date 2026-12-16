# Run summary

One-page overview; the machine-readable evidence is in `result.json`,
`quality_summary.json`, `evidence_summary.json` and `contract_report.json`.

| item | value |
|-|-|
| status | ok |
| case_id | example-case-soil-moisture |
| mode | build |
| deck | C:\Users\22628\Downloads\dsh work\_probe\example_run_v3\out\deck.pptx |
| pages | 7 |
| page_count_target | 8 |
| template | generated |
| pages_on_template_layout | 7 |
| inheritance_violations | [] |
| min_body_pt | 20.0 |
| splits | 0 |
| truncations | 0 |
| max_figure_aspect_deviation | 0.0 |
| render_status | ok |
| render_text_recall_min | 0.9474 |
| evidence_anchors | 11 |
| verbatim_rate | 1.0 |
| numbers | 22/22 |
| claim_like_rate | 1.0 |
| contract_mapped | 6/6 |
| completeness_recall | None |

## What to look at first

- `deck.pptx` - editable deck built on the supplied template's layouts
- `evidence_summary.json` - per-page claim, sources and figures
- `contract_report.json` - every declared contract field and its mapping
- `deviations.md` - every fit/split/fallback decision
- `result.json` - full machine-readable result

## Uncertainty

- No pptx template was supplied by the case; a 16:9 master/layout template was generated and used, which is recorded as a fallback.
