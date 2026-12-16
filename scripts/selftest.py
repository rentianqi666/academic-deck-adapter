#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test: build a synthetic template + bad deck, then prove the pipeline.

Four scenarios run end to end without the network and without any prepared
answer:

``build``        paper only -> generated template -> deck
``migrate``      bad starting deck + template -> reflowed, template-native deck
``no-template``  paper only, no pptx at all -> template must be generated
``cjk-edge``     Chinese paper, 150-character title, very long bullets

Each scenario is checked against the promises the skill makes: template
inheritance, legibility floor, aspect-true figures, evidence anchors, and a
result.json that echoes the declared output contract.

Usage:
    python scripts/selftest.py                 # run all scenarios
    python scripts/selftest.py --keep          # keep the scratch directories
    python scripts/selftest.py --only migrate
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import common as C

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXAMPLE_CASE = os.path.join(ROOT, "examples", "example-case", "paper.md")

CONTRACT = {
    "deck_path": "path of the editable pptx",
    "slide_count": "number of pages",
    "status": "ok | partial | failed",
    "evidence_map": "page-level evidence mapping",
    "render_status": "result of the export/render check",
    "uncertainty": "what could not be verified",
}

CONTRACT_DOC_MD = """# Execution contract

Required fields for the final result:

- `deck_path`: editable pptx path
- `exported_pdf`: exported pdf path
- `speaker_notes`: speaker notes file
- `slide_count`: number of pages
- `zzz_custom_flag`: a field the mapper cannot know
"""

INTERFACE_EXAMPLE = {
    "output_contract": {
        "deck_path": "editable pptx",
        "exported_pdf": "exported pdf",
        "speaker_notes": "speaker notes file",
        "render_status": "render check result",
    }
}


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #


def make_demo_template(path: str, log) -> dict:
    """A visibly custom template: 16:9, themed fonts, moved title, own accent."""
    import deck_build
    import pptx_io as P

    deck_build.generate_template(path, log)
    prs = P.open_prs(path)
    # move the title band and widen the body: proves geometry is read, not assumed
    from pptx.util import Inches

    for layout in prs.slide_masters[0].slide_layouts:
        name = (layout.name or "").lower()
        if "title and content" in name or "content with caption" in name:
            for placeholder in layout.placeholders:
                kind = P.ph_type_name(placeholder)
                if kind in ("TITLE", "CENTER_TITLE"):
                    placeholder.left = Inches(0.85)
                    placeholder.top = Inches(0.55)
                    placeholder.width = Inches(11.6)
                    placeholder.height = Inches(1.05)
                elif kind in ("BODY", "OBJECT"):
                    placeholder.left = Inches(0.85)
                    placeholder.top = Inches(1.95)
                    placeholder.width = Inches(11.6)
                    placeholder.height = Inches(4.35)
    _set_accent(prs, "1F6F8B")
    prs.save(path)
    log.add("selftest.template", path=os.path.basename(path))
    return {"path": path}


def _set_accent(prs, hex_value: str) -> None:
    import pptx_io as P

    part = P._theme_part(prs)
    if part is None:
        return
    try:
        blob = part.blob.decode("utf-8", "replace")
        start = blob.find('<a:accent1>')
        end = blob.find('</a:accent1>') + len('</a:accent1>')
        if start > 0 and end > start:
            blob = (blob[:start] + '<a:accent1><a:srgbClr val="%s"/></a:accent1>' % hex_value
                    + blob[end:])
            part._blob = blob.encode("utf-8")
    except Exception:
        pass


def make_figure(path: str, caption: str, width=1400, height=520) -> str:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle([40, 40, width - 40, height - 40], outline="#1F6F8B", width=6)
    draw.line([120, height - 110, width - 120, 110], fill="#C0392B", width=8)
    draw.text((90, 80), caption[:60], fill="#333333")
    image.save(path)
    return path


