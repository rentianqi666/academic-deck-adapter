#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 3 - build the deck from the template and the page plan.

Non-negotiables encoded here:

* every content page is created from a template layout, and text goes into
  layout placeholders (``is_placeholder`` stays True) so master/layout/theme
  inheritance is real and auditable;
* no page is shrunk below a legibility floor: the fit ladder steps the type
  down, then grows the box inside the template's safe area, and only then
  splits the page (truncation is a recorded last resort);
* figures are scaled proportionally inside their container, never stretched;
* every page gets the same footer/page-number treatment and a speaker note.

Output: <work>/deck.pptx, <work>/build_report.json
"""

from __future__ import annotations

import argparse
import os
import re

import common as C
import ingest
import pptx_io as P

DEFAULT_OPTIONS = {
    "min_body_pt": 14.0,
    "min_title_pt": 24.0,
    "allow_truncate": True,
    "upscale_cap": 2.0,
    "dpi_warn": 110.0,
    "ladder": (1.0, 0.94, 0.88, 0.82, 0.76, 0.70),
    "max_title_lines": 2,
    "figure_gap_in": 0.10,
}

STOPWORDS = {"the", "and", "for", "with", "from", "that", "this", "are", "was", "were",
             "have", "has", "into", "than", "then", "their", "our", "its"}


# --------------------------------------------------------------------------- #
# template handling
# --------------------------------------------------------------------------- #


def _set_layout_geometry(layout, mapping) -> None:
    """Re-position layout placeholders (only used for generated templates)."""
    for placeholder in layout.placeholders:
        kind = P.ph_type_name(placeholder)
        if kind not in mapping:
            continue
        left, top, width, height = mapping[kind]
        placeholder.left, placeholder.top = int(left), int(top)
        placeholder.width, placeholder.height = int(width), int(height)


def generate_template(path: str, log) -> dict:
    """Fallback template with a real master, 11 layouts, theme fonts and 16:9 grid."""
    from pptx import Presentation  # type: ignore
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    width, height = prs.slide_width, prs.slide_height
    margin = Inches(0.62)
    title_box = (margin, Inches(0.45), width - 2 * margin, Inches(1.15))
    body_box = (margin, Inches(1.85), width - 2 * margin, Inches(4.55))
    half = int((width - 2 * margin - Inches(0.35)) / 2)
    left_box = (margin, Inches(1.85), half, Inches(4.55))
    right_box = (margin + half + Inches(0.35), Inches(1.85), half, Inches(4.55))
    cover_title = (Inches(1.0), Inches(2.15), width - Inches(2.0), Inches(1.55))
    cover_sub = (Inches(1.0), Inches(3.85), width - Inches(2.0), Inches(0.95))
    fig_box = (margin, Inches(1.85), width - 2 * margin, Inches(4.15))
    caption_box = (margin, Inches(6.15), width - 2 * margin, Inches(0.75))

    try:
        for layout in prs.slide_layouts:
            name = (layout.name or "").lower()
            if "title slide" in name:
                mapping = {"CENTER_TITLE": cover_title, "SUBTITLE": cover_sub}
            elif "two content" in name or "comparison" in name:
                mapping = {"TITLE": title_box, "OBJECT": left_box, "BODY": right_box}
            elif "picture with caption" in name:
                mapping = {"TITLE": title_box, "PICTURE": fig_box, "BODY": caption_box}
            elif "content with caption" in name:
                mapping = {"TITLE": title_box, "OBJECT": left_box, "BODY": right_box}
            elif "section header" in name:
                mapping = {"TITLE": title_box, "BODY": body_box}
            elif "title only" in name:
                mapping = {"TITLE": title_box}
            elif "blank" in name:
                mapping = {}
            else:
                mapping = {"TITLE": title_box, "OBJECT": body_box, "BODY": body_box,
                           "VERTICAL_BODY": body_box, "VERTICAL_OBJECT": body_box}
            _set_layout_geometry(layout, mapping)
        _retire_vertical(prs)
        _set_theme_fonts(prs, "Calibri", preferred_cjk_font(), log)
        _set_theme_colors(prs, {"accent1": "1F4E79", "accent2": "2E75B6",
                                "accent3": "C55A11", "accent4": "548235"}, log)
        prs.save(path)
        log.add("template.generated", path=os.path.basename(path),
                layouts=len(prs.slide_layouts))
        return {"path": path, "source": "generated", "layouts": len(prs.slide_layouts),
                "note": "no pptx supplied by the case; a 16:9 master/layout template was generated"}
    except Exception as exc:
        log.add("template.generate.error", error="%s: %s" % (type(exc).__name__, exc))
        raise


def preferred_cjk_font() -> str:
    """A CJK typeface that actually exists in this runtime."""
    for candidate in ("Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC",
                      "WenQuanYi Zen Hei", "SimHei", "PingFang SC"):
        if C.find_font_file(candidate):
            return candidate
    return "Noto Sans CJK SC"


def _retire_vertical(prs) -> None:
    """Vertical-text layouts are unusable for wide content; mark them clearly."""
    for layout in prs.slide_layouts:
        if "vertical" in (layout.name or "").lower():
            try:
                layout.name = "Vertical (unused)"
            except Exception:
                pass


def _set_theme_fonts(prs, latin: str, ea: str, log) -> None:
    part = P._theme_part(prs)
    if part is None:
        return
    try:
        blob = part.blob.decode("utf-8", "replace")
        for kind in ("majorFont", "minorFont"):
            pattern = r"(<a:%s>\s*<a:latin typeface=\")([^\"]*)(\")" % kind
            blob = re.sub(pattern, lambda m: m.group(1) + latin + m.group(3), blob, count=1)
            ea_pattern = r"(<a:%s>.*?<a:ea typeface=\")([^\"]*)(\")" % kind
            blob = re.sub(ea_pattern, lambda m: m.group(1) + ea + m.group(3), blob, count=1, flags=re.S)
        part._blob = blob.encode("utf-8")
        log.add("template.theme", latin=latin, ea=ea)
    except Exception as exc:
        log.add("template.theme.error", error=str(exc)[:160])


def _set_theme_colors(prs, colors: dict, log) -> None:
    """Give the generated fallback template a restrained academic accent palette."""
    part = P._theme_part(prs)
    if part is None:
        return
    try:
        blob = part.blob.decode("utf-8", "replace")
        for tag, value in colors.items():
            start = blob.find("<a:%s>" % tag)
            end = blob.find("</a:%s>" % tag)
            if start < 0 or end <= start:
                continue
            closing = "</a:%s>" % tag
            blob = (blob[:start] + '<a:%s><a:srgbClr val="%s"/></a:%s>' % (tag, value, tag)
                    + blob[end + len(closing):])
        part._blob = blob.encode("utf-8")
        log.add("template.colors", **colors)
    except Exception as exc:
        log.add("template.colors.error", error=str(exc)[:160])


def prepare_template(bundle: dict, work: str, log) -> dict:
    roles = bundle.get("roles") or {}
    template_path = roles.get("template")
    if template_path and os.path.isfile(template_path):
        try:
            prs = P.open_prs(template_path)
            info = {
                "path": os.path.abspath(template_path),
                "source": "case",
                "slides_in_file": len(prs.slides),
                "layouts": sum(len(m.slide_layouts) for m in prs.slide_masters),
                "masters": len(prs.slide_masters),
                "theme": P.theme_info(prs),
                "size": list(P.slide_size(prs)),
            }
            log.add("template.open", **{k: v for k, v in info.items() if k != "theme"})
            return info
        except Exception as exc:
            log.add("template.open.error", path=template_path,
                    error="%s: %s" % (type(exc).__name__, exc))
    generated = os.path.join(work, "generated_template.pptx")
    info = generate_template(generated, log)
    return info


# --------------------------------------------------------------------------- #
# geometry / fitting
# --------------------------------------------------------------------------- #


def _box(shape) -> dict:
    return {"left": int(shape.left or 0), "top": int(shape.top or 0),
            "width": int(shape.width or 0), "height": int(shape.height or 0)}


def set_box(shape, box: dict) -> None:
    """Write all four geometry values at once.

    Writing a single dimension on a placeholder materialises an ``<a:xfrm>``
    whose other values default to zero, which silently collapses the shape.
    """
    from pptx.util import Emu  # type: ignore

    shape.left = Emu(int(box["left"]))
    shape.top = Emu(int(box["top"]))
    shape.width = Emu(int(box["width"]))
    shape.height = Emu(int(box["height"]))


def _capacity_pt(box: dict, insets: dict) -> tuple:
    width_pt = C.emu_to_pt(box["width"]) - insets["left"] - insets["right"]
    height_pt = C.emu_to_pt(box["height"]) - insets["top"] - insets["bottom"]
    return max(18.0, width_pt), max(12.0, height_pt)


def _paragraph_height(text: str, size_pt: float, width_pt: float, indent_pt: float,
                      font_file: str | None, spacing_pt: float) -> float:
    return C.text_height_pt(text, size_pt, max(24.0, width_pt - indent_pt), font_file,
                            line_factor=1.20, space_before_pt=spacing_pt)["height_pt"]


def _fit_scale(paras: list, width_pt: float, height_pt: float, base_pt: float,
               options: dict, font_file: str | None) -> tuple:
    """Choose the largest ladder step that fits; returns (scale, needed_pt, size_map)."""
    ladder = _allowed_ladder(base_pt, options)
    for scale in ladder:
        sizes = {}
        total = 0.0
        for para in paras:
            level = min(2, int(para.get("level") or 0))
            size = C.round_pt(base_pt * scale * (1.0, 0.88, 0.78)[level])
            sizes[id(para)] = size
            total += _paragraph_height(para["text"], size, width_pt, level * 16.0,
                                       font_file, spacing_pt=size * 0.35)
        if total <= height_pt:
            return scale, total, sizes
    return ladder[-1], total, sizes


def _allowed_ladder(base_pt: float, options: dict) -> list:
    """Ladder steps that stay at or above the legibility floor."""
    ladder = [step for step in options["ladder"] if base_pt * step >= options["min_body_pt"]]
    if not ladder:
        ladder = [max(0.4, options["min_body_pt"] / max(1.0, base_pt))]
    return ladder


def _fit_title(text: str, box: dict, insets: dict, base_pt: float, options: dict,
               font_file: str | None) -> tuple:
    width_pt, height_pt = _capacity_pt(box, insets)
    floor = max(options["min_title_pt"], base_pt * 0.55)
    candidates = [step for step in options["ladder"] if base_pt * step >= floor] or [floor / base_pt]
    for scale in candidates:
        size = C.round_pt(max(floor, base_pt * scale))
        measured = C.text_height_pt(text, size, width_pt, font_file, line_factor=1.15)
        if measured["height_pt"] <= height_pt and measured["lines"] <= options["max_title_lines"]:
            return size, measured, scale
    size = C.round_pt(max(floor, base_pt * candidates[-1]))
    return size, C.text_height_pt(text, size, width_pt, font_file), candidates[-1]


# --------------------------------------------------------------------------- #
# filling primitives
# --------------------------------------------------------------------------- #


EMPHASIS_RE = re.compile(r"(\*\*[^*]+\*\*)")


def _pt(value: float):
    from pptx.util import Pt  # type: ignore

    return Pt(value)


def _add_runs(paragraph, text: str, size_pt: float, bold: bool = False,
              latin: str | None = None, ea: str | None = None,
              theme_color=None) -> None:
    for chunk in EMPHASIS_RE.split(text):
        if not chunk:
            continue
        strong = chunk.startswith("**") and chunk.endswith("**") and len(chunk) > 4
        content = chunk[2:-2] if strong else chunk
        run = paragraph.add_run()
        run.text = content
        try:
            run.font.size = _pt(size_pt)
        except Exception:
            pass
        try:
            run.font.bold = bool(bold or strong)
        except Exception:
            pass
        if theme_color is not None:
            try:
                run.font.color.theme_color = theme_color
            except Exception:
                pass
        if latin or ea:
            P.set_run_font(run, latin=latin, ea=ea)


def _fill_text_placeholder(placeholder, paras: list, sizes: dict, base_pt: float,
                           latin: str | None, ea: str | None, log, slide_no: int) -> list:
    """Write paragraphs into a real placeholder, preserving level structure."""
    issues = []
    text_frame = placeholder.text_frame
    try:
        text_frame.word_wrap = True
    except Exception:
        pass
    try:
        text_frame.auto_size = None
    except Exception:
        pass
    # remove all existing paragraphs but one
    paragraphs = list(text_frame.paragraphs)
    for extra in paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    first = True
    for para in paras:
        paragraph = text_frame.paragraphs[0] if first else text_frame.add_paragraph()
        first = False
        level = min(2, int(para.get("level") or 0))
        try:
            paragraph.level = level
        except Exception:
            pass
        size = sizes.get(id(para)) or C.round_pt(base_pt * (1.0, 0.88, 0.78)[level])
        _add_runs(paragraph, para["text"], size, bold=bool(para.get("bold")),
                  latin=latin, ea=ea)
        try:
            paragraph.space_before = _pt(round(size * 0.35, 1))
            paragraph.space_after = _pt(2)
        except Exception:
            pass
    if not paras:
        issues.append("empty-body")
    return issues


def _add_textbox(slide, box: dict, paras: list, sizes: dict, base_pt: float,
                 latin: str | None, ea: str | None, name: str) -> object:
    from pptx.util import Emu  # type: ignore

    shape = slide.shapes.add_textbox(Emu(box["left"]), Emu(box["top"]),
                                     Emu(box["width"]), Emu(box["height"]))
    shape.name = name
    frame = shape.text_frame
    try:
        frame.word_wrap = True
        frame.auto_size = None
        frame.margin_left = C.pt_to_emu(7.2)
        frame.margin_right = C.pt_to_emu(7.2)
        frame.margin_top = C.pt_to_emu(3.6)
        frame.margin_bottom = C.pt_to_emu(3.6)
    except Exception:
        pass
    first = True
    for para in paras:
        paragraph = frame.paragraphs[0] if first else frame.add_paragraph()
        first = False
        level = min(2, int(para.get("level") or 0))
        try:
            paragraph.level = level
        except Exception:
            pass
        size = sizes.get(id(para)) or C.round_pt(base_pt * (1.0, 0.88, 0.78)[level])
        _add_runs(paragraph, para["text"], size, bold=bool(para.get("bold")),
                  latin=latin, ea=ea)
        try:
            paragraph.space_before = _pt(round(size * 0.35, 1))
        except Exception:
            pass
    return shape


# --------------------------------------------------------------------------- #
# figure handling
# --------------------------------------------------------------------------- #


def image_size(path: str) -> tuple:
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as image:
            return int(image.width), int(image.height)
    except Exception:
        try:
            import struct

            with open(path, "rb") as fh:
                head = fh.read(26)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                width, height = struct.unpack(">II", head[16:24])
                return int(width), int(height)
            if head[:2] == b"\xff\xd8":
                with open(path, "rb") as fh:
                    data = fh.read()
                index = 2
                while index < len(data) - 9:
                    if data[index] != 0xFF:
                        index += 1
                        continue
                    marker = data[index + 1]
                    if marker in (0xC0, 0xC1, 0xC2):
                        height, width = struct.unpack(">HH", data[index + 5:index + 9])
                        return int(width), int(height)
                    length = struct.unpack(">H", data[index + 2:index + 4])[0]
                    index += 2 + length
        except Exception:
            pass
    return 0, 0


def fit_box(box: dict, intrinsic: tuple, upscale_cap: float, gap_emu: int = 0) -> dict:
    img_w, img_h = intrinsic
    target_w = max(1, box["width"] - gap_emu)
    target_h = max(1, box["height"] - gap_emu)
    if img_w <= 0 or img_h <= 0:
        return {"left": box["left"], "top": box["top"], "width": target_w, "height": target_h,
                "scale": 1.0, "rotation": 0}
    # EMU per source pixel at 96 dpi; never magnify a figure past `upscale_cap`x
    native = C.EMU_PER_INCH / 96.0
    scale = min(target_w / float(img_w), target_h / float(img_h), native * upscale_cap)
    width = max(1, int(img_w * scale))
    height = max(1, int(img_h * scale))
    return {
        "left": box["left"] + (target_w - width) // 2,
        "top": box["top"] + (target_h - height) // 2,
        "width": width,
        "height": height,
        "scale": round(scale, 6),
    }


def _insert_picture(slide, placeholder, path: str, box: dict, intrinsic: tuple,
                    upscale_cap: float, log, slide_no: int) -> dict:
    img_w, img_h = intrinsic
    gap = int(C.EMU_PER_INCH * 0.06)
    fitted = fit_box(box, intrinsic, upscale_cap, gap)
    result = {"method": None, "box": fitted, "intrinsic": [img_w, img_h]}
    if placeholder is not None and P.is_picture_ph(placeholder):
        geo = _box(placeholder)
        try:
            picture = placeholder.insert_picture(path)
            picture.crop_left = 0
            picture.crop_right = 0
            picture.crop_top = 0
            picture.crop_bottom = 0
            picture.width = fitted["width"]
            picture.height = fitted["height"]
            picture.left = geo["left"] + (geo["width"] - fitted["width"]) // 2
            picture.top = geo["top"] + (geo["height"] - fitted["height"]) // 2
            result.update({"method": "picture-placeholder", "box": {
                "left": int(picture.left), "top": int(picture.top),
                "width": int(picture.width), "height": int(picture.height)}})
            return result
        except Exception as exc:
            log.add("figure.placeholder.error", slide=slide_no, error=str(exc)[:200])
    try:
        from pptx.util import Emu  # type: ignore

        picture = slide.shapes.add_picture(path, Emu(fitted["left"]), Emu(fitted["top"]),
                                           Emu(fitted["width"]), Emu(fitted["height"]))
        result["method"] = "free-shape-in-layout-box"
        return result
    except Exception as exc:
        log.add("figure.insert.error", slide=slide_no, error=str(exc)[:200])
        result["method"] = "failed"
        result["error"] = str(exc)[:200]
        return result


def picture_dpi(intrinsic: tuple, box: dict) -> float:
    img_w = intrinsic[0] or 1
    width_in = max(0.2, C.inches(box.get("width") or 1))
    return round(img_w / width_in, 1)


# --------------------------------------------------------------------------- #
# layout decisions
# --------------------------------------------------------------------------- #


def choose_layouts(catalog: list, log) -> dict:
    content, reasons_c = P.pick_layout(catalog, "content")
    title, reasons_t = P.pick_layout(catalog, "title")
    section, reasons_s = P.pick_layout(catalog, "section")
    two, reasons_2 = P.pick_layout(catalog, "two", need_two_body=True)
    picture, reasons_p = P.pick_layout(catalog, "picture", need_picture=True)

    # keep title geometry identical on every content page: prefer the picture
    # layout only when its title box matches, otherwise reuse the content layout
    # and derive the picture box from the template's own body box.
    consistent_picture = None
    if picture and content and content.get("title") and picture.get("title"):
        c_title, p_title = content["title"], picture["title"]
        tolerance = C.EMU_PER_INCH * 0.02
        if (abs(c_title["left"] - p_title["left"]) <= tolerance
                and abs(c_title["top"] - p_title["top"]) <= tolerance
                and abs(c_title["width"] - p_title["width"]) <= tolerance):
            consistent_picture = picture
    if consistent_picture is None:
        consistent_picture = content
        if picture:
            reasons_p.append("picture layout title box differs from content layout; "
                             "figure gets a derived box inside the content layout")
    chosen = {
        "title": title,
        "section": section if (section and section["key"] != (content or {}).get("key")) else content,
        "content": content,
        "two": two if two and two["counts"]["bodies"] >= 2 else content,
        "picture": consistent_picture,
    }
    log.add("layouts.chosen", **{role: (entry or {}).get("name") for role, entry in chosen.items()},
            reasons=(reasons_c + reasons_t + reasons_s + reasons_2 + reasons_p))
    return {
        "roles": chosen,
        "reasons": reasons_c + reasons_t + reasons_s + reasons_2 + reasons_p,
    }


def safe_area(prs, chosen: dict) -> dict:
    width, height = P.slide_size(prs)
    content = chosen.get("content") or {}
    boxes = []
    for key in ("title", "body"):
        if content.get(key):
            boxes.append(content[key])
    boxes = [b for b in boxes if b.get("width")]
    if not boxes:
        margin = C.EMU_PER_INCH * 0.6
        return {"left": margin, "top": margin, "right": width - margin,
                "bottom": height - margin, "source": "fallback-margin"}
    left = min(b["left"] for b in boxes)
    top = min(b["top"] for b in boxes)
    right = max(b["left"] + b["width"] for b in boxes)
    bottom = max(b["top"] + b["height"] for b in boxes)
    return {"left": left, "top": top, "right": right,
            "bottom": min(height - C.EMU_PER_INCH * 0.66, bottom + C.EMU_PER_INCH * 0.25),
            "source": "content-layout-boxes"}


# --------------------------------------------------------------------------- #
# deck builder
# --------------------------------------------------------------------------- #


class DeckBuilder:
    def __init__(self, prs, bundle: dict, plan: dict, options: dict, log, work: str = ""):
        self.prs = prs
        self.bundle = bundle
        self.plan = plan
        self.options = options
        self.log = log
        self.work = work
        self.catalog = P.layout_catalog(prs)
        self.defaults = P.master_defaults(prs)
        self.theme = P.theme_info(prs)
        self.chosen = choose_layouts(self.catalog, log)
        self.safe = safe_area(prs, self.chosen["roles"])
        self.audit = []
        self.splits = 0
        self.fallback_shapes = 0
        self.truncations = 0
        self.figures = []
        self.title_boxes = {}
        self.body_boxes = {}
        self.font_file_title = C.find_font_file(self.theme.get("major_latin") or "")
        self.font_file_body = C.find_font_file(self.theme.get("minor_latin") or "")
        self.latin_title = self.theme.get("major_latin")
        self.latin_body = self.theme.get("minor_latin")
        self.ea_title = self.theme.get("major_ea")
        self.ea_body = self.theme.get("minor_ea")
        self.cjk_fallback = options.get("cjk_fallback")
        if not self.ea_body and self._plan_is_cjk():
            self.ea_body = self.ea_title = self.cjk_fallback
            log.add("fonts.cjk_fallback", font=self.cjk_fallback,
                    reason="theme has no East-Asian typeface and the plan contains CJK text")

    # -- helpers ---------------------------------------------------------- #

    def _plan_is_cjk(self) -> bool:
        text = " ".join(str(s.get("title") or "") + " " +
                        " ".join(str(b.get("text") or "") for b in (s.get("bullets") or []))
                        for s in (self.plan.get("slides") or []))
        return any(C.is_cjk(ch) for ch in text)

    def _layout(self, role: str) -> dict:
        role = role if role in self.chosen["roles"] else "content"
        entry = self.chosen["roles"].get(role) or self.chosen["roles"].get("content")
        return entry

    def _apply_layout(self, layout_entry: dict):
        from pptx import Presentation  # noqa: F401  (kept for symmetry)

        if layout_entry is None:
            return None
        for master in self.prs.slide_masters:
            for layout in master.slide_layouts:
                if str(layout.part.partname) == layout_entry["part"]:
                    return layout
        return None

    def _notes_text(self, spec: dict) -> str:
        notes = (spec.get("notes") or "").strip()
        return notes

    # -- page emission ---------------------------------------------------- #

    def emit(self, spec: dict, counter: dict) -> None:
        role = (spec.get("role") or "content").lower()
        role = {"cover": "title", "divider": "section", "image": "picture"}.get(role, role)
        bullets = [b for b in (spec.get("bullets") or []) if str(b.get("text") or "").strip()]
        has_figure = bool(spec.get("figure"))
        has_table = bool(spec.get("table"))
        if role == "picture" and (bullets or has_table):
            # a picture layout's caption box is far too small for real body text:
            # keep the content layout and give the figure a derived column
            role = "content"
        layout_entry = self._layout(role)
        layout = self._apply_layout(layout_entry)
        if layout is None:
            self.log.add("slide.error", slide=spec.get("id"), reason="layout not resolvable")
            return
        slide = self.prs.slides.add_slide(layout)
        counter["n"] += 1
        page = counter["n"]
        record = {
            "page": page,
            "id": spec.get("id"),
            "role": role,
            "layout": layout_entry.get("name"),
            "layout_part": layout_entry.get("part"),
            "placeholders_filled": [],
            "fallback_shapes": [],
            "title_pt": None,
            "body_pt": None,
            "title_lines": None,
            "figure": None,
            "table": None,
            "notes_chars": 0,
            "issues": [],
            "title_box": None,
            "body_box": None,
        }
        self._fill_title(slide, spec, record)
        split_mode = bool(has_figure and bullets)
        overflow = self._fill_body(slide, spec, record, narrow=split_mode,
                                   table_split=bool(has_table and bullets))
        self._fill_columns(slide, spec, record)
        self._fill_figure(slide, spec, record)
        self._fill_table(slide, spec, record)
        self._chrome(slide, layout, page, record)
        notes = self._notes_text(spec)
        if notes:
            try:
                slide.notes_slide.notes_text_frame.text = notes
                record["notes_chars"] = len(notes)
            except Exception as exc:
                record["issues"].append("notes-failed: %s" % str(exc)[:80])
        if not notes:
            record["issues"].append("notes-missing")
        self.audit.append(record)
        # continuation pages for content that could not fit at the floor
        if overflow:
            self.splits += 1
            child = dict(spec)
            child["bullets"] = overflow
            child["id"] = "%s-cont%d" % (spec.get("id"), self.splits)
            child["title"] = self._continuation_title(spec.get("title") or "")
            child["figure"] = None
            child["table"] = None
            child["notes"] = (spec.get("notes") or "")
            self.log.add("slide.split", page=page, title=child["title"],
                         carried_bullets=len(overflow))
            self.emit(child, counter)

    def _continuation_title(self, title: str) -> str:
        suffix = "\uff08\u7eed\uff09" if self._plan_is_cjk() else " (cont.)"
        base = re.sub(r"\s*\(cont\.\)$", "", title)
        base = re.sub(r"\uff08\u7eed\uff09$", "", base)
        return C.clip(base + suffix, 110)

    # -- title ------------------------------------------------------------ #

    def _fill_title(self, slide, spec: dict, record: dict) -> None:
        title = (spec.get("title") or "").strip()
        if not title and not (spec.get("subtitle") or "").strip():
            return
        placeholder = None
        for shape in slide.placeholders:
            if P.is_title(shape):
                placeholder = shape
                break
        if title:
            if placeholder is None:
                self._title_textbox(slide, spec, record)
            else:
                box = _box(placeholder)
                insets = P.body_insets_pt(placeholder)
                base_pt = record.get("base_title_pt") or P.effective_size_pt(placeholder, self.defaults)
                size, measured, scale = _fit_title(title, box, insets, base_pt,
                                                   self.options, self.font_file_title)
                self._write_single(placeholder, title, size, bold=False,
                                   theme_color=self._title_theme_color())
                record["title_pt"] = size
                record["title_lines"] = measured["lines"]
                record["title_box"] = box
                record["placeholders_filled"].append("title")
                self.title_boxes.setdefault(record["layout"], box)
                if scale < 0.999:
                    record["issues"].append("title-stepped:%.2f" % scale)
        subtitle = (spec.get("subtitle") or "").strip()
        if subtitle:
            sub_ph = None
            for shape in slide.placeholders:
                if shape is placeholder:
                    continue
                kind = P.ph_type_name(shape)
                if kind in ("SUBTITLE", "BODY", "OBJECT"):
                    sub_ph = shape
                    break
            if sub_ph is not None:
                box = _box(sub_ph)
                insets = P.body_insets_pt(sub_ph)
                base = P.effective_size_pt(sub_ph, self.defaults)
                width_pt, height_pt = _capacity_pt(box, insets)
                size = C.round_pt(max(self.options["min_body_pt"], min(base, base * 0.62)))
                text = subtitle
                measured = C.text_height_pt(text, size, width_pt, self.font_file_body)
                while measured["height_pt"] > height_pt and size > self.options["min_body_pt"]:
                    size = C.round_pt(size * 0.92)
                    measured = C.text_height_pt(text, size, width_pt, self.font_file_body)
                if measured["height_pt"] > height_pt:
                    text = C.clip(text, max(40, int(len(text) * height_pt / measured["height_pt"])))
                    record["issues"].append("subtitle-truncated")
                self._write_single(sub_ph, text, size, bold=False,
                                   theme_color=self._subtitle_theme_color())
                record["placeholders_filled"].append("subtitle")
                record["body_pt"] = size
            else:
                content = self.chosen["roles"].get("content") or {}
                box = content.get("body")
                if box:
                    paras = [{"text": subtitle, "level": 0}]
                    sizes = {id(paras[0]): C.round_pt(max(self.options["min_body_pt"],
                                                          self.defaults["other_pt"]))}
                    _add_textbox(slide, {k: box[k] for k in ("left", "top", "width", "height")},
                                 paras, sizes, self.defaults["other_pt"],
                                 self.latin_body, self.ea_body, "Subtitle (derived box)")
                    record["fallback_shapes"].append("subtitle-textbox")
                    self.fallback_shapes += 1

    def _title_textbox(self, slide, spec: dict, record: dict) -> None:
        content = self.chosen["roles"].get("content") or {}
        title_entry = self.chosen["roles"].get("title") or content
        box = (title_entry or {}).get("title") or (content or {}).get("title")
        if not box:
            width, height = P.slide_size(self.prs)
            box = {"left": int(C.EMU_PER_INCH * 0.6), "top": int(C.EMU_PER_INCH * 0.4),
                   "width": width - int(C.EMU_PER_INCH * 1.2),
                   "height": int(C.EMU_PER_INCH * 1.1)}
        size, _measured, _scale = _fit_title(spec.get("title") or "", box,
                                             {"left": 7.2, "right": 7.2, "top": 3.6, "bottom": 3.6},
                                             self.defaults["title_pt"], self.options,
                                             self.font_file_title)
        paras = [{"text": spec.get("title") or "", "level": 0}]
        sizes = {id(paras[0]): size}
        _add_textbox(slide, box, paras, sizes, self.defaults["title_pt"],
                     self.latin_title, self.ea_title, "Title (derived box)")
        record["title_pt"] = size
        record["title_box"] = box
        record["fallback_shapes"].append("title-textbox")
        self.fallback_shapes += 1

    def _write_single(self, placeholder, text: str, size: float, bold: bool,
                      theme_color, latin: str | None = "", ea: str | None = "") -> None:
        frame = placeholder.text_frame
        try:
            frame.word_wrap = True
            frame.auto_size = None
        except Exception:
            pass
        for extra in list(frame.paragraphs)[1:]:
            extra._p.getparent().remove(extra._p)
        paragraph = frame.paragraphs[0]
        for run in list(paragraph.runs):
            run._r.getparent().remove(run._r)
        _add_runs(paragraph, text, size, bold=bold,
                  latin=(self.latin_title if latin == "" else latin) or None,
                  ea=(self.ea_title if ea == "" else ea) or None,
                  theme_color=theme_color)

    def _title_theme_color(self):
        try:
            from pptx.enum.dml import MSO_THEME_COLOR  # type: ignore

            return None       # inherit the template's title colour
        except Exception:
            return None

    def _subtitle_theme_color(self):
        return None

    # -- body ------------------------------------------------------------- #

    def _fill_body(self, slide, spec: dict, record: dict, narrow: bool = False,
                   table_split: bool = False) -> list:
        bullets = [b for b in (spec.get("bullets") or []) if str(b.get("text") or "").strip()]
        if not bullets:
            return []
        body_ph = None
        for shape in slide.placeholders:
            if P.is_body(shape) and P.ph_type_name(shape) in ("BODY", "OBJECT"):
                body_ph = shape
                break
        if body_ph is None:
            content = self.chosen["roles"].get("content") or {}
            box = content.get("body")
            if not box:
                self.log.add("body.error", slide=spec.get("id"), reason="no body placeholder")
                return bullets
            base_pt = self.defaults["body_pt"]
            width_pt = C.emu_to_pt(box["width"]) - 14.4
            height_pt = C.emu_to_pt(box["height"]) - 7.2
            fits, remainder = self._split_fit(bullets, width_pt, height_pt, base_pt)
            paras = fits
            sizes = {}
            scale, _total, sizes = _fit_scale(paras, width_pt, height_pt, base_pt,
                                              self.options, self.font_file_body)
            _add_textbox(slide, box, paras, sizes, base_pt, self.latin_body, self.ea_body,
                         "Body (derived box)")
            record["fallback_shapes"].append("body-textbox")
            self.fallback_shapes += 1
            record["body_pt"] = C.round_pt(base_pt * scale)
            return remainder

        box = _box(body_ph)
        if table_split:
            original = dict(box)
            text_height = int(original["height"] * 0.40)
            try:
                set_box(body_ph, {"left": original["left"], "top": original["top"],
                                  "width": original["width"], "height": text_height})
                box = _box(body_ph)
                gap = int(C.EMU_PER_INCH * 0.12)
                record["table_area"] = {
                    "left": original["left"],
                    "top": original["top"] + text_height + gap,
                    "width": original["width"],
                    "height": max(int(C.EMU_PER_INCH * 1.2),
                                  original["height"] - text_height - gap),
                }
                record["issues"].append("body-shortened-for-table")
            except Exception:
                record["issues"].append("table-split-failed")
        if narrow:
            original_width = box["width"]
            target_width = int(original_width * 0.54)
            try:
                narrow_box = dict(box)
                narrow_box["width"] = target_width
                set_box(body_ph, narrow_box)
                box = _box(body_ph)
                record["issues"].append("body-narrowed-for-figure")
                record["figure_column"] = {
                    "left": box["left"] + box["width"] + int(C.EMU_PER_INCH * 0.12),
                    "top": box["top"],
                    "width": original_width - box["width"] - int(C.EMU_PER_INCH * 0.12),
                    "height": box["height"],
                }
            except Exception:
                record["issues"].append("body-narrow-failed")
        insets = P.body_insets_pt(body_ph)
        base_pt = P.effective_size_pt(body_ph, self.defaults)
        width_pt, height_pt = _capacity_pt(box, insets)
        fits, remainder = self._split_fit(bullets, width_pt, height_pt, base_pt)
        scale, _total, sizes = _fit_scale(fits, width_pt, height_pt, base_pt,
                                          self.options, self.font_file_body)
        floor_scale = _allowed_ladder(base_pt, self.options)[-1]
        at_floor = scale <= floor_scale + 1e-9
        if at_floor and not remainder and fits:
            # grow the box inside the template safe area before splitting
            grown = self._grow_box(body_ph, height_pt, fits, base_pt, scale)
            if grown:
                box = _box(body_ph)
                width_pt, height_pt = _capacity_pt(box, insets)
                scale, _total, sizes = _fit_scale(fits, width_pt, height_pt, base_pt,
                                                  self.options, self.font_file_body)
                record["issues"].append("body-box-grown")
                at_floor = scale <= floor_scale + 1e-9
        record["body_box"] = box
        self.body_boxes.setdefault(record["layout"], box)
        _fill_text_placeholder(body_ph, fits, sizes, base_pt, self.latin_body, self.ea_body,
                               self.log, record["page"])
        record["placeholders_filled"].append("body")
        record["body_pt"] = C.round_pt(base_pt * scale)
        if scale < 0.999:
            record["issues"].append("body-stepped:%.2f" % scale)
        if remainder:
            record["issues"].append("body-split:%d" % len(remainder))
        if at_floor:
            record["issues"].append("body-at-floor")
        return remainder

    def _grow_box(self, placeholder, height_pt: float, paras: list, base_pt: float,
                  scale: float) -> bool:
        try:
            box = _box(placeholder)
            insets = P.body_insets_pt(placeholder)
            width_pt = C.emu_to_pt(box["width"]) - insets["left"] - insets["right"]
            needed = 0.0
            for para in paras:
                level = min(2, int(para.get("level") or 0))
                size = C.round_pt(base_pt * scale * (1.0, 0.88, 0.78)[level])
                needed += _paragraph_height(para["text"], size, width_pt, level * 16.0,
                                            self.font_file_body, spacing_pt=size * 0.35)
            need_emu = C.pt_to_emu(needed + insets["top"] + insets["bottom"] + 2)
            bottom_limit = self.safe["bottom"] - int(C.EMU_PER_INCH * 0.42)
            allowed = max(0, bottom_limit - box["top"])
            if need_emu <= box["height"]:
                return False
            if need_emu <= allowed:
                grown = dict(box)
                grown["height"] = min(allowed, int(need_emu))
                set_box(placeholder, grown)
                return True
            if allowed > box["height"]:
                grown = dict(box)
                grown["height"] = int(allowed)
                set_box(placeholder, grown)
                return True
        except Exception as exc:
            self.log.add("body.grow.error", error=str(exc)[:120])
        return False

    def _split_fit(self, bullets: list, width_pt: float, height_pt: float,
                   base_pt: float) -> tuple:
        """How many bullets fit at the floor size; the rest move to a new page."""
        floor_scale = max(0.5, self.options["min_body_pt"] / max(1.0, base_pt))
        used = 0.0
        fits = []
        for index, bullet in enumerate(bullets):
            level = min(2, int(bullet.get("level") or 0))
            size = C.round_pt(max(self.options["min_body_pt"],
                                  base_pt * floor_scale * (1.0, 0.88, 0.78)[level]))
            needed = _paragraph_height(bullet["text"], size, width_pt, level * 16.0,
                                       self.font_file_body, spacing_pt=size * 0.35)
            if fits and used + needed > height_pt:
                return fits, bullets[index:]
            fits.append(bullet)
            used += needed
        return fits, []

    # -- two columns ------------------------------------------------------ #

    def _fill_columns(self, slide, spec: dict, record: dict) -> None:
        columns = [c for c in (spec.get("columns") or []) if c]
        if len(columns) < 2:
            return
        body_phs = [shape for shape in slide.placeholders
                    if P.is_body(shape) and P.ph_type_name(shape) in ("BODY", "OBJECT")]
        if len(body_phs) < 2:
            body_phs = [shape for shape in slide.placeholders if P.is_body(shape)]
        if len(body_phs) < 2:
            record["issues"].append("two-column-fallback")
            return
        for index, column in enumerate(columns[:2]):
            placeholder = body_phs[index]
            paras = [b for b in (column.get("bullets") or []) if str(b.get("text") or "").strip()]
            if not paras:
                continue
            box = _box(placeholder)
            insets = P.body_insets_pt(placeholder)
            width_pt, height_pt = _capacity_pt(box, insets)
            base_pt = P.effective_size_pt(placeholder, self.defaults) * 0.92
            fits, remainder = self._split_fit(paras, width_pt, height_pt, base_pt)
            scale, _total, sizes = _fit_scale(fits, width_pt, height_pt, base_pt,
                                              self.options, self.font_file_body)
            _fill_text_placeholder(placeholder, fits, sizes, base_pt, self.latin_body,
                                   self.ea_body, self.log, record["page"])
            record["placeholders_filled"].append("column-%d" % (index + 1))
            record["body_pt"] = record.get("body_pt") or C.round_pt(base_pt * scale)
            if remainder:
                record["issues"].append("column-truncated:%d" % len(remainder))
                self.truncations += 1

    # -- figures ---------------------------------------------------------- #

    def _figure_asset(self, figure: dict, record: dict) -> tuple:
        path = figure.get("path")
        if path and os.path.isfile(path):
            return os.path.abspath(path), "plan-path"
        ref = (figure.get("ref") or "").strip()
        number = None
        match = re.search(r"([0-9]{1,2})", ref)
        if match:
            number = match.group(1)
        paper = self.bundle.get("paper") or {}
        registry = {item["number"]: item for item in (paper.get("figures") or [])}
        if number and number in registry:
            page = registry[number]["page"]
            assets = [a for a in (self.bundle.get("figure_assets") or [])
                      if a.get("page") == page]
            assets = sorted(assets, key=lambda a: -(a.get("bytes") or 0))
            if assets:
                return os.path.abspath(assets[0]["path"]), "paper-page-%d" % page
            pdf_path = (self.bundle.get("paper") or {}).get("path") or ""
            if pdf_path.lower().endswith(".pdf") and self.work:
                out = os.path.join(self.work, "figures", "crop",
                                   "fig%s_p%d.png" % (number, page))
                cropped = ingest.render_figure_from_page(
                    pdf_path, page, registry[number].get("caption") or "", out, self.log)
                if cropped:
                    return os.path.abspath(cropped["path"]), "page-render-crop"
        supplied = [a for a in (self.bundle.get("figure_assets") or [])
                    if a.get("page") is None]
        supplied = sorted(supplied, key=lambda a: -(a.get("bytes") or 0))
        used = getattr(self, "_used_assets", set())
        for asset in supplied:
            if asset["path"] in used:
                continue
            used.add(asset["path"])
            self._used_assets = used
            return os.path.abspath(asset["path"]), "case-asset"
        assets = sorted((self.bundle.get("figure_assets") or []),
                        key=lambda a: -(a.get("bytes") or 0))
        if assets and not number:
            return os.path.abspath(assets[0]["path"]), "largest-asset"
        return None, "missing"

    def _fill_figure(self, slide, spec: dict, record: dict) -> None:
        figure = spec.get("figure") or None
        if not figure:
            return
        path, source = self._figure_asset(figure, record)
        record["figure"] = {"ref": figure.get("ref"), "source": source, "path": path,
                            "caption": figure.get("caption")}
        if not path:
            record["issues"].append("figure-missing")
            self._figure_placeholder_card(slide, figure, record)
            return
        intrinsic = image_size(path)
        pic_ph = None
        for shape in slide.placeholders:
            if P.is_picture_ph(shape):
                pic_ph = shape
                break
        box = self._figure_box(slide, pic_ph, spec, record)
        result = _insert_picture(slide, pic_ph, path, box, intrinsic,
                                 self.options["upscale_cap"], self.log, record["page"])
        dpi = picture_dpi(intrinsic, result.get("box") or box)
        aspect_displayed = (result["box"]["width"] / float(result["box"]["height"] or 1))
        aspect_source = (intrinsic[0] / float(intrinsic[1] or 1)) if intrinsic[0] and intrinsic[1] else 0
        deviation = abs(aspect_displayed / aspect_source - 1.0) if aspect_source else 0.0
        record["figure"].update({
            "method": result.get("method"),
            "intrinsic": list(intrinsic),
            "box": result.get("box"),
            "dpi": dpi,
            "aspect_deviation": round(deviation, 5),
            "upscaled": bool(result.get("box", {}).get("width", 0) > intrinsic[0]),
        })
        if deviation > 0.005:
            record["issues"].append("figure-aspect:%.3f" % deviation)
        if dpi < self.options["dpi_warn"]:
            record["issues"].append("figure-dpi-low:%.0f" % dpi)
        self.figures.append({"page": record["page"], "ref": figure.get("ref"),
                             "dpi": dpi, "aspect_deviation": round(deviation, 5),
                             "method": result.get("method")})
        caption = (figure.get("caption") or "").strip()
        if caption:
            clipped = C.clip(caption, 160)
            if clipped != caption:
                record["issues"].append("figure-caption-clipped")
            self._figure_caption(slide, pic_ph, clipped, record)

    def _figure_box(self, slide, pic_ph, spec: dict, record: dict) -> dict:
        if pic_ph is not None:
            return _box(pic_ph)
        if record.get("figure_column"):
            return record["figure_column"]
        content = self.chosen["roles"].get("content") or {}
        body = content.get("body")
        area = {"left": self.safe["left"], "top": self.safe["top"],
                "right": self.safe["right"], "bottom": self.safe["bottom"]}
        if body:
            area["left"] = body["left"]
            area["right"] = body["left"] + body["width"]
        bullets = [b for b in (spec.get("bullets") or []) if str(b.get("text") or "").strip()]
        height_total = area["bottom"] - area["top"]
        if bullets:
            # text left, figure right, split inside the template body box
            width_total = area["right"] - area["left"]
            text_width = int(width_total * 0.54)
            record["figure_split"] = "text-left-figure-right"
            return {"left": area["left"] + text_width + int(C.EMU_PER_INCH * 0.10),
                    "top": area["top"],
                    "width": width_total - text_width - int(C.EMU_PER_INCH * 0.10),
                    "height": height_total}
        caption_space = int(C.EMU_PER_INCH * 0.62) if (spec.get("figure") or {}).get("caption") else 0
        return {"left": area["left"], "top": area["top"], "width": area["right"] - area["left"],
                "height": max(int(C.EMU_PER_INCH), height_total - caption_space)}

    def _figure_caption(self, slide, pic_ph, caption: str, record: dict) -> None:
        target = None
        for shape in slide.placeholders:
            if shape is pic_ph:
                continue
            if not (P.is_body(shape) and P.ph_type_name(shape) in ("BODY", "OBJECT")):
                continue
            # never overwrite body text that is already carrying slide content
            try:
                if (shape.text_frame.text or "").strip():
                    continue
            except Exception:
                continue
            target = shape
            break
        size = C.round_pt(max(self.options["min_body_pt"] * 0.85, self.defaults["other_pt"] * 0.72))
        if target is not None:
            box = _box(target)
            width_pt = C.emu_to_pt(box["width"]) - 14.4
            text = caption
            measured = C.text_height_pt(text, size, width_pt, self.font_file_body)
            while measured["height_pt"] > C.emu_to_pt(box["height"]) - 7.2 and size > 9:
                size = C.round_pt(size * 0.92)
                measured = C.text_height_pt(text, size, width_pt, self.font_file_body)
            self._write_single(target, text, size, bold=False, theme_color=None)
            record["placeholders_filled"].append("figure-caption")
            return
        if record.get("figure", {}).get("box"):
            box = record["figure"]["box"]
            height = int(C.EMU_PER_INCH * 0.5)
            top = box["top"] + box["height"] + int(C.EMU_PER_INCH * 0.05)
            if top + height > self.safe["bottom"]:
                top = max(self.safe["top"], self.safe["bottom"] - height)
            caption_box = {"left": box["left"], "top": top,
                           "width": box["width"], "height": height}
        else:
            caption_box = {"left": self.safe["left"], "top": self.safe["bottom"] - int(C.EMU_PER_INCH * 0.55),
                           "width": self.safe["right"] - self.safe["left"],
                           "height": int(C.EMU_PER_INCH * 0.5)}
        paras = [{"text": caption, "level": 0}]
        _add_textbox(slide, caption_box, paras, {id(paras[0]): size}, size,
                     self.latin_body, self.ea_body, "Figure caption (derived box)")
        record["fallback_shapes"].append("figure-caption-textbox")
        self.fallback_shapes += 1

    def _figure_placeholder_card(self, slide, figure: dict, record: dict) -> None:
        paper = self.bundle.get("paper") or {}
        text = "%s" % (figure.get("ref") or "figure")
        caption = (figure.get("caption") or "").strip()
        if caption:
            text += " \u2014 " + caption
        text += "  [image not extracted; see %s]" % (paper.get("name") or "source")
        box = {"left": self.safe["left"], "top": self.safe["top"] + int(C.EMU_PER_INCH * 0.2),
               "width": self.safe["right"] - self.safe["left"],
               "height": int(C.EMU_PER_INCH * 1.4)}
        size = C.round_pt(max(self.options["min_body_pt"], self.defaults["other_pt"] * 0.8))
        paras = [{"text": text, "level": 0}]
        _add_textbox(slide, box, paras, {id(paras[0]): size}, size,
                     self.latin_body, self.ea_body, "Figure note (derived box)")
        record["fallback_shapes"].append("figure-note-card")
        self.fallback_shapes += 1

    # -- tables ----------------------------------------------------------- #

    def _fill_table(self, slide, spec: dict, record: dict) -> None:
        table_spec = spec.get("table") or None
        if not table_spec:
            return
        header = [str(cell) for cell in (table_spec.get("header") or [])]
        rows = [[str(cell) for cell in row] for row in (table_spec.get("rows") or [])]
        if not header and rows:
            header, rows = rows[0], rows[1:]
        if not header:
            return
        columns = max(len(header), max([len(row) for row in rows], default=0))
        body_ph = None
        for shape in slide.placeholders:
            if P.is_body(shape):
                body_ph = shape
                break
        box = record.get("table_area") or (_box(body_ph) if body_ph is not None else {
            "left": self.safe["left"], "top": self.safe["top"],
            "width": self.safe["right"] - self.safe["left"],
            "height": self.safe["bottom"] - self.safe["top"]})
        if body_ph is not None and not record.get("table_area"):
            record["placeholders_filled"].append("table-in-body-box")
        elif record.get("table_area"):
            record["fallback_shapes"].append("table-derived-band")
            self.fallback_shapes += 1
        columns = max(1, columns)
        row_count = 1 + len(rows)
        size = C.round_pt(max(9.0, min(16.0, self.defaults["body_pt"] * 0.55)))
        try:
            from pptx.util import Emu  # type: ignore

            frame = slide.shapes.add_table(row_count, columns, Emu(box["left"]), Emu(box["top"]),
                                           Emu(box["width"]), Emu(box["height"]))
            table = frame.table
            accent = None
            band = None
            white = None
            try:
                from pptx.dml.color import RGBColor  # type: ignore

                raw_accent = str((self.theme.get("colors") or {}).get("accent1") or "1F4E79")
                accent = RGBColor.from_string(raw_accent.lstrip("#").upper()[:6])
                white = RGBColor(0xFF, 0xFF, 0xFF)
                band = RGBColor(0xEE, 0xF2, 0xF7)
            except Exception:
                accent = white = band = None
            col_width = int(box["width"] / columns)
            for column in range(columns):
                table.columns[column].width = col_width
            for column in range(columns):
                cell = table.cell(0, column)
                cell.text = header[column] if column < len(header) else ""
                for paragraph in cell.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = __import__("pptx").util.Pt(size)
                        run.font.bold = True
                        if white is not None:
                            run.font.color.rgb = white
                if accent is not None:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = accent
            for r_index, row in enumerate(rows, start=1):
                for c_index in range(columns):
                    cell = table.cell(r_index, c_index)
                    cell.text = row[c_index] if c_index < len(row) else ""
                    for paragraph in cell.text_frame.paragraphs:
                        for run in paragraph.runs:
                            run.font.size = __import__("pptx").util.Pt(size)
                    if band is not None and r_index % 2 == 0:
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = band
            record["table"] = {"rows": row_count, "columns": columns, "size_pt": size,
                               "style": "accent-header-banded" if accent is not None else "default",
                               "method": "native-table" if body_ph is not None else "native-table-derived"}
            if body_ph is None:
                record["fallback_shapes"].append("table-derived-box")
                self.fallback_shapes += 1
        except Exception as exc:
            record["issues"].append("table-failed")
            self.log.add("table.error", slide=record["page"], error=str(exc)[:200])

    # -- footer / page number -------------------------------------------- #

    def _chrome(self, slide, layout, page: int, record: dict) -> None:
        footer_text = ((self.plan.get("meta") or {}).get("footer")
                       or (self.plan.get("meta") or {}).get("deck_short_title")
                       or (self.plan.get("meta") or {}).get("title") or "")
        is_title = (record.get("role") == "title")
        # a cover page carries neither footer nor page number: cloning the
        # chrome would leave the literal placeholder token visible on export
        cloned = [] if is_title else P.clone_chrome(slide, layout, self.log)
        record["chrome_placeholders"] = cloned
        number_done, footer_done = False, False
        for shape in slide.placeholders:
            kind = P.ph_type_name(shape)
            if kind == "SLIDE_NUMBER" and not is_title:
                number_done = P.set_slide_number_text(shape, page)
                if number_done:
                    record["placeholders_filled"].append("slide-number")
            elif kind == "FOOTER" and footer_text and not is_title:
                try:
                    self._write_single(shape, C.clip(footer_text, 90), 10.0,
                                       bold=False, theme_color=None)
                    footer_done = True
                    record["placeholders_filled"].append("footer")
                except Exception:
                    footer_done = False
        if not is_title and not number_done:
            self._footer_textbox(slide, page, record)
        record["footer"] = {"page_number": (page if not is_title else None),
                            "placeholder_number": number_done,
                            "textbox_fallback": not number_done and not is_title}

    def _footer_textbox(self, slide, page: int, record: dict) -> None:
        from pptx.util import Emu  # type: ignore

        width, height = P.slide_size(self.prs)
        box = {"left": max(self.safe["right"] - int(C.EMU_PER_INCH * 1.2), C.EMU_PER_INCH * 0.4),
               "top": height - int(C.EMU_PER_INCH * 0.48),
               "width": int(C.EMU_PER_INCH * 0.8), "height": int(C.EMU_PER_INCH * 0.3)}
        shape = slide.shapes.add_textbox(Emu(box["left"]), Emu(box["top"]),
                                         Emu(box["width"]), Emu(box["height"]))
        shape.name = "Page number (derived box)"
        paragraph = shape.text_frame.paragraphs[0]
        _add_runs(paragraph, str(page), 10.0, latin=self.latin_body, ea=self.ea_body)
        record["fallback_shapes"].append("page-number-textbox")
        self.fallback_shapes += 1


# --------------------------------------------------------------------------- #
# audit
# --------------------------------------------------------------------------- #


def deck_audit(prs, builder: DeckBuilder, plan: dict, bundle: dict) -> dict:
    catalog = {entry["part"]: entry for entry in builder.catalog}
    rows = []
    inheritance_violations = []
    for index, slide in enumerate(prs.slides):
        layout = slide.slide_layout
        part = str(layout.part.partname)
        entry = catalog.get(part, {})
        shapes = []
        for shape in slide.shapes:
            is_ph = bool(getattr(shape, "is_placeholder", False))
            ph_idx = None
            ph_type = None
            if is_ph:
                try:
                    ph_idx = shape.placeholder_format.idx
                    ph_type = P.ph_type_name(shape)
                except Exception:
                    pass
            text = shape.text_frame.text if getattr(shape, "has_text_frame", False) else ""
            shapes.append({"name": shape.name, "placeholder": is_ph, "idx": ph_idx,
                           "type": ph_type, "has_text": bool(text.strip()),
                           "text_chars": len(text), "shape_type": str(getattr(shape, "shape_type", ""))})
        record = (builder.audit[index] if index < len(builder.audit) else {})
        rows.append({
            "page": index + 1,
            "layout": layout.name,
            "layout_part": part,
            "layout_declared_placeholders": entry.get("counts"),
            "shape_count": len(shapes),
            "placeholder_count": sum(1 for s in shapes if s["placeholder"]),
            "fallback_count": sum(1 for s in shapes if not s["placeholder"]),
            "fill": record.get("placeholders_filled"),
            "fallbacks": record.get("fallback_shapes"),
            "title_pt": record.get("title_pt"),
            "body_pt": record.get("body_pt"),
            "issues": record.get("issues"),
            "figure": record.get("figure"),
            "figure_column": record.get("figure_column"),
            "body_box": record.get("body_box"),
            "title_box": record.get("title_box"),
            "notes_chars": record.get("notes_chars"),
        })
        if entry and entry.get("counts", {}).get("titles", 0) and not any(
            s["placeholder"] and s["type"] in P.TITLE_TYPES for s in shapes
        ) and not any(s["placeholder"] for s in shapes):
            inheritance_violations.append({
                "page": index + 1, "reason": "no placeholder shape survived",
                "layout": layout.name})

    title_boxes = {}
    for page, box in enumerate(builder.title_boxes.values()):
        title_boxes[page] = box
    distinct_title_boxes = len({(b["left"], b["top"], b["width"], b["height"])
                                for b in builder.title_boxes.values()})
    body_sizes = [row["body_pt"] for row in rows if row["body_pt"]]
    summary = {
        "pages": len(rows),
        "pages_on_template_layout": sum(1 for row in rows if row["layout_part"]),
        "pages_with_placeholder_text": sum(1 for row in rows if row["placeholder_count"]),
        "fallback_shapes": builder.fallback_shapes,
        "splits": builder.splits,
        "truncations": builder.truncations,
        "inheritance_violations": inheritance_violations,
        "distinct_title_boxes": distinct_title_boxes,
        "min_body_pt": min(body_sizes) if body_sizes else None,
        "max_body_pt": max(body_sizes) if body_sizes else None,
        "pages_missing_notes": sum(1 for row in rows if not row["notes_chars"]),
        "figure_pages": sum(1 for row in rows if row["figure"]),
        "max_figure_aspect_deviation": max(
            [row["figure"].get("aspect_deviation") or 0.0
             for row in rows if row["figure"]] or [0.0]),
        "min_figure_dpi": min([row["figure"].get("dpi") or 0
                               for row in rows if row["figure"]] or [0]) or None,
    }
    return {
        "template": {
            "source": (bundle.get("template_info") or {}).get("source"),
            "path": (bundle.get("template_info") or {}).get("path"),
            "theme": builder.theme,
            "defaults": builder.defaults,
            "layouts_available": len(builder.catalog),
            "chosen": {role: (entry or {}).get("name")
                       for role, entry in builder.chosen["roles"].items()},
            "chosen_parts": {role: (entry or {}).get("part")
                             for role, entry in builder.chosen["roles"].items()},
            "decision_reasons": builder.chosen["reasons"],
        },
        "safe_area": builder.safe,
        "slides": rows,
        "summary": summary,
    }


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #


def build_deck(bundle: dict, plan: dict, work: str, options: dict | None = None) -> dict:
    opts = dict(DEFAULT_OPTIONS)
    if options:
        opts.update(options)
    C.ensure_dir(work)
    log = C.RunLog(os.path.join(work, "build_log.jsonl"))
    template_info = prepare_template(bundle, work, log)
    bundle["template_info"] = template_info

    from pptx import Presentation  # type: ignore

    prs = P.open_prs(template_info["path"])
    removed = P.clear_slides(prs)
    log.add("deck.clear", removed_template_slides=removed)
    builder = DeckBuilder(prs, bundle, plan, opts, log, work=work)
    counter = {"n": 0}
    for spec in plan.get("slides") or []:
        try:
            builder.emit(spec, counter)
        except Exception as exc:
            log.add("slide.fatal", slide=spec.get("id"),
                    error="%s: %s" % (type(exc).__name__, exc))

    deck_path = os.path.join(work, "deck.pptx")
    prs.save(deck_path)
    audit = deck_audit(prs, builder, plan, bundle)
    audit["build"] = {
        "options": {k: v for k, v in opts.items() if k != "ladder"},
        "ladder": list(opts["ladder"]),
        "template_slides_removed": removed,
        "slides_emitted": counter["n"],
    }
    C.write_json(os.path.join(work, "build_report.json"), audit)
    log.add("deck.saved", path=deck_path, pages=counter["n"],
            bytes=C.file_size(deck_path), summary=audit["summary"])
    return {"deck": deck_path, "audit": audit, "log": log}


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="build a deck from a template and a page plan")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--plan", default=None, help="plug-in of an agent-authored plan.json")
    parser.add_argument("--min-body-pt", type=float, default=14.0)
    parser.add_argument("--allow-truncate", action="store_true", default=True)
    args = parser.parse_args(argv)
    bundle = C.read_json(os.path.join(args.work, "case_bundle.json"))
    plan_path = args.plan or os.path.join(args.work, "plan.json")
    plan = C.read_json(plan_path)
    if not bundle or not plan:
        print("missing case_bundle.json or plan.json under %s" % args.work)
        return 2
    result = build_deck(bundle, plan, args.work, {"min_body_pt": args.min_body_pt})
    summary = result["audit"]["summary"]
    print(json_dumps({"deck": result["deck"], "summary": summary}))
    return 0


def json_dumps(obj) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    raise SystemExit(main())
