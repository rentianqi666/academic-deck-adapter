#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PowerPoint I/O: theme/layout introspection and lossless source-deck reading.

Everything the layout engine knows about a template comes from this module.
No geometry is ever invented here: every number is read from the file (layout
placeholder xfrm, master txStyles, theme fontScheme, bodyPr insets).
"""

from __future__ import annotations

import copy
import os
import re

import common as C

EMU = 914400
NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
NS_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

TITLE_TYPES = ("TITLE", "CENTER_TITLE", "VERTICAL_TITLE")
BODY_TYPES = ("BODY", "OBJECT", "VERTICAL_BODY", "VERTICAL_OBJECT")
PIC_TYPES = ("PICTURE",)
SKIP_CLONE = ("DATE", "FOOTER", "SLIDE_NUMBER", "HEADER")


# --------------------------------------------------------------------------- #
# basic accessors
# --------------------------------------------------------------------------- #


def open_prs(path: str):
    from pptx import Presentation  # type: ignore

    return Presentation(path)


def slide_size(prs) -> tuple:
    return int(prs.slide_width or 9144000), int(prs.slide_height or 6858000)


def clear_slides(prs) -> int:
    """Remove every slide from the deck, keeping masters, layouts and theme."""
    removed = 0
    sld_id_lst = prs.slides._sldIdLst
    for sld_id in list(sld_id_lst):
        r_id = sld_id.rId
        try:
            prs.part.drop_rel(r_id)
        except Exception:
            pass
        sld_id_lst.remove(sld_id)
        removed += 1
    return removed


def ph_type_name(placeholder) -> str:
    try:
        return str(placeholder.placeholder_format.type).split(" ")[0]
    except Exception:
        return "NONE"


def is_title(shape) -> bool:
    return getattr(shape, "is_placeholder", False) and ph_type_name(shape) in TITLE_TYPES


def is_body(shape) -> bool:
    return getattr(shape, "is_placeholder", False) and ph_type_name(shape) in BODY_TYPES


def is_picture_ph(shape) -> bool:
    return getattr(shape, "is_placeholder", False) and ph_type_name(shape) in PIC_TYPES


def is_footer_ph(shape) -> bool:
    return getattr(shape, "is_placeholder", False) and ph_type_name(shape) in SKIP_CLONE


# --------------------------------------------------------------------------- #
# theme + master defaults
# --------------------------------------------------------------------------- #


def _theme_part(prs):
    try:
        master_part = prs.slide_masters[0].part
        for rel in master_part.rels.values():
            if rel.reltype.endswith("/theme"):
                return rel.target_part
    except Exception:
        return None
    return None


def _scheme_color(node) -> str | None:
    if node is None:
        return None
    for child in node:
        tag = child.tag.split("}")[-1]
        if tag == "srgbClr":
            return "#" + (child.get("val") or "").upper()
        if tag == "sysClr":
            value = child.get("lastClr")
            return ("#" + value.upper()) if value else None
    return None


def theme_info(prs) -> dict:
    info = {"major_latin": None, "major_ea": None, "minor_latin": None, "minor_ea": None,
            "colors": {}, "name": None, "source": None}
    part = _theme_part(prs)
    if part is None:
        return info
    try:
        from lxml import etree

        root = etree.fromstring(part.blob)
        info["source"] = str(getattr(part, "partname", "theme"))
        info["name"] = root.get("name")
        for kind in ("majorFont", "minorFont"):
            node = root.find(".//" + NS_A + "fontScheme/" + NS_A + kind)
            if node is None:
                continue
            latin = node.find(NS_A + "latin")
            ea = node.find(NS_A + "ea")
            info["%s_latin" % kind.split("Font")[0]] = None if latin is None else latin.get("typeface")
            info["%s_ea" % kind.split("Font")[0]] = None if ea is None else ea.get("typeface")
        scheme = root.find(".//" + NS_A + "clrScheme")
        if scheme is not None:
            for child in scheme:
                tag = child.tag.split("}")[-1]
                value = _scheme_color(child)
                if value:
                    info["colors"][tag] = value
    except Exception:
        pass
    return info


def master_defaults(prs) -> dict:
    """Default point sizes declared by the master's txStyles."""
    defaults = {"title_pt": 40.0, "body_pt": 24.0, "other_pt": 18.0, "source": "fallback"}
    try:
        master = prs.slide_masters[0]
        found = {}
        for style in ("titleStyle", "bodyStyle", "otherStyle"):
            for node in master._element.xpath(".//p:txStyles/p:%s/a:lvl1pPr/a:defRPr" % style):
                size = node.get("sz")
                if size:
                    found[style] = float(size) / 100.0
                break
        if found:
            defaults.update({
                "title_pt": found.get("titleStyle", defaults["title_pt"]),
                "body_pt": found.get("bodyStyle", defaults["body_pt"]),
                "other_pt": found.get("otherStyle", defaults["other_pt"]),
                "source": "master.txStyles",
            })
    except Exception:
        pass
    return defaults


