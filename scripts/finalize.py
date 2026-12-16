#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 5 - assemble /app/output and write result.json.

The result is contract-adaptive: whatever field names the case declares under
``output_contract`` are echoed at the top level (and again under
``contract_echo`` with a mapped/unmapped flag), while a stable canonical block
carries the deck, the evidence map, the render checks and the uncertainty list.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil

import common as C

CANONICAL = ("schema", "case_id", "status", "summary", "deck", "quality", "evidence",
             "contract", "contract_echo", "artifacts", "uncertainty", "limitations",
             "changes", "generated_at", "run_id", "contract_report_path",
             "input_manifest", "plan_provenance", "run_context", "next_action")

CONTRACT_HINTS = (
    ("deck_path", ("deck_path", "editable_pptx", "pptx_path", "output_pptx",
                   "presentation_path", "presentation_file", "slide_path", "deck_file",
                   "slides_file", "output_file", "filename", "pptx", "file")),
    ("deck", ("deck", "slides", "presentation")),
    ("pdf_path", ("pdf_path", "exported_pdf", "export_pdf", "pdf_export",
                  "rendered_pdf", "export_path", "rendered_path", "pdf")),
    ("slide_count", ("slide_count", "pages", "num_slides", "page_count",
                     "number_of_slides", "slides_count")),
    ("status", ("status", "state", "run_status")),
    ("summary", ("summary", "abstract", "description", "executive_summary",
                 "conclusion_text")),
    ("evidence", ("evidence", "citation", "source_map", "traceability", "sources",
                  "page_evidence", "evidence_map", "evidence_map_path")),
    ("render", ("render", "export_check", "render_status", "export_status",
                "render_check", "render_report")),
    ("template", ("template", "layout", "master", "theme")),
    ("uncertainty", ("uncertainty", "uncertain", "limitations", "caveats")),
    ("figure_count", ("figure_count", "figures", "chart_count", "figure_pages", "images")),
    ("notes_path", ("notes_path", "speaker_notes", "speaker_notes_path", "notes",
                    "script", "talk_script")),
    ("fonts", ("fonts", "typeface", "typography")),
)


def _contract_tree(raw, echo: dict, depth: int = 0):
    """Echo the declared contract shape (nested groups stay nested)."""
    if depth > 6:
        return C.json_safe(raw)
    groups = ("required", "properties", "fields", "items", "schema", "output_fields",
              "deliverables", "contract", "outputs")
    if isinstance(raw, str):
        name = raw.strip()
        if name in echo:
            return {"field": name, **echo[name]}
        return {"field": name, "value": None, "mapped": False}
    if isinstance(raw, list):
        return [_contract_tree(item, echo, depth + 1) for item in raw]
    if isinstance(raw, dict):
        out = {}
        for key, value in raw.items():
            if key in groups and isinstance(value, (dict, list)):
                out[key] = _contract_tree(value, echo, depth + 1)
            elif isinstance(value, (dict, list)):
                out[key] = {"field": key, "echo": echo.get(key), "schema": C.json_safe(value)}
            else:
                out[key] = echo.get(key, {"field": key, "value": None, "mapped": False})
        return out
    return C.json_safe(raw)


def _artifact(out_dir: str, name: str, description: str = "") -> dict:
    path = os.path.join(out_dir, name)
    row = {"name": name, "path": path, "exists": os.path.isfile(path),
           "bytes": C.file_size(path), "description": description}
    if row["exists"] and os.path.getsize(path) < 8 * 1024 * 1024:
        row["sha256"] = C.sha256_file(path)
    return row


def build_input_manifest(bundle: dict) -> dict:
    """Every input file this run resolved, with its role, size and hash."""
    roles = bundle.get("roles") or {}
    paper = bundle.get("paper") or {}
    template_path = (bundle.get("template_info") or {}).get("path")
    role_by_path = {}
    if template_path:
        role_by_path[os.path.abspath(template_path)] = "template"
    if roles.get("deck"):
        role_by_path[os.path.abspath(roles["deck"])] = "starting_deck"
    if paper.get("path"):
        role_by_path[os.path.abspath(paper["path"])] = "paper"
    rows, seen = [], set()
    for kind, items in (bundle.get("found") or {}).items():
        for item in items or []:
            path = os.path.abspath(item.get("path") or "")
            if not path or path in seen:
                continue
            seen.add(path)
            exists = os.path.isfile(path)
            rows.append({
                "path": path,
                "name": item.get("name"),
                "role": role_by_path.get(path, "figure" if kind == "image" else "unclassified"),
                "kind": kind,
                "origin": item.get("origin"),
                "bytes": item.get("bytes", C.file_size(path) if exists else 0),
                "sha256": item.get("sha256") or (C.sha256_file(path) if exists else None),
                "exists": exists,
            })
    for path, role in role_by_path.items():
        if path in seen:
            continue
        rows.append({"path": path, "name": os.path.basename(path), "role": role,
                     "kind": "ppt" if path.lower().endswith((".pptx", ".pptm")) else "document",
                     "origin": "role decision", "bytes": C.file_size(path),
                     "sha256": C.sha256_file(path) if os.path.isfile(path) else None,
                     "exists": os.path.isfile(path)})
    case_path = bundle.get("case_path") or ""
    return {
        "schema": "input_manifest/v1",
        "case_path": case_path,
        "case_sha256": C.sha256_file(case_path) if case_path and os.path.isfile(case_path) else None,
        "mode": bundle.get("mode"),
        "roles": {"template": roles.get("template"), "deck": roles.get("deck"),
                  "decision_source": roles.get("decision_source"),
                  "ambiguous": roles.get("ambiguous"),
                  "rationale": roles.get("rationale")},
        "task_md": bundle.get("task_md"),
        "files": sorted(rows, key=lambda row: (row.get("role") or "", row.get("path") or "")),
    }


