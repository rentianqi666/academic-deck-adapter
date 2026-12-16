#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 2 - draft the page plan.

Two sources of truth, never mixed blindly:

``migrate``   a starting deck exists: every slide keeps its content, is re-homed
              onto the target template's layouts and gets evidence anchors.
``build``     no deck: pages are assembled from the paper, and every bullet is a
              verbatim sentence copied from the source, never a paraphrase.

Output: <work>/plan.json (a plan an agent may then edit before rebuilding).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import time

import common as C
import ingest

METHOD_WORDS = ("method", "materials and methods", "methodology", "approach", "experiment",
                "experimental setup", "study design", "data", "participants", "procedures",
                "方法", "实验", "数据", "研究设计")
RESULT_WORDS = ("result", "findings", "evaluation", "analysis", "results and discussion",
                "结果", "发现", "评估", "分析")
DISCUSSION_WORDS = ("discussion", "conclusion", "conclusions", "implications", "summary",
                    "讨论", "结论", "总结", "意义")
LIMIT_WORDS = ("limitation", "limitations", "future work", "caveat", "threats to validity",
               "局限", "不足", "展望", "局限性与展望")
BACKGROUND_WORDS = ("background", "introduction", "related work", "motivation", "prior work",
                    "背景", "引言", "相关工作", "研究现状")
ABSTRACT_WORDS = ("abstract", "摘要")
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|％|fold|times|×|pp|mg|kg|mm|cm|m|km|s|ms|min|h|d|"
                       r"years?|K|°C|n\s*=|p\s*[<=>])")
SENTENCE_RE = re.compile(r"(?<=[\u3002\uff01\uff1f])|(?<=[.!?])\s+")
HEADING_LINE_RE = re.compile(
    r"^\s*(?:(?:\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+\S.{2,70}|(?:abstract|摘要|introduction|引言|"
    r"related work|background|methods?|materials and methods|results?|discussion|conclusions?|"
    r"limitations?|references|acknowledg(?:e)?ments|supplementary|appendix)\s*:?)\s*$",
    re.IGNORECASE,
)
CAPTION_START = re.compile(r"^\s*(?:fig(?:ure)?s?\.?|tables?|图|表)\s*[0-9]{1,2}\b", re.IGNORECASE)
BOILERPLATE_SENTENCE_RE = re.compile(
    r"(?:conference on|proceedings of|\bneurips\b|\bnips\b|\bicml\b|\biclr\b|\bcvpr\b|"
    r"\biccv\b|\beccv\b|\bemnlp\b|\bnaacl\b|\barxiv\b|preprint|copyright|"
    r"all rights reserved|accepted at|published in|corresponding author|"
    r"@[\w.-]+\.\w+|\bdoi\b)", re.IGNORECASE)


def is_boilerplate_sentence(sentence: str) -> bool:
    """Conference/copyright/footnote lines are not evidence for a slide claim."""
    return bool(BOILERPLATE_SENTENCE_RE.search(sentence or ""))


# --------------------------------------------------------------------------- #
# paper structure
# --------------------------------------------------------------------------- #


def paragraphs(paper: dict) -> list:
    """Paragraphs with page + section path (leaf heading plus its ancestors)."""
    rows = []
    stack = []
    for page in paper.get("pages") or []:
        lines = page["text"].splitlines()
        buffer = []

        def section_title() -> str:
            return stack[-1]["title"] if stack else "Front matter"

        def section_path() -> str:
            return " > ".join(item["title"] for item in stack) if stack else "Front matter"

        def flush(page_no=page["n"]):
            nonlocal buffer
            if not buffer:
                return
            text = C.clean(C.join_lines(buffer))
            if text:
                rows.append({"page": page_no, "section": section_title(),
                             "section_path": section_path(),
                             "kind": section_kind_path(section_path()), "text": text})
            buffer = []

        for index, raw in enumerate(lines):
            line = raw.strip()
            if not line:
                flush()
                continue
            if line.count("|") >= 2 and len([cell for cell in line.split("|")
                                              if cell.strip()]) >= 2:
                # table rows read by ingest.parse_pipe_tables are evidence, not prose
                flush()
                continue
            heading = ingest.heading_of(line)
            if heading:
                flush()
                number, title, level = heading
                while stack and stack[-1]["level"] >= level:
                    stack.pop()
                stack.append({"level": level, "title": title, "page": page["n"]})
                continue
            buffer.append(line)
        flush()
    cleaned = []
    for row in rows:
        text = C.clean(row["text"])
        if len(text) < 25:
            continue
        if CAPTION_START.match(text):
            continue
        # continuation artefacts: "(left) …", "and the encoder …" - a wrapped
        # caption or a sentence fragment that lost its first line
        if text.startswith("(") and len(text) < 220:
            continue
        if text[:1].islower() and len(text) < 200 and not text.endswith((".", "!", "?")):
            continue
        if re.match(r"^(?:arxiv|doi|https?://|keywords?|copyright|received|accepted)", text, re.I):
            continue
        row["text"] = text
        cleaned.append(row)
    return cleaned


def section_kind(section_title: str) -> str:
    low = (section_title or "").lower()
    if any(word in low for word in ABSTRACT_WORDS):
        return "abstract"
    if any(word in low for word in BACKGROUND_WORDS):
        return "background"
    if any(word in low for word in METHOD_WORDS):
        return "method"
    if any(word in low for word in RESULT_WORDS):
        return "result"
    if any(word in low for word in LIMIT_WORDS):
        return "limitation"
    if any(word in low for word in DISCUSSION_WORDS):
        return "discussion"
    return "other"


def section_kind_path(path: str) -> str:
    """Classify by the deepest ancestor that names a known section type.

    "Results > 6.1 Machine Translation" is a results page even though the leaf
    heading says nothing about results.
    """
    parts = [part.strip() for part in str(path or "").split(">") if part.strip()]
    for part in reversed(parts):
        kind = section_kind(part)
        if kind != "other":
            return kind
    return "other"


def sentences(text: str) -> list:
    parts = SENTENCE_RE.split(text)
    out = []
    for part in parts:
        part = part.strip()
        if len(part) >= 24 or (len(part) >= 18 and any(C.is_cjk(ch) for ch in part)):
            out.append(part)
    return out or ([text.strip()] if len(text.strip()) >= 20 else [])


