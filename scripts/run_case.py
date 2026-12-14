#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command pipeline: case.json -> editable deck -> evidence map -> result.json.

    python scripts/run_case.py --case /input/case.json --work /app/work --out /app/output

Every stage is wrapped: a failure in one stage is recorded and the run still
produces the best artefact it can plus an honest result.json. That is deliberate
- a partial deliverable with a clear limit beats a clean crash.
"""

from __future__ import annotations

import argparse
import json
import os
import time
import traceback

import common as C


def _stage(name: str, fn, log, errors: list):
    started = time.time()
    try:
        value = fn()
        log.add("stage.ok", stage=name, seconds=round(time.time() - started, 2))
        return value
    except Exception as exc:
        elapsed = round(time.time() - started, 2)
        errors.append({"stage": name, "error": "%s: %s" % (type(exc).__name__, exc),
                       "traceback": traceback.format_exc()[-2000:]})
        log.add("stage.error", stage=name, seconds=elapsed,
                error="%s: %s" % (type(exc).__name__, exc))
        return None


def run(case_path: str, work: str, out_dir: str, plan_path: str | None = None,
        strict: bool = False, render: bool = True, min_body_pt: float = 14.0,
        cjk_fallback: str | None = None) -> dict:
    C.ensure_dir(work)
    C.ensure_dir(out_dir)
    log = C.RunLog(os.path.join(work, "run_log.jsonl"))
    errors = []
    log.add("run.start", case=os.path.abspath(case_path), work=os.path.abspath(work),
            out=os.path.abspath(out_dir), strict=strict, render=render)

    import ingest
    import autoplan
    import plan_lint
    import deck_build
    import render_check
    import finalize

    bundle = _stage("ingest", lambda: ingest.build_bundle(case_path, work), log, errors)
    if not bundle:
        bundle = {"case_id": os.path.splitext(os.path.basename(case_path))[0],
                  "mode": "build", "brief": {}, "contract": {"fields": {}},
                  "output_names": {"deck": "deck.pptx", "pdf": "deck.pdf"},
                  "paper": {}, "roles": {}, "figure_assets": []}
        C.write_json(os.path.join(work, "case_bundle.json"), bundle)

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

    linted = _stage("plan_lint", lambda: plan_lint.lint_plan(plan, bundle, strict=strict),
                    log, errors)
    if linted:
        plan = linted["plan"]
        C.write_json(os.path.join(work, "plan.json"), plan)
        C.write_json(os.path.join(work, "lint_report.json"), linted["report"])
    else:
        linted = {"report": {}}

    built = _stage("build", lambda: deck_build.build_deck(
        bundle, plan, work, {"min_body_pt": min_body_pt,
                             "cjk_fallback": cjk_fallback or default_cjk_font()}), log, errors)

    rendered = None
    if render and built:
        rendered = _stage("render", lambda: render_check.check(
            built["deck"], work, C.RunLog(os.path.join(work, "render_log.jsonl"))), log, errors)

    result = finalize.finalize(bundle, plan, work, out_dir,
                               build_report=(built or {}).get("audit"),
                               render_report=rendered,
                               lint_report=(linted or {}).get("report"),
                               errors=errors)
    log.add("run.end", status=result.get("status"), errors=len(errors))
    return result


def default_cjk_font() -> str:
    if os.name == "nt":
        return "Microsoft YaHei"
    for candidate in ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei"):
        if C.find_font_file(candidate):
            return candidate
    return "Noto Sans CJK SC"


def main(argv=None) -> int:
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
    result = run(args.case, args.work, args.out, plan_path=args.plan, strict=args.strict,
                 render=not args.no_render, min_body_pt=args.min_body_pt,
                 cjk_fallback=args.cjk_fallback)
    summary = {
        "status": result.get("status"),
        "case_id": result.get("case_id"),
        "deck": result.get("deck", {}).get("path"),
        "slides": result.get("deck", {}).get("slides"),
        "render": result.get("quality", {}).get("rendering", {}).get("status"),
        "errors": [item.get("stage") for item in result.get("errors") or []],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if result.get("status") in ("ok", "partial") else 1


def json_dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    raise SystemExit(main())