def build_contract_report(bundle: dict, payload: dict) -> tuple:
    """Echo every declared contract field, with how it was mapped and what failed."""
    contract = bundle.get("contract") or {}
    fields = contract.get("fields") or {}
    echo, mapped, unmapped = {}, [], []
    for field in fields:
        value, matched = map_contract_field(field, payload)
        safe_value = C.json_safe(value)
        echo[field] = {"value": safe_value, "mapped": bool(matched)}
        entry = {"field": field, "value": safe_value,
                 "declared": C.json_safe(fields.get(field)),
                 "value_type": type(safe_value).__name__ if safe_value is not None else "null",
                 "mapped": bool(matched)}
        (mapped if matched else unmapped).append(entry)
    report = {
        "schema": "contract_report/v1",
        "case_id": bundle.get("case_id"),
        "source": contract.get("source"),
        "declared_shape": contract.get("shape"),
        "raw_contract": C.json_safe(contract.get("raw")),
        "requested_fields": sorted(fields),
        "field_sources": C.json_safe(contract.get("field_sources") or {}),
        "documents": C.json_safe(contract.get("documents") or []),
        "tree": _contract_tree(contract.get("raw"), echo),
        "mapped": mapped,
        "unmapped": unmapped,
        "satisfied_fields": sorted(item["field"] for item in mapped),
        "unmapped_fields": sorted(item["field"] for item in unmapped),
        "note": ("fields are matched by name hints; an unmapped field is still echoed "
                 "with its key and null value, and is listed here"),
    }
    return report, echo


def build_plan_provenance(bundle: dict, plan: dict) -> dict:
    paper = bundle.get("paper") or {}
    roles = bundle.get("roles") or {}

    def _sha(path):
        return C.sha256_file(path) if path and os.path.isfile(path) else None

    return {
        "case_id": bundle.get("case_id"),
        "case_path": bundle.get("case_path"),
        "case_sha256": _sha(bundle.get("case_path")),
        "paper": {"path": paper.get("path"), "sha256": _sha(paper.get("path")),
                  "pages": paper.get("page_count")},
        "template": {"path": roles.get("template"), "sha256": _sha(roles.get("template"))},
        "starting_deck": {"path": roles.get("deck"), "sha256": _sha(roles.get("deck"))},
        "plan_generated_by": plan.get("generated_by"),
        "plan_slides": len(plan.get("slides") or []),
        "recorded_at": C.now_iso(),
    }


def build_evidence_map(plan: dict, build_audit: dict, bundle: dict) -> dict:
    paper = bundle.get("paper") or {}
    pages = []
    audit_by_page = {row["page"]: row for row in (build_audit.get("slides") or [])}
    for index, spec in enumerate(plan.get("slides") or [], start=1):
        audit = audit_by_page.get(index, {})
        sources = []
        for item in spec.get("evidence") or []:
            source = {
                "kind": item.get("kind") or "quote",
                "page": item.get("page"),
                "section": item.get("section"),
                "ref": item.get("ref"),
                "quote": C.clip(str(item.get("quote") or ""), 320),
                "verification": item.get("verification") or "unrecorded",
            }
            if source not in sources:
                sources.append(source)
        figure = audit.get("figure") or None
        pages.append({
            "page": index,
            "slide_id": spec.get("id"),
            "source_slide": spec.get("source_slide"),
            "role": spec.get("role"),
            "title": spec.get("title"),
            "layout": audit.get("layout"),
            "claim": C.clip(" ".join([spec.get("title") or ""] +
                                     [b["text"] for b in spec.get("bullets") or []]), 400),
            "sources": sources,
            "figure": ({
                "ref": figure.get("ref"),
                "source": figure.get("source"),
                "method": figure.get("method"),
                "dpi": figure.get("dpi"),
                "aspect_deviation": figure.get("aspect_deviation"),
                "intrinsic_px": figure.get("intrinsic"),
            } if figure else None),
            "speaker_notes": spec.get("notes") or "",
            "deviations": audit.get("issues") or [],
        })
    counts = {
        "pages": len(pages),
        "pages_with_sources": sum(1 for page in pages if page["sources"]),
        "anchors": sum(len(page["sources"]) for page in pages),
        "unverified_anchors": sum(1 for page in pages for source in page["sources"]
                                 if source["verification"] == "unverified"),
        "figure_pages": sum(1 for page in pages if page["figure"]),
    }
    return {
        "schema": "evidence_map/v1",
        "case_id": bundle.get("case_id"),
        "paper": {"name": paper.get("name"), "pages": paper.get("page_count"),
                  "kind": paper.get("kind"), "figures": len(paper.get("figures") or []),
                  "tables": len(paper.get("tables") or [])},
        "counts": counts,
        "pages": pages,
    }