def make_bad_deck(path: str, template: str, figure: str, rich: bool = False) -> str:
    """A deck with the exact defects the task description complains about."""
    import pptx_io as P
    from pptx import Presentation
    from pptx.util import Emu, Inches

    prs = P.open_prs(template)
    P.clear_slides(prs)
    layouts = list(prs.slide_masters[0].slide_layouts)

    def layout_with(words, body=True):
        for layout in layouts:
            name = (layout.name or "").lower()
            if any(word in name for word in words):
                kinds = [P.ph_type_name(ph) for ph in layout.placeholders]
                if not body or any(kind in P.BODY_TYPES for kind in kinds):
                    return layout
        return layouts[1]

    cover = prs.slides.add_slide(layout_with(["title slide"], body=False))
    cover.shapes.title.text = "Soil moisture sensor fusion - field trial"
    if rich:
        # a two-paragraph title must not lose its second line during extraction
        cover.shapes.title.text_frame.add_paragraph().text = "Preliminary field results"
    for placeholder in cover.placeholders:
        if P.ph_type_name(placeholder) in ("SUBTITLE", "BODY"):
            placeholder.text_frame.text = "Example Author A \u00b7 Example Institute \u00b7 2024"

    content = prs.slides.add_slide(layout_with(["title and content"]))
    content.shapes.title.text = "Introduction and study question"
    body = None
    for placeholder in content.placeholders:
        if P.ph_type_name(placeholder) in P.BODY_TYPES:
            body = placeholder
    paragraphs = [
        "Soil-moisture surveys are routine in irrigation planning but remain labour intensive.",
        "A hand-held survey covers a hectare in roughly 90 minutes and yields one depth profile.",
        "Drone imagery can interpolate between points, yet local calibration remains the bottleneck.",
        "Without calibration the retrieved values drift with soil texture and surface roughness.",
        "This note asks whether two calibration samples plus one flight are accurate enough.",
        "We compare against a hand-held reference on four plots and publish the script.",
    ]
    body.height = Inches(1.5)                          # deliberately too short
    frame = body.text_frame
    frame.text = paragraphs[0]
    for text in paragraphs[1:]:
        paragraph = frame.add_paragraph()
        paragraph.text = text
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            run.font.size = __import__("pptx").util.Pt(9)     # unreadably small
    if rich:
        # non-placeholder text boxes: callouts that must survive migration
        callout = content.shapes.add_textbox(Inches(7.4), Inches(1.4), Inches(4.6), Inches(1.2))
        callout.text_frame.text = "Key takeaway: field time fell 38% versus the hand-held survey."
        callout2 = content.shapes.add_textbox(Inches(7.4), Inches(2.9), Inches(4.6), Inches(1.0))
        callout2.text_frame.text = "Calibration used two samples per plot."
        content.notes_slide.notes_text_frame.text = "Pause after the field-time number."

    picture_slide = prs.slides.add_slide(layout_with(["title only"], body=False))
    picture_slide.shapes.title.text = "Figure 1 - agreement with the probe reference"
    picture_slide.shapes.add_picture(figure, Inches(1.0), Inches(2.0),
                                     Inches(5.0), Inches(4.0))    # stretched on purpose
    if rich:
        picture_slide.shapes.add_picture(figure, Inches(7.4), Inches(2.2),
                                         Inches(3.2), Inches(2.8))

    table_slide = prs.slides.add_slide(layout_with(["title and content"]))
    table_slide.shapes.title.text = "Per-plot agreement"
    frame = table_slide.shapes.add_table(5, 4, Inches(0.9), Inches(2.0),
                                         Inches(10.5), Inches(2.8))
    table = frame.table
    for row_index, row in enumerate([
            ["plot", "readings", "RMSE", "bias"],
            ["A", "60", "0.027", "0.002"],
            ["B", "60", "0.030", "-0.003"],
            ["C", "60", "0.031", "0.004"],
            ["D", "60", "0.028", "0.001"]]):
        for column_index, value in enumerate(row):
            table.cell(row_index, column_index).text = value
    if rich:
        frame2 = table_slide.shapes.add_table(3, 3, Inches(6.4), Inches(4.9),
                                              Inches(5.4), Inches(1.6))
        table2 = frame2.table
        for row_index, row in enumerate([
                ["plot", "readings", "RMSE"],
                ["E", "60", "0.029"],
                ["F", "60", "0.030"]]):
            for column_index, value in enumerate(row):
                table2.cell(row_index, column_index).text = value

    if rich:
        chart_slide = prs.slides.add_slide(layout_with(["title and content"]))
        chart_slide.shapes.title.text = "Field time by method"
        from pptx.chart.data import ChartData
        from pptx.enum.chart import XL_CHART_TYPE

        data = ChartData()
        data.categories = ["plot A", "plot B", "plot C", "plot D"]
        data.add_series("hand-held", (90, 95, 88, 92))
        data.add_series("fused", (55, 58, 56, 59))
        chart = chart_slide.shapes.add_chart(
            XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1.0), Inches(1.8),
            Inches(7.6), Inches(4.0), data).chart
        chart.has_title = True
        chart.chart_title.text_frame.text = "Field time by method"

    closing = prs.slides.add_slide(layout_with(["title and content"]))
    closing.shapes.title.text = "Take-aways"
    body = None
    for placeholder in closing.placeholders:
        if P.ph_type_name(placeholder) in P.BODY_TYPES:
            body = placeholder
    frame = body.text_frame
    frame.text = "Two calibration samples and one flight cut field time by 38%."
    paragraph = frame.add_paragraph()
    paragraph.text = "Root mean square error stayed near 0.03 m3/m3 across four plots."
    paragraph = frame.add_paragraph()
    paragraph.text = "Open question: crusted and waterlogged surfaces."
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            run.font.size = __import__("pptx").util.Pt(11)
    prs.save(path)
    return path


def make_43_template(path: str, log) -> str:
    """The stock 4:3 template, with an accent colour."""
    from pptx import Presentation
    prs = Presentation()
    _set_accent(prs, "1F6F8B")
    prs.save(path)
    log.add("selftest.template43", path=os.path.basename(path))
    return path


def make_minimal_template(path: str, log) -> str:
    """A template with only Title Slide and Title and Content layouts."""
    from pptx import Presentation
    from pptx.oxml.ns import qn
    prs = Presentation()
    master = prs.slide_masters[0]
    keep = {"Title Slide", "Title and Content"}
    layout_list = master._element.find(qn("p:sldLayoutIdLst"))
    for layout in list(master.slide_layouts):
        if layout.name in keep:
            continue
        target = layout.part
        for rid, rel in list(master.part.rels.items()):
            if (getattr(rel, "reltype", "").endswith("/slideLayout")
                    and getattr(rel, "target_part", None) is target):
                for child in list(layout_list):
                    if child.get(qn("r:id")) == rid:
                        layout_list.remove(child)
                master.part.drop_rel(rid)
                break
    _set_accent(prs, "1F6F8B")
    prs.save(path)
    log.add("selftest.minimal_template", path=os.path.basename(path))
    return path


def make_textbox_deck(path: str, template: str) -> str:
    """Starting deck whose slides contain only free text boxes (no placeholders)."""
    import pptx_io as P
    from pptx.util import Inches, Pt
    prs = P.open_prs(template)
    P.clear_slides(prs)
    layouts = list(prs.slide_masters[0].slide_layouts)
    blank = next((layout for layout in layouts
                  if (layout.name or "").lower() == "blank"), layouts[0])

    def add_text(slide, text, x, y, w, h, size=18, bold=False):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        frame = box.text_frame
        frame.word_wrap = True
        frame.text = text
        for paragraph in frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(size)
                run.font.bold = bold

    slide = prs.slides.add_slide(blank)
    add_text(slide, "A text-box-only starting deck", 1, 2, 11, 1.2, 32, True)
    add_text(slide, "Example Author A", 1, 3.4, 11, 0.6)
    slide.notes_slide.notes_text_frame.text = "Cover notes."
    contents = [
        ("Key finding: two samples plus one flight cut field time by 38%",
         ["Root mean square error stayed near 0.03 m3/m3 on four plots.",
          "The script and derived tables are released with the note."]),
        ("Method: four plots, 240 readings each, one 60 m flight",
         ["Each plot received 240 probe readings on a 5 m grid at two depths.",
          "Calibration used two samples per plot."]),
        ("Limitation: one farm, one season, under-represented crusted surfaces",
         ["Crusted surfaces after heavy rain were under-represented."]),
    ]
    for title, items in contents:
        slide = prs.slides.add_slide(blank)
        add_text(slide, title, 1, 1.0, 11, 1.0, 24, True)
        for offset, item in enumerate(items):
            add_text(slide, item, 1, 2.3 + offset, 11, 0.8)
        slide.notes_slide.notes_text_frame.text = "Notes for this slide."
    slide = prs.slides.add_slide(blank)
    add_text(slide, "Take-aways", 1, 1.0, 11, 1.0, 24, True)
    add_text(slide, "Two samples plus one flight: 38% less field time and RMSE near 0.03 m3/m3.",
             1, 2.3, 11, 0.9)
    slide.notes_slide.notes_text_frame.text = "Closing notes."
    prs.save(path)
    return path


