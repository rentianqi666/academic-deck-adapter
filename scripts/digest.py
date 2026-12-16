#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 1b - evidence digest.

Builds a compact, evidence-only index of the case (paper sentences with page and
section, numbers, figures, tables, template layouts, brief, contract fields and
a migrated deck outline) so an agent can write a claim-first plan without
inventing anything. The digest is a working file; it never replaces the plan.

Usage:
    python3 digest.py --case /input/case.json --work /app/work
    python3 digest.py --case /input/case.json --work /app/work --suggest-plan
"""

from __future__ import annotations

import argparse
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import common as C  # noqa: E402
import autoplan  # noqa: E402


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="write the evidence digest for a case")
    parser.add_argument("--case", default="/input/case.json", help="path to case.json")
    parser.add_argument("--work", default="/app/work", help="work directory")
    parser.add_argument("--refresh", action="store_true",
                        help="re-run ingest instead of reusing case_bundle.json")
    parser.add_argument("--suggest-plan", action="store_true",
                        help="also draft plan.json from the digest (deterministic claim-first)")
    args = parser.parse_args(argv)
    try:
        import ingest
    except Exception as exc:  # pragma: no cover
        print("cannot import ingest: %s" % exc)
        return 2
    bundle = None
    if not args.refresh:
        bundle = C.read_json(os.path.join(args.work, "case_bundle.json"))
    if not bundle:
        try:
            bundle = ingest.build_bundle(args.case, args.work)
        except Exception as exc:
            print("ingest failed: %s: %s" % (type(exc).__name__, exc))
            return 2
    try:
        data = autoplan.write_digest(bundle, args.work)
    except Exception as exc:
        print("digest failed: %s: %s" % (type(exc).__name__, exc))
        return 2
    if args.suggest_plan:
        try:
            autoplan.draft_plan(bundle, args.work)
        except Exception as exc:
            print("draft plan failed: %s: %s" % (type(exc).__name__, exc))
    print("digest: %s" % os.path.join(args.work, "digest.json"))
    print("  paper: %s | evidence=%d numbers=%d figures=%d tables=%d" % (
        (data.get("paper") or {}).get("name"), len(data.get("evidence") or []),
        len(data.get("numbers") or []), len(data.get("figures") or []),
        len(data.get("tables") or [])))
    print("  template layouts: %s | source deck slides: %s" % (
        len(((data.get("template") or {}).get("layouts") or [])) or "n/a",
        (data.get("source_deck") or {}).get("slide_count") or "n/a"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
