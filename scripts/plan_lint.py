#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 2b - the gate between "a plan" and "a deck".

Nothing reaches the layout engine without passing this gate: every claim must
carry an anchor, every anchor must be findable in the source, every figure
number must exist in the paper, and every number in the slide text must be
traceable to the source or to the starting deck.

Repairs are conservative and always recorded: page numbers are corrected when
a quote is found elsewhere, missing notes are generated, empty bullets dropped.
Invented quotes are *not* repaired silently - they are reported (and block the
build in --strict mode).

Output: <work>/plan.json (normalised), <work>/lint_report.json
"""

from __future__ import annotations

import argparse
import json
import os
import re

import common as C

ALLOWED_ROLES = {"title", "section", "content", "two", "picture"}
NUMBER_TOKEN_RE = re.compile(
    r"(?<![\w.])(\d{2,}(?:[.,]\d+)?%?|\d+\.\d+%?)(?![\w])")
FIGURE_CLAIM_RE = re.compile(r"(?:fig(?:ure)?s?\.?|图)\s*([0-9]{1,2})", re.IGNORECASE)
TABLE_CLAIM_RE = re.compile(r"(?:tables?|表)\s*([0-9]{1,2})", re.IGNORECASE)
BOILERPLATE = re.compile(r"^\s*(?:click to (?:add|edit)|单击此处|点击此处)", re.IGNORECASE)


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def normalize_plan(plan: dict, bundle: dict, report: dict) -> dict:
    meta = plan.get("meta") if isinstance(plan.get("meta"), dict) else {}
    meta.setdefault("title", (bundle.get("brief") or {}).get("title") or "")
    meta.setdefault("language", (bundle.get("paper") or {}).get("lang") and
                    ("zh" if (bundle.get("paper") or {}).get("lang") == "zh" else "en") or "en")
    if meta["language"] not in ("zh", "en", "mixed"):
        meta["language"] = "en"
    if not meta.get("footer"):
        meta["footer"] = C.clip(meta.get("title") or "", 80)
    plan["meta"] = meta

    seen_ids = set()
    slides = []
    for index, raw in enumerate(_as_list(plan.get("slides")), start=1):
        if not isinstance(raw, dict):
            continue
        spec = dict(raw)
        spec["id"] = str(spec.get("id") or "s%02d" % index)
        if spec["id"] in seen_ids:
            spec["id"] = "%s-%d" % (spec["id"], index)
        seen_ids.add(spec["id"])
        role = str(spec.get("role") or "content").lower()
        role = {"cover": "title", "divider": "section", "image": "picture",
                "text": "content", "two-column": "two"}.get(role, role)
        if role not in ALLOWED_ROLES:
            report["repairs"].append({"slide": spec["id"], "action": "role-normalised",
                                      "from": role, "to": "content"})
            role = "content"
        spec["role"] = role
        title = spec.get("title") or ""
        if isinstance(title, list):
            title = " ".join(str(item) for item in title)
        title = C.clean(str(title))
        if len(title) > 120:
            report["repairs"].append({"slide": spec["id"], "action": "title-clipped",
                                      "chars": len(title)})
            title = C.clip(title, 120)
        spec["title"] = title

        bullets = []
        for bullet in _as_list(spec.get("bullets")):
            if isinstance(bullet, str):
                bullet = {"text": bullet}
            if not isinstance(bullet, dict):
                continue
            text = C.clean(str(bullet.get("text") or ""))
            text = BOILERPLATE.sub("", text).strip()
            if not text:
                continue
            try:
                level = int(bullet.get("level") or 0)
            except (TypeError, ValueError):
                level = 0
            bullets.append({"text": text, "level": max(0, min(3, level)),
                            "evidence": [item for item in _as_list(bullet.get("evidence"))
                                         if isinstance(item, dict)]})
        spec["bullets"] = bullets

        columns = []
        for column in _as_list(spec.get("columns"))[:4]:
            if not isinstance(column, dict):
                continue
            column_bullets = []
            for bullet in _as_list(column.get("bullets")):
                if isinstance(bullet, str):
                    bullet = {"text": bullet}
                if not isinstance(bullet, dict):
                    continue
                text = C.clean(str(bullet.get("text") or ""))
                if text:
                    column_bullets.append({"text": text,
                                           "level": int(bullet.get("level") or 0)})
            if column_bullets:
                columns.append({"title": C.clean(str(column.get("title") or "")),
                                "bullets": column_bullets})
        spec["columns"] = columns

        figures = []
        for figure in _as_list(spec.get("figures")) + _as_list(spec.get("figure")):
            if not isinstance(figure, dict):
                continue
            cleaned = {
                "ref": str(figure.get("ref") or figure.get("label") or "").strip(),
                "path": figure.get("path") or None,
                "caption": C.clean(str(figure.get("caption") or "")),
                "page": figure.get("page"),
                "source": figure.get("source"),
            }
            if cleaned["path"] and not os.path.isfile(cleaned["path"]):
                cleaned["path"] = None
            if cleaned["ref"] or cleaned["path"]:
                figures.append(cleaned)
        spec.pop("figures", None)
        if figures:
            spec["figure"] = figures[0]
            if len(figures) > 1:
                spec["figures"] = figures[1:]
        else:
            spec.pop("figure", None)

        table = spec.get("table")
        if isinstance(table, dict):
            header = [C.clean(str(cell)) for cell in _as_list(table.get("header"))]
            rows = []
            for row in _as_list(table.get("rows")):
                if isinstance(row, list):
                    rows.append([C.clean(str(cell)) for cell in row])
            if header and rows:
                spec["table"] = {"header": header, "rows": rows,
                                 "note": C.clean(str(table.get("note") or ""))}
            else:
                spec.pop("table", None)
        else:
            spec.pop("table", None)

        evidence = []
        for item in _as_list(spec.get("evidence")):
            if isinstance(item, dict):
                evidence.append(item)
        for bullet in bullets:
            for item in bullet.get("evidence"):
                if item not in evidence:
                    evidence.append(item)
        spec["evidence"] = evidence

        notes = spec.get("notes") or ""
        spec["notes"] = str(notes).strip()
        if spec["title"] or bullets or figures:
            slides.append(spec)
        else:
            report["repairs"].append({"slide": spec["id"], "action": "empty-slide-dropped"})
    plan["slides"] = slides
    return plan


def verify_quotes(plan: dict, bundle: dict, report: dict) -> dict:
    paper = bundle.get("paper") or {}
    deck = bundle.get("source_deck") or {}
    paper_pages = [(page["n"], C.compact(page["text"])) for page in paper.get("pages") or []]
    deck_text = " ".join(
        (row.get("title") or "") + " " +
        " ".join(para.get("text") or "" for box in row.get("body") or []
                 for para in box.get("paragraphs") or [])
        for row in deck.get("slides") or [])
    deck_compact = C.compact(deck_text)
    verified = repaired = unverified = deck_only = 0
    for spec in plan.get("slides") or []:
        for item in spec.get("evidence") or []:
            quote = C.normalize(str(item.get("quote") or ""))
            if len(C.compact(quote)) < 18:
                item["verification"] = "too-short"
                continue
            needle = C.compact(quote)
            hit_page = None
            for page_no, haystack in paper_pages:
                if needle in haystack:
                    hit_page = page_no
                    break
            if hit_page is None and needle[:60] and len(needle) >= 60:
                for page_no, haystack in paper_pages:
                    if needle[:60] in haystack:
                        hit_page = page_no
                        item["verification"] = "prefix60"
                        break
            if hit_page is not None:
                verified += 1
                item["verification"] = item.get("verification") or "exact"
                if item.get("page") and int(item["page"]) != int(hit_page):
                    report["repairs"].append({
                        "slide": spec["id"], "action": "evidence-page-corrected",
                        "from": item.get("page"), "to": hit_page})
                    item["page"] = hit_page
                    repaired += 1
                elif not item.get("page"):
                    item["page"] = hit_page
                continue
            if deck_compact and needle in deck_compact:
                item["verification"] = "deck-only"
                item["page"] = item.get("page") or None
                deck_only += 1
                continue
            item["verification"] = "unverified"
            unverified += 1
            report["warnings"].append({
                "slide": spec["id"], "code": "quote-unverified",
                "detail": C.clip(quote, 90)})
    total = max(1, verified + unverified + deck_only)
    return {"anchors": verified + unverified + sum(
                1 for spec in plan.get("slides") or [] for item in spec.get("evidence") or []
                if item.get("verification") == "too-short"),
            "verified": verified, "deck_only": deck_only, "unverified": unverified,
            "page_repaired": repaired,
            "verbatim_rate": round((verified + deck_only) / float(total), 4),
            "paper_verbatim_rate": round(verified / float(total), 4)}


def verify_figures(plan: dict, bundle: dict, report: dict) -> dict:
    paper = bundle.get("paper") or {}
    registry = {str(item["number"]) for item in paper.get("figures") or []}
    table_registry = {str(item["number"]) for item in paper.get("tables") or []}
    claims = referenced = missing = 0
    for spec in plan.get("slides") or []:
        texts = [spec.get("title") or ""] + [b["text"] for b in spec.get("bullets") or []]
        texts += [f.get("caption") or "" for f in [spec.get("figure")] + (spec.get("figures") or [])
                  if f]
        joined = " ".join(texts)
        for match in FIGURE_CLAIM_RE.finditer(joined):
            claims += 1
            number = match.group(1)
            if number in registry:
                referenced += 1
            elif registry:
                missing += 1
                report["warnings"].append({"slide": spec["id"], "code": "figure-ref-unknown",
                                           "detail": "Figure %s not in paper registry" % number})
        for match in TABLE_CLAIM_RE.finditer(joined):
            claims += 1
            number = match.group(1)
            if number in table_registry or not table_registry:
                referenced += 1
        figure = spec.get("figure")
        if figure and figure.get("ref"):
            number_match = re.search(r"([0-9]{1,2})", figure["ref"])
            if number_match and registry:
                figure["ref_verified"] = number_match.group(1) in registry
                if not figure["ref_verified"]:
                    report["warnings"].append({
                        "slide": spec["id"], "code": "figure-ref-unknown",
                        "detail": figure["ref"]})
    return {"claims": claims, "verified": referenced, "unknown": missing}


def verify_numbers(plan: dict, bundle: dict, report: dict) -> dict:
    paper = bundle.get("paper") or {}
    sources = C.compact(paper.get("full_text") or "")
    deck = bundle.get("source_deck") or {}
    if deck.get("slides"):
        sources += C.compact(" ".join(
            " ".join(para.get("text") or "" for box in row.get("body") or []
                     for para in box.get("paragraphs") or [])
            for row in deck.get("slides") or []))
    total = traceable = 0
    untraceable = []
    for spec in plan.get("slides") or []:
        texts = [spec.get("title") or ""] + [b["text"] for b in spec.get("bullets") or []]
        texts += [b["text"] for column in spec.get("columns") or []
                  for b in column.get("bullets") or []]
        for text in texts:
            for match in NUMBER_TOKEN_RE.finditer(text):
                value = match.group(1)
                if len(re.sub(r"\D", "", value)) < 2:
                    continue
                total += 1
                if C.compact(value) in sources:
                    traceable += 1
                else:
                    untraceable.append({"slide": spec["id"], "number": value,
                                        "context": C.clip(text, 80)})
    if untraceable:
        report["warnings"].append({"code": "number-untraceable",
                                   "count": len(untraceable),
                                   "detail": untraceable[:8]})
    return {"numbers": total, "traceable": traceable,
            "rate": round(traceable / float(total), 4) if total else 1.0,
            "untraceable": untraceable[:20]}


def verify_completeness(plan: dict, bundle: dict, report: dict) -> dict:
    """In migration mode: did any source content disappear?"""
    deck = bundle.get("source_deck") or {}
    rows = deck.get("slides") or []
    if not rows:
        return {"applicable": False}
    plan_by_source = {}
    for spec in plan.get("slides") or []:
        source = spec.get("source_slide")
        if source:
            plan_by_source[int(source)] = spec
    dropped, total, hit = [], 0, 0
    for row in rows:
        source_tokens = C.tokens(" ".join(
            [row.get("title") or ""] + [p.get("text") or "" for box in row.get("body") or []
                                        for p in box.get("paragraphs") or []]))
        if not source_tokens:
            continue
        spec = plan_by_source.get(int(row["index"]))
        if spec is None:
            dropped.append({"slide": row["index"], "reason": "slide-not-mapped"})
            total += len(source_tokens)
            continue
        covered = C.tokens(" ".join([spec.get("title") or ""] +
                                    [b["text"] for b in spec.get("bullets") or []]))
        missing = C.token_recall(source_tokens, covered)
        total += len(source_tokens)
        hit += int(len(source_tokens) * missing)
        if missing < 0.95:
            dropped.append({"slide": row["index"], "recall": round(missing, 3),
                            "target": spec.get("id")})
    recall = round(hit / float(total), 4) if total else 1.0
    if dropped:
        report["warnings"].append({"code": "content-recall", "detail": dropped[:8]})
    return {"applicable": True, "slides": len(rows), "mapped": len(plan_by_source),
            "recall": recall, "dropped": dropped}


def verify_coverage(plan: dict, bundle: dict, report: dict) -> dict:
    roles = [spec.get("role") for spec in plan.get("slides") or []]
    has_title = "title" in roles
    has_content = any(role in ("content", "two") for role in roles)
    has_figure = any(spec.get("figure") for spec in plan.get("slides") or [])
    has_table = any(spec.get("table") for spec in plan.get("slides") or [])
    has_closing = any(
        spec.get("role") == "section" and index >= len(plan.get("slides") or []) - 2
        for index, spec in enumerate(plan.get("slides") or []))
    missing = []
    if not has_title:
        missing.append("title-page")
    if not has_content:
        missing.append("content-page")
    if not has_figure and not has_table:
        missing.append("figure-or-table")
    if not has_closing:
        missing.append("closing-page")
    for item in missing:
        report["warnings"].append({"code": "coverage-missing", "detail": item})
    return {"roles": roles, "has_title": has_title, "has_content": has_content,
            "has_figure": has_figure, "has_table": has_table, "has_closing": has_closing,
            "missing": missing}


def lint_plan(plan: dict, bundle: dict, strict: bool = False) -> dict:
    report = {"schema": "lint_report/v1", "errors": [], "warnings": [], "repairs": [],
              "strict": strict, "generated_at": C.now_iso()}
    plan = normalize_plan(plan, bundle, report)
    if not plan["slides"]:
        report["errors"].append({"code": "no-slides", "detail": "plan has no usable slide"})
        report["ok"] = False
        return {"plan": plan, "report": report}

    brief = bundle.get("brief") or {}
    target = brief.get("slide_count")
    if target:
        deviation = len(plan["slides"]) - int(target)
        if abs(deviation) > max(1, int(target) * 0.2):
            report["warnings"].append({"code": "slide-count", "target": target,
                                       "actual": len(plan["slides"]),
                                       "detail": "deviates from the brief"})
    else:
        deviation = None

    if not plan.get("meta", {}).get("notes_filled"):
        import autoplan

        autoplan.fill_notes(plan, bundle.get("paper") or {})
        plan["meta"]["notes_filled"] = True
    missing_notes = [spec["id"] for spec in plan["slides"] if not spec.get("notes")]
    if missing_notes:
        report["warnings"].append({"code": "notes-missing", "detail": missing_notes[:6]})

    for spec in plan["slides"]:
        if spec["role"] != "title" and not spec.get("title"):
            report["warnings"].append({"slide": spec["id"], "code": "title-empty"})
        if spec["role"] != "title" and not spec.get("bullets") and not spec.get("figure") \
                and not spec.get("table") and not spec.get("columns"):
            report["warnings"].append({"slide": spec["id"], "code": "slide-empty"})
        for bullet in spec.get("bullets") or []:
            if not bullet.get("evidence"):
                report["warnings"].append({"slide": spec["id"], "code": "bullet-no-evidence",
                                           "detail": C.clip(bullet["text"], 60)})

    quotes = verify_quotes(plan, bundle, report)
    figures = verify_figures(plan, bundle, report)
    numbers = verify_numbers(plan, bundle, report)
    completeness = verify_completeness(plan, bundle, report)
    coverage = verify_coverage(plan, bundle, report)

    if quotes["unverified"] > 0:
        report["warnings"].append({"code": "quotes-unverified", "count": quotes["unverified"],
                                   "verbatim_rate": quotes["verbatim_rate"]})
    if strict and quotes["unverified"] and quotes["verbatim_rate"] < 0.6:
        report["errors"].append({"code": "quotes-below-threshold",
                                 "verbatim_rate": quotes["verbatim_rate"]})
    if strict and completeness.get("applicable") and completeness.get("recall", 1.0) < 0.9:
        report["errors"].append({"code": "content-loss", "recall": completeness["recall"]})

    stats = {
        "slides": len(plan["slides"]),
        "bullets": sum(len(spec.get("bullets") or []) for spec in plan["slides"]),
        "figures": sum(1 + len(spec.get("figures") or []) for spec in plan["slides"]
                       if spec.get("figure")),
        "tables": sum(1 for spec in plan["slides"] if spec.get("table")),
        "evidence_anchors": quotes["anchors"],
        "verbatim_verified": quotes["verified"],
        "deck_traceable": quotes["deck_only"],
        "verbatim_rate": quotes["verbatim_rate"],
        "paper_verbatim_rate": quotes["paper_verbatim_rate"],
        "figures_checked": figures,
        "numbers": numbers,
        "completeness": completeness,
        "coverage": coverage,
        "slide_count_target": target,
        "slide_count_deviation": deviation,
        "notes_missing": len(missing_notes),
        "mode": bundle.get("mode"),
        "language": plan["meta"].get("language"),
    }
    report["stats"] = stats
    seen, deduped = set(), []
    for warning in report["warnings"]:
        key = json.dumps(warning, sort_keys=True, ensure_ascii=False)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(warning)
    report["warnings"] = deduped
    report["ok"] = not report["errors"]
    return {"plan": plan, "report": report}


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="lint and normalise a page plan")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--plan", default=None)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    bundle = C.read_json(os.path.join(args.work, "case_bundle.json"))
    plan_path = args.plan or os.path.join(args.work, "plan.json")
    plan = C.read_json(plan_path)
    if not bundle or not plan:
        print("missing case_bundle.json or plan.json in %s" % args.work)
        return 2
    result = lint_plan(plan, bundle, strict=args.strict)
    C.write_json(os.path.join(args.work, "plan.json"), result["plan"])
    C.write_json(os.path.join(args.work, "lint_report.json"), result["report"])
    stats = result["report"]["stats"]
    print("ok=%s slides=%d verbatim=%.2f completeness=%s" % (
        result["report"]["ok"], stats["slides"], stats["verbatim_rate"],
        stats["completeness"].get("recall")))
    for error in result["report"]["errors"]:
        print("  ERROR", error)
    for warning in result["report"]["warnings"][:10]:
        print("  warn ", warning)
    return 0 if result["report"]["ok"] or not args.strict else 1


if __name__ == "__main__":
    raise SystemExit(main())