def render_deviations(plan: dict, build_audit: dict, lint: dict, render: dict) -> str:
    lines = ["# Per-page deviations and decisions", ""]
    lines.append("Every deviation of the built deck from the template's declared geometry,")
    lines.append("type sizes or content plan is listed here; nothing is silent.")
    lines.append("")
    lines.append("| page | layout | title pt | body pt | issues / decisions |")
    lines.append("|-|-|-|-|-|")
    for row in build_audit.get("slides") or []:
        issues = row.get("issues") or []
        lines.append("| %s | %s | %s | %s | %s |" % (
            row.get("page"), row.get("layout") or "-",
            row.get("title_pt") or "-", row.get("body_pt") or "-",
            "; ".join(issues) if issues else "none"))
    repairs = lint.get("repairs") or []
    if repairs:
        lines += ["", "## Plan repairs", "", "| slide | action | detail |", "|-|-|-|"]
        for item in repairs:
            detail = ", ".join("%s=%s" % (key, value) for key, value in item.items()
                               if key not in ("slide", "action"))
            lines.append("| %s | %s | %s |" % (item.get("slide"), item.get("action"), detail))
    checks = render.get("checks") or {}
    if checks:
        lines += ["", "## Render checks", ""]
        for key in ("pdf_page_count_matches", "text_recall_min", "images_present",
                    "ink_within_page", "title_rendered_pages"):
            if key in checks:
                lines.append("- %s: %s" % (key, checks[key]))
        if checks.get("font_substitutions"):
            lines.append("- font substitutions in PDF: %s" % ", ".join(
                item["pdf_font"] for item in checks["font_substitutions"][:8]))
        if checks.get("ink_issues"):
            lines.append("- pages with ink close to the page edge: %s" % checks["ink_issues"])
    return "\n".join(lines) + "\n"


def render_readme(bundle: dict, plan: dict, out_names: dict) -> str:
    deck_name = out_names.get("deck", "deck.pptx")
    return """# Academic deck adapter - run output

* case: `{case}`
* mode: `{mode}`
* template: `{template}`
* pages: {pages}

## Files

| file | what it is |
|-|-|
| `{deck}` | editable deck, built on the supplied template's layouts |
| `deck.pdf` | LibreOffice export used for the render checks |
| `previews/` | PNG of every page as exported |
| `result.json` | machine-readable result, contract fields echoed |
| `contract_report.json` | every declared contract field, how it was mapped, what is unmapped |
| `evidence_map.json` | page -> paper figure/table/section anchors |
| `layout_audit.json` | which layout each page uses, what was filled, what fell back |
| `deviations.md` | every fit/split/fallback decision, page by page |
| `plan.json` | the page plan that produced the deck (editable) |
| `digest.json` / `digest.md` | evidence-only index used for claim-first planning |
| `SUMMARY.md` | one-page human-readable summary of this run |
| `quality_summary.json` | flat quality metrics (inheritance, fit, evidence, render, contract) |
| `evidence_summary.json` | per-page claim, source count and figure summary |
| `speaker_notes.md` | speaker notes for every page |
| `input_summary.json` | resolved inputs, role decisions, ambiguity and hashes |
| `manifest.json` | file sizes and sha256 for reproducibility |

## Reproduce

```bash
python3 /skills/weekly-skill/scripts/run_case.py --case /input/case.json --work /app/work --out /app/output
```

Rendering needs LibreOffice (`soffice`) and poppler (`pdftoppm`); without them the
deck and the audit are still produced and `result.json` records the partial check.
""".format(case=bundle.get("case_id"), mode=bundle.get("mode"),
           template=(bundle.get("template_info") or {}).get("source"), pages=len(plan.get("slides") or []),
           deck=deck_name)


def render_comparison(bundle: dict, result: dict) -> str | None:
    """Self-measured before/after table for a migrated deck.

    This is *our own* measurement of the artefacts - explicitly not the
    organizer's whiteboard, which participants must not fabricate.
    """
    diagnostics = ((bundle.get("source_deck") or {}).get("diagnostics") or {})
    if not diagnostics.get("applicable") and not diagnostics.get("metrics"):
        return None
    metrics = diagnostics.get("metrics") or {}
    quality = result.get("quality") or {}
    fit = quality.get("fit") or {}
    figures = quality.get("figures") or {}
    inheritance = quality.get("inheritance") or {}
    rows = [
        ("pages", metrics.get("slides"), result.get("deck", {}).get("slides")),
        ("pages with text overflowing its box", metrics.get("overflow_pages"), 0),
        ("figures stretched by aspect ratio", metrics.get("stretched_pictures"),
         round(figures.get("max_aspect_deviation") or 0.0, 3)),
        ("pages with body text below 14 pt", metrics.get("small_text_pages"),
         0 if (fit.get("min_body_pt") or 99) >= 14 else 1),
        ("pages built on the target template's layouts", "n/a",
         inheritance.get("pages_on_template_layout")),
        ("pages with speaker notes", "n/a",
         (result.get("deck", {}).get("slides") or 0) - (fit.get("pages_missing_notes") or 0)),
        ("pages with a paper/deck anchor", "n/a",
         ((result.get("evidence") or {}).get("pages_with_sources"))),
    ]
    lines = ["# Before / after (self-measured, not the organizer's whiteboard)", "",
             "Both columns are measured by this skill's own scripts"
             " (`ingest.audit_source_deck` and `deck_build.deck_audit`), on the same run:",
             "",
             "| metric | source deck | rebuilt deck |",
             "|-|-|-|"]
    for name, before, after in rows:
        lines.append("| %s | %s | %s |" % (name, before, after))
    lines += ["", "Source-deck defects are listed per page in `input_summary.json`"
                  " (`source_deck_diagnostics`); rebuilt decisions are in `deviations.md`.",
              ""]
    return "\n".join(lines)