def best_sentences(rows: list, want_numbers: bool = False, limit: int = 3,
                   max_chars: int = 130) -> list:
    scored = []
    for row in rows:
        for sentence in sentences(row["text"]):
            if is_boilerplate_sentence(sentence):
                continue
            score = 0.0
            if NUMBER_RE.search(sentence):
                score += 3.0 if want_numbers else 0.6
            if 70 <= len(sentence) <= 220:
                score += 1.5
            if any(word in sentence.lower() for word in ("we ", "our ", "here ", "this study",
                                                          "we observed", "we found", "本文")):
                score += 0.4
            scored.append((score, sentence, row))
    scored.sort(key=lambda item: -item[0])
    chosen, seen = [], set()
    for _score, sentence, row in scored:
        key = C.compact(sentence)[:80]
        if key in seen:
            continue
        seen.add(key)
        chosen.append({"text": shorten_bullet(sentence, max_chars), "quote": sentence,
                       "page": row["page"],
                       "section": C.clip(row.get("section_path") or row["section"], 80)})
        if len(chosen) >= limit:
            break
    return chosen


GENERIC_TITLES = {
    "research question", "background", "method", "methods", "approach", "results", "result",
    "evidence", "discussion", "limitation", "limitations", "take-aways", "takeaways",
    "conclusion", "conclusions", "introduction", "overview", "implications", "summary",
    "key evidence", "key points", "\u7814\u7a76\u95ee\u9898", "\u7814\u7a76\u80cc\u666f",
    "\u65b9\u6cd5", "\u7ed3\u679c", "\u8ba8\u8bba", "\u5c40\u9650\u6027", "\u7ed3\u8bba",
    "\u5173\u952e\u8bc1\u636e", "\u6982\u8ff0", "\u65b9\u6cd5\uff082\uff09",
}
_TITLE_SUFFIX_RE = re.compile(
    r"\s*(?:\(\s*(?:cont\.?|continued|\d+)\s*\)|\uff08\s*(?:\u7eed|\d+)\s*\uff09)\s*$",
    re.IGNORECASE,
)


def strip_title_noise(title: str) -> str:
    text = C.clean(title or "").strip()
    previous = None
    while previous != text:
        previous = text
        text = _TITLE_SUFFIX_RE.sub("", text).strip()
    return text


def is_generic_title(title: str) -> bool:
    key = strip_title_noise(title).lower().strip(" :\uFF1A")
    return key in GENERIC_TITLES


def _similar_title(left: str, right: str) -> bool:
    """Two page titles should not read as the same claim."""
    a, b = C.compact(left or ""), C.compact(right or "")
    if not a or not b:
        return False
    if a == b:
        return True
    length = min(len(a), len(b), 24)
    if length >= 12 and a[:length] == b[:length]:
        return True
    return len(a) >= 32 and len(b) >= 32 and (a in b or b in a)


def shorten_bullet(sentence: str, max_chars: int = 130) -> str:
    """Display form of a source sentence: prefer a complete clause, never add facts."""
    text = C.clean(sentence or "").rstrip()
    if len(text) <= max_chars:
        return text
    parts = re.split(r"(?<=[,;:\u2014\u2013\uFF0C\uFF1B\uFF1A\u3001])\s*", text)
    out = ""
    for part in parts:
        candidate = (out + " " + part).strip() if out else part
        if len(candidate) <= max_chars:
            out = candidate
        else:
            break
    if len(out) >= 40:
        return out.rstrip(" ,;:\uFF0C\uFF1B\uFF1A") + "\u2026"
    return C.clip(text, max_chars)


def claim_text(sentence: str, fallback: str, max_len: int = 72) -> str:
    """A page claim (editorial heading) derived from one supporting sentence."""
    text = C.clean(sentence or "")
    text = re.sub(r"^(?:Moreover|Furthermore|However|In addition|Therefore|Thus|Also|Finally|"
                  r"Overall|In conclusion)\s*,?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(?:Here we|In this (?:study|paper|work|note))\s+", "", text,
                  flags=re.IGNORECASE)
    if not text:
        return fallback
    if text[0].islower():
        text = text[0].upper() + text[1:]
    if len(text) <= max_len:
        return text.rstrip(" .;\u3002\uff1b")
    parts = re.split(r"(?<=[,;:\u2014\u2013\uFF0C\uFF1B\uFF1A])\s*", text)
    out = ""
    for part in parts:
        candidate = (out + " " + part).strip() if out else part
        if len(candidate) <= max_len:
            out = candidate
        else:
            break
    if len(out) >= 24:
        return out.rstrip(" ,;:\uFF0C\uFF1B\uFF1A") + "\u2026"
    return C.clip(text, max_len).rstrip(" .")


def title_from_picked(picked: list, fallback: str) -> str:
    if not picked:
        return fallback
    return claim_text(picked[0].get("quote") or picked[0].get("text") or "", fallback)


def claim_support_from(picked: list, status: str = "deterministic-extract") -> dict:
    return {
        "status": status,
        "quotes": [{"page": item.get("page"), "section": item.get("section"),
                    "quote": item.get("quote")} for item in picked[:3] if item.get("quote")],
    }


def _unique_picked(picked: list, used: set) -> list:
    out = []
    for item in picked or []:
        key = C.compact(item.get("quote") or "")
        if not key or key in used:
            continue
        used.add(key)
        out.append(item)
    return out


def pick_rows(rows: list, kind: str, limit: int = 6) -> list:
    chosen = [row for row in rows if row.get("kind") == kind]
    if not chosen:
        return []
    return chosen[:limit]


def find_quote(text: str, paper: dict) -> dict | None:
    """Locate `text` in the paper (exact after space-insensitive normalisation)."""
    needle = C.compact(text)
    if len(needle) < 20:
        return None
    for page in paper.get("pages") or []:
        haystack = C.compact(page["text"])
        index = haystack.find(needle)
        if index >= 0:
            section = "Front matter"
            for item in paper.get("sections") or []:
                if item["page"] <= page["n"]:
                    section = item["title"]
            return {"page": page["n"], "section": section, "method": "exact"}
    # fall back to a shorter distinctive slice
    short = needle[:60]
    if short:
        for page in paper.get("pages") or []:
            if short in C.compact(page["text"]):
                return {"page": page["n"], "section": "unknown", "method": "prefix60"}
    return None


def evidence_for(text: str, paper: dict, fallback_page: int | None = None) -> dict:
    found = find_quote(text, paper) if paper.get("pages") else None
    if found:
        return {"kind": "quote", "page": found["page"], "section": found["section"],
                "quote": text, "method": found["method"]}
    return {"kind": "quote", "page": fallback_page, "section": None, "quote": text,
            "method": "unverified"}


def figure_for_page(paper: dict, page: int | None, asset_pages=()) -> dict | None:
    """Closest figure to the evidence page, preferring ones we can actually show."""
    figures = paper.get("figures") or []
    if not figures:
        return None
    if page is None:
        return figures[0]
    asset_pages = set(asset_pages or ())
    ranked = sorted(figures, key=lambda item: (
        0 if item["page"] in asset_pages else 1, abs(item["page"] - page)))
    return ranked[0] if ranked else None