def body_insets_pt(shape) -> dict:
    """Text insets from bodyPr; defaults follow PowerPoint's own defaults."""
    insets = {"left": 7.2, "right": 7.2, "top": 3.6, "bottom": 3.6, "anchor": "t"}
    try:
        body_pr = shape.text_frame._txBody.bodyPr
        for attr, key in (("lIns", "left"), ("rIns", "right"), ("tIns", "top"), ("bIns", "bottom")):
            value = body_pr.get(attr)
            if value is not None:
                insets[key] = float(value) / 12700.0
        anchor = body_pr.get("anchor")
        if anchor:
            insets["anchor"] = anchor
    except Exception:
        pass
    return insets


def effective_size_pt(placeholder, defaults: dict) -> float:
    """Point size that the placeholder would render at, following inheritance."""
    kind = ph_type_name(placeholder)
    fallback = defaults["body_pt"]
    if kind in TITLE_TYPES:
        fallback = defaults["title_pt"]
    try:
        nodes = placeholder._element.xpath(".//a:lstStyle/a:lvl1pPr/a:defRPr")
        for node in nodes:
            size = node.get("sz")
            if size:
                return float(size) / 100.0
    except Exception:
        pass
    return float(fallback)


# --------------------------------------------------------------------------- #
# layout catalogue
# --------------------------------------------------------------------------- #


def layout_catalog(prs) -> list:
    defaults = master_defaults(prs)
    catalog = []
    index = 0
    for master_index, master in enumerate(prs.slide_masters):
        for layout in master.slide_layouts:
            entry = {
                "index": index,
                "master": master_index,
                "name": layout.name,
                "part": str(layout.part.partname),
                "placeholders": [],
            }
            for placeholder in layout.placeholders:
                kind = ph_type_name(placeholder)
                entry["placeholders"].append({
                    "idx": placeholder.placeholder_format.idx,
                    "type": kind,
                    "name": placeholder.name,
                    "left": int(placeholder.left or 0),
                    "top": int(placeholder.top or 0),
                    "width": int(placeholder.width or 0),
                    "height": int(placeholder.height or 0),
                    "size_pt": effective_size_pt(placeholder, defaults),
                    "title": kind in TITLE_TYPES,
                    "body": kind in BODY_TYPES,
                    "picture": kind in PIC_TYPES,
                })
            titles = [p for p in entry["placeholders"] if p["title"]]
            bodies = [p for p in entry["placeholders"] if p["body"]]
            pictures = [p for p in entry["placeholders"] if p["picture"]]
            entry["counts"] = {"titles": len(titles), "bodies": len(bodies),
                               "pictures": len(pictures),
                               "chrome": sum(1 for p in entry["placeholders"]
                                             if p["type"] in SKIP_CLONE)}
            entry["title"] = titles[0] if titles else None
            entry["body"] = bodies[0] if bodies else None
            entry["second_body"] = bodies[1] if len(bodies) > 1 else None
            entry["picture"] = pictures[0] if pictures else None
            entry["key"] = (("t" if titles else "-") + ("b" if bodies else "-")
                            + ("p" if pictures else "-") + str(len(bodies)))
            catalog.append(entry)
            index += 1
    return catalog