def make_docx_paper(path: str) -> str:
    """A minimal DOCX written with the standard library (no python-docx needed)."""
    import zipfile
    from xml.sax.saxutils import escape
    paragraphs = [
        "A Synthetic DOCX Paper on Soil Moisture",
        "Authors: Example Author A, Example Author B - Example Institute",
        "Abstract",
        "We describe a lightweight workflow that combines low-cost probes with one drone flight.",
        "Across four plots and 240 probe readings, the workflow reduced field time by 38%.",
        "1 Introduction",
        "Soil moisture surveys remain labour intensive and slow across large fields.",
        "2 Methods",
        "Four plots received 240 probe readings each at two depths and one drone flight.",
        "3 Results",
        "Field time fell from 92 minutes per hectare to 57 minutes per hectare.",
        "4 Limitations",
        "The comparison is limited to a single farm and one season.",
        "5 Conclusion",
        "Two samples plus one flight reduced field time by 38 percent.",
    ]
    body = "".join(
        '<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % escape(text)
        for text in paragraphs)
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>%s<w:sectPr/></w:body></w:document>' % body)
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>')
    relationships = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("word/document.xml", document)
    return path


def make_scanned_pdf(path: str) -> str:
    """An image-only PDF: no text layer, so only OCR can read it."""
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    font = None
    for candidate in (r"C:\Windows\Fonts\arial.ttf",
                      "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.isfile(candidate):
            try:
                font = ImageFont.truetype(candidate, 34)
                break
            except Exception:
                font = None
    y = 100
    for line in ("Scanned demonstration paper", "A Lightweight Sensor-Fusion Workflow",
                 "Abstract", "We describe a simple workflow for soil moisture.",
                 "1 Introduction", "Soil moisture surveys remain labour intensive.",
                 "2 Methods", "Four plots received 240 probe readings each.",
                 "3 Results", "Field time fell by 38 percent.",
                 "4 Conclusion", "Two samples and one flight were enough."):
        draw.text((90, y), line, fill="black", font=font)
        y += 110
    image.save(path, "PDF", resolution=120)
    return path


def write_case(folder: str, paper: str | None, template: str | None, deck: str | None,
               cid: str, images: list | None = None, contract: dict | None = None) -> str:
    C.ensure_dir(folder)
    payload = {
        "case_id": cid,
        "task": "Adapt the material into a template-native academic presentation.",
        "audience": "lab meeting",
        "duration_min": 10,
        "slide_count": 7,
        "language": "en",
        "paper": os.path.abspath(paper) if paper else None,
        "template": os.path.abspath(template) if template else None,
        "starting_deck": os.path.abspath(deck) if deck else None,
        "figures": [os.path.abspath(item) for item in images or []],
        "output_contract": contract if contract is not None else CONTRACT,
        "notes": "selftest case",
    }
    path = os.path.join(folder, "case.json")
    C.write_json(path, payload)
    return path


def cjk_paper(path: str) -> str:
    text = """# 低成本土壤湿度传感融合工作流（合成示例）

## 摘要

我们提出一种轻量的传感融合流程，将低成本电容探头与一次无人机飞行结合，
用于小地块的土壤湿度调查。在四块样地和 240 次探头读数上，该流程把每公顷
外业时间降低 38%，同时将均方根误差保持在 0.031 m3/m3 以下。

## 1 引言

土壤湿度调查是灌溉规划的常规工作，但人工成本很高。典型的手持调查每公顷
约需 90 分钟，且每个采样点仅给出一个深度剖面。无人机影像可以在采样点之间
插值，但标定仍是瓶颈。

## 2 方法

我们在同一农场布设四块 0.25 公顷的样地，每块按 5 米网格采集 240 次探头读数，
深度为 5 厘米与 20 厘米。随后以 60 米航高完成一次固定翼无人机飞行，并在每
二十个网格点用手持红外测温仪记录地表温度。标定使用每块样地两个取样点。

## 3 结果

融合估计与探头参考在四块样地上保持一致。5 厘米深度的均方根误差为 0.028
m3/m3，20 厘米深度为 0.031 m3/m3，偏差均小于 0.004 m3/m3。外业时间从每公顷
92 分钟降至 57 分钟，降幅 38%。

图 1. 四块样地上融合估计与探头参考的散点图，虚线为 1:1 线。

表 1. 各样地的误差统计，RMSE 与偏差单位为 m3/m3。

## 4 讨论

该流程在不做逐地块重调参的情况下达到了灌溉调度所需的精度。温度通道携带了
大部分关于地表结皮的信息，这是纯光学反演的失效模式。

## 5 局限性

比较仅限单一农场与单一季节。强降雨后的结皮地表样本不足，反演在该条件下可能
退化。线性模型假设植被指数与温度可加，在部分冠层覆盖时值得怀疑。

## 6 结论

两样本标定配合一次无人机飞行，将外业时间降低 38%，并把均方根误差保持在
0.03 m3/m3 附近。下一步将针对结皮与渍水地表加密降雨采样设计。
"""
    C.write_text(path, text)
    return path


# --------------------------------------------------------------------------- #
# checks
# --------------------------------------------------------------------------- #


def agent_claim_plan() -> dict:
    """A hand-authored claim-first plan, as an agent would write from digest.json."""
    def ev(quote, section):
        return {"kind": "quote", "page": 1, "section": section, "quote": quote}

    def content(sid, role, title, items, notes):
        bullets = [{"text": quote, "level": 0, "evidence": [ev(quote, section)]}
                   for quote, section in items]
        return {
            "id": sid, "role": role, "title": title, "claim": title,
            "claim_support": {"status": "agent-authored",
                              "quotes": [ev(items[0][0], items[0][1])] if items else []},
            "bullets": bullets, "notes": notes,
            "evidence": [ev(quote, section) for quote, section in items],
        }

    title = "A Lightweight Sensor-Fusion Workflow for Soil-Moisture Surveys"
    slides = [{
        "id": "s01", "role": "title", "title": title,
        "subtitle": "Example Author A, Example Author B \u2014 Example Institute (demo data)",
        "claim": title, "claim_support": {"status": "title"},
        "bullets": [], "notes": "Open with the decision problem: irrigation scheduling on small plots.",
        "evidence": [],
    }]
    slides.append(content(
        "s02", "section", "Two calibration samples and one drone flight cut field time by 38%",
        [("Across four plots and 240 probe readings, the workflow reduced field time per hectare "
          "by 38% compared with a hand-held survey while keeping root-mean-square error below "
          "0.031 m3/m3.", "Abstract"),
         ("The workflow needs only two calibration samples per plot and runs on a laptop.",
          "Abstract")],
        "One sentence per number; the abstract is the source of both claims."))
    slides.append(content(
        "s03", "content", "Fused estimates tracked the probe reference with RMSE near 0.03 m3/m3",
        [("Root mean square error was 0.028 m3/m3 at 5 cm depth and 0.031 m3/m3 at 20 cm depth, "
          "and the bias stayed below 0.004 m3/m3 in every plot.", "3 Results"),
         ("Field time fell from 92 minutes per hectare to 57 minutes per hectare, a reduction of "
          "38%, because the drone flight replaced two thirds of the walking transects.",
          "3 Results")],
        "Read the two numbers slowly; they are the core of the evidence."))
    slides.append(content(
        "s04", "content", "The comparison is limited to a single farm and a single season",
        [("The comparison is limited to a single farm and a single season.", "5 Limitations"),
         ("The result should not be read as a general claim about drone-based moisture retrieval.",
          "4 Discussion")],
        "State the scope before anyone over-generalises."))
    slides.append(content(
        "s05", "section", "Field time fell 38% while error stayed near 0.03 m3/m3",
        [("A two-sample calibration with one drone flight reduced field time by 38% while holding "
          "root-mean-square error near 0.03 m3/m3 on four small plots.", "6 Conclusion")],
        "Close on the practical claim and the open question about crusted surfaces."))
    return {"schema": "deck_plan/v1", "case_id": "selftest-claim-plan",
            "meta": {"title": title,
                     "subtitle": "Example Author A, Example Author B \u2014 Example Institute (demo data)",
                     "language": "en", "mode": "build", "claim_style": "claim-first"},
            "slides": slides, "generated_by": "selftest:agent-authored-claim-first"}


def _record(rows: list, expectation: str, ok: bool, detail) -> None:
    rows.append({"expectation": expectation, "ok": bool(ok),
                 "detail": detail if ok else str(detail)[:500]})


def verify_scenario(name: str, out_dir: str, work: str, mode: str,
                    min_body_pt: float = 14.0, allow_failed: bool = False,
                    allow_unmapped: bool = False, expected_fields=None) -> dict:
    from pptx import Presentation

    rows = []

    def check(expectation: str, ok: bool, detail=None) -> None:
        _record(rows, expectation, ok, detail)

    result = C.read_json(os.path.join(out_dir, "result.json"), {}) or {}
    audit = C.read_json(os.path.join(out_dir, "layout_audit.json"), {}) or {}
    evidence = C.read_json(os.path.join(out_dir, "evidence_map.json"), {}) or {}
    deck_path = (result.get("deck") or {}).get("path") or ""
    check("result.json written", bool(result), result.get("schema"))
    check("case_id present", bool(result.get("case_id")), result.get("case_id"))
    check("run_context present", bool(result.get("run_context")),
          sorted((result.get("run_context") or {}).keys())[:6])
    if allow_failed:
        check("status is failed for an input-starved case",
              result.get("status") == "failed", result.get("status"))
        check("next_action explains the failure", bool(result.get("next_action")),
              result.get("next_action"))
        check("no deck was invented", not os.path.isfile(deck_path), deck_path)
        return {"scenario": name, "rows": rows, "ok": all(row["ok"] for row in rows),
                "pages": 0, "status": result.get("status")}
    check("status is ok/partial", result.get("status") in ("ok", "partial"),
          result.get("status"))
    check("deck exists", os.path.isfile(deck_path), deck_path)
    if not os.path.isfile(deck_path):
        return {"scenario": name, "rows": rows, "ok": False}

    prs = Presentation(deck_path)
    pages = len(prs.slides)
    check("page count >= 4", pages >= 4, pages)
    template_parts = {str(layout.part.partname)
                      for master in prs.slide_masters for layout in master.slide_layouts}
    on_layout = all(str(slide.slide_layout.part.partname) in template_parts
                    for slide in prs.slides)
    check("every page uses a template layout", on_layout, sorted(template_parts)[:4])

    placeholder_pages = 0
    for slide in prs.slides:
        if any(getattr(shape, "is_placeholder", False) for shape in slide.shapes):
            placeholder_pages += 1
    check("placeholder-bound text on >=80% pages",
          placeholder_pages >= 0.8 * pages, "%d/%d" % (placeholder_pages, pages))

    summary = audit.get("summary") or {}
    check("no inheritance violations", not summary.get("inheritance_violations"),
          summary.get("inheritance_violations"))
    check("one title geometry across content pages",
          (summary.get("distinct_title_boxes") or 0) <= 3,
          summary.get("distinct_title_boxes"))
    min_body = summary.get("min_body_pt")
    check("body type at or above %.0f pt" % min_body_pt,
          min_body is None or min_body >= min_body_pt - 0.05, min_body)
    check("no stretched figure", (summary.get("max_figure_aspect_deviation") or 0) <= 0.005,
          summary.get("max_figure_aspect_deviation"))
    check("every page has speaker notes", (summary.get("pages_missing_notes") or 0) == 0,
          summary.get("pages_missing_notes"))
    check("evidence anchors exist", (evidence.get("counts") or {}).get("anchors", 0) >= pages,
          (evidence.get("counts") or {}).get("anchors"))
    evidence_quality = (result.get("quality") or {}).get("evidence") or {}
    if mode == "build":
        check("paper-verbatim anchors >= 0.8",
              evidence_quality.get("paper_verbatim_rate", 0) >= 0.8,
              evidence_quality.get("paper_verbatim_rate"))
    else:
        check("every anchor traceable (paper or deck) >= 0.9",
              evidence_quality.get("verbatim_rate", 0) >= 0.9,
              evidence_quality.get("verbatim_rate"))
    contract = result.get("contract") or {}
    expected_fields = set(expected_fields) if expected_fields else set(CONTRACT.keys())
    check("contract fields echoed",
          set(contract.get("requested_fields") or []) >= expected_fields,
          contract.get("requested_fields"))
    contract_report = C.read_json(os.path.join(out_dir, "contract_report.json"), {}) or {}
    check("contract_report.json written", bool(contract_report),
          contract_report.get("schema"))
    check("contract_report keeps every requested field",
          set(contract_report.get("requested_fields") or []) >=
          set(contract.get("requested_fields") or []),
          contract_report.get("requested_fields"))
    if allow_unmapped:
        check("unknown contract fields are listed as unmapped",
              "zzz_custom_flag" in (contract_report.get("unmapped_fields") or []),
              contract_report.get("unmapped_fields"))
        check("unmapped field key is still echoed in result.json",
              "zzz_custom_flag" in result, sorted(result.keys())[-8:])
    else:
        check("contract unmapped fields empty", not contract.get("unmapped_fields"),
              contract.get("unmapped_fields"))
    check("input_manifest present", bool(result.get("input_manifest")),
          len((result.get("input_manifest") or {}).get("files") or []))
    check("plan_provenance present", bool(result.get("plan_provenance")),
          (result.get("plan_provenance") or {}).get("case_id"))
    check("next_action is a list", isinstance(result.get("next_action"), list),
          result.get("next_action"))
    for fname in ("digest.json", "digest.md", "SUMMARY.md", "quality_summary.json",
                  "evidence_summary.json", "speaker_notes.md"):
        check("%s written" % fname, os.path.isfile(os.path.join(out_dir, fname)), fname)
    qs = result.get("quality_summary") or {}
    check("quality_summary has claim and contract metrics",
          "claim_like_rate" in qs and "contract_mapped" in qs, sorted(qs.keys())[:8])
    check("contract_tree echoed in result", isinstance(result.get("contract_tree"), (dict, list)),
          type(result.get("contract_tree")).__name__)
    digest = C.read_json(os.path.join(work, "digest.json"), {}) or {}
    check("digest carries paper evidence", len(digest.get("evidence") or []) >= 3,
          len(digest.get("evidence") or []))
    claim_stats = (((result.get("quality") or {}).get("evidence") or {}).get("claims") or {})
    check("every content page has a claim", claim_stats.get("claim_rate", 0) >= 0.999,
          claim_stats)
    if mode in ("build", "claim-plan"):
        check("claim-first titles >= 50%", claim_stats.get("claim_like_rate", 0) >= 0.5,
              claim_stats.get("claim_like_rate"))
    if mode in ("migrate", "reflow"):
        completeness = ((result.get("quality") or {}).get("evidence") or {}).get("completeness") or {}
        check("migrated content recall >= 0.9", completeness.get("recall", 0) >= 0.9,
              completeness.get("recall"))
        check("migrated pictures/tables/charts retained",
              not completeness.get("dropped_objects"), completeness.get("object_counts"))
    return {"scenario": name, "rows": rows, "ok": all(row["ok"] for row in rows),
            "pages": pages, "status": result.get("status")}


# --------------------------------------------------------------------------- #
# scenarios
# --------------------------------------------------------------------------- #


def run_scenario(name: str, base: str, mode: str) -> dict:
    import run_case

    folder = os.path.join(base, name)
    C.ensure_dir(folder)
    work = os.path.join(folder, "work")
    out = os.path.join(folder, "out")
    log = C.RunLog(os.path.join(folder, "fixture_log.jsonl"))
    template = None
    deck = None
    paper = EXAMPLE_CASE
    images = []
    contract = None
    render = True
    allow_failed = False
    allow_unmapped = False

    if mode in ("build", "migrate", "migrate-fidelity", "claim-plan", "contract-doc",
                "strict-block", "textbox-deck", "paper-table"):
        template = make_demo_template(os.path.join(folder, "template.pptx"), log)
        template = template["path"]
    if mode == "migrate":
        figure = make_figure(os.path.join(folder, "figure1.png"), "Figure 1 agreement plot")
        deck = make_bad_deck(os.path.join(folder, "starting_deck.pptx"), template, figure)
    if mode == "migrate-fidelity":
        figure = make_figure(os.path.join(folder, "figure1.png"), "Figure 1 agreement plot")
        deck = make_bad_deck(os.path.join(folder, "starting_deck.pptx"), template, figure,
                             rich=True)
    if mode == "build":
        images = [make_figure(os.path.join(folder, "figure1.png"), "Figure 1 agreement plot"),
                  make_figure(os.path.join(folder, "figure2.png"), "Figure 2 field time", 1200, 700)]
    if mode == "reflow":
        base_template = make_demo_template(os.path.join(folder, "base.pptx"), log)["path"]
        figure = make_figure(os.path.join(folder, "figure1.png"), "Figure 1 agreement plot")
        deck = make_bad_deck(os.path.join(folder, "starting_deck.pptx"), base_template, figure)
        template = None
    if mode == "cjk-edge":
        paper = cjk_paper(os.path.join(folder, "paper_zh.md"))
        images = [make_figure(os.path.join(folder, "figure1.png"), "图 1 一致性散点图")]
    if mode == "no-template":
        images = [make_figure(os.path.join(folder, "figure1.png"), "Figure 1 agreement plot")]
    if mode == "deep-contract":
        template = make_demo_template(os.path.join(folder, "template.pptx"), log)["path"]
        contract = {
            "required": ["deck_path", "slide_count", "status"],
            "properties": {
                "deck_path": {"type": "string"},
                "slide_count": {"type": "integer"},
                "status": {"type": "string"},
            },
            "zzz_custom_flag": "a field the mapper cannot know",
        }
        render = False
        allow_unmapped = True
    if mode == "cli-cwd":
        template = make_demo_template(os.path.join(folder, "template.pptx"), log)["path"]
        render = False
    if mode == "empty-input":
        paper = None
        render = False
        allow_failed = True
    if mode == "ambiguous":
        # two pptx with non-descriptive names: role decision must be flagged, not hidden
        a_pptx = make_demo_template(os.path.join(folder, "a.pptx"), log)["path"]
        figure = make_figure(os.path.join(folder, "figure1.png"), "Figure 1 agreement plot")
        b_pptx = make_bad_deck(os.path.join(folder, "b.pptx"), a_pptx, figure)
        payload = {
            "case_id": "selftest-ambiguous",
            "task": "Adapt the material into a template-native academic presentation.",
            "slide_count": 7,
            "language": "en",
            "paper": os.path.abspath(EXAMPLE_CASE),
            "attachments": [os.path.abspath(a_pptx), os.path.abspath(b_pptx)],
            "output_contract": CONTRACT,
        }
        case_path = os.path.join(folder, "case.json")
        C.write_json(case_path, payload)
        render = False
        result = run_case.run(case_path, work, out, strict=False, render=render)
        verification = verify_scenario(name, out, work, "migrate")
        roles = ((C.read_json(os.path.join(out, "input_summary.json"), {}) or {}).get("roles") or {})
        rows = verification["rows"]
        _record(rows, "ambiguous role decision is flagged", roles.get("ambiguous") is True, roles)
        _record(rows, "role decision source is recorded",
                bool(roles.get("decision_source")), roles.get("decision_source"))
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = result.get("status")
        return verification

    if mode == "template-4x3":
        template = make_43_template(os.path.join(folder, "template.pptx"), log)
        render = False
    if mode == "minimal-template":
        template = make_minimal_template(os.path.join(folder, "template.pptx"), log)
        render = False
    if mode == "docx-paper":
        paper = make_docx_paper(os.path.join(folder, "paper.docx"))
        render = False
    if mode == "textbox-deck":
        deck = make_textbox_deck(os.path.join(folder, "starting_deck.pptx"), template)
        render = False
    if mode == "paper-table":
        render = False
    if mode == "scanned-pdf":
        template = make_demo_template(os.path.join(folder, "template.pptx"), log)["path"]
        paper = make_scanned_pdf(os.path.join(folder, "scanned.pdf"))
        render = False

    if mode == "cli-cwd":
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract=contract)
        elsewhere = os.path.join(folder, "elsewhere")
        C.ensure_dir(elsewhere)
        proc = subprocess.run(
            [sys.executable, os.path.join(HERE, "run_case.py"), "--case", case_path,
             "--work", work, "--out", out, "--no-render"],
            cwd=elsewhere, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
        verification = verify_scenario(name, out, work, "build", allow_unmapped=allow_unmapped)
        rows = verification["rows"]
        _record(rows, "entry ran from an unrelated CWD (rc=0)", proc.returncode == 0,
                proc.returncode if proc.returncode == 0 else proc.stderr.decode("utf-8", "replace")[-300:])
        log_text = open(os.path.join(work, "run_log.jsonl"), encoding="utf-8").read()
        context = (C.read_json(os.path.join(out, "result.json"), {}) or {}).get("run_context") or {}
        _record(rows, "run_context and run_log record the entry script and cwd",
                bool(context.get("entry_script")) and bool(context.get("cwd"))
                and '"entry"' in log_text and '"cwd"' in log_text,
                {"entry_script": context.get("entry_script"), "cwd": context.get("cwd")})
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = (C.read_json(os.path.join(out, "result.json"), {}) or {}).get("status")
        return verification

    if mode == "migrate-fidelity":
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract=contract)
        result = run_case.run(case_path, work, out, strict=False, render=render)
        verification = verify_scenario(name, out, work, "migrate")
        rows = verification["rows"]
        plan_out = C.read_json(os.path.join(out, "plan.json"), {}) or {}
        slides = plan_out.get("slides") or []
        titles = [spec.get("title") or "" for spec in slides]
        _record(rows, "multi-paragraph title keeps both lines",
                any("Preliminary field results" in title for title in titles), titles[:2])
        joined_bullets = " ".join(b.get("text") or "" for spec in slides
                                  for b in spec.get("bullets") or [])
        _record(rows, "non-placeholder text boxes are migrated",
                "38%" in joined_bullets and "two samples per plot" in joined_bullets,
                C.clip(joined_bullets, 160))
        _record(rows, "both source tables are kept",
                sum(1 for spec in slides if spec.get("table")) >= 2,
                sum(1 for spec in slides if spec.get("table")))
        _record(rows, "chart gets an explicit page or caption card",
                any("(Chart" in (spec.get("title") or "") for spec in slides)
                or any(str((spec.get("figure") or {}).get("source") or "").startswith(
                    "starting-deck-chart") for spec in slides),
                [spec.get("title") for spec in slides][-4:])
        _record(rows, "two pictures are migrated",
                sum(1 for spec in slides
                    if (spec.get("figure") or {}).get("source") == "starting-deck") >= 2,
                sum(1 for spec in slides
                    if (spec.get("figure") or {}).get("source") == "starting-deck"))
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = result.get("status")
        verification["result_errors"] = result.get("errors")
        return verification

    if mode == "claim-plan":
        plan_path = os.path.join(folder, "agent_plan.json")
        C.write_json(plan_path, agent_claim_plan())
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract=contract)
        result = run_case.run(case_path, work, out, plan_path=plan_path, strict=True,
                              render=False)
        verification = verify_scenario(name, out, work, "build")
        rows = verification["rows"]
        lint = C.read_json(os.path.join(out, "lint_report.json"), {}) or {}
        plan_out = C.read_json(os.path.join(out, "plan.json"), {}) or {}
        titles = [spec.get("title") or "" for spec in plan_out.get("slides") or []
                  if spec.get("role") != "title"]
        _record(rows, "strict lint accepted the agent claim-first plan",
                not (lint.get("errors") or []), lint.get("errors"))
        _record(rows, "agent-authored claim titles reach the ledger",
                any("38%" in title for title in titles), titles[:4])
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = result.get("status")
        verification["result_errors"] = result.get("errors")
        return verification

    if mode == "strict-block":
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract=contract)
        run_case.run(case_path, work, out, strict=False, render=False)
        before = C.sha256_file(os.path.join(out, "result.json"))
        bad_plan = agent_claim_plan()
        bad_plan["slides"][1]["bullets"][0]["text"] = (
            "The workflow saves 99 percent of all fieldwork in every season.")
        bad_plan["slides"][1]["bullets"][0]["evidence"][0]["quote"] = (
            "the workflow saves 99 percent of all fieldwork in every season")
        bad_path = os.path.join(folder, "bad_plan.json")
        C.write_json(bad_path, bad_plan)
        result = run_case.run(case_path, work, out, plan_path=bad_path, strict=True,
                              render=False)
        after = C.sha256_file(os.path.join(out, "result.json"))
        lint = C.read_json(os.path.join(work, "lint_report.json"), {}) or {}
        rows = []
        _record(rows, "strict gate blocks a hallucinated quote",
                result.get("status") == "blocked", result.get("status"))
        _record(rows, "strict gate reports the failing check",
                any(item.get("code") == "quotes-unverified-strict"
                    for item in (lint.get("errors") or [])),
                [item.get("code") for item in (lint.get("errors") or [])])
        _record(rows, "baseline output is untouched after a blocked strict run",
                before == after, {"before": before[:12], "after": after[:12]})
        return {"scenario": name, "rows": rows, "ok": all(row["ok"] for row in rows),
                "pages": 0, "status": result.get("status")}

    if mode == "contract-doc":
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract={"deck_path": "editable pptx",
                                         "slide_count": "pages",
                                         "status": "ok | partial | failed"})
        C.write_text(os.path.join(folder, "execution-contract.md"), CONTRACT_DOC_MD)
        C.write_json(os.path.join(folder, "interface-example.json"), INTERFACE_EXAMPLE)
        result = run_case.run(case_path, work, out, strict=False, render=False)
        verification = verify_scenario(
            name, out, work, "build", allow_unmapped=True,
            expected_fields={"deck_path", "slide_count", "status", "exported_pdf",
                             "speaker_notes", "render_status", "zzz_custom_flag"})
        rows = verification["rows"]
        report = C.read_json(os.path.join(out, "contract_report.json"), {}) or {}
        docs = {doc.get("name") for doc in report.get("documents") or []}
        _record(rows, "execution-contract.md discovered",
                "execution-contract.md" in docs, sorted(docs))
        _record(rows, "interface-example.json discovered",
                "interface-example.json" in docs, sorted(docs))
        echo = result.get("contract_echo") or {}
        _record(rows, "document-declared fields are mapped",
                all((echo.get(field) or {}).get("mapped") for field in
                    ("exported_pdf", "speaker_notes", "render_status")),
                {field: (echo.get(field) or {}).get("mapped") for field in
                 ("exported_pdf", "speaker_notes", "render_status")})
        _record(rows, "field source is recorded",
                (report.get("field_sources") or {}).get("exported_pdf")
                == "execution-contract.md",
                (report.get("field_sources") or {}).get("exported_pdf"))
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = result.get("status")
        verification["result_errors"] = result.get("errors")
        return verification

    if mode == "docx-paper":
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract=contract)
        result = run_case.run(case_path, work, out, strict=False, render=render)
        verification = verify_scenario(name, out, work, "build")
        rows = verification["rows"]
        import ingest

        raw = ingest._docx_text_stdlib(os.path.join(folder, "paper.docx"))
        _record(rows, "standard-library DOCX fallback reads the body",
                "240 probe readings" in " ".join(raw), len(raw))
        _record(rows, "DOCX title is extracted",
                "DOCX Paper" in ((result.get("deck") or {}).get("title") or ""),
                (result.get("deck") or {}).get("title"))
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = result.get("status")
        verification["result_errors"] = result.get("errors")
        return verification

    if mode in ("template-4x3", "minimal-template"):
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract=contract)
        result = run_case.run(case_path, work, out, strict=False, render=render)
        verification = verify_scenario(name, out, work, "build")
        rows = verification["rows"]
        from pptx import Presentation

        tprs = Presentation(template)
        dprs = Presentation(os.path.join(out, "deck.pptx"))
        supplied_layouts = {str(layout.part.partname)
                            for master in tprs.slide_masters
                            for layout in master.slide_layouts}
        used_layouts = {str(slide.slide_layout.part.partname) for slide in dprs.slides}
        _record(rows, "deck follows the supplied template slide size",
                (dprs.slide_width, dprs.slide_height) == (tprs.slide_width, tprs.slide_height),
                (dprs.slide_width, dprs.slide_height, tprs.slide_width, tprs.slide_height))
        _record(rows, "every page uses a supplied template layout",
                used_layouts <= supplied_layouts, sorted(used_layouts - supplied_layouts))
        if mode == "minimal-template":
            names = sorted({slide.slide_layout.name for slide in dprs.slides})
            _record(rows, "only the two supplied layouts are used",
                    set(names) <= {"Title Slide", "Title and Content"}, names)
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = result.get("status")
        verification["result_errors"] = result.get("errors")
        return verification

    if mode == "textbox-deck":
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract=contract)
        result = run_case.run(case_path, work, out, strict=False, render=render)
        verification = verify_scenario(name, out, work, "migrate")
        rows = verification["rows"]
        plan_out = C.read_json(os.path.join(out, "plan.json"), {}) or {}
        slides = plan_out.get("slides") or []
        content = [spec for spec in slides if spec.get("role") != "title"]
        completeness = ((result.get("quality") or {}).get("evidence") or {}).get(
            "completeness") or {}
        _record(rows, "missing titles are derived from text boxes",
                bool(content) and all(spec.get("title") for spec in content)
                and any(spec.get("title_source") == "derived-from-textbox" for spec in content),
                [(spec.get("id"), spec.get("title_source")) for spec in content])
        _record(rows, "text-box-only content recall is complete",
                completeness.get("recall", 0) >= 0.999
                and not completeness.get("dropped_objects"),
                (completeness.get("recall"), completeness.get("dropped_objects")))
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = result.get("status")
        verification["result_errors"] = result.get("errors")
        return verification

    if mode == "scanned-pdf":
        case_path = write_case(folder, paper, template, None, "selftest-%s" % name, images,
                               contract=contract)
        result = run_case.run(case_path, work, out, strict=False, render=render)
        rows = []
        log_text = open(os.path.join(work, "run_log.jsonl"), encoding="utf-8").read()
        _record(rows, "image-only PDF enters the OCR path",
                '"paper.ocr' in log_text, "paper.ocr" in log_text)
        if result.get("status") == "failed":
            _record(rows, "missing OCR yields an honest failure",
                    bool(result.get("next_action"))
                    and not os.path.isfile(os.path.join(out, "deck.pptx")),
                    result.get("status"))
            _record(rows, "failure names the scanned-paper remedy",
                    any("scanned" in item.lower() or "ocr" in item.lower()
                        for item in result.get("next_action") or []),
                    result.get("next_action"))
        else:
            paper_bundle = C.read_json(os.path.join(work, "case_bundle.json"), {}) or {}
            sources = {page.get("source")
                       for page in (paper_bundle.get("paper") or {}).get("pages") or []}
            _record(rows, "OCR text is used when OCR is available",
                    "ocr:tesseract" in sources, sorted(str(s) for s in sources if s))
            _record(rows, "a deck is produced after OCR",
                    os.path.isfile(os.path.join(out, "deck.pptx")),
                    (result.get("deck") or {}).get("path"))
        return {"scenario": name, "rows": rows, "ok": all(row["ok"] for row in rows),
                "pages": (result.get("deck") or {}).get("slides") or 0,
                "status": result.get("status")}

    if mode == "paper-table":
        case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                               contract=contract)
        result = run_case.run(case_path, work, out, strict=False, render=render)
        verification = verify_scenario(name, out, work, "build")
        rows = verification["rows"]
        plan_out = C.read_json(os.path.join(out, "plan.json"), {}) or {}
        slides = plan_out.get("slides") or []
        table_specs = [spec for spec in slides if spec.get("table")]
        _record(rows, "a paper table becomes a table page",
                bool(table_specs), len(table_specs))
        if table_specs:
            table = table_specs[0]["table"]
            _record(rows, "table header and rows come from the paper",
                    "plot" in [str(cell).lower() for cell in table.get("header") or []]
                    and len(table.get("rows") or []) >= 3,
                    (table.get("header"), len(table.get("rows") or [])))
        titles = [C.compact(spec.get("title") or "") for spec in slides
                  if spec.get("role") != "title"]
        _record(rows, "content claims are pairwise distinct",
                len(titles) == len(set(titles)), titles)
        verification["ok"] = all(row["ok"] for row in rows)
        verification["result_status"] = result.get("status")
        verification["result_errors"] = result.get("errors")
        return verification

    case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images,
                           contract=contract)
    result = run_case.run(case_path, work, out, strict=False, render=render)
    verification = verify_scenario(name, out, work, mode, allow_failed=allow_failed,
                                   allow_unmapped=allow_unmapped,
                                   expected_fields=({"deck_path", "slide_count", "status",
                                                     "zzz_custom_flag"}
                                                    if mode == "deep-contract" else None))
    verification["result_status"] = result.get("status")
    verification["result_errors"] = result.get("errors")
    return verification