def table_spec(rows: list) -> dict | None:
    cleaned = [[cell for cell in row[:6]] for row in rows[:9] if any(cell for cell in row)]
    if len(cleaned) < 2:
        return None
    width = max(len(row) for row in cleaned)
    cleaned = [row + [""] * (width - len(row)) for row in cleaned]
    return {"header": cleaned[0], "rows": cleaned[1:], "note": "verbatim from source table"}


def render_chart_assets(deck: dict, work: str, log) -> dict:
    """Rasterise native charts from the source deck so they are not silently lost.

    Returns {slide_index: [{"path": png, "chart": info}, ...]}. If LibreOffice or
    poppler is unavailable this returns {} and the plan keeps an explicit caption
    card instead, recorded as chart retention "caption-card".
    """
    charts = [(row["index"], chart)
              for row in deck.get("slides") or []
              for chart in row.get("chart_objects") or []]
    if not charts:
        return {}
    if not C.soffice() or not C.which("pdftoppm"):
        log.add("charts.render.unavailable", charts=len(charts))
        return {}
    try:
        import render_check as R
    except Exception as exc:
        log.add("charts.render.error", error=str(exc)[:160])
        return {}
    render_dir = os.path.join(work, "source_render")
    C.ensure_dir(render_dir)
    try:
        converted = R.convert_to_pdf(deck["path"], render_dir, log)
    except Exception as exc:
        log.add("charts.render.error", error=str(exc)[:160])
        return {}
    if not converted.get("ok"):
        log.add("charts.render.pdf_failed", reason=str(converted.get("reason"))[:160])
        return {}
    pdf_path = converted["pdf"]
    slide_w, slide_h = (deck.get("slide_size") or [9144000, 6858000])[:2]
    out_dir = os.path.join(work, "figures", "charts")
    C.ensure_dir(out_dir)
    result = {}
    for slide_index, chart in charts:
        prefix = os.path.join(render_dir, "chartpage_%02d" % slide_index)
        for stale in glob.glob(prefix + "*"):
            try:
                os.remove(stale)
            except OSError:
                pass
        run = C.run([C.which("pdftoppm"), "-png", "-r", "150", "-f", str(slide_index),
                     "-l", str(slide_index), pdf_path, prefix], timeout=180)
        files = sorted(glob.glob(prefix + "*.png"))
        if run["rc"] != 0 or not files:
            log.add("charts.render.page_failed", slide=slide_index, rc=run["rc"])
            continue
        try:
            from PIL import Image  # type: ignore

            with Image.open(files[0]) as image:
                width, height = image.size
                scale_x = width / float(slide_w or 1)
                scale_y = height / float(slide_h or 1)
                margin = int(width * 0.006)
                box = (
                    max(0, int((chart.get("left") or 0) * scale_x) - margin),
                    max(0, int((chart.get("top") or 0) * scale_y) - margin),
                    min(width, int(((chart.get("left") or 0) + (chart.get("width") or 0)) * scale_x)
                        + margin),
                    min(height, int(((chart.get("top") or 0) + (chart.get("height") or 0)) * scale_y)
                        + margin),
                )
                if box[2] - box[0] < 30 or box[3] - box[1] < 30:
                    log.add("charts.render.small_box", slide=slide_index, box=list(box))
                    continue
                slug = "s%02d_c%02d.png" % (slide_index, len(result.get(slide_index, [])) + 1)
                out = os.path.join(out_dir, slug)
                image.crop(box).convert("RGB").save(out)
                result.setdefault(slide_index, []).append({"path": out, "chart": chart})
        except Exception as exc:
            log.add("charts.render.crop_error", slide=slide_index, error=str(exc)[:160])
    log.add("charts.render", requested=len(charts),
            produced=sum(len(v) for v in result.values()))
    return result


# --------------------------------------------------------------------------- #
# plan from a starting deck
# --------------------------------------------------------------------------- #


