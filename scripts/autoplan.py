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
import os
import re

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
                   max_chars: int = 230) -> list:
    scored = []
    for row in rows:
        for sentence in sentences(row["text"]):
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
        chosen.append({"text": C.clip(sentence, max_chars), "quote": sentence,
                       "page": row["page"],
                       "section": C.clip(row.get("section_path") or row["section"], 80)})
        if len(chosen) >= limit:
            break
    return chosen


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
    for row in deck.get("slides") or []:
        kind = row.get("kind")
        role = "title" if kind == "title" else ("picture" if kind == "picture" else "content")
        if kind == "two-column":
            role = "two"
        bullets = []
        for box in row.get("body") or []:
            for para in box.get("paragraphs") or []:
                text = C.normalize(para.get("text") or "")
                if not text:
                    continue
                anchor = evidence_for(text, paper, row["index"])
                if anchor.get("method") == "unverified":
                    anchor["kind"] = "deck"
                    anchor["source_slide"] = row["index"]
                bullets.append({"text": text, "level": int(para.get("level") or 0),
                                "evidence": [anchor]})
        spec = {
            "id": "s%02d" % row["index"],
            "role": role,
            "title": row.get("title") or "",
            "source_slide": row["index"],
            "source_layout": row.get("layout"),
            "bullets": bullets,
            "notes": row.get("notes") or "",
            "evidence": [anchor for bullet in bullets for anchor in bullet["evidence"]],
        }
        # figures
        figures = []
        for picture in row.get("pictures") or []:
            label = None
            caption = picture.get("caption") or ""
            match = re.search(r"(?:fig(?:ure)?|图)\s*([0-9]{1,2})", caption, re.IGNORECASE)
            if match:
                label = "Figure %s" % match.group(1)
            elif row.get("figure_labels"):
                label = "Figure %s" % row["figure_labels"][0]
            figures.append({"ref": label, "path": picture["path"], "caption": caption,
                            "source": "starting-deck"})
        if figures:
            spec["figure"] = figures[0]
            if len(figures) > 1:
                spec["figures"] = figures
            if figures[0].get("caption"):
                spec.setdefault("evidence", []).append({
                    "kind": "figure", "page": None, "section": None,
                    "ref": figures[0].get("ref"), "quote": figures[0].get("caption")})
            else:
                spec.setdefault("evidence", []).append({
                    "kind": "figure", "page": None, "section": None,
                    "ref": figures[0].get("ref"),
                    "quote": "picture migrated from source slide %d, byte-identical"
                             % row["index"]})
        if row.get("tables"):
            spec["table"] = table_spec(row["tables"][0]["rows"])
            table_rows = row["tables"][0].get("rows") or []
            if table_rows:
                spec.setdefault("evidence", []).append({
                    "kind": "table", "page": None, "section": None,
                    "quote": " | ".join(str(cell) for cell in table_rows[0])})
        if role == "title":
            subtitle_parts = [C.normalize(t["text"]) for t in row.get("extra_texts") or []
                              if t.get("text")]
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
            spec["evidence"] = []
        slides.append(spec)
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
            "structure_fallback": structure_fallback}
    slides = [{
        "id": "s01", "role": "title", "title": title, "subtitle": authors,
        "bullets": [], "notes": "", "evidence": [],
    }]

    def add(role: str, heading: str, picked: list, figure: dict | None = None,
            table: dict | None = None) -> None:
        if not picked and not figure and not table:
            return
        index = len(slides) + 1
        evidence = [{"kind": "quote", "page": item["page"], "section": item["section"],
                     "quote": item["quote"], "method": "verbatim"} for item in picked]
        spec = {
            "id": "s%02d" % index,
            "role": role,
            "title": heading,
            "bullets": [{"text": item["text"], "level": 0,
                         "evidence": [{"kind": "quote", "page": item["page"],
                                       "section": item["section"], "quote": item["quote"]}]}
                        for item in picked],
            "notes": "",
            "evidence": evidence,
        }
        if figure:
            spec["figure"] = {"ref": figure["label"], "caption": figure["caption"],
                              "source": "paper", "page": figure["page"]}
            spec["evidence"].append({"kind": "figure", "page": figure["page"],
                                     "section": None, "ref": figure["label"],
                                     "quote": figure["caption"]})
        if table:
            spec["table"] = table
        slides.append(spec)

    abstract_rows = pick_rows(rows, "abstract", 2)
    if abstract_rows:
        picked = best_sentences(abstract_rows, limit=3, max_chars=240)
        add("section", "Research question" if lang == "en" else "\u7814\u7a76\u95ee\u9898", picked)
    background_rows = pick_rows(rows, "background", 5)
    if background_rows:
        add("content", "Background" if lang == "en" else "\u7814\u7a76\u80cc\u666f",
            best_sentences(background_rows, limit=3))
    method_rows = pick_rows(rows, "method", 6)
    if method_rows:
        add("content", "Methods" if lang == "en" else "\u65b9\u6cd5",
            best_sentences(method_rows, limit=3))
    result_rows = pick_rows(rows, "result", 8)
    if result_rows:
        picked = best_sentences(result_rows, want_numbers=True, limit=3)
        asset_pages = {item.get("page") for item in (bundle.get("figure_assets") or [])
                       if item.get("page")}
        figure = figure_for_page(paper, picked[0]["page"] if picked else None,
                                 asset_pages=asset_pages)
        if figure:
            caption_sentences = sentences(figure.get("caption") or "")
            headline = (caption_sentences[0].rstrip(".") if caption_sentences
                        else (figure.get("caption") or ""))
            title = "%s \u2014 %s" % (figure["label"], C.clip(headline, 70))
            add("picture", title,
                best_sentences(result_rows, want_numbers=True, limit=2), figure=figure)
        add("content", "Results" if lang == "en" else "\u7ed3\u679c", picked)
    discussion_rows = pick_rows(rows, "discussion", 5)
    if discussion_rows:
        add("content", "Discussion" if lang == "en" else "\u8ba8\u8bba",
            best_sentences(discussion_rows, limit=3))
    limitation_rows = pick_rows(rows, "limitation", 4)
    if limitation_rows:
        add("content", "Limitations" if lang == "en" else "\u5c40\u9650\u6027",
            best_sentences(limitation_rows, limit=2))
    if len(slides) <= 2:
        # thin extraction: fall back to the most informative opening paragraphs
        picked = best_sentences(rows[:6], want_numbers=True, limit=4)
        add("content", "Key evidence" if lang == "en" else "\u5173\u952e\u8bc1\u636e", picked)
    add("section", "Take-aways" if lang == "en" else "\u7ed3\u8bba",
        best_sentences(rows[-4:], want_numbers=True, limit=3))
    added = expand_to_target(plan={"slides": slides, "meta": meta}, rows=rows,
                             target=brief.get("slide_count"))
    if added:
        meta["expanded_pages"] = added
    for index, spec in enumerate(slides, start=1):
        spec["id"] = "s%02d" % index
    return {"schema": "deck_plan/v1", "case_id": bundle.get("case_id"),
            "meta": meta, "slides": slides, "generated_by": "autoplan:paper-outline"}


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
                    used.add(key)
                    picked.append({"text": C.clip(sentence, 230), "quote": sentence,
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
            spec = {
                "id": "tmp",
                "role": "content",
                "title": label + suffix,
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

        deck = P.read_source_deck(deck_path, work, log)
        bundle["source_deck"] = deck
        if deck.get("ok") and deck.get("slides"):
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
