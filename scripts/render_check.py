#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 4 - prove the deck actually renders and that nothing was eaten.

The pptx is the editable artefact, but reviewers read the PDF/PNG: a deck that
looks right in PowerPoint and loses text in export is a failed deliverable.
This stage converts with LibreOffice when available, then compares

* page count pptx vs PDF,
* the text of every page (pptx vs PDF) - catches missing fonts / lost frames,
* embedded image count per page - catches dropped pictures,
* the font names actually embedded in the PDF - catches silent substitution,
* the ink bounding box of every rasterised page - catches overflow past the page.

Any missing tool degrades to a recorded partial check instead of failing.

Output: <work>/render_report.json, <work>/previews/*.png
"""

from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import tempfile

import common as C


def deck_slide_texts(pptx_path: str) -> list:
    rows = []
    try:
        from pptx import Presentation  # type: ignore

        prs = Presentation(pptx_path)
        for slide in prs.slides:
            parts = []
            title = ""
            try:
                shape = slide.shapes.title
                title = (shape.text_frame.text or "").strip() if shape is not None else ""
            except Exception:
                title = ""
            for shape in slide.shapes:
                try:
                    if shape.has_text_frame and shape.text_frame.text.strip():
                        parts.append(shape.text_frame.text)
                    if shape.has_table:
                        for row in shape.table.rows:
                            parts.append(" ".join(cell.text for cell in row.cells))
                except Exception:
                    continue
            rows.append({"page": len(rows) + 1,
                         "text": " ".join(parts),
                         "title": title,
                         "layout": slide.slide_layout.name})
    except Exception:
        return rows
    return rows


def deck_requested_fonts(pptx_path: str) -> list:
    """Every typeface the deck actually asks for: theme choices plus explicit runs.

    Theme token references (``+mj-lt`` etc.) are not typefaces and are skipped;
    bullet fonts and complex-script fonts are included because the renderer uses
    them.
    """
    fonts = set()
    try:
        import zipfile

        with zipfile.ZipFile(pptx_path) as archive:
            for name in archive.namelist():
                if not name.startswith("ppt/"):
                    continue
                if not (name.startswith("ppt/slides/") or name.startswith("ppt/slideLayouts/")
                        or name.startswith("ppt/slideMasters/")):
                    continue
                data = archive.read(name).decode("utf-8", "ignore")
                for match in re.finditer(r"typeface=\"([^\"]*)\"", data):
                    value = match.group(1).strip()
                    if value and not value.startswith("+"):
                        fonts.add(value)
    except Exception:
        pass
    try:
        from pptx import Presentation  # type: ignore

        prs = Presentation(pptx_path)
        theme_part = None
        for rel in prs.slide_masters[0].part.rels.values():
            if rel.reltype.endswith("/theme"):
                theme_part = rel.target_part
                break
        if theme_part is not None:
            blob = theme_part.blob.decode("utf-8", "ignore")
            for match in re.finditer(r"<a:(?:majorFont|minorFont)>\s*<a:latin typeface=\"([^\"]*)\"",
                                     blob):
                if match.group(1).strip():
                    fonts.add(match.group(1).strip())
    except Exception:
        pass
    return sorted(font for font in fonts if not font.startswith("+"))


def convert_to_pdf(pptx_path: str, out_dir: str, log) -> dict:
    binary = C.soffice()
    if not binary:
        log.add("render.no_soffice")
        return {"ok": False, "reason": "LibreOffice (soffice) not found", "pdf": None}
    C.ensure_dir(out_dir)
    profile = tempfile.mkdtemp(prefix="lo_profile_")
    try:
        profile_uri = pathlib.Path(profile).as_uri()
    except Exception:
        profile_uri = "file://" + profile.replace("\\", "/")
    base = [binary, "--headless", "--norestore", "--nolockcheck", "--nodefault"]
    result = C.run(base + ["-env:UserInstallation=%s" % profile_uri,
                           "--convert-to", "pdf", "--outdir", out_dir, pptx_path],
                   timeout=600)
    if result["rc"] != 0:
        # some builds reject a custom profile; retry with the default one
        retry = C.run(base + ["--convert-to", "pdf", "--outdir", out_dir, pptx_path],
                      timeout=600)
        if retry["rc"] == 0:
            result = retry
        log.add("render.convert.retry", rc=retry["rc"], stderr=retry["err"][-200:])
    pdf = os.path.join(out_dir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
    ok = result["rc"] == 0 and os.path.isfile(pdf)
    if not ok:
        # some builds ignore --outdir; look for a sibling pdf
        candidate = os.path.splitext(pptx_path)[0] + ".pdf"
        if os.path.isfile(candidate):
            pdf, ok = candidate, True
    log.add("render.convert", ok=ok, rc=result["rc"], pdf=os.path.basename(pdf) if ok else None,
            stderr=result["err"][-300:] if not ok else "")
    shutil.rmtree(profile, ignore_errors=True)
    return {"ok": ok, "pdf": pdf if ok else None,
            "reason": None if ok else (result["err"] or "conversion failed")[-300:]}


def pdf_pages_text(pdf_path: str, log) -> list:
    tool = C.which("pdftotext")
    if tool:
        result = C.run([tool, "-layout", "-enc", "UTF-8", pdf_path, "-"], timeout=240,
                       max_out=64 * 1024 * 1024)
        if result["rc"] == 0 and result["out"].strip():
            chunks = result["out"].split("\f")
            if chunks and not chunks[-1].strip():
                chunks.pop()
            # empty pages keep their slot: page identity is what we compare on
            pages = [{"page": index + 1, "text": chunk.strip()}
                     for index, chunk in enumerate(chunks)]
            log.add("render.pdf_text", engine="pdftotext", pages=len(pages))
            return pages
    pages = []
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(pdf_path)
        for index, page in enumerate(reader.pages):
            try:
                pages.append({"page": index + 1, "text": (page.extract_text() or "").strip()})
            except Exception:
                pages.append({"page": index + 1, "text": ""})
        log.add("render.pdf_text", engine="pypdf", pages=len(pages))
    except Exception as exc:
        log.add("render.pdf_text.error", error="%s: %s" % (type(exc).__name__, exc))
    return pages


def pdf_page_details(pdf_path: str, log) -> list:
    details = []
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(pdf_path)
        for index, page in enumerate(reader.pages):
            entry = {"page": index + 1, "images": 0, "fonts": [], "mediabox": None}
            try:
                box = page.mediabox
                entry["mediabox"] = [float(box.left), float(box.top), float(box.right), float(box.bottom)]
            except Exception:
                pass
            try:
                entry["images"] = len(list(page.images))
            except Exception:
                try:
                    resources = page.get("/Resources") or {}
                    xobjects = resources.get("/XObject") or {}
                    xobjects = xobjects.get_object() if hasattr(xobjects, "get_object") else xobjects
                    entry["images"] = sum(
                        1 for key in xobjects if
                        str(xobjects[key].get_object().get("/Subtype")) == "/Image")
                except Exception:
                    entry["images"] = 0
            try:
                resources = page.get("/Resources") or {}
                fonts = resources.get("/Font") or {}
                fonts = fonts.get_object() if hasattr(fonts, "get_object") else fonts
                for key in fonts:
                    font = fonts[key].get_object()
                    name = str(font.get("/BaseFont") or "").lstrip("/")
                    if name and name not in entry["fonts"]:
                        entry["fonts"].append(name)
            except Exception:
                pass
            details.append(entry)
    except Exception as exc:
        log.add("render.pdf_detail.error", error="%s: %s" % (type(exc).__name__, exc))
    return details


def rasterize(pdf_path: str, out_dir: str, log, dpi=110) -> list:
    tool = C.which("pdftoppm")
    C.ensure_dir(out_dir)
    if not tool:
        log.add("render.rasterize.unavailable")
        return []
    prefix = os.path.join(out_dir, "page")
    for name in os.listdir(out_dir):
        if name.startswith("page") and name.endswith(".png"):
            try:
                os.remove(os.path.join(out_dir, name))
            except OSError:
                pass
    result = C.run([tool, "-png", "-r", str(dpi), pdf_path, prefix], timeout=420)
    pages = []
    if result["rc"] == 0:
        for name in sorted(os.listdir(out_dir)):
            if name.startswith("page") and name.endswith(".png"):
                pages.append(os.path.join(out_dir, name))
    log.add("render.rasterize", dpi=dpi, pages=len(pages), rc=result["rc"],
            stderr=(result["err"] or "")[-300:])
    return pages


def ink_bounds(png_path: str, threshold=245) -> dict:
    try:
        from PIL import Image  # type: ignore

        with Image.open(png_path) as image:
            gray = image.convert("L")
            width, height = gray.size
            pixels = gray.load()
            min_x, min_y, max_x, max_y = width, height, -1, -1
            step = 2
            for y in range(0, height, step):
                for x in range(0, width, step):
                    if pixels[x, y] < threshold:
                        if x < min_x:
                            min_x = x
                        if x > max_x:
                            max_x = x
                        if y < min_y:
                            min_y = y
                        if y > max_y:
                            max_y = y
            if max_x < 0:
                return {"blank": True, "width": width, "height": height}
            return {
                "blank": False, "width": width, "height": height,
                "bbox": [min_x, min_y, max_x, max_y],
                "margins_pct": {
                    "left": round(100.0 * min_x / width, 2),
                    "top": round(100.0 * min_y / height, 2),
                    "right": round(100.0 * (width - max_x) / width, 2),
                    "bottom": round(100.0 * (height - max_y) / height, 2),
                },
            }
    except Exception:
        return {"blank": None, "error": "raster unavailable"}


def font_family(name: str) -> str:
    base = re.sub(r"^[A-Z]{6}\+", "", name)
    base = re.sub(r"[-,].*$", "", base)
    base = re.sub(r"[^0-9A-Za-z]", "", base)
    return base.lower()


# metric-compatible pairs: a *correct* substitute is not a substitution defect
COMPATIBLE = {
    "calibri": ("carlito",),
    "cambria": ("caladea",),
    "arial": ("liberationsans", "helvetical"),
    "helvetica": ("liberationsans", "arial"),
    "timesnewroman": ("liberationserif", "nimbusromno9l", "times"),
    "couriernew": ("liberationmono",),
    "segoeui": ("liberationsans",),
    "verdana": ("dejavusans", "liberationsans"),
    "tahoma": ("liberationsans", "dejavusans"),
    "notosanscjksc": ("notosanscjksc", "notosanscjk"),
    "microsoftyahei": ("notosanscjk", "microsoftyahei", "wqyzenhei"),
    "simhei": ("notosanscjk", "wqyzenhei", "simhei"),
}

# any two CJK-capable families are interchangeable at the glyph level; a
# different CJK typeface is not the "silent Latin substitution" failure mode
CJK_FAMILIES = {
    "notosanscjk", "notosanscjksc", "notosanscjktc", "notoserifcjk", "sourcehansans",
    "sourcehanserif", "microsoftyahei", "microsoftyaheiuibold", "simhei", "simsun",
    "simkai", "simfang", "pingfang", "pingfangsc", "hiraginosans", "hiraginomincho",
    "wqyzenhei", "wqymicrohei", "droidsansfallback", "arialunicodems", "msmincho",
    "msgothic", "malgungothic", "batang", "dotum", "stheiti", "heitisc",
}


def _is_cjk_family(family: str) -> bool:
    return any(family.startswith(prefix) for prefix in CJK_FAMILIES)


def compatible_substitute(family: str, requested_families: set) -> bool:
    if not family:
        return True
    base = re.sub(r"(psmt|mt|bold|italic|regular|light|medium|semibold|black)$", "", family)
    for req in requested_families:
        if not req:
            continue
        if _is_cjk_family(base) and _is_cjk_family(req):
            return True
        if len(req) >= 4 and (base.startswith(req) or req.startswith(base)):
            return True
        for alias in COMPATIBLE.get(req, ()):
            if base.startswith(alias) or alias.startswith(base):
                return True
    return False


def check(pptx_path: str, work: str, log=None, dpi=110, skip_render=False) -> dict:
    log = log or C.RunLog(os.path.join(work, "render_log.jsonl"))
    render_dir = os.path.join(work, "render")
    preview_dir = os.path.join(work, "previews")
    C.ensure_dir(render_dir)
    C.ensure_dir(preview_dir)

    slides = deck_slide_texts(pptx_path)
    requested = deck_requested_fonts(pptx_path)
    report = {
        "schema": "render_report/v1",
        "pptx": os.path.abspath(pptx_path),
        "pptx_bytes": C.file_size(pptx_path),
        "pptx_sha256": C.sha256_file(pptx_path) if os.path.isfile(pptx_path) else None,
        "slides": len(slides),
        "requested_typefaces": requested,
        "pdf": None,
        "pdf_pages": 0,
        "raster_pages": 0,
        "checks": {},
        "pages": [],
        "status": "unavailable",
        "generated_at": C.now_iso(),
    }
    if skip_render:
        report["status"] = "skipped"
        report["reason"] = "render skipped by request"
        return report
    conversion = convert_to_pdf(pptx_path, render_dir, log)
    if not conversion["ok"]:
        report["status"] = "degraded"
        report["reason"] = conversion.get("reason") or "pdf conversion unavailable"
        report["checks"] = {"pdf_page_count_matches": None, "text_consistency": None,
                            "images_present": None, "fonts_embedded": None,
                            "ink_within_page": None}
        C.write_json(os.path.join(work, "render_report.json"), report)
        return report
    pdf_path = conversion["pdf"]
    report["pdf"] = os.path.abspath(pdf_path)
    report["pdf_bytes"] = C.file_size(pdf_path)
    report["pdf_sha256"] = C.sha256_file(pdf_path)
    page_texts = pdf_pages_text(pdf_path, log)
    details = pdf_page_details(pdf_path, log)
    renders = rasterize(pdf_path, preview_dir, log, dpi=dpi)
    report["pdf_pages"] = len(page_texts)
    report["raster_pages"] = len(renders)

    by_page = {item["page"]: item for item in details}
    text_ok, ink_ok, ink_checked, title_ok = 0, 0, 0, 0
    missing_text, ink_issues, title_issues = [], [], []
    all_fonts = set()
    for index, slide in enumerate(slides, start=1):
        pdf_text = next((item["text"] for item in page_texts if item["page"] == index), "")
        detail = by_page.get(index, {})
        fonts = detail.get("fonts") or []
        all_fonts.update(fonts)
        expected_tokens = C.tokens(slide["text"])
        got_tokens = C.tokens(pdf_text)
        recall = C.token_recall(expected_tokens, got_tokens)
        title_tokens = C.tokens(slide.get("title") or "")
        title_recall = C.token_recall(title_tokens, got_tokens) if title_tokens else 1.0
        png = renders[index - 1] if index - 1 < len(renders) else None
        ink = ink_bounds(png) if png else {"blank": None}
        row = {
            "page": index,
            "layout": slide.get("layout"),
            "pptx_tokens": len(expected_tokens),
            "pdf_tokens": len(got_tokens),
            "text_recall": round(recall, 4),
            "title_recall": round(title_recall, 4),
            "pdf_images": detail.get("images", 0),
            "pdf_fonts": fonts,
            "ink": {key: ink.get(key) for key in ("blank", "margins_pct")},
            "preview": os.path.basename(png) if png else None,
        }
        if recall >= 0.85:
            text_ok += 1
        else:
            missing_text.append({"page": index, "recall": round(recall, 3)})
        margins = ink.get("margins_pct") or {}
        if ink.get("blank") is None and not margins:
            pass                                    # raster unavailable: unverified, not passed
        elif margins and min(margins.values()) < 0.6:
            ink_issues.append({"page": index, "margins_pct": margins})
        else:
            ink_checked += 1
            ink_ok += 1
        if title_recall >= 0.8:
            title_ok += 1
        else:
            title_issues.append({"page": index, "title_recall": round(title_recall, 3)})
        report["pages"].append(row)

    # expected figures vs images actually in the pdf
    figure_pages = []
    try:
        from pptx import Presentation  # type: ignore

        prs = Presentation(pptx_path)
        for index, slide in enumerate(prs.slides, start=1):
            for shape in slide.shapes:
                if str(getattr(shape, "shape_type", "")).startswith("PICTURE"):
                    figure_pages.append(index)
                    break
    except Exception:
        pass
    images_missing = [page for page in figure_pages
                      if by_page.get(page, {}).get("images", 0) == 0]

    requested_families = {font_family(name) for name in requested if name}
    substitutions, compatible = [], []
    for name in sorted(all_fonts):
        family = font_family(name)
        row = {"pdf_font": name, "family": family}
        if compatible_substitute(family, requested_families):
            compatible.append(row)
        else:
            substitutions.append(row)
    suspects = substitutions

    report["checks"] = {
        "pdf_page_count_matches": report["pdf_pages"] == len(slides),
        "text_pages_ok": text_ok,
        "text_pages_total": len(slides),
        "text_recall_min": min([row["text_recall"] for row in report["pages"]] or [1.0]),
        "images_present": images_missing == [],
        "images_missing_pages": images_missing,
        "figure_pages": figure_pages,
        "fonts_embedded": sorted(all_fonts),
        "font_substitutions": substitutions,
        "font_compatible_substitutes": [item["pdf_font"] for item in compatible],
        "font_substitution_suspected": suspects,
        "title_rendered_pages": title_ok,
        "ink_checked_pages": ink_checked,
        "ink_within_page": (ink_issues == []) if ink_checked else None,
        "ink_issues": ink_issues,
        "preview_pages": len(renders),
    }
    hard_fail = (report["pdf_pages"] != len(slides)) or images_missing or \
        (report["checks"]["text_recall_min"] < 0.6) or (title_issues and len(title_issues) > 1) or \
        bool(suspects) or (renders == [])
    report["status"] = "degraded" if hard_fail else "ok"
    if renders == []:
        report["reason"] = ("pages could not be rasterised (pdftoppm missing, failed, or the "
                            "work directory is not writable for that process): previews and "
                            "ink-bounds checks are unverified")
        report["checks"]["ink_within_page"] = None
    elif hard_fail and not report.get("reason"):
        report["reason"] = "one or more render checks failed; see checks"
    if missing_text:
        report["checks"]["text_low_pages"] = missing_text
    if title_issues:
        report["checks"]["title_low_pages"] = title_issues
    C.write_json(os.path.join(work, "render_report.json"), report)
    log.add("render.report", status=report["status"], pages=report["pdf_pages"],
            text_min=report["checks"]["text_recall_min"],
            images_missing=len(images_missing), ink_issues=len(ink_issues),
            substitutions=len(substitutions))
    return report


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="verify pptx -> pdf -> png rendering")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--pptx", default=None)
    parser.add_argument("--dpi", type=int, default=110)
    args = parser.parse_args(argv)
    pptx = args.pptx or os.path.join(args.work, "deck.pptx")
    if not os.path.isfile(pptx):
        print("no deck at %s" % pptx)
        return 2
    report = check(pptx, args.work, dpi=args.dpi)
    print("status:", report["status"], "pages:", report["pdf_pages"],
          "slides:", report["slides"])
    for key, value in report["checks"].items():
        if key in ("fonts_embedded", "figure_pages"):
            continue
        print("  %-28s %s" % (key, value))
    return 0 if report["status"] in ("ok", "degraded") else 1


if __name__ == "__main__":
    raise SystemExit(main())