ROLE_HINTS = {
    "title": ("title slide", "title", "cover", "封面", "首页"),
    "section": ("section", "divider", "章节", "过渡", "separator"),
    "content": ("content", "text", "正文", "内容"),
    "two": ("two content", "comparison", "two", "双栏", "对比"),
    "picture": ("picture", "image", "photo", "图片"),
    "blank": ("blank", "empty", "空白"),
}


def _name_score(entry: dict, role: str) -> float:
    name = (entry.get("name") or "").lower()
    score = 0.0
    for rank, hint in enumerate(ROLE_HINTS.get(role, ())):
        if hint in name:
            score = max(score, 3.0 - 0.1 * rank)
    return score


def pick_layout(catalog: list, role: str, need_picture: bool = False,
                need_two_body: bool = False) -> tuple:
    """Score every layout for a slide role; returns (entry|None, reasons)."""
    reasons = []
    best, best_score = None, -1e9
    for entry in catalog:
        counts = entry["counts"]
        score = _name_score(entry, role)
        if role == "title":
            score += 4.0 if counts["titles"] and not counts["bodies"] else 0.0
            score += 3.0 if counts["titles"] and counts["bodies"] == 1 and not need_two_body else 0.0
            score -= 2.0 if counts["titles"] > 1 else 0.0
        elif role == "section":
            score += 4.0 if counts["titles"] and counts["bodies"] >= 1 else 0.0
        elif role == "content":
            score += 5.0 if counts["titles"] == 1 and counts["bodies"] == 1 else 0.0
            score += 1.0 if counts["pictures"] else 0.0
        elif role == "two":
            score += 6.0 if counts["bodies"] >= 2 else 0.0
        elif role == "picture":
            score += 6.0 if counts["pictures"] >= 1 else 0.0
            score += 2.0 if counts["bodies"] <= 1 else 0.0
        if need_picture:
            score += 4.0 if counts["pictures"] else 0.0
        if need_two_body:
            score += 4.0 if counts["bodies"] >= 2 else -3.0
        if counts["titles"] == 0:
            score -= 5.0 if role != "blank" else 0.0
        if not counts["bodies"] and role in ("content", "two"):
            score -= 2.0
        if score > best_score:
            best, best_score = entry, score
    if best is None:
        reasons.append("no layout available")
        return None, reasons
    reasons.append("role=%s -> layout %r (score %.1f)" % (role, best["name"], best_score))
    if need_picture and not best["counts"]["pictures"]:
        reasons.append("no picture placeholder; fallback to geometry box inside body")
    if need_two_body and best["counts"]["bodies"] < 2:
        reasons.append("no two-body layout; second column falls back to geometry box")
    return best, reasons


# --------------------------------------------------------------------------- #
# source deck reading
# --------------------------------------------------------------------------- #


def _shape_text(shape) -> str:
    try:
        if shape.has_text_frame:
            return shape.text_frame.text or ""
    except Exception:
        pass
    return ""


def _walk(shapes, depth=0):
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore

    for shape in shapes:
        yield shape
        try:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP and depth < 3:
                for child in _walk(shape.shapes, depth + 1):
                    yield child
        except Exception:
            continue


def _paragraphs(shape) -> list:
    rows = []
    try:
        for paragraph in shape.text_frame.paragraphs:
            text = "".join(run.text for run in paragraph.runs)
            if not text.strip():
                continue
            sizes = [run.font.size.pt for run in paragraph.runs if run.font.size]
            rows.append({
                "text": text,
                "level": int(getattr(paragraph, "level", 0) or 0),
                "size_pt": max(sizes) if sizes else None,
                "bold": any(bool(run.font.bold) for run in paragraph.runs),
            })
    except Exception:
        pass
    return rows


