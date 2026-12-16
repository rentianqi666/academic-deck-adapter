# Figures: extraction, fitting, numbering

## 1. Extraction order

| source | how | method recorded |
|-|-|-|
| plan path | file referenced by `figure.path` / `figures[].path` | `plan-path` |
| paper raster | `pypdf` page images, largest per page, ≥12 KB | `pdf-embedded` |
| case file | any image listed in `case.json` or next to it, largest first, used once | `case-asset` |
| vector figure | `pdftoppm` raster of the caption's page, cropped to the band above the caption using `pdftotext -bbox-layout` | `page-render-crop` |
| nothing | a caption card naming the figure, the caption and the source page | `figure-missing` |

The page crop exists because academic figures are usually vector: it renders the
page at 200 dpi, finds the caption block in the text layer, and keeps everything
between the text above and the caption — axes, legend, labels included. If the
band is thinner than 18% of the page it widens upward; if it is still implausible,
the crop is abandoned and the card is used instead.

## 2. Fitting

```
scale = min(container_w / px_w, container_h / px_h, native_scale × 2.0)
```

* **contain**, never fill: the figure is centred in its container with the aspect
  ratio preserved exactly;
* `native_scale = 914400 / 96` EMU per pixel, i.e. 1:1 at 96 dpi; the 2× cap stops
  a 400 px thumbnail from being blown up across a page;
* when a picture placeholder exists the image is inserted *through* the
  placeholder (`insert_picture`) and then resized with crops set to 0, so it stays
  a placeholder-bound picture inside the layout's own box;
* otherwise the image is a free shape positioned on the derived column / safe area,
  recorded as `free-shape-in-layout-box`.

Reported per page in `layout_audit.slides[].figure` and mirrored into
`evidence_map.json`:

```json
{"ref": "Figure 2", "method": "picture-placeholder", "intrinsic": [1200, 700],
 "box": {"left": 0, "top": 0, "width": 0, "height": 0}, "dpi": 262.2,
 "aspect_deviation": 0.0, "upscaled": false}
```

`aspect_deviation` is `|displayed_ratio / intrinsic_ratio − 1|`; anything above
0.005 is an issue (`figure-aspect:0.417`) and shows up in `deviations.md`.
`dpi < 110` raises `figure-dpi-low` so a blurry print is a recorded fact rather
than a surprise.

## 3. Multi-figure pages

A page may carry several figures (`figures[]`). The first uses the picture
placeholder when one exists; the rest are free shapes in the same column, and the
method list records each one. This is what keeps "before/after" or "two panels"
pages from being split into unrelated pages.

## 4. Captions and numbering

* the caption goes into the layout's second body placeholder (the classic
  "Picture with Caption" slot) when there is one, else a derived box directly
  below the figure;
* caption bodies are fitted with the same metrics and can step down to 9 pt;
* figure numbers are taken from `Figure N` / `Fig. N` / `图 N` in the caption or
  the nearest text box below the picture;
* the paper's caption registry (`ingest.detect_captions`) maps numbers to pages and
  captions; `plan_lint.verify_figures` checks every `Figure N` mention on a slide
  against that registry and flags `figure-ref-unknown`;
* `图 N` / `表 N` captions keep their Chinese label, so a Chinese deck is not
  renamed into "Figure N".

## 5. Migrated pictures

Pictures embedded in a starting deck are written out byte-for-byte to
`work/figures/source/` and re-inserted, so resolution is never lost. Their original
displayed aspect ratio is compared with the intrinsic one and the difference is
reported in `input_summary.source_deck_diagnostics.stretched_pictures` — the
"before" number next to the rebuilt deck's `max_aspect_deviation: 0.0` "after".
If a slide carries several pictures, the first stays on the slide and each extra
picture becomes an explicit continuation page; nothing is dropped. The same is
done for a second/third table.

Native charts in a starting deck are counted and recorded. When LibreOffice and
poppler are available they are rasterised from the source deck (page render,
cropped to the chart shape) and placed as a figure with source
`starting-deck-chart-raster`; the retention method (`raster` or `caption-card`)
is written to the chart evidence record. Without those tools an explicit caption
card keeps the chart's identity instead of silently deleting it. A chart-only
slide keeps its chart on the same page rather than leaving an empty title page.

## 5.1 Paper tables

Markdown pipe tables and DOCX tables (rows joined with ` | `) are parsed by
`ingest.parse_pipe_tables`; table rows are kept out of prose evidence. The build
planner turns the first caption-matched table into a page with the verbatim
header and rows (up to 9 rows / 6 columns), and the table header is recorded as
evidence. Table headers use the template theme's `accent1` fill with white bold
text and banded rows; `layout_audit.slides[].table.style` records the styling.
PDF tables without pipe separators are not reconstructed (the caption registry
still records them).

## 6. What this does not do

* It does not read data out of a chart image; native charts are rasterised to a
  picture (or kept as a caption card), not re-created as editable chart objects.
* It does not deep-copy SmartArt, animations or chart XML; those are reported as
  limitations, not silently reconstructed.
* It does not vectorise rasters; a page crop is a raster at ~200 dpi.
* It does not replace a figure whose file is missing: it says so on the page and in
  the audit.
