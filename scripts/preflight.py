#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pre-submission gate for the skill package (stdlib first, PyYAML when available).

Checks, in order:

1. ``SKILL.md`` frontmatter really parses as YAML and has non-empty string
   ``name`` and ``description`` - the exact thing the DeepSeek Harness skill
   loader validates; a broken frontmatter makes the loader ignore the skill;
2. package limits: <=50 text files, <=500 KB each, <=2 MB total, no symlinks,
   no ``__pycache__``/``.pyc``, no binary files, no credential-looking strings;
3. entry points: ``scripts/run_case.py`` exists, adds its own directory to
   ``sys.path``, compiles, and answers ``--help`` from an unrelated CWD;
4. declared Python requirements exist (``requirements.txt``);
5. optional: ``--smoke`` runs ``selftest.py`` (slow, needs LibreOffice for full
   marks).

    python3 scripts/preflight.py --dir /skills/weekly-skill --expect-skill academic-deck-adapter

Exit code 0 only when every hard check passes.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile

TEXT_EXT = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".csv", ".tex", ".html", ".rst"}
FORBIDDEN_EXT = {".pptx", ".ppt", ".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg", ".gif",
                 ".zip", ".pyc", ".so", ".dll", ".exe"}
SECRET_PATTERNS = (r"ghp_[A-Za-z0-9]{20,}", r"github_pat_[A-Za-z0-9_]{20,}",
                   r"asp_[A-Za-z0-9]{20,}", r"sk-[A-Za-z0-9]{20,}")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _yaml_load(text: str, yaml_path: str | None):
    if yaml_path:
        sys.path.insert(0, yaml_path)
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text), "PyYAML"
    except Exception as exc:
        return None, "unavailable: %s" % exc


def _frontmatter(text: str):
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    return parts[1]


def check_frontmatter(root: str, expect: str | None, yaml_path: str | None) -> dict:
    rows = []
    path = os.path.join(root, "SKILL.md")
    result = {"ok": False, "path": path, "checks": rows}
    if not os.path.isfile(path):
        rows.append({"check": "SKILL.md exists", "ok": False, "detail": "missing"})
        return result
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        text = handle.read().lstrip("\ufeff")
    rows.append({"check": "SKILL.md exists", "ok": True, "detail": path})
    fm = _frontmatter(text)
    if fm is None:
        rows.append({"check": "frontmatter delimited by ---", "ok": False,
                     "detail": "no leading --- block"})
        return result
    rows.append({"check": "frontmatter delimited by ---", "ok": True, "detail": ""})
    data, engine = _yaml_load(fm, yaml_path)
    result["yaml_parser"] = engine
    if data is None:
        rows.append({"check": "frontmatter parses as YAML", "ok": False,
                     "detail": "PyYAML unavailable or parse failed (%s)" % engine})
        return result
    rows.append({"check": "frontmatter parses as YAML", "ok": True, "detail": engine})
    if not isinstance(data, dict):
        rows.append({"check": "frontmatter is a mapping", "ok": False,
                     "detail": type(data).__name__})
        return result
    rows.append({"check": "frontmatter is a mapping", "ok": True, "detail": ""})
    name = data.get("name")
    desc = data.get("description")
    rows.append({"check": "name is non-empty string",
                 "ok": isinstance(name, str) and bool(name.strip()),
                 "detail": repr(name)})
    rows.append({"check": "description is non-empty string",
                 "ok": isinstance(desc, str) and bool(desc.strip()),
                 "detail": "len=%d" % len(desc) if isinstance(desc, str) else repr(desc)})
    rows.append({"check": "name character set",
                 "ok": isinstance(name, str) and bool(SKILL_NAME_RE.match(name)),
                 "detail": repr(name)})
    if expect:
        rows.append({"check": "name matches expected",
                     "ok": name == expect, "detail": "%r vs %r" % (name, expect)})
    result["name"] = name
    result["description_chars"] = len(desc) if isinstance(desc, str) else None
    result["ok"] = all(row["ok"] for row in rows)
    return result