def read_source_deck(path: str, work: str, log) -> dict:
    """Extract content (never styling) from a starting deck."""
    deck = {"path": path, "name": os.path.basename(path), "slides": [],
            "ok": False, "error": None, "slide_size": None}
    try:
        prs = open_prs(path)
    except Exception as exc:
        deck["error"] = "%s: %s" % (type(exc).__name__, exc)
        log.add("deck.open.error", path=path, error=deck["error"])
        return deck
    deck["slide_size"] = list(slide_size(prs))
    fig_dir = os.path.join(work, "figures", "source")
    C.ensure_dir(fig_dir)

    for index, slide in enumerate(prs.slides):
        row = {
            "index": index + 1,
            "layout": None,
            "title": "",
            "title_source": None,
            "body": [],
            "extra_texts": [],
            "pictures": [],
            "tables": [],
            "charts": 0,
            "chart_objects": [],
            "notes": "",
            "has_title_ph": False,
            "size_pt_min": None,
            "size_pt_max": None,
        }
        try:
            row["layout"] = slide.slide_layout.name
        except Exception:
            pass
        if slide.has_notes_slide:
            try:
                row["notes"] = (slide.notes_slide.notes_text_frame.text or "").strip()
            except Exception:
                row["notes"] = ""

        sizes = []
        for shape in _walk(slide.shapes):
            if getattr(shape, "is_placeholder", False) and is_title(shape):
                text = _shape_text(shape).strip()
                if text and not row["title"]:
                    # a title placeholder can hold several paragraphs; keep them all
                    row["title"] = " ".join(line.strip() for line in text.splitlines()
                                            if line.strip())
                    row["title_source"] = "title-placeholder"
                    row["has_title_ph"] = True
                for para in _paragraphs(shape):
                    if para["size_pt"]:
                        sizes.append(para["size_pt"])
                continue
            if getattr(shape, "is_placeholder", False) and is_body(shape):
                paras = _paragraphs(shape)
                for para in paras:
                    if para["size_pt"]:
                        sizes.append(para["size_pt"])
                if paras:
                    row["body"].append({
                        "placeholder_idx": shape.placeholder_format.idx,
                        "left": int(shape.left or 0), "top": int(shape.top or 0),
                        "width": int(shape.width or 0), "height": int(shape.height or 0),
                        "paragraphs": paras,
                    })
                continue
            if getattr(shape, "is_placeholder", False) and is_footer_ph(shape):
                continue
            # non-placeholder content
            text = _shape_text(shape).strip()
            if text:
                row["extra_texts"].append({
                    "text": text,
                    "left": int(shape.left or 0), "top": int(shape.top or 0),
                    "width": int(shape.width or 0), "height": int(shape.height or 0),
                    "paragraphs": _paragraphs(shape),
                })
                for para in _paragraphs(shape):
                    if para["size_pt"]:
                        sizes.append(para["size_pt"])
                if not row["title"] and index == 0:
                    row["title"] = " ".join(line.strip() for line in text.splitlines()
                                            if line.strip())
                    row["title_source"] = "first-text"
            try:
                if shape.has_table:
                    rows = []
                    for r_index, tr in enumerate(shape.table.rows):
                        cells = [cell.text.strip() for cell in tr.cells]
                        rows.append(cells)
                    if rows:
                        row["tables"].append({
                            "rows": rows,
                            "left": int(shape.left or 0), "top": int(shape.top or 0),
                            "width": int(shape.width or 0), "height": int(shape.height or 0),
                        })
                if shape.has_chart:
                    row["charts"] += 1
                    chart_info = {"left": int(shape.left or 0), "top": int(shape.top or 0),
                                  "width": int(shape.width or 0),
                                  "height": int(shape.height or 0)}
                    try:
                        chart = shape.chart
                        chart_info["chart_type"] = str(getattr(chart, "chart_type", ""))
                        try:
                            if chart.has_title:
                                chart_info["title"] = (chart.chart_title.text_frame.text or "").strip()
                        except Exception:
                            pass
                        try:
                            chart_info["series"] = [str(getattr(s, "name", "") or "")
                                                    for s in chart.plots[0].series][:8]
                        except Exception:
                            pass
                    except Exception:
                        pass
                    row["chart_objects"].append(chart_info)
            except Exception:
                pass
            try:
                if str(getattr(shape, "shape_type", "")).startswith("PICTURE") or shape.__class__.__name__ == "Picture":
                    image = shape.image
                    ext = (image.ext or "png").lower()
                    if ext in ("emf", "wmf"):
                        ext = "png"
                    out = os.path.join(fig_dir, "s%02d_%02d.%s" % (index + 1, len(row["pictures"]) + 1, ext))
                    with open(out, "wb") as fh:
                        fh.write(image.blob)
                    row["pictures"].append({
                        "path": out,
                        "bytes": len(image.blob),
                        "ext": ext,
                        "left": int(shape.left or 0), "top": int(shape.top or 0),
                        "width": int(shape.width or 0), "height": int(shape.height or 0),
                        "caption": "",
                    })
            except Exception as exc:
                log.add("deck.picture.error", slide=index + 1, error=str(exc)[:160])
        if sizes:
            row["size_pt_min"] = min(sizes)
            row["size_pt_max"] = max(sizes)
        deck["slides"].append(row)

    # attach caption-ish text to pictures (nearest text box below, else figure label in text)
    for row in deck["slides"]:
        texts = row["extra_texts"] + [
            {"text": p["text"], "left": b.get("left", 0), "top": b.get("top", 0),
             "width": b.get("width", 0), "height": b.get("height", 0)}
            for b in row["body"] for p in b["paragraphs"]
        ]
        for pic in row["pictures"]:
            best, best_gap = None, None
            for text in texts:
                gap = text["top"] - (pic["top"] + pic["height"])
                if -pic["height"] * 0.2 <= gap <= C.EMU_PER_INCH * 0.9:
                    if best_gap is None or abs(gap) < abs(best_gap):
                        best, best_gap = text["text"], gap
            if best:
                pic["caption"] = C.clip(best, 240)
        labels = []
        joined = " ".join([row["title"]] + [t["text"] for t in row["extra_texts"]] +
                          [p["text"] for b in row["body"] for p in b["paragraphs"]])
        for match in re.finditer(r"(?:fig(?:ure)?|图)\s*([0-9]{1,2})", joined, re.IGNORECASE):
            labels.append(match.group(1))
        row["figure_labels"] = sorted(set(labels), key=lambda value: int(value))
        row["kind"] = classify_slide(row)

    deck["ok"] = True
    deck["diagnostics"] = audit_source_deck(deck)
    log.add("deck.read", path=deck["name"], slides=len(deck["slides"]),
            pictures=sum(len(s["pictures"]) for s in deck["slides"]),
            tables=sum(len(s["tables"]) for s in deck["slides"]),
            diagnostics=deck["diagnostics"])
    return deck


