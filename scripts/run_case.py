#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command pipeline: case.json -> editable deck -> evidence map -> result.json.

    python3 /skills/weekly-skill/scripts/run_case.py \
        --case /input/case.json --work /app/work --out /app/output

Design rules:

* the script resolves its own module directory, so the current working directory
  never matters;
* every stage is wrapped, and a fatal failure still leaves a valid ``result.json``
  written by a stdlib-only emergency writer;
* missing source material (no paper and no starting deck and no supplied plan)
  ends as ``failed`` with a concrete ``next_action`` - never an empty deck that
  pretends to be a result.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import sys
import time
import traceback

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

try:
    import common as C
except Exception as _exc:                                       # pragma: no cover
    C = None
    _COMMON_IMPORT_ERROR = _exc
else:
    _COMMON_IMPORT_ERROR = None


# --------------------------------------------------------------------------- #
# environment + emergency result
# --------------------------------------------------------------------------- #


def dependency_report() -> dict:
    report = {}
    for module, required in (("pptx", True), ("PIL", True), ("pypdf", False),
                             ("yaml", False), ("lxml", False)):
        entry = {"required": required, "available": False, "version": None}
        try:
            spec = importlib.util.find_spec(module)
            entry["available"] = spec is not None
            if spec is not None:
                loaded = __import__(module)
                entry["version"] = str(getattr(loaded, "__version__", "")) or None
        except Exception as exc:                                # pragma: no cover
            entry["error"] = "%s: %s" % (type(exc).__name__, exc)
        report[module] = entry
    return report


def run_context(case_path: str, work: str, out_dir: str) -> dict:
    import shutil

    deps = dependency_report()
    return {
        "entry_script": os.path.abspath(__file__),
        "cwd": os.getcwd(),
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "case_path": os.path.abspath(case_path),
        "work": os.path.abspath(work),
        "out": os.path.abspath(out_dir),
        "dependencies": deps,
        "missing_required": sorted(name for name, item in deps.items()
                                   if item["required"] and not item["available"]),
        "tools": {"soffice": shutil.which("soffice") is not None,
                  "pdftoppm": shutil.which("pdftoppm") is not None,
                  "pdftotext": shutil.which("pdftotext") is not None},
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime()),
    }


def _case_id_from(case_path: str) -> str:
    try:
        with open(case_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        for key in ("case_id", "caseId", "id"):
            if isinstance(data.get(key), str) and data[key].strip():
                return data[key].strip()
    except Exception:
        pass
    return os.path.splitext(os.path.basename(case_path))[0] or "unknown"


def write_emergency_result(out_dir: str, case_path: str, work: str,
                           stage: str, error: str, next_action=None) -> dict:
    """Write a minimal, valid result.json using only the standard library."""
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    payload = {
        "schema": "academic-deck-adapter/result/v1",
        "case_id": _case_id_from(case_path),
        "run_id": "emergency-%d" % int(time.time()),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime()),
        "status": "failed",
        "summary": "run failed at stage %s; no deck was produced" % stage,
        "deck": {"path": None, "exists": False, "slides": None},
        "quality": {},
        "evidence": {},
        "contract": {"requested_fields": [], "satisfied_fields": [], "unmapped_fields": []},
        "contract_echo": {},
        "artifacts": [],
        "uncertainty": ["emergency result: the pipeline could not complete"],
        "next_action": list(next_action or []),
        "limitations": [],
        "changes": [],
        "errors": [{"stage": stage, "error": error,
                    "traceback": traceback.format_exc()[-2000:] if error else ""}],
    }
    path = os.path.join(out_dir, "result.json")
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
            handle.write("\n")
    except OSError:
        pass
    return payload


# --------------------------------------------------------------------------- #
# stage helper
# --------------------------------------------------------------------------- #


def _stage(name: str, fn, log, errors: list):
    started = time.time()
    try:
        value = fn()
        if log is not None:
            log.add("stage.ok", stage=name, seconds=round(time.time() - started, 2))
        return value
    except Exception as exc:
        elapsed = round(time.time() - started, 2)
        errors.append({"stage": name, "error": "%s: %s" % (type(exc).__name__, exc),
                       "traceback": traceback.format_exc()[-2000:]})
        if log is not None:
            log.add("stage.error", stage=name, seconds=elapsed,
                    error="%s: %s" % (type(exc).__name__, exc))
        return None


# --------------------------------------------------------------------------- #
# pipeline
# --------------------------------------------------------------------------- #