def plan_from_deck(bundle: dict, deck: dict) -> dict:
    paper = bundle.get("paper") or {}
    meta = {
        "title": "",
        "subtitle": "",
        "footer": "",
        "language": "zh" if paper.get("lang") == "zh" else "en",
        "mode": "migrate",
        "source_deck": deck.get("name"),
    }
    slides = []

    def extra_bullets(row: dict, existing: set) -> list:
        """Non-placeholder text boxes (callouts, captions, notes) must not vanish."""
        out = []
        captions = {C.compact(p.get("caption") or "")
                    for p in row.get("pictures") or [] if p.get("caption")}
        for shape in sorted(row.get("extra_texts") or [],
                            key=lambda t: (t.get("top") or 0, t.get("left") or 0)):
            for para in shape.get("paragraphs") or []:
                text = C.normalize(para.get("text") or "")
                if not text or re.fullmatch(r"\d{1,3}", text.strip()):
                    continue
                key = C.compact(text)
                if not key or key in existing or key in captions:
                    continue
                anchor = evidence_for(text, paper, row["index"])
                if anchor.get("method") == "unverified":
                    anchor["kind"] = "deck"
                    anchor["source_slide"] = row["index"]
                out.append({"text": text, "level": int(para.get("level") or 0),
                            "kind": "extra_text", "evidence": [anchor]})
                existing.add(key)
        return out

    def base_title(row: dict) -> str:
        text = strip_title_noise(row.get("title") or "") or "Slide %d" % row["index"]
        return text

    for row in deck.get("slides") or []:
        kind = row.get("kind")
        role = "title" if kind == "title" else ("picture" if kind == "picture" else "content")
        if kind == "two-column":
            role = "two"
        bullets, existing = [], set()
        for box in row.get("body") or []:
            for para in box.get("paragraphs") or []:
                text = C.normalize(para.get("text") or "")
                key = C.compact(text)
                if not text or key in existing:
                    continue
                existing.add(key)
                anchor = evidence_for(text, paper, row["index"])
                if anchor.get("method") == "unverified":
                    anchor["kind"] = "deck"
                    anchor["source_slide"] = row["index"]
                bullets.append({"text": text, "level": int(para.get("level") or 0),
                                "kind": "body", "evidence": [anchor]})
        title = row.get("title") or ""
        title_source = row.get("title_source") or ("deck" if title else None)
        if role != "title" and not title:
            # text-box-only slides have no title placeholder: derive one and
            # remove that sentence from the body so it is not shown twice
            derived = ""
            if bullets:
                derived = C.clip(bullets[0].get("text") or "", 100)
                target = C.compact(bullets[0].get("text") or "")
                bullets = [b for b in bullets if C.compact(b.get("text") or "") != target]
                title_source = "derived-from-body"
            else:
                for shape in sorted(row.get("extra_texts") or [],
                                    key=lambda t: (t.get("top") or 0, t.get("left") or 0)):
                    for para in shape.get("paragraphs") or []:
                        text = C.normalize(para.get("text") or "")
                        if text and not re.fullmatch(r"\d{1,3}", text.strip()):
                            derived = text
                            existing.add(C.compact(text))
                            break
                    if derived:
                        break
                title_source = "derived-from-textbox" if derived else "slide-number"
            title = C.clip(derived, 100) if derived else "Slide %d" % row["index"]
            row["title"] = title
            row["title_source"] = title_source
        if role != "title":
            bullets.extend(extra_bullets(row, existing))
        spec = {
            "id": "s%02d" % row["index"],
            "role": role,
            "title": title,
            "claim": title,
            "claim_support": {"status": "migrated-from-deck"},
            "source_slide": row["index"],
            "source_layout": row.get("layout"),
            "title_source": title_source,
            "bullets": bullets,
            "notes": row.get("notes") or "",
            "evidence": [anchor for bullet in bullets for anchor in bullet["evidence"]],
        }
        extras = []

        # figures
        for pic_index, picture in enumerate(row.get("pictures") or []):
            label = None
            caption = picture.get("caption") or ""
            match = re.search(r"(?:fig(?:ure)?|图)\s*([0-9]{1,2})", caption, re.IGNORECASE)
            if match:
                label = "Figure %s" % match.group(1)
            elif row.get("figure_labels"):
                label = "Figure %s" % row["figure_labels"][0]
            figure = {"ref": label, "path": picture["path"], "caption": caption,
                      "source": "starting-deck"}
            anchor = ({"kind": "figure", "page": None, "section": None,
                       "ref": figure.get("ref"),
                       "quote": caption or
                       ("picture migrated from source slide %d, byte-identical"
                        % row["index"])})
            if pic_index == 0:
                spec["figure"] = figure
                spec["evidence"].append(anchor)
            else:
                extra_title = "%s (Figure %d)" % (base_title(row), pic_index + 1)
                extras.append({
                    "id": "tmp", "role": "picture", "title": extra_title,
                    "claim": extra_title,
                    "claim_support": {"status": "migrated-from-deck"},
                    "source_slide": row["index"], "bullets": [], "notes": "",
                    "figure": figure, "evidence": [anchor],
                })
        if row.get("tables"):
            for table_index, table in enumerate(row["tables"]):
                table_rows = table.get("rows") or []
                table_value = table_spec(table_rows)
                if not table_value:
                    continue
                anchor = ({"kind": "table", "page": None, "section": None,
                           "quote": " | ".join(str(cell) for cell in table_rows[0]),
                           "source_slide": row["index"]}) if table_rows else None
                if table_index == 0:
                    spec["table"] = table_value
                    if anchor:
                        spec["evidence"].append(anchor)
                else:
                    extra_title = "%s (Table %d)" % (base_title(row), table_index + 1)
                    extras.append({
                        "id": "tmp", "role": "content", "title": extra_title,
                        "claim": extra_title,
                        "claim_support": {"status": "migrated-from-deck"},
                        "source_slide": row["index"], "bullets": [], "notes": "",
                        "table": table_value, "evidence": [anchor] if anchor else [],
                    })
        # charts: keep an explicit, reviewable record; use a raster if one was made
        chart_objects = row.get("chart_objects") or []
        chart_assets = deck.get("chart_assets") or {}
        assets_for_slide = chart_assets.get(row["index"]) or []
        chart_extras = []
        for chart_index, chart in enumerate(chart_objects):
            chart_title = (chart.get("title") or "").strip()
            chart_kind = chart.get("chart_type") or "chart"
            ref = "Chart %d" % (chart_index + 1)
            retention = "caption-card"
            figure = None
            if chart_index < len(assets_for_slide):
                asset = assets_for_slide[chart_index]
                retention = "raster"
                caption = ("Chart from source slide %d%s"
                           % (row["index"], (": " + chart_title) if chart_title else ""))
                figure = {"ref": ref, "path": asset.get("path"), "caption": caption,
                          "source": "starting-deck-chart-raster"}
            else:
                caption = ("Native chart from source slide %d (%s%s) is not editable; "
                           "rasterization was unavailable, so this card keeps its identity"
                           % (row["index"], chart_kind,
                              (", " + chart_title) if chart_title else ""))
                figure = {"ref": ref, "path": None, "caption": caption,
                          "source": "starting-deck-chart"}
            anchor = {"kind": "chart", "page": None, "section": None,
                      "ref": ref, "retention": retention,
                      "quote": "source slide %d: %s%s"
                               % (row["index"], chart_kind,
                                  (", " + chart_title) if chart_title else "")}
            spec["evidence"].append(anchor)
            extra_title = "%s (Chart %d)" % (base_title(row), chart_index + 1)
            chart_extras.append({
                "id": "tmp", "role": "picture", "title": extra_title,
                "claim": extra_title,
                "claim_support": {"status": "migrated-from-deck"},
                "source_slide": row["index"], "bullets": [], "notes": "",
                "figure": figure, "evidence": [anchor],
            })
        if (chart_extras and not spec.get("figure") and not spec.get("table")
                and not spec.get("bullets") and role != "title"):
            # a chart-only slide keeps its chart on the same page instead of
            # leaving an empty title page behind
            first_chart = chart_extras.pop(0)
            spec["figure"] = first_chart["figure"]
        extras.extend(chart_extras)
        if role == "title":
            title_key = C.compact(spec.get("title") or "")
            subtitle_parts = [C.normalize(t["text"]) for t in row.get("extra_texts") or []
                              if t.get("text") and C.compact(t["text"]) != title_key]
            if not subtitle_parts:
                for box in row.get("body") or []:
                    for para in box.get("paragraphs") or []:
                        if para.get("text"):
                            subtitle_parts.append(C.normalize(para["text"]))
            spec["subtitle"] = C.clip(" \u00b7 ".join(dict.fromkeys(subtitle_parts)), 180)
            if not meta["title"]:
                meta["title"] = spec["title"]
            if not meta["subtitle"]:
                meta["subtitle"] = spec["subtitle"]
            spec["bullets"] = []
            chart_evidence = [item for item in spec["evidence"] if item.get("kind") == "chart"]
            spec["evidence"] = chart_evidence
        slides.append(spec)
        for extra in extras:
            extra["claim"] = extra.get("claim") or extra.get("title")
        slides.extend(extras)
    if not meta["title"]:
        first = next((item["title"] for item in slides if item.get("title")), "")
        meta["title"] = first
    meta["footer"] = meta["title"][:80]
    return {"schema": "deck_plan/v1", "case_id": bundle.get("case_id"),
            "meta": meta, "slides": slides,
            "generated_by": "autoplan:deck-migration"}