def classify_slide(row: dict) -> str:
    bodies = len(row["body"])
    pictures = len(row["pictures"])
    tables = len(row["tables"])
    if row["index"] == 1 and not row["body"] and not pictures:
        return "title"
    if pictures and not row["body"] and not tables:
        return "picture"
    if pictures and row["body"]:
        return "text+picture"
    if tables and not pictures:
        return "table"
    if bodies >= 2:
        return "two-column"
    if row["body"]:
        return "text"
    return "title-only"


def audit_source_deck(deck: dict) -> dict:
    """Objective defects of the incoming deck, used for before/after evidence."""
    slides = deck.get("slides") or []
    overflow, stretched, small_text = [], [], []
    for row in slides:
        boxes = row["body"]
        for box in boxes:
            width_pt = C.emu_to_pt(box["width"]) - 14.4
            height_pt = C.emu_to_pt(box["height"]) - 7.2
            total = 0.0
            for para in box["paragraphs"]:
                size = para["size_pt"] or 18.0
                estimate = C.text_height_pt(para["text"], size, width_pt, newline_breaks=True)
                total += estimate["height_pt"]
            if total > height_pt + 1.0:
                overflow.append({"slide": row["index"], "need_pt": round(total, 1),
                                 "have_pt": round(height_pt, 1),
                                 "excess_pt": round(total - height_pt, 1)})
                break
        for pic in row["pictures"]:
            try:
                from PIL import Image  # type: ignore

                with Image.open(pic["path"]) as image:
                    intrinsic = image.width / float(image.height or 1)
            except Exception:
                continue
            displayed = (pic["width"] or 1) / float(pic["height"] or 1)
            deviation = abs(displayed / intrinsic - 1.0)
            if deviation > 0.02:
                stretched.append({"slide": row["index"], "intrinsic_ratio": round(intrinsic, 4),
                                  "displayed_ratio": round(displayed, 4),
                                  "deviation": round(deviation, 4)})
        smallest = row.get("size_pt_min")
        if smallest is not None and smallest < 14.0:
            small_text.append({"slide": row["index"], "min_pt": smallest})
    total_slides = max(1, len(slides))
    return {
        "slides": len(slides),
        "overflow_slides": sorted({item["slide"] for item in overflow}),
        "stretched_pictures": stretched,
        "small_text_slides": small_text,
        "overflow_detail": overflow,
        "metrics": {
            "overflow_pages": len({item["slide"] for item in overflow}),
            "stretched_pictures": len(stretched),
            "small_text_pages": len({item["slide"] for item in small_text}),
            "slides": total_slides,
            "pictures": sum(len(row.get("pictures") or []) for row in slides),
            "tables": sum(len(row.get("tables") or []) for row in slides),
            "charts": sum(int(row.get("charts") or 0) for row in slides),
            "extra_texts": sum(len(row.get("extra_texts") or []) for row in slides),
            "notes_pages": sum(1 for row in slides if (row.get("notes") or "").strip()),
        },
    }


