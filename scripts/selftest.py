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
import tempfile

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


def make_bad_deck(path: str, template: str, figure: str) -> str:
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

    picture_slide = prs.slides.add_slide(layout_with(["title only"], body=False))
    picture_slide.shapes.title.text = "Figure 1 - agreement with the probe reference"
    picture_slide.shapes.add_picture(figure, Inches(1.0), Inches(2.0),
                                     Inches(5.0), Inches(4.0))    # stretched on purpose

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


def write_case(folder: str, paper: str, template: str | None, deck: str | None,
               cid: str, images: list | None = None) -> str:
    C.ensure_dir(folder)
    payload = {
        "case_id": cid,
        "task": "Adapt the material into a template-native academic presentation.",
        "audience": "lab meeting",
        "duration_min": 10,
        "slide_count": 7,
        "language": "en",
        "paper": os.path.abspath(paper),
        "template": os.path.abspath(template) if template else None,
        "starting_deck": os.path.abspath(deck) if deck else None,
        "figures": [os.path.abspath(item) for item in images or []],
        "output_contract": CONTRACT,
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


def _record(rows: list, expectation: str, ok: bool, detail) -> None:
    rows.append({"expectation": expectation, "ok": bool(ok),
                 "detail": detail if ok else str(detail)[:500]})


def verify_scenario(name: str, out_dir: str, work: str, mode: str,
                    min_body_pt: float = 14.0) -> dict:
    from pptx import Presentation

    rows = []

    def check(expectation: str, ok: bool, detail=None) -> None:
        _record(rows, expectation, ok, detail)

    result = C.read_json(os.path.join(out_dir, "result.json"), {}) or {}
    audit = C.read_json(os.path.join(out_dir, "layout_audit.json"), {}) or {}
    evidence = C.read_json(os.path.join(out_dir, "evidence_map.json"), {}) or {}
    deck_path = (result.get("deck") or {}).get("path") or ""
    check("result.json written", bool(result), result.get("schema"))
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
    check("contract fields echoed",
          set(contract.get("requested_fields") or []) >= set(CONTRACT.keys()),
          contract.get("requested_fields"))
    check("contract unmapped fields empty", not contract.get("unmapped_fields"),
          contract.get("unmapped_fields"))
    if mode in ("migrate", "reflow"):
        completeness = ((result.get("quality") or {}).get("evidence") or {}).get("completeness") or {}
        check("migrated content recall >= 0.9", completeness.get("recall", 0) >= 0.9,
              completeness.get("recall"))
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

    if mode in ("build", "migrate"):
        template = make_demo_template(os.path.join(folder, "template.pptx"), log)
        template = template["path"]
    if mode == "migrate":
        figure = make_figure(os.path.join(folder, "figure1.png"), "Figure 1 agreement plot")
        deck = make_bad_deck(os.path.join(folder, "starting_deck.pptx"), template, figure)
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

    case_path = write_case(folder, paper, template, deck, "selftest-%s" % name, images)
    result = run_case.run(case_path, work, out, strict=False, render=True)
    verification = verify_scenario(name, out, work, mode)
    verification["result_status"] = result.get("status")
    verification["result_errors"] = result.get("errors")
    return verification


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="run the adapter's own regression suite")
    parser.add_argument("--keep", action="store_true", help="keep scratch directories")
    parser.add_argument("--only", default=None,
                        help="build|migrate|reflow|no-template|cjk-edge")
    parser.add_argument("--out", default=None, help="where to write the report")
    parser.add_argument("--base", default=None,
                        help="scratch root (default: a temp directory; pass a workspace path "
                             "when external tools cannot write into the system temp area)")
    args = parser.parse_args(argv)

    base = args.base or tempfile.mkdtemp(prefix="deck_adapter_selftest_")
    C.ensure_dir(base)
    scenarios = ["build", "migrate", "reflow", "no-template", "cjk-edge"]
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
               "ok": all(item.get("ok") for item in reports)}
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