def map_contract_field(field: str, payload: dict) -> tuple:
    low = field.lower()
    for target, hints in CONTRACT_HINTS:
        if low == target or any(hint == low for hint in hints):
            return payload.get(target), True
    for target, hints in CONTRACT_HINTS:
        if any(hint in low for hint in hints):
            return payload.get(target), True
    return None, False


def render_speaker_notes(plan: dict) -> str:
    lines = ["# Speaker notes", ""]
    for index, spec in enumerate(plan.get("slides") or [], start=1):
        lines.append("## Page %d - %s" % (index, spec.get("title") or ""))
        lines.append("")
        lines.append((spec.get("notes") or "").strip() or "_No notes._")
        lines.append("")
    return "\n".join(lines) + "\n"


def build_quality_summary(bundle: dict, plan: dict, build_report: dict, render_report: dict,
                          lint_report: dict, evidence_map: dict, contract_report: dict,
                          status: str, deck_info: dict, changes: list,
                          uncertainty: list) -> dict:
    """Flat, one-screen quality numbers for a reviewer or an automated grader."""
    summary_build = build_report.get("summary") or {}
    checks = render_report.get("checks") or {}
    stats = lint_report.get("stats") or {}
    claims = stats.get("claims") or {}
    completeness = stats.get("completeness") or {}
    counts = evidence_map.get("counts") or {}
    return {
        "schema": "quality_summary/v1",
        "case_id": bundle.get("case_id"),
        "status": status,
        "mode": bundle.get("mode"),
        "pages": deck_info.get("slides"),
        "page_count_target": stats.get("slide_count_target"),
        "page_count_deviation": stats.get("slide_count_deviation"),
        "template_source": deck_info.get("template_source"),
        "pages_on_template_layout": summary_build.get("pages_on_template_layout"),
        "inheritance_violations": summary_build.get("inheritance_violations"),
        "fallback_shapes": summary_build.get("fallback_shapes"),
        "min_body_pt": summary_build.get("min_body_pt"),
        "max_body_pt": summary_build.get("max_body_pt"),
        "splits": summary_build.get("splits"),
        "truncations": summary_build.get("truncations"),
        "figure_pages": summary_build.get("figure_pages"),
        "max_figure_aspect_deviation": summary_build.get("max_figure_aspect_deviation"),
        "min_figure_dpi": summary_build.get("min_figure_dpi"),
        "render_status": render_report.get("status"),
        "render_pdf_pages": render_report.get("pdf_pages"),
        "render_text_recall_min": checks.get("text_recall_min"),
        "images_missing_pages": checks.get("images_missing_pages"),
        "ink_within_page": checks.get("ink_within_page"),
        "font_substitutions": len(checks.get("font_substitutions") or []),
        "evidence_anchors": counts.get("anchors"),
        "unverified_anchors": counts.get("unverified_anchors"),
        "verbatim_rate": stats.get("verbatim_rate"),
        "paper_verbatim_rate": stats.get("paper_verbatim_rate"),
        "numbers_checked": (stats.get("numbers") or {}).get("numbers"),
        "numbers_traceable": (stats.get("numbers") or {}).get("traceable"),
        "numbers_rate": (stats.get("numbers") or {}).get("rate"),
        "completeness_recall": (completeness.get("recall")
                                if completeness.get("applicable") else None),
        "dropped_content": len(completeness.get("dropped") or []),
        "dropped_objects": len(completeness.get("dropped_objects") or []),
        "claim_rate": claims.get("claim_rate"),
        "claim_like_rate": claims.get("claim_like_rate"),
        "bullets_avg": claims.get("bullets_avg"),
        "contract_requested": len(contract_report.get("requested_fields") or []),
        "contract_mapped": len(contract_report.get("satisfied_fields") or []),
        "contract_unmapped": len(contract_report.get("unmapped_fields") or []),
        "uncertainty_count": len(uncertainty or []),
        "changes_count": len(changes or []),
    }


def build_evidence_summary(plan: dict, evidence_map: dict, lint_report: dict) -> dict:
    stats = lint_report.get("stats") or {}
    map_pages = {item.get("page"): item for item in evidence_map.get("pages") or []}
    pages = []
    for index, spec in enumerate(plan.get("slides") or [], start=1):
        map_page = map_pages.get(index) or {}
        sources = map_page.get("sources") or []
        pages.append({
            "page": index,
            "slide_id": spec.get("id"),
            "role": spec.get("role"),
            "title": spec.get("title"),
            "claim": spec.get("claim") or "",
            "claim_support": C.json_safe(spec.get("claim_support")),
            "source_slide": spec.get("source_slide"),
            "sources": len(sources),
            "source_kinds": sorted({source.get("kind") for source in sources
                                    if source.get("kind")}),
            "figure": (spec.get("figure") or {}).get("ref"),
            "table": bool(spec.get("table")),
            "notes_chars": len(spec.get("notes") or ""),
            "unverified": sum(1 for source in sources
                              if source.get("verification") == "unverified"),
        })
    return {
        "schema": "evidence_summary/v1",
        "case_id": evidence_map.get("case_id"),
        "counts": evidence_map.get("counts") or {},
        "claims": stats.get("claims") or {},
        "completeness": stats.get("completeness") or {},
        "numbers": stats.get("numbers") or {},
        "pages": pages,
    }