# --------------------------------------------------------------------------- #
# writing helpers
# --------------------------------------------------------------------------- #


def clone_chrome(slide, layout, log=None) -> list:
    """Deep-copy footer and slide-number placeholders from the layout.

    The copies keep ``p:ph`` so they stay placeholder-bound to the layout, but
    shape ids are renumbered: a cloned id would collide with a live shape and
    produce a deck PowerPoint wants to repair.
    """
    cloned = []
    try:
        sp_tree = slide.shapes._spTree
        used = [int(el.get("id")) for el in sp_tree.xpath(".//p:cNvPr")
                if (el.get("id") or "").isdigit()]
        next_id = max(used or [1]) + 1
    except Exception:
        sp_tree, next_id = None, 2
    for placeholder in layout.placeholders:
        kind = ph_type_name(placeholder)
        if kind not in ("FOOTER", "SLIDE_NUMBER"):
            continue
        try:
            element = copy.deepcopy(placeholder._element)
            for node in element.xpath(".//p:cNvPr"):
                node.set("id", str(next_id))
                next_id += 1
            sp_tree.append(element)
            cloned.append(kind)
        except Exception as exc:
            if log:
                log.add("chrome.clone.error", error=str(exc)[:160])
    return cloned


def set_run_font(run, latin: str | None = None, ea: str | None = None) -> None:
    """Set Latin and East-Asian typefaces on a run without touching sizes/colour."""
    try:
        rpr = run._r.get_or_add_rPr()
    except Exception:
        return
    for tag, face in (("latin", latin), ("ea", ea), ("cs", latin)):
        if not face:
            continue
        node = rpr.find(NS_A + tag)
        if node is None:
            node = rpr.makeelement(NS_A + tag, {})
            rpr.append(node)
        node.set("typeface", face)


def set_slide_number_text(placeholder, number: int) -> bool:
    """Write a live slidenum field with a correct cached value."""
    try:
        text_frame = placeholder.text_frame
        text_frame.text = ""
        paragraph = text_frame.paragraphs[0]
        from lxml import etree

        fld = etree.SubElement(paragraph._p, NS_A + "fld")
        fld.set("id", "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}")
        fld.set("type", "slidenum")
        rpr = etree.SubElement(fld, NS_A + "rPr")
        rpr.set("lang", "en-US")
        text = etree.SubElement(fld, NS_A + "t")
        text.text = str(number)
        return True
    except Exception:
        try:
            placeholder.text_frame.text = str(number)
            return False
        except Exception:
            return False


def shape_text(shape) -> str:
    return _shape_text(shape)