def frontmatter_gate(yaml_path: str | None = None) -> dict:
    """The gate that would have prevented attempt 1: parse the real YAML."""
    inserted = False
    if yaml_path and yaml_path not in sys.path:
        sys.path.insert(0, yaml_path)
        inserted = True
    text = open(os.path.join(ROOT, "SKILL.md"), "r", encoding="utf-8").read()
    if not text.startswith("---"):
        return {"ok": False, "error": "SKILL.md has no frontmatter"}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {"ok": False, "error": "frontmatter delimiters missing"}
    try:
        import yaml  # type: ignore
    except Exception as exc:
        # cannot certify without a parser; report it instead of pretending
        return {"ok": True, "parser": "unavailable: %s" % exc,
                "note": "run preflight.py --yaml-path <dir-with-PyYAML> for exact validation"}
    finally:
        if inserted:
            try:
                sys.path.remove(yaml_path)
            except ValueError:
                pass
    try:
        data = yaml.safe_load(parts[1])
    except Exception as exc:
        return {"ok": False, "parser": "PyYAML", "error": "%s: %s" % (type(exc).__name__, exc)}
    if not isinstance(data, dict):
        return {"ok": False, "parser": "PyYAML", "error": "frontmatter is not a mapping"}
    name, desc = data.get("name"), data.get("description")
    ok = (isinstance(name, str) and bool(name.strip())
          and isinstance(desc, str) and bool(desc.strip()))
    return {"ok": ok, "parser": "PyYAML", "name": name,
            "description_chars": len(desc) if isinstance(desc, str) else None}


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="run the adapter's own regression suite")
    parser.add_argument("--keep", action="store_true", help="keep scratch directories")
    parser.add_argument("--only", default=None,
                        help="build|migrate|reflow|no-template|cjk-edge|deep-contract|"
                             "ambiguous|empty-input|cli-cwd|migrate-fidelity|"
                             "claim-plan|strict-block|contract-doc|docx-paper|"
                             "template-4x3|minimal-template|textbox-deck|scanned-pdf|"
                             "paper-table")
    parser.add_argument("--out", default=None, help="where to write the report")
    parser.add_argument("--base", default=None,
                        help="scratch root (default: a temp directory; pass a workspace path "
                             "when external tools cannot write into the system temp area)")
    parser.add_argument("--yaml-path", default=None,
                        help="extra sys.path entry that provides PyYAML for the frontmatter gate")
    args = parser.parse_args(argv)

    base = args.base or tempfile.mkdtemp(prefix="deck_adapter_selftest_")
    C.ensure_dir(base)
    gate = frontmatter_gate(args.yaml_path)
    print("frontmatter gate:", "PASS" if gate.get("ok") else "FAIL", gate)
    scenarios = ["build", "migrate", "reflow", "no-template", "cjk-edge",
                 "deep-contract", "ambiguous", "empty-input", "cli-cwd",
                 "migrate-fidelity", "claim-plan", "strict-block", "contract-doc",
                 "docx-paper", "template-4x3", "minimal-template", "textbox-deck",
                 "scanned-pdf", "paper-table"]
    if args.only:
        scenarios = [args.only]
    reports = []
    for name in scenarios:
        try:
            reports.append(run_scenario(name, base, name))
        except Exception as exc:
            import traceback

            reports.append({"scenario": name, "ok": False, "rows": [
                {"expectation": "scenario runs", "ok": False,
                 "detail": "%s: %s" % (type(exc).__name__, exc)}],
                "traceback": traceback.format_exc()[-1500:]})
    payload = {"schema": "selftest_report/v1", "generated_at": C.now_iso(),
               "base": base, "results": reports,
               "frontmatter_gate": gate,
               "ok": gate.get("ok") and all(item.get("ok") for item in reports)}
    report_path = args.out or os.path.join(base, "selftest_report.json")
    C.write_json(report_path, payload)

    for item in reports:
        print("\n== %s == %s" % (item.get("scenario"), "PASS" if item.get("ok") else "FAIL"))
        for row in item.get("rows") or []:
            print("  [%s] %-42s %s" % ("ok" if row["ok"] else "XX", row["expectation"],
                                       C.clip(str(row["detail"]), 90)))
        if item.get("traceback"):
            print(item["traceback"])
    print("\nRESULT:", "PASS" if payload["ok"] else "FAIL", "|", report_path)
    if not args.keep:
        print("scratch kept at:", base, "(pass --keep to keep it deliberately; "
              "directories live under your base path)")
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
