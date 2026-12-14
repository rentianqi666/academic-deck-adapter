# Layout engine: how a page becomes a template-native slide

## 1. What is read from the template (never assumed)

| source | read via | used for |
|-|-|-|
| slide size | `prs.slide_width/height` | all safe-area maths |
| masters | `prs.slide_masters` | theme, default type styles |
| layouts | `master.slide_layouts` | the only slide factory |
| placeholders | `layout.placeholders` | idx, type, name, xfrm, list style |
| theme | theme part XML | major/minor Latin + East-Asian fonts, colour scheme |
| default sizes | `p:txStyles` → `titleStyle/bodyStyle/otherStyle` | base of the type ladder |
| insets | `a:bodyPr` `lIns/rIns/tIns/bIns`, `anchor` | text capacity |

`layout_catalog()` records, per layout: name, part name, every placeholder
(idx/type/name/geometry/effective size), and a summary key such as `tb1`
(title + one body) or `t-p` (title + picture).

## 2. Choosing a layout per role

`pick_layout()` scores every layout:

| role | scoring |
|-|-|
| `title` | has a title; **no** body (or exactly one body used as subtitle); name hints `title slide/cover/封面` |
| `section` | has a title and ≥1 body; name hints `section/divider/章节` |
| `content` | exactly one title + one body; name hints `content/text/正文` |
| `two` | ≥2 bodies; name hints `two content/comparison/双栏` |
| `picture` | ≥1 picture placeholder; name hints `picture/image` |

Then a **cross-page consistency rule** applies: a picture layout is used only if
its title box matches the content layout's within 0.02 in on left/top/width.
Otherwise the content layout is used and the figure takes a derived column, so the
title never jumps between neighbouring pages. The decision, including the reason,
is in `layout_audit.template.decision_reasons`.

Roles that cannot be satisfied degrade in this order:

1. `two` without a two-body layout → one body, second column becomes a derived box
   (recorded `two-column-fallback`);
2. `picture` with bullets → treated as `content` (a picture layout's caption box is
   far too small for body text), figure gets the derived right column;
3. a layout without a title → title goes to a derived text box and is counted in
   `fallback_shapes`.

## 3. Safe area

```
left   = min(title.left,  body.left)
top    = min(title.top,   body.top)
right  = max(title.right, body.right)
bottom = min(slide_height - 0.18", max(title.bottom, body.bottom) + 0.35")
```

Derived boxes (figures, captions, footers) are clamped to this area, so a page can
never bleed outside the template's own margins. `layout_audit.safe_area` records
the numbers and how they were derived.

## 4. Type ladder

Base sizes come from the template: `effective_size_pt(placeholder)` reads the
layout's `lstStyle` override first, then the master's `txStyles`. Nothing is
invented; the engine only scales.

```
title candidates : base × [1.00, 0.94, 0.88, 0.82, 0.76, 0.70]
title floor      : max(24 pt, base × 0.55), at most 2 lines
body candidates  : base × [1.00, 0.94, 0.88, 0.82, 0.76, 0.70]
body floor       : --min-body-pt (default 14 pt)
level multipliers: 1.00 / 0.88 / 0.78 of the chosen body size
```

Text is measured with real metrics: CJK glyphs count 1.0 em, Latin runs are
measured with PIL against the theme's own font file when it exists (falling back
to a conservative per-character table when it does not), wrapped greedily with
CJK break-anywhere, and multiplied by a 1.08 safety factor for LibreOffice's
slightly wider rendering.

## 5. Overflow ladder (in order, each step recorded)

1. **step the type down** the ladder (never below the floor);
2. **grow the box** inside the safe area, `body-box-grown`;
3. **split the page**: paragraphs that fit stay, the rest move to a continuation
   page with `(cont.)` / `（续）` appended to the title, `body-split:N`;
4. **truncate** at a word boundary with `…` — only as a last resort, recorded as
   `subtitle-truncated` / `column-truncated:N`, and reported in `uncertainty`.

`body-at-floor` means the ladder bottomed out: the page is at the legibility limit
even if it fits.

## 6. Body narrowing for figures

When a content page carries both bullets and a figure, the body placeholder is
narrowed to 54% of its inherited width and the figure gets the remaining column
(12 pt gutter). This is a real placeholder resize, so the text still inherits the
template's list styling; `body-narrowed-for-figure` and `figure_column` are
recorded with exact EMU numbers.

> Implementation note: writing a single dimension on a placeholder materialises
> an `<a:xfrm>` whose other dimensions default to zero. `set_box()` writes all four
> values every time — without it a narrowed body silently collapses to height 0.

## 7. Tables

Native `add_table` positioned at the body placeholder's box (or the safe area when
there is no body), header row bold, column widths equal, font size
`clamp(9, body×0.55, 16)`. Cells keep the migrated or quoted text verbatim.
`table-in-body-box` vs `table-derived-box` records which case applied.

## 8. Footer and page number

* template layouts usually carry footer / slide-number placeholders that
  `add_slide()` does **not** clone; `clone_chrome()` deep-copies them and
  renumbers shape ids so the deck stays valid;
* the footer placeholder receives the deck's short title (10 pt);
* the slide-number placeholder receives a live `<a:fld type="slidenum">` with the
  correct cached text, so both PowerPoint and LibreOffice show the right number;
* if the layout has no such placeholders, a single text box at a fixed
  safe-area position is used and counted as a fallback;
* the cover page gets neither footer nor number: an empty placeholder would export
  the literal `‹#›` token.

## 9. Inheritance audit

For every slide the audit records: layout name and part, placeholder count,
fallback shape count, which placeholders were filled (`title`, `subtitle`, `body`,
`figure-caption`, `column-1`, `slide-number`, `footer`), the type sizes used, the
figure placement, and the issues raised while building.

`summary.inheritance_violations` lists pages whose shapes are all free shapes on a
layout that actually offers placeholders — the one condition that would mean the
template was not really used. It must be empty.
