# Per-page deviations and decisions

Every deviation of the built deck from the template's declared geometry,
type sizes or content plan is listed here; nothing is silent.

| page | layout | title pt | body pt | issues / decisions |
|-|-|-|-|-|
| 1 | Title Slide | 44.0 | 20.0 | none |
| 2 | Title and Content | 38.5 | 32.0 | title-stepped:0.88 |
| 3 | Title and Content | 44.0 | 32.0 | none |
| 4 | Title and Content | 38.5 | 32.0 | title-stepped:0.88; body-shortened-for-table |
| 5 | Title and Content | 38.5 | 32.0 | title-stepped:0.88 |
| 6 | Title and Content | 31.0 | 32.0 | title-stepped:0.70 |
| 7 | Title and Content | 33.5 | 32.0 | title-stepped:0.76 |

## Render checks

- pdf_page_count_matches: True
- text_recall_min: 0.9474
- images_present: True
- ink_within_page: True
- title_rendered_pages: 7