def check_package(root: str, max_files: int, max_file_kb: int, max_total_mb: float) -> dict:
    rows, files, total = [], [], 0
    bad_links, bad_ext, bad_secret, pycache = [], [], [], []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(dirnames)
        if "__pycache__" in dirnames:
            pycache.append(os.path.join(dirpath, "__pycache__"))
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace("\\", "/")
            if os.path.islink(full):
                bad_links.append(rel)
            ext = os.path.splitext(name)[1].lower()
            if ext in FORBIDDEN_EXT:
                bad_ext.append(rel)
            size = os.path.getsize(full)
            total += size
            files.append((rel, size))
            if size > max_file_kb * 1024:
                rows.append({"check": "file size %s" % rel, "ok": False,
                             "detail": "%d bytes > %d KB" % (size, max_file_kb)})
            if ext in TEXT_EXT or ext == "":
                try:
                    content = open(full, "r", encoding="utf-8", errors="replace").read()
                except OSError:
                    content = ""
                for pattern in SECRET_PATTERNS:
                    if re.search(pattern, content):
                        bad_secret.append((rel, pattern))
    rows.append({"check": "file count <= %d" % max_files, "ok": len(files) <= max_files,
                 "detail": "%d files" % len(files)})
    rows.append({"check": "total size <= %.1f MB" % max_total_mb,
                 "ok": total <= max_total_mb * 1024 * 1024,
                 "detail": "%d bytes" % total})
    rows.append({"check": "no symlinks", "ok": not bad_links, "detail": bad_links[:8]})
    rows.append({"check": "no binary documents in package", "ok": not bad_ext,
                 "detail": bad_ext[:8]})
    rows.append({"check": "no __pycache__/.pyc", "ok": not pycache and
                 not [rel for rel, _ in files if rel.endswith(".pyc")],
                 "detail": pycache[:4]})
    rows.append({"check": "no credential-looking strings", "ok": not bad_secret,
                 "detail": bad_secret[:4]})
    return {"ok": all(row["ok"] for row in rows), "checks": rows,
            "files": len(files), "bytes": total}


def check_entry(root: str) -> dict:
    rows = []
    entry = os.path.join(root, "scripts", "run_case.py")
    rows.append({"check": "scripts/run_case.py exists", "ok": os.path.isfile(entry),
                 "detail": entry})
    py_files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in sorted(filenames):
            if name.endswith(".py"):
                py_files.append(os.path.join(dirpath, name))
    syntax_errors = []
    for path in py_files:
        try:
            ast.parse(open(path, "r", encoding="utf-8").read(), filename=path)
        except SyntaxError as exc:
            syntax_errors.append("%s:%s %s" % (os.path.relpath(path, root), exc.lineno, exc.msg))
    rows.append({"check": "all python files compile", "ok": not syntax_errors,
                 "detail": syntax_errors[:5]})
    if os.path.isfile(entry):
        text = open(entry, "r", encoding="utf-8", errors="replace").read()
        rows.append({"check": "entry script bootstraps sys.path",
                     "ok": "sys.path.insert" in text,
                     "detail": "adds its own directory before sibling imports"})
        with tempfile.TemporaryDirectory(prefix="preflight_") as temp:
            try:
                env = dict(os.environ)
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run([sys.executable, entry, "--help"],
                                      cwd=temp, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, timeout=90, env=env)
                rows.append({"check": "entry answers --help from an unrelated CWD",
                             "ok": proc.returncode == 0 and b"usage" in proc.stdout.lower(),
                             "detail": "rc=%d" % proc.returncode})
            except Exception as exc:
                rows.append({"check": "entry answers --help from an unrelated CWD",
                             "ok": False, "detail": str(exc)[:160]})
    req = os.path.join(root, "requirements.txt")
    if os.path.isfile(req):
        content = open(req, "r", encoding="utf-8", errors="replace").read().lower()
        rows.append({"check": "requirements.txt declares python-pptx and Pillow",
                     "ok": "python-pptx" in content and "pillow" in content,
                     "detail": "requirements.txt"})
    else:
        rows.append({"check": "requirements.txt exists", "ok": False,
                     "detail": "missing"})
    return {"ok": all(row["ok"] for row in rows), "checks": rows}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="validate the skill package before submission")
    parser.add_argument("--dir", default=None, help="package root (default: parent of this script)")
    parser.add_argument("--expect-skill", default=None)
    parser.add_argument("--yaml-path", default=None,
                        help="extra sys.path entry that provides PyYAML (e.g. a vendored dir)")
    parser.add_argument("--max-files", type=int, default=50)
    parser.add_argument("--max-file-kb", type=int, default=500)
    parser.add_argument("--max-total-mb", type=float, default=2.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = os.path.abspath(args.dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    fm = check_frontmatter(root, args.expect_skill, args.yaml_path)
    pkg = check_package(root, args.max_files, args.max_file_kb, args.max_total_mb)
    entry = check_entry(root)
    report = {"root": root, "frontmatter": fm, "package": pkg, "entry": entry,
              "ok": fm["ok"] and pkg["ok"] and entry["ok"]}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for section, data in (("frontmatter", fm), ("package", pkg), ("entry", entry)):
            print("[%s] %s" % (section, "PASS" if data["ok"] else "FAIL"))
            for row in data["checks"]:
                print("  %s %-46s %s" % ("ok" if row["ok"] else "XX", row["check"],
                                         str(row.get("detail", ""))[:120]))
        print("RESULT:", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