def run(case_path: str, work: str, out_dir: str, plan_path: str | None = None,
        strict: bool = False, render: bool = True, min_body_pt: float = 14.0,
        cjk_fallback: str | None = None) -> dict:
    if C is None:                                              # pragma: no cover
        return write_emergency_result(
            out_dir, case_path, work, "import",
            "cannot import common.py: %s" % _COMMON_IMPORT_ERROR,
            ["skill files are incomplete: keep scripts/common.py next to run_case.py"])

    C.ensure_dir(work)
    C.ensure_dir(out_dir)
    log = C.RunLog(os.path.join(work, "run_log.jsonl"), reset=True)
    errors: list = []
    context = run_context(case_path, work, out_dir)
    log.add("run.start", case=os.path.abspath(case_path), work=os.path.abspath(work),
            out=os.path.abspath(out_dir), strict=strict, render=render,
            entry=context["entry_script"], cwd=context["cwd"],
            python=context["python"], missing_required=context["missing_required"])

    missing_required = context["missing_required"]
    if missing_required:
        action = ['install the missing Python packages: '
                  '"$PY" -m pip install -r "%s/requirements.txt"' % SCRIPT_DIR]
        result = write_emergency_result(
            out_dir, case_path, work, "environment",
            "missing required Python packages: %s" % ", ".join(missing_required), action)
        result["run_context"] = context
        result["errors"][-1]["traceback"] = ""
        C.write_json(os.path.join(out_dir, "result.json"), result)
        log.add("run.abort", reason="missing_packages", missing=missing_required)
        return result

    try:
        import ingest
        import autoplan
        import plan_lint
        import deck_build
        import render_check
        import finalize
    except Exception as exc:
        action = ["skill files are incomplete; re-install the skill directory as a whole",
                  "python3 -m pip install -r %s/requirements.txt" % SCRIPT_DIR]
        result = write_emergency_result(out_dir, case_path, work, "import",
                                        "%s: %s" % (type(exc).__name__, exc), action)
        result["run_context"] = context
        C.write_json(os.path.join(out_dir, "result.json"), result)
        log.add("run.abort", reason="import_error",
                error="%s: %s" % (type(exc).__name__, exc))
        return result

    bundle = _stage("ingest", lambda: ingest.build_bundle(case_path, work), log, errors)
    if not bundle:
        bundle = {"case_id": _case_id_from(case_path), "case_path": os.path.abspath(case_path),
                  "mode": "build", "brief": {}, "contract": {"fields": {}},
                  "output_names": {"deck": "deck.pptx", "pdf": "deck.pdf"},
                  "paper": {}, "roles": {}, "figure_assets": [], "found": {}}
        C.write_json(os.path.join(work, "case_bundle.json"), bundle)
    bundle["run_context"] = context
    C.write_json(os.path.join(work, "case_bundle.json"), bundle)

    # Evidence digest: makes the paper's evidence and constraints addressable
    # before any page is planned (and lets an agent author a claim-first plan).
    _stage("digest", lambda: autoplan.write_digest(bundle, work), log, errors)

    plan = None
    if plan_path and os.path.isfile(plan_path):
        plan = _stage("plan.load", lambda: C.read_json(plan_path), log, errors)
        if plan:
            log.add("plan.external", path=os.path.abspath(plan_path),
                    slides=len(plan.get("slides") or []))
            from pptx_io import read_source_deck

            if (bundle.get("roles") or {}).get("deck"):
                deck = _stage("deck.read",
                              lambda: read_source_deck(bundle["roles"]["deck"], work, log),
                              log, errors)
                if deck:
                    bundle["source_deck"] = deck
    if not plan:
        plan = _stage("autoplan", lambda: autoplan.draft_plan(bundle, work), log, errors)
    if not plan:
        plan = {"schema": "deck_plan/v1", "case_id": bundle.get("case_id"),
                "meta": {"title": bundle.get("case_id"), "language": "en"},
                "slides": []}

    # ---- honest failure: without source material there is nothing to derive ----
    paper_ok = bool((bundle.get("paper") or {}).get("pages"))
    deck_ok = bool((bundle.get("roles") or {}).get("deck"))
    deck_payload = bundle.get("source_deck") or {}
    content_slides = [
        spec for spec in (plan.get("slides") or [])
        if spec.get("role") != "title"
        and (spec.get("bullets") or spec.get("figure") or spec.get("table")
             or spec.get("columns"))
    ]
    fatal = None
    if not paper_ok and not deck_ok and not content_slides:
        fatal = ("no source material found: the case has no readable paper and no "
                 "starting deck, and no external plan was supplied")
    if not (plan.get("slides") or []):
        fatal = fatal or "the page plan is empty after drafting"

    if fatal:
        log.add("run.fatal", reason=fatal)
        action = [
            "check /input/case.json and /input/task.md for the paper/template paths",
            "ensure the paper (PDF/DOCX/TeX/Markdown) or the starting deck is readable",
            "if the paper is a scanned PDF, install poppler + tesseract (OCR fallback) "
            "or supply a text-based copy",
            "re-run: \"$PY\" \"%s/run_case.py\" --case /input/case.json "
            "--work /app/work --out /app/output" % SCRIPT_DIR,
        ]
        result = finalize.finalize(
            bundle, plan, work, out_dir, build_report={}, render_report={},
            lint_report={}, errors=errors, status="failed", next_action=action,
            run_context=context)
        log.add("run.end", status=result.get("status"), errors=len(errors), fatal=fatal)
        return result

    linted = _stage("plan_lint", lambda: plan_lint.lint_plan(plan, bundle, strict=strict),
                    log, errors)
    if linted:
        plan = linted["plan"]
        C.write_json(os.path.join(work, "plan.json"), plan)
        C.write_json(os.path.join(work, "lint_report.json"), linted["report"])
    else:
        linted = {"report": {}}

    if strict and (linted.get("report") or {}).get("errors"):
        lint_errors = (linted.get("report") or {}).get("errors") or []
        log.add("run.strict_blocked", errors=lint_errors[:8])
        message = ("strict plan gate rejected the plan; /app/output was left unchanged. "
                   "Fix /app/work/plan.json using /app/work/lint_report.json and re-run, "
                   "or keep the step-1 baseline.")
        return {"status": "blocked", "case_id": bundle.get("case_id"),
                "message": message, "errors": lint_errors,
                "next_action": ["read /app/work/lint_report.json",
                                "fix or drop unverified bullets/quotes/claims in /app/work/plan.json",
                                "re-run with --plan /app/work/plan.json --strict, or keep the baseline"],
                "lint_report": os.path.join(work, "lint_report.json")}

    built = _stage("build", lambda: deck_build.build_deck(
        bundle, plan, work, {"min_body_pt": min_body_pt,
                             "cjk_fallback": cjk_fallback or default_cjk_font()}), log, errors)

    rendered = None
    if render and built:
        rendered = _stage("render", lambda: render_check.check(
            built["deck"], work, C.RunLog(os.path.join(work, "render_log.jsonl"))), log, errors)

    try:
        result = finalize.finalize(bundle, plan, work, out_dir,
                                   build_report=(built or {}).get("audit"),
                                   render_report=rendered,
                                   lint_report=(linted or {}).get("report"),
                                   errors=errors, run_context=context)
    except Exception as exc:
        log.add("run.abort", reason="finalize_error",
                error="%s: %s" % (type(exc).__name__, exc))
        result = write_emergency_result(
            out_dir, case_path, work, "finalize",
            "%s: %s" % (type(exc).__name__, exc),
            ["read /app/work/run_log.jsonl for the failing stage",
             "re-run with --no-render to isolate export problems"])
    log.add("run.end", status=result.get("status"), errors=len(errors))
    return result