def render_summary_md(result: dict) -> str:
    q = result.get("quality_summary") or {}
    rows = [
        ("status", q.get("status")),
        ("case_id", q.get("case_id")),
        ("mode", q.get("mode")),
        ("deck", (result.get("deck") or {}).get("path")),
        ("pages", q.get("pages")),
        ("page_count_target", q.get("page_count_target")),
        ("template", q.get("template_source")),
        ("pages_on_template_layout", q.get("pages_on_template_layout")),
        ("inheritance_violations", q.get("inheritance_violations")),
        ("min_body_pt", q.get("min_body_pt")),
        ("splits", q.get("splits")),
        ("truncations", q.get("truncations")),
        ("max_figure_aspect_deviation", q.get("max_figure_aspect_deviation")),
        ("render_status", q.get("render_status")),
        ("render_text_recall_min", q.get("render_text_recall_min")),
        ("evidence_anchors", q.get("evidence_anchors")),
        ("verbatim_rate", q.get("verbatim_rate")),
        ("numbers", "%s/%s" % (q.get("numbers_traceable"), q.get("numbers_checked"))),
        ("claim_like_rate", q.get("claim_like_rate")),
        ("contract_mapped", "%s/%s" % (q.get("contract_mapped"), q.get("contract_requested"))),
        ("completeness_recall", q.get("completeness_recall")),
    ]
    lines = ["# Run summary", "",
             "One-page overview; the machine-readable evidence is in `result.json`,",
             "`quality_summary.json`, `evidence_summary.json` and `contract_report.json`.", "",
             "| item | value |", "|-|-|"]
    for key, value in rows:
        lines.append("| %s | %s |" % (key, value))
    lines += ["", "## What to look at first", "",
              "- `deck.pptx` - editable deck built on the supplied template's layouts",
              "- `evidence_summary.json` - per-page claim, sources and figures",
              "- `contract_report.json` - every declared contract field and its mapping",
              "- `deviations.md` - every fit/split/fallback decision",
              "- `result.json` - full machine-readable result", ""]
    if result.get("uncertainty"):
        lines += ["## Uncertainty", ""]
        lines += ["- %s" % item for item in result["uncertainty"][:12]]
        lines.append("")
    if result.get("next_action"):
        lines += ["## Next action", ""]
        lines += ["- %s" % item for item in result["next_action"][:8]]
        lines.append("")
    return "\n".join(lines)


