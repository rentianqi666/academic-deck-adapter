# Render verification: pptx in, proof out

A deck is only finished when the exported PDF agrees with it. `render_check.py`
converts with LibreOffice, reads the PDF with `pypdf`, rasterises with `pdftoppm`,
and compares.

## 1. Conversion

```bash
soffice --headless --norestore --nolockcheck --nodefault \
        -env:UserInstallation=file:///<temp profile> \
        --convert-to pdf --outdir <work>/render <work>/deck.pptx
```

A throw-away user profile avoids the "another instance is running" lock that
otherwise makes headless runs hang on build servers.

## 2. Per-page checks

| check | method | pass criterion |
|-|-|-|
| page count | `len(reader.pages)` vs `len(prs.slides)` | equal |
| text survived | token recall of pptx slide text in the PDF page text | ≥ 0.85 per page, ≥ 0.60 worst case |
| title survived | token recall of the title only | ≥ 0.80 |
| images survived | image XObjects on the figure pages | every figure page has ≥ 1 |
| fonts embedded | `/Font` resources, `BaseFont` without the subset prefix | match the requested typefaces (see §3) |
| ink bounds | non-white bounding box of the 110 dpi raster | ≥ 0.6% margin on all four edges |
| previews | PNG per page | one per slide |

Output per page in `render_report.json`:

```json
{"page": 3, "layout": "Content with Caption", "pptx_tokens": 84, "pdf_tokens": 83,
 "text_recall": 0.988, "title_recall": 1.0, "pdf_images": 1,
 "pdf_fonts": ["ABCDEF+Calibri"], "ink": {"blank": false,
 "margins_pct": {"left": 6.1, "top": 5.8, "right": 6.2, "bottom": 4.9}},
 "preview": "page-03.png"}
```

## 3. Font substitution

The requested typefaces are collected from the theme, the masters, the layouts and
every run. The PDF's embedded fonts are normalised (`ABCDEE+Calibri` → `calibri`)
and compared. Metric-compatible substitutions are accepted:

| requested | accepted substitute |
|-|-|
| Calibri | Carlito |
| Cambria | Caladea |
| Arial / Helvetica | Liberation Sans |
| Times New Roman | Liberation Serif, Nimbus Roman |
| Courier New | Liberation Mono |
| Microsoft YaHei / SimHei | Noto Sans CJK, WenQuanYi Zen Hei |

Anything else is listed in `checks.font_substitutions` and reported as an
uncertainty; a possible substitution is treated as `degraded`, never as a silent
pass. That is exactly the failure mode the task calls out: "导出 PDF 后字体被替换".

## 4. Statuses

| status | meaning |
|-|-|
| `ok` | conversion succeeded, all page checks passed |
| `degraded` | conversion succeeded, but a check failed (text recall, missing image, ink near the edge, suspect font) or the toolchain was incomplete |
| `unavailable` | no PDF was produced (LibreOffice missing or conversion failed) |
| `skipped` | `--no-render` |

`degraded`/`unavailable` never hide the deck: it is still in the output, and the
reason is in `render_report.reason` plus `result.uncertainty`.

## 5. What cannot be checked automatically

* whether the science is right (that is `evidence_map.json`'s job);
* whether the talk fits the time slot (that is the plan's job);
* whether a colour scheme is legible for a colour-blind reader — contrast is not
  measured here; the engine inherits the template's palette rather than inventing
  one.