# --------------------------------------------------------------------------- #
# plan from the paper
# --------------------------------------------------------------------------- #


def choose_figure(paper: dict, page: int | None, asset_pages, context_text: str,
                  used_labels=()) -> dict | None:
    """Pick the figure that best supports the current claim (not merely the nearest page)."""
    used = set(used_labels or ())
    figures = [f for f in (paper.get("figures") or []) if f.get("label") not in used]
    if not figures:
        return None
    ctx = set(C.tokens(context_text or ""))
    best, best_score = None, -1e9
    for figure in figures:
        fpage = figure.get("page") or 0
        score = 0.0
        if page and fpage == page:
            score += 2.0
        if fpage in (asset_pages or set()):
            score += 1.5
        caption = set(C.tokens(figure.get("caption") or ""))
        if caption and ctx:
            score += 6.0 * len(caption & ctx) / max(1.0, float(len(caption)))
        if page:
            score += 1.0 / (1.0 + abs(fpage - page))
        if not figure.get("caption"):
            score -= 0.5
        if score > best_score:
            best, best_score = figure, score
    return best


def plan_from_paper(bundle: dict) -> dict:
    paper = bundle.get("paper") or {}
    rows = paragraphs(paper)
    brief = bundle.get("brief") or {}
    structure_fallback = False
    if rows and not any(row.get("kind") != "other" for row in rows) and len(rows) >= 3:
        # no usable headings (scanned text, unusual layout): give the pages
        # positional titles so the deck still covers the whole document
        quarter = max(1, len(rows) // 4)
        for index, row in enumerate(rows):
            if index < quarter:
                row["kind"], row["section_path"] = "background", "Overview"
            elif index < 2 * quarter:
                row["kind"], row["section_path"] = "method", "Approach"
            elif index < 3 * quarter:
                row["kind"], row["section_path"] = "result", "Evidence"
            else:
                row["kind"], row["section_path"] = "discussion", "Implications"
        structure_fallback = True
    title = (brief.get("title") or "").strip()
    if not title:
        title = (paper.get("title") or "").strip()
    if not title:
        first_page = (paper.get("pages") or [{}])[0].get("text", "")
        for line in first_page.splitlines():
            candidate = line.strip()
            if 12 <= len(candidate) <= 160 and not re.match(
                    r"^(arxiv|doi|https?://|preprint|accepted|published|copyright|provided)",
                    candidate, re.I):
                title = candidate
                break
    if not title:
        title = os.path.splitext(paper.get("name") or "Academic Presentation")[0]
    authors = (paper.get("authors") or "").strip()
    if paper.get("pages"):
        lines = [line.strip() for line in paper["pages"][0]["text"].splitlines() if line.strip()]
        for index, line in enumerate(lines[:12] if not authors else []):
            if line[:60] == title[:60] and index + 1 < len(lines):
                candidate = lines[index + 1]
                if ingest.heading_of(candidate) or candidate.lower().strip(": ").strip() in (
                        "abstract", "\u6458\u8981"):
                    authors = ""
                else:
                    authors = C.clip(candidate, 140)
                break
    lang = "zh" if paper.get("lang") == "zh" else "en"
    meta = {"title": title, "subtitle": authors, "footer": title[:80], "language": lang,
            "mode": "build", "audience": brief.get("audience"),
            "duration_min": brief.get("duration_min"),
            "structure_fallback": structure_fallback,
            "planner": "claim-first-deterministic"}
    slides = [{
        "id": "s01", "role": "title", "title": title, "subtitle": authors,
        "claim": title, "claim_support": {"status": "title"},
        "bullets": [], "notes": "", "evidence": [],
    }]
    used_quotes = set()
    used_figures = set()
    used_titles = {title}

    def pick(pool: list, want_numbers: bool = False, limit: int = 3, max_chars: int = 130) -> list:
        return best_sentences(pool, want_numbers=want_numbers, limit=limit,
                              max_chars=max_chars)

    def add(role: str, fallback: str, picked: list, figure: dict | None = None,
            claim_hint: str | None = None, table: dict | None = None,
            table_label: str = "Table") -> None:
        picked = _unique_picked(picked, used_quotes)
        if not picked and not figure and not table:
            return
        choices = []
        if claim_hint:
            choices.append(claim_hint)
        choices.extend(claim_text(item.get("quote") or item.get("text") or "", fallback)
                       for item in picked)
        choices.append(fallback)
        claim = ""
        for candidate in choices:
            candidate = (candidate or "").strip()
            if not candidate or is_generic_title(candidate):
                continue
            if any(_similar_title(candidate, other) for other in used_titles):
                continue
            claim = candidate
            break
        if not claim:
            claim = title_from_picked(picked, fallback)
        used_titles.add(claim)
        index = len(slides) + 1
        spec = {
            "id": "s%02d" % index,
            "role": role,
            "title": claim,
            "claim": claim,
            "claim_support": claim_support_from(picked),
            "bullets": [{"text": item["text"], "level": 0,
                         "evidence": [{"kind": "quote", "page": item["page"],
                                       "section": item["section"],
                                       "quote": item["quote"]}]}
                        for item in picked],
            "notes": "",
            "evidence": [{"kind": "quote", "page": item["page"], "section": item["section"],
                          "quote": item["quote"], "method": "verbatim"} for item in picked],
        }
        if figure:
            spec["figure"] = {"ref": figure.get("label") or "Figure",
                              "caption": figure.get("caption") or "",
                              "source": "paper", "page": figure.get("page")}
            spec["evidence"].append({"kind": "figure", "page": figure.get("page"),
                                     "section": None, "ref": figure.get("label"),
                                     "quote": figure.get("caption") or ""})
            used_figures.add(figure.get("label"))
        if table:
            spec["table"] = table
            header = " | ".join(str(cell) for cell in table.get("header") or [])
            spec["evidence"].append({"kind": "table", "page": None, "section": table_label,
                                     "quote": header})
        slides.append(spec)

    abstract_rows = pick_rows(rows, "abstract", 2)
    if abstract_rows:
        add("section", "Research question" if lang == "en" else "\u7814\u7a76\u95ee\u9898",
            pick(abstract_rows, limit=2))
    background_rows = pick_rows(rows, "background", 5)
    if background_rows:
        add("content", "Background" if lang == "en" else "\u7814\u7a76\u80cc\u666f",
            pick(background_rows, limit=3))
    method_rows = pick_rows(rows, "method", 6)
    if method_rows:
        add("content", "Methods" if lang == "en" else "\u65b9\u6cd5",
            pick(method_rows, limit=3))
    result_rows = pick_rows(rows, "result", 8)
    if result_rows:
        picked = pick(result_rows, want_numbers=True, limit=3)
        add("content", "Results" if lang == "en" else "\u7ed3\u679c", picked)
        asset_pages = {item.get("page") for item in (bundle.get("figure_assets") or [])
                       if item.get("page")}
        context = " ".join(item["quote"] for item in picked) or title
        figure = choose_figure(paper, picked[0]["page"] if picked else None,
                               asset_pages, context, used_figures)
        if figure:
            caption_sentences = sentences(figure.get("caption") or "")
            headline = (caption_sentences[0] if caption_sentences
                        else (figure.get("caption") or figure.get("label") or ""))
            fig_claim = claim_text(headline, figure.get("label") or "Figure")
            add("picture", figure.get("label") or "Figure",
                pick(result_rows, want_numbers=True, limit=2),
                figure=figure, claim_hint=fig_claim)
    table_items = [item for item in (paper.get("tables") or []) if item.get("rows")]
    if table_items:
        table_item = table_items[0]
        spec_table = table_spec(table_item.get("rows") or [])
        if spec_table:
            caption = (table_item.get("caption") or "").strip()
            caption_sentences = sentences(caption) if caption else []
            table_claim = claim_text(caption_sentences[0] if caption_sentences else caption,
                                     table_item.get("label") or "Table")
            table_picked = []
            if caption:
                table_picked = [{
                    "text": shorten_bullet(caption, 130), "quote": caption,
                    "page": table_item.get("page"),
                    "section": table_item.get("label") or "Table",
                }]
            add("content", table_item.get("label") or "Table", table_picked,
                claim_hint=table_claim, table=spec_table,
                table_label=table_item.get("label") or "Table")
    discussion_rows = pick_rows(rows, "discussion", 5)
    if discussion_rows:
        add("content", "Discussion" if lang == "en" else "\u8ba8\u8bba",
            pick(discussion_rows, limit=3))
    limitation_rows = pick_rows(rows, "limitation", 4)
    if limitation_rows:
        add("content", "Limitations" if lang == "en" else "\u5c40\u9650\u6027",
            pick(limitation_rows, limit=2))
    if len(slides) <= 2:
        # thin extraction: fall back to the most informative opening paragraphs
        add("content", "Key evidence" if lang == "en" else "\u5173\u952e\u8bc1\u636e",
            pick(rows[:6], want_numbers=True, limit=4))
    conclusion_rows = [row for row in rows
                       if re.search(r"(conclusion|conclusions|summary|\u7ed3\u8bba|\u603b\u7ed3)",
                                    row.get("section_path") or row.get("section") or "",
                                    re.IGNORECASE)]
    if not conclusion_rows:
        conclusion_rows = rows[-4:]
    add("section", "Take-aways" if lang == "en" else "\u7ed3\u8bba",
        pick(conclusion_rows, want_numbers=True, limit=3))
    target = brief.get("slide_count")
    if not target:
        duration = brief.get("duration_min")
        if duration:
            try:
                target = max(5, min(24, int(round(float(duration) * 0.8))))
            except (TypeError, ValueError):
                target = None
    added = expand_to_target(plan={"slides": slides, "meta": meta}, rows=rows, target=target)
    if added:
        meta["expanded_pages"] = added
    for index, spec in enumerate(slides, start=1):
        spec["id"] = "s%02d" % index
    return {"schema": "deck_plan/v1", "case_id": bundle.get("case_id"),
            "meta": meta, "slides": slides,
            "generated_by": "autoplan:claim-first-deterministic"}


# --------------------------------------------------------------------------- #
# notes
# --------------------------------------------------------------------------- #


def fill_notes(plan: dict, paper: dict) -> None:
    """Deterministic speaker script: claim, then the evidence it rests on."""
    zh = (plan.get("meta") or {}).get("language") == "zh"
    for index, spec in enumerate(plan.get("slides") or [], start=1):
        if (spec.get("notes") or "").strip():
            continue
        parts = []
        title = spec.get("title") or ""
        if zh:
            parts.append("\u7b2c %d \u9875\uff1a%s\u3002" % (index, title))
        else:
            parts.append("Page %d: %s." % (index, title))
        bullets = [b["text"] for b in spec.get("bullets") or [] if b.get("text")]
        if bullets:
            if zh:
                parts.append("\u8981\u70b9\uff1a" + "\uff1b".join(C.clip(item, 70) for item in bullets[:3]) + "\u3002")
            else:
                parts.append("Points: " + "; ".join(C.clip(item, 70) for item in bullets[:3]) + ".")
        anchors = []
        for item in spec.get("evidence") or []:
            page = item.get("page")
            section = item.get("section")
            if page and section:
                anchors.append(("%s p.%s" % ("\u6765\u6e90" if zh else "source", page)) +
                               (" \u00a7" + str(section) if section else ""))
            elif page:
                anchors.append(("%s p.%s" % ("\u6765\u6e90" if zh else "source", page)))
        if spec.get("figure"):
            ref = spec["figure"].get("ref") or ""
            page = spec["figure"].get("page")
            anchors.append("%s%s" % (ref, (" p.%s" % page) if page else ""))
        if anchors:
            parts.append(("\u5f15\u7528\uff1a" if zh else "Evidence: ") + "; ".join(dict.fromkeys(anchors)) + ".")
        if spec.get("role") == "title":
            parts = []
            if zh:
                parts.append("\u5c01\u9762\uff1a%s\u3002\u4ecb\u7ecd\u62a5\u544a\u4eba\u3001\u6750\u6599\u6765\u6e90\u4e0e\u6f14\u8bb2\u65f6\u957f\u3002" % title)
            else:
                parts.append("Cover: %s. Introduce the speaker, the source material and the run time." % title)
        spec["notes"] = " ".join(parts)


def expand_to_target(plan: dict, rows: list, target: int | None) -> int:
    """Use the page budget: add pages from the source until the brief is met.

    Only sentences not already on a page are used, so no page repeats another;
    the closing page stays last.
    """
    if not target or target <= len(plan.get("slides") or []):
        return 0
    used = {C.compact(item.get("quote") or "")
            for spec in plan.get("slides") or [] for item in spec.get("evidence") or []}
    used.discard("")
    order = [("method", "Methods"), ("result", "Results"),
             ("discussion", "Discussion"), ("background", "Background")]
    added = 0
    rounds = 0
    while len(plan["slides"]) < target - 1 and rounds < 6:
        rounds += 1
        progressed = False
        for kind, label in order:
            pool = [row for row in rows if row.get("kind") == kind]
            picked = []
            for row in pool:
                for sentence in sentences(row["text"]):
                    key = C.compact(sentence)
                    if not key or key in used or len(sentence) < 34:
                        continue
                    if is_boilerplate_sentence(sentence):
                        continue
                    used.add(key)
                    picked.append({"text": shorten_bullet(sentence, 130), "quote": sentence,
                                   "page": row["page"],
                                   "section": C.clip(row.get("section_path") or "", 80)})
                    if len(picked) >= 3:
                        break
                if len(picked) >= 3:
                    break
            if not picked:
                continue
            same = sum(1 for spec in plan["slides"]
                       if str(spec.get("title") or "").startswith(label))
            suffix = " (%d)" % (same + 1) if same else " (cont.)"
            existing_titles = [strip_title_noise(spec.get("title") or "")
                               for spec in plan["slides"]]
            claim = title_from_picked(picked, label)
            if (not claim or is_generic_title(claim)
                    or any(_similar_title(claim, other) for other in existing_titles)):
                claim = label + suffix
            spec = {
                "id": "tmp",
                "role": "content",
                "title": claim,
                "claim": claim,
                "claim_support": claim_support_from(picked),
                "bullets": [{"text": item["text"], "level": 0,
                             "evidence": [{"kind": "quote", "page": item["page"],
                                           "section": item["section"],
                                           "quote": item["quote"]}]} for item in picked],
                "notes": "",
                "evidence": [{"kind": "quote", "page": item["page"],
                              "section": item["section"], "quote": item["quote"]}
                             for item in picked],
            }
            plan["slides"].insert(len(plan["slides"]) - 1, spec)
            added += 1
            progressed = True
            if len(plan["slides"]) >= target - 1:
                break
        if not progressed:
            break
    return added


def _template_layout_summary(bundle: dict):
    """Layout names and placeholder kinds, so an agent can choose real layouts."""
    path = (bundle.get("roles") or {}).get("template")
    if not path or not os.path.isfile(path):
        return None
    try:
        import pptx_io as P

        prs = P.open_prs(path)
        layouts = []
        for entry in P.layout_catalog(prs)[:16]:
            layouts.append({
                "name": entry.get("name"),
                "placeholders": [{"idx": p.get("idx"), "type": p.get("type")}
                                 for p in entry.get("placeholders") or []
                                 if p.get("type") not in ("DATE", "FOOTER", "SLIDE_NUMBER")],
            })
        return {"source": "case", "layouts": layouts}
    except Exception:
        return None


def build_digest_data(bundle: dict) -> dict:
    """A compact, evidence-only index of the case for an agent to plan from."""
    paper = bundle.get("paper") or {}
    rows = paragraphs(paper)
    brief = bundle.get("brief") or {}
    contract = bundle.get("contract") or {}
    limits = {"abstract": 8, "background": 8, "method": 12, "result": 16,
              "limitation": 8, "discussion": 10, "other": 6}
    counts: dict = {}
    evidence = []
    for row in rows:
        kind = row.get("kind") or "other"
        if counts.get(kind, 0) >= limits.get(kind, 4):
            continue
        for sentence in sentences(row["text"]):
            if is_boilerplate_sentence(sentence):
                continue
            if counts.get(kind, 0) >= limits.get(kind, 4):
                break
            counts[kind] = counts.get(kind, 0) + 1
            evidence.append({
                "kind": kind, "page": row["page"],
                "section": C.clip(row.get("section_path") or row.get("section") or "", 100),
                "quote": sentence,
                "has_number": bool(NUMBER_RE.search(sentence)),
                "chars": len(sentence),
            })
    for index, item in enumerate(evidence, start=1):
        item["id"] = "E%03d" % index

    numbers, seen_numbers = [], set()
    for row in rows:
        for sentence in sentences(row["text"]):
            for match in re.finditer(r"\d+(?:[.,]\d+)?\s*(?:%|\uFF05)?", sentence):
                value = match.group(0).strip()
                if len(re.sub(r"\D", "", value)) < 2:
                    continue
                key = C.compact(value)
                if key in seen_numbers:
                    continue
                seen_numbers.add(key)
                numbers.append({"value": value, "page": row["page"],
                                "section": C.clip(row.get("section_path") or "", 80),
                                "context": C.clip(sentence, 160)})
                if len(numbers) >= 40:
                    break
            if len(numbers) >= 40:
                break
        if len(numbers) >= 40:
            break

    assets = bundle.get("figure_assets") or []
    figures = []
    for figure in paper.get("figures") or []:
        page = figure.get("page")
        on_page = sorted([a for a in assets if a.get("page") == page],
                         key=lambda a: -(a.get("bytes") or 0))
        asset = on_page[0] if on_page else None
        figures.append({"id": figure.get("label"), "page": page,
                        "caption": figure.get("caption") or "",
                        "asset_path": (asset or {}).get("path"),
                        "asset_method": (asset or {}).get("method")})
    tables = [{"id": item.get("label"), "page": item.get("page"),
               "caption": item.get("caption") or "",
               "rows": len(item.get("rows") or [])} for item in paper.get("tables") or []]
    sections = [{"title": item.get("title"), "number": item.get("number"),
                 "page": item.get("page")} for item in paper.get("sections") or []][:40]
    deck_summary = None
    deck = bundle.get("source_deck") or {}
    if deck.get("slides"):
        deck_summary = {"name": deck.get("name"), "path": deck.get("path"),
                        "slide_count": len(deck["slides"]), "slides": []}
        for row in deck["slides"][:40]:
            bullets = [p.get("text") for box in row.get("body") or []
                       for p in box.get("paragraphs") or []][:8]
            deck_summary["slides"].append({
                "index": row.get("index"), "title": row.get("title") or "",
                "bullets": bullets,
                "pictures": len(row.get("pictures") or []),
                "tables": len(row.get("tables") or []),
                "charts": int(row.get("charts") or 0),
                "extra_texts": [t.get("text") for t in row.get("extra_texts") or []][:6],
                "notes_chars": len(row.get("notes") or ""),
            })
    return {
        "schema": "evidence_digest/v1",
        "case_id": bundle.get("case_id"),
        "generated_at": C.now_iso(),
        "mode": bundle.get("mode"),
        "paper": {"name": paper.get("name"), "kind": paper.get("kind"),
                  "title": paper.get("title") or "", "authors": paper.get("authors") or "",
                  "language": paper.get("lang"), "pages": paper.get("page_count"),
                  "chars": paper.get("chars")},
        "brief": brief,
        "contract": {"source": contract.get("source"),
                     "fields": sorted((contract.get("fields") or {}).keys())},
        "sections": sections,
        "evidence": evidence,
        "numbers": numbers,
        "figures": figures,
        "tables": tables,
        "template": _template_layout_summary(bundle),
        "source_deck": deck_summary,
        "rules": {
            "verbatim_bullets": "each bullet text is a verbatim excerpt of the paper; "
                                "its evidence.quote is the full source sentence",
            "claim_style": "one page = one claim; claim titles may be editorial summaries "
                           "supported by the page's evidence; never invent facts or numbers",
            "numbers": "numbers with two or more digits must exist verbatim in the source",
            "figures": "refer only to figure/table ids listed in this digest",
        },
    }


def write_digest(bundle: dict, work: str) -> dict:
    C.ensure_dir(work)
    if (bundle.get("mode") in ("migrate", "reflow")
            and (bundle.get("roles") or {}).get("deck")
            and not (bundle.get("source_deck") or {}).get("slides")):
        try:
            import pptx_io as P

            log = C.RunLog(os.path.join(work, "digest_log.jsonl"))
            bundle["source_deck"] = P.read_source_deck(bundle["roles"]["deck"], work, log)
            C.write_json(os.path.join(work, "case_bundle.json"), bundle)
        except Exception:
            pass
    data = build_digest_data(bundle)
    C.write_json(os.path.join(work, "digest.json"), data)
    C.write_text(os.path.join(work, "digest.md"), digest_markdown(data))
    return data


def digest_markdown(data: dict) -> str:
    lines = ["# Evidence digest", "",
             "- case_id: `%s`" % data.get("case_id"),
             "- mode: `%s`" % data.get("mode"),
             "- paper: %s (%s, %s, %s pages)" % (
                 data["paper"].get("name"), data["paper"].get("kind"),
                 data["paper"].get("language"), data["paper"].get("pages")),
             "- title: %s" % data["paper"].get("title"),
             "- authors: %s" % data["paper"].get("authors"), ""]
    brief = data.get("brief") or {}
    if brief:
        lines += ["## Brief", ""]
        for key, value in brief.items():
            lines.append("- %s: %s" % (key, value))
        lines.append("")
    contract_fields = (data.get("contract") or {}).get("fields") or []
    if contract_fields:
        lines += ["## Contract fields", "", ", ".join(contract_fields), ""]
    lines += ["## Sections", ""]
    for section in data.get("sections") or []:
        lines.append("- p.%s  %s%s" % (
            section.get("page"),
            (section.get("number") + " ") if section.get("number") else "",
            section.get("title")))
    lines += ["", "## Evidence (use page/section/quote for evidence anchors)", ""]
    for item in data.get("evidence") or []:
        lines.append("%s  [p.%s | %s | %s]  %s" % (
            item.get("id"), item.get("page"), item.get("kind"), item.get("section"),
            item.get("quote")))
    lines += ["", "## Figures", ""]
    for figure in data.get("figures") or []:
        lines.append("- %s p.%s: %s%s" % (
            figure.get("id"), figure.get("page"), figure.get("caption"),
            " [asset available]" if figure.get("asset_path") else ""))
    lines += ["", "## Tables", ""]
    for table in data.get("tables") or []:
        lines.append("- %s p.%s: %s" % (table.get("id"), table.get("page"),
                                        table.get("caption")))
    lines += ["", "## Numbers", ""]
    for number in data.get("numbers") or []:
        lines.append("- %s (p.%s) %s" % (number.get("value"), number.get("page"),
                                         number.get("context")))
    template = data.get("template")
    if template:
        lines += ["", "## Template layouts"]
        for layout in template.get("layouts") or []:
            types = sorted({p.get("type") for p in layout.get("placeholders") or []})
            lines.append("- %s  [%s]" % (layout.get("name"), ", ".join(t for t in types if t)))
    deck = data.get("source_deck")
    if deck:
        lines += ["", "## Source deck (%s slides)" % deck.get("slide_count")]
        for slide in deck.get("slides") or []:
            lines.append("- slide %s: %s | bullets=%d pictures=%d tables=%d charts=%d texts=%d" % (
                slide.get("index"), slide.get("title"), len(slide.get("bullets") or []),
                slide.get("pictures"), slide.get("tables"), slide.get("charts"),
                len(slide.get("extra_texts") or [])))
    lines += ["", "## Rules", ""]
    for key, value in (data.get("rules") or {}).items():
        lines.append("- %s: %s" % (key, value))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #


def draft_plan(bundle: dict, work: str) -> dict:
    log = C.RunLog(os.path.join(work, "autoplan_log.jsonl"))
    kind = bundle.get("mode")
    plan = None
    if kind in ("migrate", "reflow") and bundle.get("roles", {}).get("deck"):
        deck_path = bundle["roles"]["deck"]
        import pptx_io as P

        deck = bundle.get("source_deck") or {}
        if not (deck.get("ok") and deck.get("slides")):
            deck = P.read_source_deck(deck_path, work, log)
            bundle["source_deck"] = deck
        if deck.get("ok") and deck.get("slides"):
            chart_assets = render_chart_assets(deck, work, log)
            if chart_assets:
                deck["chart_assets"] = chart_assets
            plan = plan_from_deck(bundle, deck)
            log.add("plan.from_deck", slides=len(plan["slides"]))
    if plan is None:
        plan = plan_from_paper(bundle)
        bundle["mode"] = "build"
        log.add("plan.from_paper", slides=len(plan["slides"]))
    fill_notes(plan, bundle.get("paper") or {})
    plan["meta"]["slide_count_target"] = (bundle.get("brief") or {}).get("slide_count")
    C.write_json(os.path.join(work, "plan.json"), plan)
    C.write_json(os.path.join(work, "case_bundle.json"), bundle)
    try:
        write_digest(bundle, work)
    except Exception as exc:
        log.add("digest.error", error="%s: %s" % (type(exc).__name__, exc))
    log.add("plan.draft", slides=len(plan["slides"]), mode=bundle.get("mode"),
            generator=plan.get("generated_by"))
    return plan


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="draft a page plan from the case bundle")
    parser.add_argument("--work", default="/app/work")
    args = parser.parse_args(argv)
    bundle = C.read_json(os.path.join(args.work, "case_bundle.json"))
    if not bundle:
        print("missing case_bundle.json in %s (run ingest.py first)" % args.work)
        return 2
    plan = draft_plan(bundle, args.work)
    print("plan slides:", len(plan["slides"]), "mode:", bundle.get("mode"))
    for spec in plan["slides"]:
        print("  %-4s %-9s %s" % (spec.get("id"), spec.get("role"),
                                  C.clip(spec.get("title") or "", 70)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