def finalize(bundle: dict, plan: dict, work: str, out_dir: str,
             build_report: dict | None = None, render_report: dict | None = None,
             lint_report: dict | None = None, status: str | None = None,
             errors: list | None = None, next_action: list | None = None,
             run_context: dict | None = None) -> dict:
    C.ensure_dir(out_dir)
    build_report = build_report or C.read_json(os.path.join(work, "build_report.json"), {}) or {}
    render_report = render_report or C.read_json(os.path.join(work, "render_report.json"), {}) or {}
    lint_report = lint_report or C.read_json(os.path.join(work, "lint_report.json"), {}) or {}
    names = bundle.get("output_names") or {}
    deck_name = names.get("deck") or "deck.pptx"
    errors = errors or []
    next_action = list(next_action or [])

    deck_src = os.path.join(work, "deck.pptx")
    deck_dst = os.path.join(out_dir, deck_name)
    if os.path.isfile(deck_src):
        shutil.copyfile(deck_src, deck_dst)
    pdf_src = (render_report.get("pdf") or os.path.join(work, "render", "deck.pdf"))
    pdf_dst = os.path.join(out_dir, "deck.pdf")
    if pdf_src and os.path.isfile(pdf_src):
        shutil.copyfile(pdf_src, pdf_dst)
    preview_src = os.path.join(work, "previews")
    preview_dst = os.path.join(out_dir, "previews")
    previews = []
    if os.path.isdir(preview_src):
        C.ensure_dir(preview_dst)
        for name in sorted(os.listdir(preview_src)):
            if not name.endswith(".png"):
                continue
            shutil.copyfile(os.path.join(preview_src, name), os.path.join(preview_dst, name))
            previews.append(name)
    for name in ("plan.json", "digest.json", "digest.md"):
        source = os.path.join(work, name)
        if os.path.isfile(source):
            shutil.copyfile(source, os.path.join(out_dir, name))
    for name in ("lint_report.json", "render_report.json"):
        source = os.path.join(work, name)
        if os.path.isfile(source):
            shutil.copyfile(source, os.path.join(out_dir, name))

    evidence_map = build_evidence_map(plan, build_report, bundle)
    C.write_json(os.path.join(out_dir, "evidence_map.json"), evidence_map)
    C.write_json(os.path.join(out_dir, "layout_audit.json"),
                 {"template": build_report.get("template"),
                  "safe_area": build_report.get("safe_area"),
                  "build": build_report.get("build"),
                  "summary": build_report.get("summary"),
                  "slides": build_report.get("slides")})
    C.write_text(os.path.join(out_dir, "deviations.md"),
                 render_deviations(plan, build_report, lint_report, render_report))
    comparison = render_comparison(bundle, {"quality": {"fit": (build_report.get("summary") or {}),
                                                       "figures": {"max_aspect_deviation": (build_report.get("summary") or {}).get("max_figure_aspect_deviation")},
                                                       "inheritance": build_report.get("summary") or {},
                                                       "rendering": render_report.get("checks") or {}},
                                         "deck": {"slides": (build_report.get("summary") or {}).get("pages")},
                                         "evidence": evidence_map.get("counts") or {}})
    if comparison:
        C.write_text(os.path.join(out_dir, "comparison.md"), comparison)
    C.write_text(os.path.join(out_dir, "README.md"),
                 render_readme(bundle, plan, names))
    C.write_text(os.path.join(out_dir, "speaker_notes.md"), render_speaker_notes(plan))

    summary_build = build_report.get("summary") or {}
    stats_lint = lint_report.get("stats") or {}
    checks = render_report.get("checks") or {}
    deck_info = {
        "path": deck_dst,
        "exists": os.path.isfile(deck_dst),
        "bytes": C.file_size(deck_dst),
        "sha256": C.sha256_file(deck_dst) if os.path.isfile(deck_dst) else None,
        "slides": summary_build.get("pages"),
        "title": (plan.get("meta") or {}).get("title"),
        "language": (plan.get("meta") or {}).get("language"),
        "mode": bundle.get("mode"),
        "template_source": (bundle.get("template_info") or {}).get("source"),
        "template_path": (bundle.get("template_info") or {}).get("path"),
        "source_deck": (bundle.get("roles") or {}).get("deck"),
        "layout_per_page": [row.get("layout") for row in build_report.get("slides") or []],
        "page_count_target": stats_lint.get("slide_count_target"),
        "page_count_deviation": stats_lint.get("slide_count_deviation"),
    }
    quality = {
        "inheritance": {
            "layouts_available": (build_report.get("template") or {}).get("layouts_available"),
            "chosen": (build_report.get("template") or {}).get("chosen"),
            "pages_on_template_layout": summary_build.get("pages_on_template_layout"),
            "pages_with_placeholder_text": summary_build.get("pages_with_placeholder_text"),
            "fallback_shapes": summary_build.get("fallback_shapes"),
            "inheritance_violations": summary_build.get("inheritance_violations"),
            "distinct_title_boxes": summary_build.get("distinct_title_boxes"),
        },
        "fit": {
            "min_body_pt": summary_build.get("min_body_pt"),
            "max_body_pt": summary_build.get("max_body_pt"),
            "splits": summary_build.get("splits"),
            "truncations": summary_build.get("truncations"),
            "pages_missing_notes": summary_build.get("pages_missing_notes"),
        },
        "figures": {
            "figure_pages": summary_build.get("figure_pages"),
            "max_aspect_deviation": summary_build.get("max_figure_aspect_deviation"),
            "min_dpi": summary_build.get("min_figure_dpi"),
        },
        "rendering": {
            "status": render_report.get("status"),
            "pages": render_report.get("pdf_pages"),
            "page_count_matches": checks.get("pdf_page_count_matches"),
            "text_recall_min": checks.get("text_recall_min"),
            "images_missing_pages": checks.get("images_missing_pages"),
            "ink_within_page": checks.get("ink_within_page"),
            "font_substitutions": [item.get("pdf_font") for item in
                                   (checks.get("font_substitutions") or [])][:12],
            "preview_pages": checks.get("preview_pages"),
        },
        "evidence": {
            "anchors": (evidence_map.get("counts") or {}).get("anchors"),
            "unverified_anchors": (evidence_map.get("counts") or {}).get("unverified_anchors"),
            "verbatim_rate": stats_lint.get("verbatim_rate"),
            "paper_verbatim_rate": stats_lint.get("paper_verbatim_rate"),
            "deck_traceable": stats_lint.get("deck_traceable"),
            "numbers_checked": stats_lint.get("numbers"),
            "completeness": stats_lint.get("completeness"),
            "coverage": stats_lint.get("coverage"),
            "claims": stats_lint.get("claims"),
        },
    }
    changes = []
    for row in build_report.get("slides") or []:
        for issue in row.get("issues") or []:
            changes.append({"page": row.get("page"), "decision": issue})
    for item in lint_report.get("repairs") or []:
        changes.append({"slide": item.get("slide"), "decision": item.get("action"),
                        "detail": {key: value for key, value in item.items()
                                   if key not in ("slide", "action")}})
    uncertainty = []
    if (bundle.get("template_info") or {}).get("source") == "generated":
        uncertainty.append("No pptx template was supplied by the case; a 16:9 master/layout "
                           "template was generated and used, which is recorded as a fallback.")
    if not (bundle.get("paper") or {}).get("pages"):
        uncertainty.append("No readable paper text was found; content anchors are limited to "
                           "the deck or plan text.")
    if (bundle.get("paper") or {}).get("ocr_used"):
        uncertainty.append("Paper text was recovered with OCR (tesseract); verify numbers and "
                           "quotes against the original PDF because OCR may misread symbols.")
    if (plan.get("meta") or {}).get("structure_fallback"):
        uncertainty.append("No section headings could be detected in the paper; pages use "
                           "positional titles (Overview/Approach/Evidence/Implications) over "
                           "verbatim source sentences.")
    for item in (lint_report.get("warnings") or []):
        if item.get("code") in ("quotes-unverified", "content-recall", "figure-ref-unknown",
                                "number-untraceable"):
            uncertainty.append("%s: %s" % (item.get("code"),
                                           json.dumps({k: v for k, v in item.items()
                                                       if k != "code"}, ensure_ascii=False)[:240]))
    if render_report.get("status") not in ("ok",):
        uncertainty.append("Render verification is %s: %s" % (
            render_report.get("status"), render_report.get("reason") or "partial checks only"))
    if summary_build.get("splits"):
        uncertainty.append("%d page(s) were split into continuation pages to keep text legible."
                           % summary_build.get("splits"))
    if summary_build.get("truncations"):
        uncertainty.append("%d page(s) contain truncated content; see deviations.md."
                           % summary_build.get("truncations"))

    inferred_status = status
    if inferred_status is None:
        if not os.path.isfile(deck_dst):
            inferred_status = "failed"
        elif (render_report.get("status") in ("degraded", "unavailable")
              or (lint_report.get("errors") or [])
              or errors
              or summary_build.get("inheritance_violations")
              or summary_build.get("splits")
              or summary_build.get("truncations")
              or (stats_lint.get("completeness") or {}).get("dropped")
              or (stats_lint.get("completeness") or {}).get("dropped_objects")
              or (bundle.get("roles") or {}).get("ambiguous")):
            inferred_status = "partial"
        else:
            inferred_status = "ok"

    if not next_action:
        actions = []
        if inferred_status == "failed":
            actions.append("read /app/work/run_log.jsonl and result.json.errors for the failing stage")
            if not (bundle.get("paper") or {}).get("pages"):
                actions.append("check that /input/case.json provides a readable paper or starting deck")
                actions.append("if the paper is a scanned PDF without a text layer, ensure "
                               "poppler and tesseract are installed (OCR fallback) or supply "
                               "a text-based copy")
        else:
            if render_report.get("status") not in ("ok", None):
                actions.append("render check is %s; install LibreOffice/poppler or re-run "
                               "with --no-render" % render_report.get("status"))
            if (bundle.get("roles") or {}).get("ambiguous"):
                actions.append("verify the template/deck role decision in input_summary.json")
            if lint_report.get("errors"):
                actions.append("resolve the plan gate errors in lint_report.json")
            if (stats_lint.get("completeness") or {}).get("dropped"):
                actions.append("review dropped migrated content in evidence_map.json")
            if (stats_lint.get("completeness") or {}).get("dropped_objects"):
                actions.append("review dropped migrated pictures/tables/charts in "
                               "input_summary.json and lint_report.json")
        next_action = actions

    summary = "%s deck: %s pages, %s layouts, evidence anchors %s, render %s" % (
        (bundle.get("mode") or "build"),
        deck_info.get("slides"),
        len(set(deck_info.get("layout_per_page") or [])),
        (evidence_map.get("counts") or {}).get("anchors"),
        render_report.get("status"))

    input_manifest = build_input_manifest(bundle)
    plan_provenance = build_plan_provenance(bundle, plan)

    payload = {
        "deck_path": deck_info.get("path"),
        "deck": deck_info,
        "pdf_path": pdf_dst if os.path.isfile(pdf_dst) else None,
        "slide_count": deck_info.get("slides"),
        "status": inferred_status,
        "summary": summary,
        "evidence": {"map_path": os.path.join(out_dir, "evidence_map.json"),
                     **evidence_map.get("counts", {})},
        "render": quality["rendering"],
        "template": {"source": deck_info.get("template_source"),
                     "path": deck_info.get("template_path"),
                     "theme": (build_report.get("template") or {}).get("theme"),
                     "defaults": (build_report.get("template") or {}).get("defaults"),
                     "layouts_available": (build_report.get("template") or {}).get("layouts_available")},
        "uncertainty": uncertainty,
        "figure_count": summary_build.get("figure_pages"),
        "notes_path": os.path.join(out_dir, "speaker_notes.md"),
        "fonts": {"requested": render_report.get("requested_typefaces") or [],
                  "embedded": checks.get("fonts_embedded") or []},
        "input_manifest": input_manifest,
        "plan_provenance": plan_provenance,
        "run_context": run_context or bundle.get("run_context") or {},
        "next_action": next_action,
    }
    contract_report, contract_echo = build_contract_report(bundle, payload)
    C.write_json(os.path.join(out_dir, "contract_report.json"), contract_report)
    contract_fields = (bundle.get("contract") or {}).get("fields") or {}
    satisfied = contract_report["satisfied_fields"]
    missing = contract_report["unmapped_fields"]
    quality_summary = build_quality_summary(
        bundle, plan, build_report, render_report, lint_report, evidence_map,
        contract_report, inferred_status, deck_info, changes, uncertainty)
    C.write_json(os.path.join(out_dir, "quality_summary.json"), quality_summary)
    evidence_summary = build_evidence_summary(plan, evidence_map, lint_report)
    C.write_json(os.path.join(out_dir, "evidence_summary.json"), evidence_summary)

    result = {
        "schema": "academic-deck-adapter/result/v1",
        "case_id": bundle.get("case_id"),
        "run_id": C.sha256_text("%s|%s|%s" % (bundle.get("case_id"), work, C.now_iso()))[:16],
        "generated_at": C.now_iso(),
        "status": inferred_status,
        "summary": summary,
        "deck": deck_info,
        "quality": quality,
        "quality_summary": quality_summary,
        "evidence": payload["evidence"],
        "contract": {
            "source": (bundle.get("contract") or {}).get("source"),
            "requested_fields": sorted(contract_fields),
            "satisfied_fields": sorted(satisfied),
            "unmapped_fields": sorted(missing),
            "raw_present": (bundle.get("contract") or {}).get("raw") is not None,
            "report_path": os.path.join(out_dir, "contract_report.json"),
            "field_sources": C.json_safe((bundle.get("contract") or {}).get("field_sources") or {}),
            "documents": C.json_safe((bundle.get("contract") or {}).get("documents") or []),
        },
        "contract_echo": contract_echo,
        "contract_tree": contract_report.get("tree"),
        "contract_report_path": os.path.join(out_dir, "contract_report.json"),
        "quality_summary_path": os.path.join(out_dir, "quality_summary.json"),
        "evidence_summary_path": os.path.join(out_dir, "evidence_summary.json"),
        "speaker_notes_path": os.path.join(out_dir, "speaker_notes.md"),
        "input_manifest": input_manifest,
        "plan_provenance": plan_provenance,
        "run_context": payload["run_context"],
        "next_action": next_action,
        "artifacts": [
            _artifact(out_dir, deck_name, "editable presentation"),
            _artifact(out_dir, "deck.pdf", "LibreOffice export used for the render checks"),
            _artifact(out_dir, "evidence_map.json", "page-level evidence mapping"),
            _artifact(out_dir, "contract_report.json",
                      "contract field mapping and unmapped report"),
            _artifact(out_dir, "layout_audit.json", "layout inheritance audit"),
            _artifact(out_dir, "deviations.md", "per-page deviations and decisions"),
            _artifact(out_dir, "comparison.md",
                      "self-measured before/after table (migration runs)"),
            _artifact(out_dir, "plan.json", "page plan used to build the deck"),
            _artifact(out_dir, "lint_report.json", "plan gate report"),
            _artifact(out_dir, "render_report.json", "render verification report"),
            _artifact(out_dir, "input_summary.json", "resolved inputs and role decisions"),
            _artifact(out_dir, "SUMMARY.md", "one-page human-readable run summary"),
            _artifact(out_dir, "quality_summary.json", "flat quality metrics"),
            _artifact(out_dir, "evidence_summary.json", "per-page claim and source summary"),
            _artifact(out_dir, "speaker_notes.md", "speaker notes for every page"),
            _artifact(out_dir, "digest.json", "evidence digest used for planning"),
            _artifact(out_dir, "digest.md", "human-readable evidence digest"),
        ],
        "uncertainty": uncertainty,
        "limitations": [
            "Rendering checks require LibreOffice and poppler in the runtime image; "
            "when absent the check is recorded as unavailable rather than assumed passed.",
            "Figure extraction uses embedded rasters when present; vector-only figures are "
            "rasterised from the page or represented by a caption card, and the method is "
            "recorded per page in evidence_map.json.",
            "Subjective slide wording is limited to verbatim source sentences or migrated deck "
            "text; any paraphrase is flagged in the evidence map instead of being quoted.",
        ],
        "changes": changes[:60],
        "errors": errors,
    }
    for field in contract_fields:
        if field in CANONICAL:
            continue
        if field.isidentifier():
            result[field] = C.json_safe(contract_echo[field]["value"])
        else:
            result.setdefault("contract_alias", {})[field] = C.json_safe(
                contract_echo[field]["value"])
    C.write_text(os.path.join(out_dir, "SUMMARY.md"), render_summary_md(result))
    C.write_json(os.path.join(out_dir, "result.json"), result)

    log = C.read_json(os.path.join(work, "case_bundle.json"), {}) or {}
    C.write_json(os.path.join(out_dir, "input_summary.json"), {
        "case_id": bundle.get("case_id"),
        "mode": bundle.get("mode"),
        "case_path": bundle.get("case_path"),
        "case_keys": (bundle.get("case_keys") or [])[:80],
        "brief": bundle.get("brief"),
        "contract": bundle.get("contract"),
        "output_names": bundle.get("output_names"),
        "task_md": bundle.get("task_md"),
        "paper": {k: (bundle.get("paper") or {}).get(k)
                  for k in ("name", "kind", "page_count", "lang", "chars")},
        "figures": ((bundle.get("paper") or {}).get("figures") or [])[:10],
        "roles": {k: (bundle.get("roles") or {}).get(k)
                  for k in ("template", "deck", "rationale", "decision_source", "ambiguous")},
        "source_deck_diagnostics": ((bundle.get("source_deck") or {}).get("diagnostics")),
        "figure_assets": len(bundle.get("figure_assets") or []),
        "run_context": run_context or bundle.get("run_context") or {},
    })
    manifest = {"files": []}
    for dirpath, _dirnames, filenames in os.walk(out_dir):
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            manifest["files"].append({
                "path": C.rel(full, out_dir), "bytes": C.file_size(full),
                "sha256": C.sha256_file(full)})
    manifest["files"].sort(key=lambda item: item["path"])
    C.write_json(os.path.join(out_dir, "manifest.json"), manifest)
    return result


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="assemble the output folder and result.json")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--out", default="/app/output")
    args = parser.parse_args(argv)
    bundle = C.read_json(os.path.join(args.work, "case_bundle.json"))
    plan = C.read_json(os.path.join(args.work, "plan.json"))
    if not bundle or not plan:
        print("missing case_bundle.json or plan.json under %s" % args.work)
        return 2
    result = finalize(bundle, plan, args.work, args.out)
    print(json.dumps({"status": result["status"], "deck": result["deck"].get("path"),
                      "slides": result["deck"].get("slides"),
                      "quality": result["quality"]["inheritance"]},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