def default_cjk_font() -> str:
    if os.name == "nt":
        return "Microsoft YaHei"
    if C is not None:
        for candidate in ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei"):
            if C.find_font_file(candidate):
                return candidate
    return "Noto Sans CJK SC"


def main(argv=None) -> int:
    if C is not None:
        C.utf8_stdout()
    parser = argparse.ArgumentParser(
        description="academic-deck-adapter: paper + template -> editable deck + evidence map")
    parser.add_argument("--case", default="/input/case.json", help="case.json for this case")
    parser.add_argument("--work", default="/app/work", help="scratch directory")
    parser.add_argument("--out", default="/app/output", help="final artefacts directory")
    parser.add_argument("--plan", default=None, help="use this page plan instead of the draft")
    parser.add_argument("--strict", action="store_true",
                        help="block the build when quotes or migrated content fail verification")
    parser.add_argument("--no-render", action="store_true", help="skip LibreOffice/poppler checks")
    parser.add_argument("--min-body-pt", type=float, default=14.0,
                        help="legibility floor for body text (default 14)")
    parser.add_argument("--cjk-fallback", default=None,
                        help="East-Asian typeface when the template theme declares none")
    args = parser.parse_args(argv)
    try:
        result = run(args.case, args.work, args.out, plan_path=args.plan, strict=args.strict,
                     render=not args.no_render, min_body_pt=args.min_body_pt,
                     cjk_fallback=args.cjk_fallback)
    except Exception as exc:                                   # pragma: no cover
        result = write_emergency_result(
            args.out, args.case, args.work, "main",
            "%s: %s" % (type(exc).__name__, exc),
            ["read /app/work/run_log.jsonl", "re-run with --no-render if the renderer is missing"])
    summary = {
        "status": result.get("status"),
        "case_id": result.get("case_id"),
        "deck": (result.get("deck") or {}).get("path"),
        "slides": (result.get("deck") or {}).get("slides"),
        "render": ((result.get("quality") or {}).get("rendering") or {}).get("status"),
        "errors": [item.get("stage") or item.get("code")
                   for item in (result.get("errors") or [])],
        "message": result.get("message"),
        "next_action": result.get("next_action"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if result.get("status") in ("ok", "partial") else 1


if __name__ == "__main__":
    raise SystemExit(main())
