#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 1 - resolve the case, read the paper, index evidence.

The grader's case.json schema is not published, so this stage is deliberately
tolerant: it flattens whatever JSON it is given, resolves every file reference
against the plausible roots, classifies the artefacts by name *and* by content,
and only then decides the run mode.

Output: <work>/case_bundle.json
"""

from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import tempfile

import common as C

TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".tex", ".html", ".htm", ".csv", ".json"}
DOC_EXT = {".pdf", ".docx"}
SLIDE_EXT = {".pptx", ".pptm"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}

HEADING_NAMES = (
    "abstract", "introduction", "background", "related work", "motivation",
    "methods", "method", "materials and methods", "methodology", "approach",
    "experiments", "experimental setup", "evaluation", "results", "findings",
    "analysis", "discussion", "conclusion", "conclusions", "limitations",
    "future work", "references", "acknowledgements", "acknowledgments",
    "supplementary", "appendix", "摘要", "引言", "背景", "方法", "实验", "结果",
    "讨论", "结论", "局限", "参考文献", "致谢",
)

CAPTION_RE = re.compile(
    r"^\s*(?:(?:fig(?:ure)?s?\.?)|(?:图))\s*([0-9]{1,2}|[sS][0-9]{1,2})\s*[:：.．|\-–—]?\s*(.*)$",
    re.IGNORECASE,
)
TABLE_RE = re.compile(
    r"^\s*(?:(?:tables?)|(?:表))\s*([0-9]{1,2}|[sS][0-9]{1,2})\s*[:：.．|\-–—]?\s*(.*)$",
    re.IGNORECASE,
)
HEADING_RE = re.compile(r"^\s*((?:\d{1,2})(?:\.\d{1,2}){0,2})\.?\s+(\S.{1,80})$")
HEADING_BAD_CHARS = ("\u3002", "\uff0c", "\uff1b", ";", "\u3001", "\uff1a", "\uff01", "\uff1f")
NUM_HEADING_RE = re.compile(r"^\s*((?:\d{1,2})(?:\.\d{1,2}){0,2})\.?\s+(\S.{2,80})$")
REF_RE = re.compile(
    r"\b(?:fig(?:ure)?s?\.?|table|tab\.?)\s*([0-9]{1,2}|[sS][0-9]{1,2})\b", re.IGNORECASE
)
CJK_REF_RE = re.compile(r"(图|表)\s*([0-9]{1,2})")


# --------------------------------------------------------------------------- #
# case resolution
# --------------------------------------------------------------------------- #


def flatten(obj, prefix="", out=None, depth=0):
    """Flatten nested JSON into {dotted_key: value} for tolerant lookup."""
    if out is None:
        out = {}
    if depth > 8:
        return out
    if isinstance(obj, dict):
        for key, value in obj.items():
            flatten(value, "%s.%s" % (prefix, key) if prefix else str(key), out, depth + 1)
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            flatten(value, "%s[%d]" % (prefix, index), out, depth + 1)
    else:
        out[prefix] = obj
    return out


def pick(flat, keys, default=None):
    """First flattened value whose leaf key matches one of `keys` (case-insens.)."""
    wanted = [k.lower() for k in keys]
    for dotted, value in flat.items():
        leaf = re.split(r"[.\[]", dotted)[-1].strip("]").lower()
        if leaf in wanted:
            return value
    return default


def candidate_roots(case_path: str) -> list:
    base = os.path.dirname(os.path.abspath(case_path))
    roots = [base, os.path.dirname(base), os.getcwd()]
    for extra in ("/input", "/app/work", "/app/input", "/app", "/data", "/mnt/data", "/workspace"):
        roots.append(extra)
    seen, unique = set(), []
    for root in roots:
        if root and root not in seen and os.path.isdir(root):
            seen.add(root)
            unique.append(root)
    return unique


def resolve_file(ref: str, roots: list) -> str | None:
    if not isinstance(ref, str) or not ref.strip():
        return None
    raw = ref.strip().strip("'\"")
    if raw.lower().startswith("file://"):
        raw = raw[7:]
    if os.path.isabs(raw) and os.path.isfile(raw):
        return os.path.abspath(raw)
    for root in roots:
        path = os.path.abspath(os.path.join(root, raw))
        if os.path.isfile(path):
            return path
    base = os.path.basename(raw)
    for root in roots:
        for dirpath, _dirnames, filenames in os.walk(root):
            if dirpath.count(os.sep) - root.count(os.sep) > 4:
                _dirnames[:] = []
                continue
            if base in filenames:
                return os.path.join(dirpath, base)
    return None


def collect_strings(obj, out=None, depth=0):
    if out is None:
        out = []
    if depth > 8:
        return out
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            collect_strings(value, out, depth + 1)
    elif isinstance(obj, list):
        for value in obj:
            collect_strings(value, out, depth + 1)
    return out


def classify_pptx(path: str) -> dict:
    """Peek inside a pptx: slide count, real text volume, layout wealth."""
    info = {"path": path, "name": os.path.basename(path), "slides": 0, "text_chars": 0,
            "layouts": 0, "pictures": 0, "titles": [], "ok": False, "error": None}
    try:
        from pptx import Presentation  # type: ignore

        prs = Presentation(path)
        info["slides"] = len(prs.slides)
        masters = list(prs.slide_masters)
        info["layouts"] = sum(len(m.slide_layouts) for m in masters)
        for slide in prs.slides:
            chars, title = 0, ""
            for shape in slide.shapes:
                if shape.has_text_frame:
                    text = shape.text_frame.text or ""
                    chars += len(text.strip())
                    if not title and text.strip():
                        title = text.strip().split("\n")[0][:90]
                if getattr(shape, "shape_type", None) is not None and str(
                    getattr(shape, "shape_type", "")
                ).startswith("PICTURE"):
                    info["pictures"] += 1
            info["text_chars"] += chars
            info["titles"].append(title)
        info["ok"] = True
    except Exception as exc:                                    # pragma: no cover
        info["error"] = "%s: %s" % (type(exc).__name__, exc)
    return info


def _explicit_pptx_refs(flat: dict, roots: list) -> dict:
    """Pptx paths named by explicit case fields (template / deck / starting_deck ...)."""
    found = {"template": [], "deck": []}
    for dotted, value in flat.items():
        if not isinstance(value, str) or dotted.startswith("__"):
            continue
        low = dotted.lower()
        if any(word in low for word in ("template", "母版", "模板", "theme")):
            bucket = "template"
        elif any(word in low for word in ("deck", "starting", "start", "source_deck",
                                          "existing", "旧稿", "演示", "起始")):
            bucket = "deck"
        else:
            continue
        if not value.strip().lower().endswith((".pptx", ".pptm")):
            continue
        parsed = resolve_file(value, roots)
        if parsed and os.path.splitext(parsed)[1].lower() in SLIDE_EXT:
            found[bucket].append(os.path.abspath(parsed))
    return found


def _task_md_hints(task_text: str, roots: list) -> dict:
    """Pptx files mentioned in task.md, classified by the wording of their line."""
    hints = {"template": [], "deck": [], "mentioned": []}
    for line in (task_text or "").splitlines():
        low = line.lower()
        for match in re.finditer(r'([^\s`"\'()\[\]]+\.pptx)', line, re.IGNORECASE):
            resolved = resolve_file(match.group(1), roots)
            if not resolved:
                continue
            resolved = os.path.abspath(resolved)
            hints["mentioned"].append(resolved)
            if any(word in low for word in ("template", "模板", "母版")):
                hints["template"].append(resolved)
            elif any(word in low for word in ("deck", "starting", "start", "existing",
                                              "旧稿", "起始", "演示")):
                hints["deck"].append(resolved)
    return hints


def decide_roles(pptx_infos: list, flat: dict, roots=None, task_text: str = "") -> dict:
    """Decide which pptx is the template and which is the starting deck.

    Priority: explicit case field -> task.md mention -> filename hint -> content
    heuristics. The source of every decision is recorded; when two or more pptx
    files are plausible and only content heuristics separated them, the result is
    flagged ``ambiguous`` instead of pretending to be certain.
    """
    rationale: list = []
    sources: dict = {}
    if not pptx_infos:
        return {"template": None, "deck": None,
                "rationale": ["no pptx supplied; template will be generated"],
                "decision_source": {}, "ambiguous": False, "inventory": pptx_infos}

    roots = roots or []
    by_path = {info["path"]: info for info in pptx_infos}
    explicit = _explicit_pptx_refs(flat, roots)
    hints = _task_md_hints(task_text, roots) if task_text else {"template": [], "deck": []}

    def first_known(candidates):
        for path in candidates:
            if path in by_path:
                return path
        return None

    template_path = first_known(explicit["template"])
    if template_path:
        sources["template"] = "explicit case field"
    deck_path = first_known(explicit["deck"])
    if deck_path:
        sources["deck"] = "explicit case field"
    if not template_path:
        template_path = first_known(hints.get("template", []))
        if template_path:
            sources["template"] = "task.md mention"
    if not deck_path:
        deck_path = first_known(hints.get("deck", []))
        if deck_path:
            sources["deck"] = "task.md mention"
    if not template_path:
        for info in pptx_infos:
            if any(w in info["name"].lower()
                   for w in ("template", "master", "theme", "模板", "母版")):
                template_path = info["path"]
                sources["template"] = "filename hint"
                break
    if not deck_path:
        for info in pptx_infos:
            if any(w in info["name"].lower()
                   for w in ("deck", "slides", "start", "source", "稿", "演示")):
                deck_path = info["path"]
                sources["deck"] = "filename hint"
                break

    template = by_path.get(template_path) if template_path else None
    deck = by_path.get(deck_path) if deck_path else None

    if template and deck and template["path"] == deck["path"]:
        rationale.append("both roles matched the same file: keeping deck only "
                         "would lose content, so reflow-in-place is used")
        deck = None
        sources.pop("deck", None)

    if template is None and deck is not None:
        others = [i for i in pptx_infos if i["path"] != deck["path"]]
        if others:
            template = others[0]
            sources["template"] = "elimination (deck identified)"
            rationale.append("template chosen by elimination (deck matched)")
        elif deck["slides"] >= 3 and deck["text_chars"] >= 120:
            template = deck
            sources["template"] = "same pptx (reflow)"
            rationale.append("single pptx with real content: used as both template and starting deck")

    if template is None and deck is None:
        if len(pptx_infos) == 1:
            only = pptx_infos[0]
            if only["slides"] >= 3 and only["text_chars"] >= 120:
                template = deck = only
                sources["template"] = sources["deck"] = "content heuristic (single ppTx, reflow)"
                rationale.append("single pptx, >=3 content slides: in-place reflow migration")
            else:
                template = only
                sources["template"] = "content heuristic (single pptx, looks like a template)"
                rationale.append("single pptx looks like a layout template: build from paper")
        else:
            info_sorted = sorted(pptx_infos, key=lambda i: (i["slides"], -i["layouts"]))
            template = info_sorted[0]
            deck = sorted(pptx_infos, key=lambda i: -i["text_chars"])[0]
            if template["path"] == deck["path"]:
                deck = None
            sources["template"] = "content heuristic (fewest slides)"
            sources["deck"] = "content heuristic (most text)"
            rationale.append("multiple unnamed pptx: fewest slides used as template")

    if template is not None and deck is not None and template["path"] == deck["path"]:
        rationale.append("template and starting deck are the same file (reflow in place)")

    ambiguous = bool(
        len(pptx_infos) >= 2
        and all(source.startswith("content heuristic") for source in sources.values())
    )
    if ambiguous:
        rationale.append("role decision is ambiguous: two pptx candidates and only content "
                         "heuristics separated them; verify input_summary.json")
    return {
        "template": template["path"] if template else None,
        "deck": deck["path"] if deck else None,
        "rationale": rationale,
        "decision_source": sources,
        "ambiguous": ambiguous,
        "inventory": pptx_infos,
    }


def discover_files(flat: dict, case_path: str, roots: list, log) -> dict:
    """Find every real file the case refers to (plus loose files next to case.json)."""
    found = {"pdf": [], "pptx": [], "text": [], "image": [], "docx": [], "other": []}
    seen = set()

    def add(path, origin):
        if not path or path in seen:
            return
        seen.add(path)
        ext = os.path.splitext(path)[1].lower()
        item = {"path": path, "name": os.path.basename(path), "origin": origin,
                "bytes": C.file_size(path), "sha256": C.sha256_file(path)}
        if ext in SLIDE_EXT:
            found["pptx"].append(item)
        elif ext == ".pdf":
            found["pdf"].append(item)
        elif ext in TEXT_EXT:
            found["text"].append(item)
        elif ext in IMAGE_EXT:
            found["image"].append(item)
        elif ext == ".docx":
            found["docx"].append(item)
        else:
            found["other"].append(item)

    refs = []
    for dotted, value in flat.items():
        if not isinstance(value, str):
            continue
        low = value.strip().lower()
        if low.endswith(tuple(TEXT_EXT | DOC_EXT | SLIDE_EXT | IMAGE_EXT)) or "/" in low or "\\" in low:
            refs.append((dotted, value))
    for dotted, value in refs:
        if len(value) > 400 or "\n" in value:
            continue
        path = resolve_file(value, roots)
        if path:
            add(path, "case:%s" % dotted)

    # loose artefacts sitting next to the case file
    for root in roots[:2]:
        try:
            for name in sorted(os.listdir(root)):
                path = os.path.join(root, name)
                if os.path.isfile(path):
                    add(os.path.abspath(path), "scan:%s" % root)
        except OSError:
            pass
    # a couple of conventional sub-directories
    for root in roots:
        for sub in ("input", "inputs", "materials", "assets", "figures", "data", "papers"):
            folder = os.path.join(root, sub)
            if not os.path.isdir(folder):
                continue
            for name in sorted(os.listdir(folder))[:60]:
                path = os.path.join(folder, name)
                if os.path.isfile(path):
                    add(os.path.abspath(path), "scan:%s" % folder)

    log.add("discover", counts={k: len(v) for k, v in found.items()},
            paths={k: [i["name"] for i in v] for k, v in found.items()})
    return found


# --------------------------------------------------------------------------- #
# paper reading
# --------------------------------------------------------------------------- #


TOKEN_ARTIFACT = re.compile(r"</?(?:EOS|PAD|S|UNK|SEP|CLS|endoftext|pad|eos|s|unk)>",
                            re.IGNORECASE)


def _clean_page_text(text: str) -> str:
    text = TOKEN_ARTIFACT.sub(" ", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\u00a0\u2007\u202f]", " ", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


OCR_CHARS_MIN = 80
OCR_MAX_PAGES = 12


def ocr_pdf_pages(path: str, work: str, log, max_pages: int = OCR_MAX_PAGES) -> list:
    """Optional OCR fallback for PDFs without a text layer (pdftoppm + tesseract)."""
    pdftoppm = C.which("pdftoppm")
    tesseract = C.which("tesseract")
    if not pdftoppm or not tesseract:
        log.add("paper.ocr.unavailable", pdftoppm=bool(pdftoppm), tesseract=bool(tesseract))
        return []
    out_dir = os.path.join(work, "ocr")
    C.ensure_dir(out_dir)
    total = OCR_MAX_PAGES
    try:
        from pypdf import PdfReader  # type: ignore

        total = len(PdfReader(path).pages)
    except Exception:
        total = OCR_MAX_PAGES
    total = max(1, min(int(total or 1), max_pages))
    prefix = os.path.join(out_dir, "ocrpage")
    pages = []
    for page_number in range(1, total + 1):
        for stale in glob.glob(prefix + "*.png"):
            try:
                os.remove(stale)
            except OSError:
                pass
        rendered = C.run([pdftoppm, "-png", "-r", "120", "-f", str(page_number),
                          "-l", str(page_number), path, prefix], timeout=150)
        files = sorted(glob.glob(prefix + "*.png"))
        if rendered["rc"] != 0 or not files:
            log.add("paper.ocr.page_render_failed", page=page_number, rc=rendered["rc"])
            continue
        result = C.run([tesseract, files[0], "stdout", "--psm", "3"], timeout=150,
                       max_out=300000)
        if result["rc"] != 0:
            log.add("paper.ocr.page_tesseract_failed", page=page_number, rc=result["rc"])
            continue
        text = _clean_page_text(result["out"] or "")
        pages.append({"n": page_number, "text": text, "source": "ocr:tesseract"})
    log.add("paper.ocr", pages=len(pages), chars=sum(len(page["text"]) for page in pages),
            max_pages=total)
    return pages


def _text_quality(pages: list) -> dict:
    """Score an extraction: headings found, junk tokens, prose-like density."""
    text = "\n".join(page.get("text") or "" for page in pages)
    if not text.strip():
        return {"score": -1e9, "headings": 0, "junk": 0, "words": 0, "pages": 0}
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    headings = sum(1 for line in lines if len(line) < 90 and heading_of(line))
    junk = len(TOKEN_ARTIFACT.findall(text))
    words = len(re.findall(r"\b[\w'-]{2,}\b", text))
    short_lines = sum(1 for line in lines if len(line.split()) <= 2)
    short_ratio = short_lines / max(1, len(lines))
    score = headings * 120.0 + words / 40.0 - junk * 15.0 - short_ratio * 400.0
    return {"score": round(score, 2), "headings": headings, "junk": junk,
            "words": words, "pages": len(pages), "short_line_ratio": round(short_ratio, 3)}


def _pdftotext_pages(path: str) -> list:
    tool = C.which("pdftotext")
    if not tool:
        return []
    result = C.run([tool, "-enc", "UTF-8", path, "-"], timeout=240, max_out=64 * 1024 * 1024)
    if result["rc"] != 0 or not result["out"].strip():
        return []
    chunks = result["out"].split("\f")
    if chunks and not chunks[-1].strip():
        chunks.pop()                     # trailing separator, not a page
    # empty pages stay in the list: page numbers are evidence locators and must
    # never shift because a page happens to have no text layer
    return [{"n": index + 1, "text": _clean_page_text(chunk), "source": "pdftotext"}
            for index, chunk in enumerate(chunks)]


def _pypdf_pages(path: str, log) -> list:
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(path)
    except Exception as exc:
        log.add("paper.error", error="%s: %s" % (type(exc).__name__, exc))
        return []
    pages = []
    for index, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception as exc:                                # pragma: no cover
            text = ""
            log.add("paper.page.error", page=index + 1, error=str(exc)[:200])
        pages.append({"n": index + 1, "text": _clean_page_text(text), "source": "pypdf"})
    return pages


def pdf_pages(path: str, log) -> list:
    """Page texts, choosing between pdftotext and pypdf by measured quality.

    Both engines have real failure modes on published PDFs (overlaid annotation
    text, multi-column reading order), so the better one is picked per document
    instead of being assumed.
    """
    candidates = []
    poppler_pages = _pdftotext_pages(path)
    if poppler_pages:
        candidates.append(("pdftotext", poppler_pages, _text_quality(poppler_pages)))
    pypdf_pages = _pypdf_pages(path, log)
    if pypdf_pages:
        candidates.append(("pypdf", pypdf_pages, _text_quality(pypdf_pages)))
    if not candidates:
        log.add("paper.text.empty")
        return []
    candidates.sort(key=lambda item: -item[2]["score"])
    engine, pages, quality = candidates[0]
    log.add("paper.text", engine=engine, page_count=len(pages),
            **{key: value for key, value in quality.items() if key != "pages"},
            alternatives=[{"engine": name, **info} for name, _pages, info in candidates])
    return pages


def _docx_text_stdlib(path: str) -> list:
    """Read word/document.xml with the standard library (no python-docx needed)."""
    import xml.etree.ElementTree as ET
    import zipfile

    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    def paragraph_text(node) -> str:
        return "".join(part.text or "" for part in node.iter(word + "t"))

    chunks = []
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    body = root.find(word + "body")
    if body is None:
        return chunks
    for child in list(body):
        if child.tag == word + "p":
            text = paragraph_text(child).strip()
            if text:
                chunks.append(text)
        elif child.tag == word + "tbl":
            for row in child.findall(word + "tr"):
                cells = []
                for cell in row.findall(word + "tc"):
                    cells.append(" ".join(paragraph_text(par).strip()
                                          for par in cell.findall(word + "p")).strip())
                if any(cells):
                    chunks.append(" | ".join(cells))
    return chunks


def docx_text(path: str, log) -> str:
    try:
        import docx  # type: ignore

        document = docx.Document(path)
        chunks = [para.text for para in document.paragraphs if para.text.strip()]
        for table in document.tables:
            for row in table.rows:
                chunks.append(" | ".join(cell.text.strip() for cell in row.cells))
        if chunks:
            log.add("paper.text", engine="python-docx", paragraphs=len(chunks))
            return "\n".join(chunks)
    except Exception as exc:
        log.add("paper.docx.error", error="%s: %s" % (type(exc).__name__, exc))
    try:
        chunks = _docx_text_stdlib(path)
        log.add("paper.text", engine="zipfile+ElementTree", paragraphs=len(chunks))
        return "\n".join(chunks)
    except Exception as exc:
        log.add("paper.docx.stdlib_error", error="%s: %s" % (type(exc).__name__, exc))
        return ""


BOILERPLATE_LINE = re.compile(
    r"(arxiv|doi\.org|https?://|copyright|licen[cs]e|permission|attribution|"
    r"provided proper|hereby grant|all rights reserved|preprint|under review|"
    r"correspondence|@\w+\.\w+|proceedings of|accepted (?:at|for)|published|"
    r"solely for|journalistic|scholarly works|reproduce the tables|grants permission|"
    r"non-?commercial|reprints?|vol\.\s*\d+)",
    re.IGNORECASE,
)
STOP_END = re.compile(
    r"\b(?:or|and|the|a|an|of|to|in|for|with|by|on|at|from|as|is|are|be|that|this)$",
    re.IGNORECASE,
)
MARKERS = "∗*†‡\u2020\u2021\u00b9\u00b2\u00b3\u2070-\u2079"


def pdf_metadata(path: str, log) -> dict:
    """Document info dictionary: often carries the real title and authors."""
    meta = {"title": "", "author": "", "subject": "", "pages": 0}
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(path)
        meta["pages"] = len(reader.pages)
        info = reader.metadata or {}
        for key in ("title", "author", "subject"):
            value = getattr(info, key, None) or (info.get("/" + key.capitalize())
                                                 if hasattr(info, "get") else None)
            if value:
                meta[key] = C.clean(str(value))
    except Exception as exc:
        log.add("paper.metadata.error", error="%s: %s" % (type(exc).__name__, exc))
    return meta


def plausible_title(text: str) -> bool:
    if not text or not (8 <= len(text) <= 160):
        return False
    if BOILERPLATE_LINE.search(text) or STOP_END.search(text):
        return False
    if any(C.is_cjk(ch) for ch in text):
        return True
    return text[:1].isupper()


def guess_title(pages: list, meta: dict) -> tuple:
    """Title and author lines: metadata first, then a filtered first-page scan."""
    title = (meta.get("title") or "").strip()
    if plausible_title(title):
        author = (meta.get("author") or "").strip()
        return C.clip(title, 180), C.clip(re.sub(r"[%s]" % MARKERS, "", author), 160)
    lines = []
    for page in pages[:1]:
        for raw in page["text"].splitlines():
            line = C.clean(raw)
            if line:
                lines.append(line)
    candidates = []
    for index, line in enumerate(lines[:40]):
        if len(line) < 12 or len(line) > 200:
            continue
        if BOILERPLATE_LINE.search(line):
            continue
        if line.lower().rstrip(":") in ("abstract", "摘要", "introduction", "引言"):
            break
        if any(C.is_cjk(ch) for ch in line) and len(line) < 15:
            continue
        if line[:1].islower():
            continue
        if STOP_END.search(line) or line.endswith((",", ";", ":")):
            continue
        if "  " in line:
            continue
        word_count = len(line.split())
        if word_count < 4 and not any(C.is_cjk(ch) for ch in line):
            continue
        if line.endswith((".", ";", ",")) and word_count > 14:
            continue
        candidates.append(line)
        if len(candidates) >= 3:
            break
    if not candidates:
        return "", ""
    title = candidates[0]
    title_index = lines.index(title) if title in lines else 0
    authors = []
    for line in lines[title_index + 1: title_index + 8]:
        if BOILERPLATE_LINE.search(line) or "@" in line:
            continue
        if re.search(r"(universit|institut|department|laborator|research|google|microsoft|"
                     r"meta ai|deepmind|inc\b|ltd\b|college|school|centre|center|"
                     r"hospital|academy)", line, re.IGNORECASE):
            continue
        if 3 <= len(line) <= 70 and not line.endswith((",", ";")):
            cleaned = re.sub(r"[%s]" % MARKERS, "", line).strip()
            if cleaned and cleaned not in authors:
                authors.append(cleaned)
        if len(authors) >= 3:
            break
    return C.clip(title, 180), C.clip(", ".join(authors), 160)


LATEX_SKIP = re.compile(r"\\(?:cite|ref|label|includegraphics|bibliography|bibliographystyle)(?:\[[^\]]*\])?\{[^}]*\}")


def tex_text(raw: str) -> str:
    text = re.sub(r"(?<!\\)%.*", "", raw)
    text = LATEX_SKIP.sub(" ", text)
    text = re.sub(r"\\(?:begin|end)\{[^}]*\}", "\n", text)
    text = re.sub(r"\\(?:section|subsection|subsubsection|paragraph)\*?\{([^}]*)\}", r"\n\1\n", text)
    text = re.sub(r"\\(?:textbf|textit|emph|mathrm|text)\{([^}]*)\}", r"\1", text)
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    text = text.replace("\\\\", "\n").replace("~", " ")
    text = re.sub(r"[{}$]", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def html_text(raw: str) -> str:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h[1-6]>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&nbsp;?", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&lt;", "<", text)
    text = re.sub(r"&gt;", ">", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def md_text(raw: str) -> str:
    """Strip Markdown scaffolding so headings and paragraphs read like prose."""
    text = re.sub(r"(?s)<!--.*?-->", " ", raw)
    text = re.sub(r"^\s*```.*?^\s*```\s*$", " ", text, flags=re.S | re.M)
    lines = []
    seen_heading = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            lines.append("")
            continue
        if not seen_heading and stripped.startswith(">"):
            # a leading blockquote is front-matter / a disclaimer, not body text
            continue
        if re.match(r"^#{1,6}\s", stripped):
            seen_heading = True
        stripped = re.sub(r"^#{1,6}\s*", "", stripped)
        stripped = re.sub(r"^>\s*", "", stripped)
        stripped = re.sub(r"^[-*+]\s+", "- ", stripped)
        stripped = re.sub(r"^\d+\.\s+", lambda m: m.group(0), stripped)
        stripped = stripped.replace("**", "").replace("__", "")
        stripped = re.sub(r"(?<!\w)[*_]([^*_]+)[*_](?!\w)", r"\1", stripped)
        stripped = re.sub(r"`([^`]*)`", r"\1", stripped)
        stripped = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", stripped)
        stripped = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", stripped)
        lines.append(stripped)
    return "\n".join(lines)


def markdown_title_authors(raw: str) -> tuple:
    """Prefer the first real '# ' heading and an explicit Authors line in Markdown."""
    lines = []
    in_fence = False
    for line in (raw or "").splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        lines.append(line)
    title, title_index = "", None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(">"):
            continue
        match = re.match(r"^#\s+(.+)$", stripped)
        if match:
            title = re.sub(r"[*_`]", "", match.group(1)).strip()
            title_index = index
            break
        if re.match(r"^#{2,6}\s", stripped) or stripped.lower() in ("abstract", "\u6458\u8981"):
            break
    if not title:
        return "", ""
    authors = ""
    for line in lines[(title_index or 0) + 1:(title_index or 0) + 12]:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(">") or re.match(r"^#{1,6}\s", stripped):
            break
        match = re.match(r"^(?:authors?|by)\s*[:\-\uFF1A]\s*(.+)$", stripped, re.IGNORECASE)
        if match:
            authors = re.sub(r"[*_`]", "", match.group(1)).strip()
            break
        if not authors and len(stripped) <= 160 and any(
                sep in stripped for sep in (",", " and ", "\u00b7", "\u2014", "University",
                                            "Institute", "Laboratory")):
            authors = stripped
            break
    authors = C.clip(re.sub(r"[%s]" % MARKERS, "", authors), 160)
    return title, authors


def read_paper(path: str, log, work: str | None = None) -> dict:
    ext = os.path.splitext(path)[1].lower()
    pages = []
    raw_md = ""
    ocr_used = False
    if ext == ".pdf":
        pages = pdf_pages(path, log)
        text_chars = sum(len(page.get("text") or "") for page in pages)
        if text_chars < OCR_CHARS_MIN:
            ocr_dir = work or tempfile.mkdtemp(prefix="deck_ocr_")
            ocr_pages = ocr_pdf_pages(path, ocr_dir, log)
            ocr_chars = sum(len(page.get("text") or "") for page in ocr_pages)
            if ocr_chars > text_chars:
                pages = ocr_pages
                ocr_used = True
    elif ext == ".docx":
        text = docx_text(path, log)
        text = _clean_page_text(text)
        pages = [{"n": 1, "text": text, "source": "python-docx"}] if text.strip() else []
    elif ext in (".tex",):
        text = _clean_page_text(tex_text(C.read_text(path)))
        pages = [{"n": 1, "text": text, "source": "latex"}]
    elif ext in (".html", ".htm"):
        text = _clean_page_text(html_text(C.read_text(path)))
        pages = [{"n": 1, "text": text, "source": "html"}]
    elif ext in (".md", ".markdown"):
        raw_md = C.read_text(path)
        text = _clean_page_text(md_text(raw_md))
        pages = [{"n": 1, "text": text, "source": "markdown"}]
    else:
        text = _clean_page_text(C.read_text(path))
        pages = [{"n": 1, "text": text, "source": "plain"}]
    if not pages or not any(p.get("text") for p in pages):
        return {"path": path, "pages": [], "full_text": "", "sections": [],
                "figures": [], "tables": [], "chars": 0, "lang": "unknown",
                "ocr_used": ocr_used}
    full = "\n\n".join(p["text"] for p in pages)
    paper = {
        "path": path,
        "name": os.path.basename(path),
        "kind": ext.lstrip("."),
        "pages": pages,
        "full_text": full,
        "chars": len(full),
        "page_count": len(pages),
        "ocr_used": ocr_used,
    }
    paper["sections"] = detect_sections(pages)
    paper["figures"], paper["tables"] = detect_captions(pages)
    parsed_tables = parse_pipe_tables(pages)
    for parsed in parsed_tables:
        target = next((item for item in paper["tables"]
                       if item.get("page") == parsed["page"] and not item.get("rows")), None)
        if target is not None:
            target["rows"] = parsed["rows"]
        else:
            number = str(len(paper["tables"]) + 1)
            paper["tables"].append({
                "label": "Table %s" % number, "number": number, "kind": "table",
                "caption": "", "page": parsed["page"], "rows": parsed["rows"],
            })
    paper["lang"] = detect_lang(full)
    meta = pdf_metadata(path, log) if ext == ".pdf" else {}
    paper["metadata"] = meta
    paper["title"], paper["authors"] = guess_title(pages, meta)
    if raw_md:
        md_title, md_authors = markdown_title_authors(raw_md)
        if md_title:
            paper["title"] = C.clip(md_title, 180)
        if md_authors:
            paper["authors"] = md_authors
    log.add("paper.read", path=os.path.basename(path), kind=paper["kind"],
            pages=len(pages), chars=len(full), sections=len(paper["sections"]),
            figures=len(paper["figures"]), tables=len(paper["tables"]),
            parsed_table_rows=len(parsed_tables), lang=paper["lang"],
            title=paper["title"][:80])
    return paper


def detect_lang(text: str) -> str:
    cjk = sum(1 for ch in text if C.is_cjk(ch))
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    if cjk > 0.12 * max(1, latin + cjk):
        return "zh" if cjk > 0.35 * max(1, latin + cjk) else "mixed"
    return "en" if latin else "unknown"


def heading_of(line: str):
    """Return (number, title, level) when the line reads like a section heading.

    Rejects prose that merely starts with a number ("92 minutes per hectare...")
    and accepts two-character CJK headings such as "1 引言".
    """
    raw = (line or "").strip()
    if not raw or len(raw) > 90:
        return None
    stripped = raw.rstrip(":").rstrip("\uff1a").strip()
    if not stripped:
        return None
    low = stripped.lower()
    if low in HEADING_NAMES:
        return "", stripped, 1
    match = HEADING_RE.match(stripped)
    if not match:
        return None
    if stripped.endswith((".", "\u3002", ";", "\uff1b")):
        return None
    if any(bad in stripped for bad in HEADING_BAD_CHARS):
        return None
    number, title = match.group(1), match.group(2).strip().rstrip(": ").strip()
    if not title or title[:1].islower() or title.lower() in ("the", "a", "an", "of"):
        return None
    letters = sum(1 for ch in title if ch.isalpha() and not C.is_cjk(ch))
    cjk_chars = sum(1 for ch in title if C.is_cjk(ch))
    digits = sum(1 for ch in title if ch.isdigit())
    if letters + cjk_chars < 2:
        return None                       # "16 16 5.01 25.4" is a table row, not a heading
    if digits > 0.35 * max(1, len(title)):
        return None
    if len(title.split()) > 12:
        return None
    if len(title) > 48 and all(C.is_cjk(ch) for ch in title[:6]):
        return None
    return number, title, number.count(".") + 1


def detect_sections(pages: list) -> list:
    sections = []
    offset = 0
    for page in pages:
        for raw_line in page["text"].splitlines():
            line = raw_line.strip()
            if not line or len(line) > 90:
                offset += len(raw_line) + 1
                continue
            heading = heading_of(line)
            if heading:
                number, title, level = heading
                sections.append({
                    "title": title,
                    "number": number,
                    "level": level,
                    "page": page["n"],
                    "offset": offset,
                    "id": ("S%s" % number) if number else title[:24],
                })
            offset += len(raw_line) + 1
    # de-duplicate, keep first occurrence
    seen, unique = set(), []
    for item in sections:
        key = (item["number"], item["title"].lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def detect_captions(pages: list) -> tuple:
    figures, tables = [], []
    for page in pages:
        lines = page["text"].splitlines()
        for index, line in enumerate(lines):
            for regex, bucket, kind in ((CAPTION_RE, figures, "figure"), (TABLE_RE, tables, "table")):
                match = regex.match(line)
                if not match:
                    continue
                number = match.group(1).upper()
                caption = match.group(2).strip()
                if len(caption) < 18 and index + 1 < len(lines):
                    caption = (caption + " " + lines[index + 1].strip()).strip()
                caption = C.clip(C.normalize(caption), 420)
                cjk_marker = line.strip()[:1] in ("\u56fe", "\u8868")
                if cjk_marker:
                    label = "%s %s" % ("\u56fe" if kind == "figure" else "\u8868", number)
                else:
                    label = "%s %s" % ("Figure" if kind == "figure" else "Table", number)
                bucket.append({
                    "label": label,
                    "number": number,
                    "kind": kind,
                    "caption": caption,
                    "page": page["n"],
                })
    return figures, tables


def parse_pipe_tables(pages: list) -> list:
    """Pipe-delimited tables (Markdown, or DOCX rows joined with ' | ')."""
    tables = []
    for page in pages:
        block: list = []

        def flush() -> None:
            nonlocal block
            if not block:
                return
            rows = []
            for raw in block:
                cells = [cell.strip() for cell in raw.strip().strip("|").split("|")]
                if cells and all(re.fullmatch(r":?-+:?", cell or "-") for cell in cells):
                    continue
                if len(cells) >= 2 and any(cells):
                    rows.append(cells)
            if len(rows) >= 2:
                tables.append({"page": page["n"], "rows": rows[:12]})
            block = []

        for line in (page.get("text") or "").splitlines():
            stripped = line.strip()
            if "|" in stripped and len([cell for cell in stripped.split("|")
                                        if cell.strip()]) >= 2:
                block.append(stripped)
            else:
                flush()
        flush()
    return tables


# --------------------------------------------------------------------------- #
# figure assets
# --------------------------------------------------------------------------- #


def extract_pdf_images(pdf_path: str, out_dir: str, log) -> list:
    """Embedded raster images from a PDF, largest-first per page."""
    assets = []
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(pdf_path)
        C.ensure_dir(out_dir)
        for page_index, page in enumerate(reader.pages):
            try:
                images = list(page.images)
            except Exception:
                images = []
            candidates = []
            for image_index, image in enumerate(images):
                try:
                    data = image.data
                except Exception:
                    continue
                if len(data) < 12000:
                    continue
                candidates.append((len(data), image_index, data, getattr(image, "name", "")))
            candidates.sort(reverse=True)
            for rank, (_size, image_index, data, name) in enumerate(candidates[:3]):
                ext = os.path.splitext(name)[1].lower()
                if ext not in (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"):
                    ext = ".png" if data[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
                path = os.path.join(out_dir, "pdf_p%02d_%d%s" % (page_index + 1, rank, ext))
                try:
                    with open(path, "wb") as fh:
                        fh.write(data)
                except OSError:
                    continue
                assets.append({"path": path, "page": page_index + 1, "bytes": len(data),
                               "method": "pdf-embedded", "rank": rank})
        log.add("figures.pdf", extracted=len(assets))
    except Exception as exc:
        log.add("figures.pdf.error", error="%s: %s" % (type(exc).__name__, exc))
    return assets


def render_pdf_pages(pdf_path: str, out_dir: str, log, dpi=150) -> list:
    """Rasterise PDF pages (poppler first, then LibreOffice+pdftoppm)."""
    tool = C.which("pdftoppm")
    C.ensure_dir(out_dir)
    if not tool:
        log.add("figures.render.unavailable", tool="pdftoppm")
        return []
    prefix = os.path.join(out_dir, "page")
    result = C.run([tool, "-png", "-r", str(dpi), pdf_path, prefix], timeout=300)
    pages = []
    if result["rc"] == 0:
        for name in sorted(os.listdir(out_dir)):
            if name.startswith("page") and name.endswith(".png"):
                pages.append({"path": os.path.join(out_dir, name), "dpi": dpi,
                              "method": "page-render"})
    log.add("figures.render", pages=len(pages), rc=result["rc"])
    return pages


def _bbox_blocks(pdf_path: str, page_no: int, log) -> list:
    """Word blocks with bounding boxes for one page (pdftotext -bbox-layout)."""
    tool = C.which("pdftotext")
    if not tool:
        return []
    result = C.run([tool, "-bbox-layout", "-enc", "UTF-8", "-f", str(page_no),
                    "-l", str(page_no), pdf_path, "-"], timeout=180,
                   max_out=32 * 1024 * 1024)
    if result["rc"] != 0 or not result["out"].strip():
        return []
    blocks = []
    try:
        from lxml import etree

        root = etree.fromstring(result["out"].encode("utf-8"))
        for block in root.iter():
            if block.tag.split("}")[-1] != "block":
                continue
            words = [word.text for word in block.iter()
                     if word.tag.split("}")[-1] == "word" and word.text]
            try:
                box = (float(block.get("xMin")), float(block.get("yMin")),
                       float(block.get("xMax")), float(block.get("yMax")))
            except (TypeError, ValueError):
                continue
            if words:
                blocks.append({"text": " ".join(words), "page_box": box})
    except Exception as exc:
        log.add("figures.bbox.error", error="%s: %s" % (type(exc).__name__, exc))
    return blocks


def render_figure_from_page(pdf_path: str, page_no: int, caption: str,
                            out_path: str, log, dpi=200) -> dict | None:
    """Rasterise a vector figure: crop the band above its own caption.

    Used only when the PDF has no embedded raster for that figure. The crop is
    derived from the caption's bounding box, so axes and legend above it survive
    while the running text does not.
    """
    raster = C.which("pdftoppm")
    if not raster:
        return None
    out_dir = os.path.dirname(out_path)
    C.ensure_dir(out_dir)
    stem = os.path.splitext(out_path)[0]
    result = C.run([raster, "-png", "-r", str(dpi), "-f", str(page_no), "-l", str(page_no),
                    pdf_path, stem], timeout=240)
    if result["rc"] != 0:
        log.add("figures.crop.render_failed", page=page_no, rc=result["rc"])
        return None
    candidates = [name for name in os.listdir(out_dir)
                  if name.startswith(os.path.basename(stem)) and name.endswith(".png")]
    if not candidates:
        return None
    rendered = os.path.join(out_dir, sorted(candidates)[0])
    blocks = _bbox_blocks(pdf_path, page_no, log)
    try:
        from PIL import Image  # type: ignore

        with Image.open(rendered) as image:
            width_px, height_px = image.size
            page_height_pt = max((block["page_box"][3] for block in blocks), default=0.0)
            scale = height_px / page_height_pt if page_height_pt else 1.0
            caption_needle = C.compact(caption)[:40]
            caption_top = None
            previous_bottom = 0.0
            for block in blocks:
                if caption_needle and caption_needle in C.compact(block["text"]):
                    caption_top = block["page_box"][1]
                    break
                previous_bottom = max(previous_bottom, block["page_box"][3])
            if caption_top is None:
                top_pt = 0.03 * (page_height_pt or height_px)
                bottom_pt = 0.75 * (page_height_pt or height_px)
            else:
                top_pt = max(previous_bottom + 6.0, 0.02 * (page_height_pt or 1.0))
                bottom_pt = caption_top - 4.0
                if bottom_pt - top_pt < 0.18 * (page_height_pt or 1.0):
                    top_pt = 0.02 * (page_height_pt or 1.0)
            box = (int(0.04 * width_px), max(0, int(top_pt * scale)),
                   int(0.96 * width_px), min(height_px, int(bottom_pt * scale)))
            if box[3] - box[1] < 40 or box[2] - box[0] < 80:
                return None
            image.crop(box).convert("RGB").save(out_path)
        os.remove(rendered)
        log.add("figures.crop", page=page_no, out=os.path.basename(out_path), box=list(box))
        return {"path": out_path, "page": page_no, "method": "page-render-crop",
                "bytes": C.file_size(out_path)}
    except Exception as exc:
        log.add("figures.crop.error", page=page_no,
                error="%s: %s" % (type(exc).__name__, exc))
        return None


# --------------------------------------------------------------------------- #
# contract / brief
# --------------------------------------------------------------------------- #


SCHEMA_GROUP_KEYS = ("required", "properties", "fields", "output_fields", "items",
                     "contract", "schema", "deliverables")
CONTRACT_NAME_KEYS = ("name", "field", "key", "id")


def _collect_contract_fields(raw, out: dict, depth: int = 0) -> dict:
    """Flatten any contract shape (object / array / nested schema) to field names."""
    if depth > 5:
        return out
    if isinstance(raw, str):
        name = raw.strip()
        if 0 < len(name) < 80 and not name.endswith((".", "\u3002", ":", "\uff1a")):
            out.setdefault(name, None)
        return out
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and any(isinstance(item.get(key), str)
                                              for key in CONTRACT_NAME_KEYS):
                name = next(item[key] for key in CONTRACT_NAME_KEYS
                            if isinstance(item.get(key), str))
                out.setdefault(name, item.get("description") or item.get("type"))
            else:
                _collect_contract_fields(item, out, depth + 1)
        return out
    if isinstance(raw, dict):
        for key, value in raw.items():
            key = str(key)
            if key in SCHEMA_GROUP_KEYS and isinstance(value, (dict, list)):
                _collect_contract_fields(value, out, depth + 1)
            elif isinstance(value, dict):
                # nested group: keep its own name and descend for leaf fields
                out.setdefault(key, out.get(key))
                _collect_contract_fields(value, out, depth + 1)
            elif isinstance(value, list):
                out.setdefault(key, out.get(key))
                _collect_contract_fields(value, out, depth + 1)
            else:
                out[key] = value if isinstance(value, str) else out.get(key)
    return out


def find_contract(case: dict, flat: dict) -> dict:
    for key in ("output_contract", "outputContract", "contract", "output_fields",
                "deliverables", "outputs"):
        if isinstance(case, dict) and key in case:
            value = case[key]
            if isinstance(value, (dict, list, str)):
                fields = _collect_contract_fields(value, {})
                return {"fields": fields, "raw": value, "source": key,
                        "shape": type(value).__name__}
    return {"fields": {}, "raw": None, "source": None, "shape": None}


CONTRACT_DOC_EXTENSIONS = (".json", ".md", ".txt", ".yaml", ".yml")
CONTRACT_DOC_NAME_RE = re.compile(
    r"(contract|interface|execution|deliverable|schema|output)", re.IGNORECASE)
CONTRACT_KNOWN_FIELDS = {
    "status", "summary", "uncertainty", "limitations", "limitation", "deck", "pdf",
    "title", "notes", "slides", "evidence", "render", "template", "fonts", "font",
    "results", "artifacts", "sources", "case_id", "page_evidence", "figure_count",
    "slide_count", "deck_path", "pdf_path", "render_status", "extraction", "coverage",
    "files", "outputs", "deliverables", "method", "next_action", "changes", "run_id",
    "task", "evidence_map", "render_report", "contract_report", "provenance", "mode",
    "language", "theme", "exports", "figure_refs", "table_refs", "claim",
}


def _contract_name_ok(name: str) -> bool:
    name = str(name or "").strip()
    if not re.match(r"^[A-Za-z][A-Za-z0-9_\-]{1,59}$", name):
        return False
    low = name.lower()
    return ("_" in name or "-" in name or low in CONTRACT_KNOWN_FIELDS
            or bool(re.search(r"[a-z][A-Z]", name)))


def _add_contract_name(out: dict, name: str) -> None:
    if _contract_name_ok(name):
        out.setdefault(name, None)


def _fields_from_contract_json(data, name: str) -> dict:
    low = (name or "").lower()
    out: dict = {}
    if isinstance(data, dict):
        for key in ("output_contract", "outputContract", "contract", "output_fields",
                    "deliverables", "outputs", "required_fields", "result_schema",
                    "result", "schema"):
            if key in data:
                out.update(_collect_contract_fields(data[key], {}, 0))
        if out:
            return out
    if "interface" in low or "example" in low:
        return out
    _collect_contract_fields(data, out, 0)
    return out


def _fields_from_contract_text(text: str, max_fields: int = 40) -> dict:
    out: dict = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        for match in re.finditer(r"`([A-Za-z_][A-Za-z0-9_\-]{1,59})`", line):
            _add_contract_name(out, match.group(1))
        match = re.match(r"^(?:[-*+\u2022]|\d+[.)])?\s*([A-Za-z_][A-Za-z0-9_\-]{1,59})\s*"
                         r"[:\uFF1A]", line)
        if match:
            _add_contract_name(out, match.group(1))
        if len(out) >= max_fields:
            break
    return out


def _fields_from_task_md(text: str, max_fields: int = 20) -> dict:
    out: dict = {}
    keys = ("output_contract", "/app/output", "result.json", "deliverable", "output field",
            "outputs", "\u4ea4\u4ed8", "\u5b57\u6bb5", "\u4ea7\u7269")
    for line in (text or "").splitlines():
        low = line.lower()
        if not any(key in low for key in keys):
            continue
        for match in re.finditer(r"`([A-Za-z_][A-Za-z0-9_\-]{1,59})`", line):
            _add_contract_name(out, match.group(1))
        match = re.match(r"^(?:[-*+\u2022]|\d+[.)])?\s*`?"
                         r"([A-Za-z_][A-Za-z0-9_\-]{1,59})`?\s*[:\uFF1A]", line)
        if match:
            _add_contract_name(out, match.group(1))
        if len(out) >= max_fields:
            break
    return out


def discover_contract_documents(found: dict, roots: list, task_md: dict, log) -> list:
    """Read execution-contract / schema / interface resources dropped into /input."""
    candidates: dict = {}

    def consider(path: str, origin: str) -> None:
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].lower()
        if ext not in CONTRACT_DOC_EXTENSIONS:
            return
        if not CONTRACT_DOC_NAME_RE.search(name):
            return
        candidates[os.path.abspath(path)] = {"path": os.path.abspath(path),
                                             "name": name, "origin": origin}

    for kind, items in (found or {}).items():
        if kind in ("text", "other", "docx", "pdf"):
            for item in items or []:
                consider(item.get("path") or "", item.get("origin") or kind)
    for root in roots or []:
        try:
            for name in os.listdir(root):
                path = os.path.join(root, name)
                if os.path.isfile(path):
                    consider(path, "scan:%s" % os.path.basename(root))
        except OSError:
            continue
    documents = []
    for path, meta in sorted(candidates.items()):
        name = meta["name"]
        ext = os.path.splitext(name)[1].lower()
        fields: dict = {}
        try:
            if ext == ".json":
                fields = _fields_from_contract_json(C.read_json(path, default={}), name)
            else:
                fields = _fields_from_contract_text(C.read_text(path))
        except Exception as exc:
            log.add("contract.doc.error", name=name, error=str(exc)[:160])
        documents.append({
            "name": name, "path": path, "origin": meta["origin"],
            "kind": ext.lstrip("."), "sha256": C.sha256_file(path),
            "bytes": C.file_size(path), "fields": sorted(fields), "field_count": len(fields),
        })
    task_text = (task_md or {}).get("text") or ""
    if task_text:
        task_fields = _fields_from_task_md(task_text)
        if task_fields:
            documents.append({
                "name": "task.md", "path": (task_md or {}).get("path"),
                "origin": "task", "kind": "md",
                "sha256": (task_md or {}).get("sha256"),
                "bytes": (task_md or {}).get("chars"),
                "fields": sorted(task_fields), "field_count": len(task_fields),
            })
    return documents


def find_brief(case: dict, flat: dict) -> dict:
    brief = {}
    aliases = {
        "audience": ("audience", "target_audience", "audience_desc"),
        "duration_min": ("duration_min", "duration", "minutes", "talk_minutes", "time_min"),
        "slide_count": ("slide_count", "slides", "num_slides", "page_count", "slide_target"),
        "language": ("language", "lang", "output_language"),
        "title": ("title", "deck_title", "presentation_title"),
        "presenter": ("presenter", "author", "speaker"),
        "event": ("event", "venue", "occasion", "meeting"),
        "template_style": ("template_style", "style", "theme_name"),
    }
    for target, keys in aliases.items():
        value = pick(flat, keys)
        if isinstance(value, (str, int, float)) and str(value).strip():
            brief[target] = value
    for target in ("slide_count", "duration_min"):
        if target in brief:
            try:
                brief[target] = int(float(brief[target]))
            except (TypeError, ValueError):
                brief.pop(target, None)
    return brief


def output_names(contract: dict, brief: dict) -> dict:
    names = {"deck": "deck.pptx", "pdf": "deck.pdf"}
    for value in (contract.get("raw") or {}).values() if isinstance(contract.get("raw"), dict) else []:
        if isinstance(value, str):
            low = value.lower().strip()
            if low.endswith(".pptx"):
                names["deck"] = os.path.basename(value)
            elif low.endswith(".pdf"):
                names["pdf"] = os.path.basename(value)
    return names


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def build_bundle(case_path: str, work: str) -> dict:
    C.ensure_dir(work)
    log = C.RunLog(os.path.join(work, "run_log.jsonl"))
    case = C.read_json(case_path, default={}) or {}
    flat = flatten(case)
    flat["__all__"] = case
    roots = candidate_roots(case_path)
    log.add("start", case_path=os.path.abspath(case_path), work=os.path.abspath(work),
            roots=roots, case_keys=sorted(k for k in flat if not k.startswith("__"))[:60])

    found = discover_files(flat, case_path, roots, log)
    pptx_infos = [classify_pptx(item["path"]) for item in found["pptx"]]
    for info in pptx_infos:
        info["sha256"] = C.sha256_file(info["path"])
        info["bytes"] = C.file_size(info["path"])
    for info in pptx_infos:
        log.add("pptx.inspect", name=info["name"], slides=info["slides"],
                layouts=info["layouts"], text_chars=info["text_chars"], ok=info["ok"],
                error=info["error"])
    # task.md carries role wording in the official cases; read it before deciding
    task_md = {"path": None, "chars": 0, "sha256": None, "text": ""}
    task_candidates = [item for item in found["text"]
                       if item["name"].lower() in ("task.md", "task.txt")]
    task_candidates.sort(key=lambda item: -item["bytes"])
    if task_candidates:
        task_md["path"] = task_candidates[0]["path"]
        task_md["text"] = C.read_text(task_candidates[0]["path"])
        task_md["chars"] = len(task_md["text"])
        task_md["sha256"] = task_candidates[0]["sha256"]
    roles = decide_roles(pptx_infos, flat, roots=roots, task_text=task_md["text"])
    log.add("roles", template=roles.get("template"), deck=roles.get("deck"),
            rationale=roles["rationale"], decision_source=roles.get("decision_source"),
            ambiguous=roles.get("ambiguous"))

    # ---- paper: prefer pdf, then docx/tex/md/txt by size
    paper_path = None
    pdfs = sorted(found["pdf"], key=lambda item: -item["bytes"])
    if pdfs:
        paper_path = pdfs[0]["path"]
    else:
        docs = found["docx"] + [t for t in found["text"]
                                if os.path.splitext(t["path"])[1].lower() in (".tex", ".md", ".txt", ".html", ".htm", ".rst")]
        docs = sorted(docs, key=lambda item: -item["bytes"])
        if docs:
            paper_path = docs[0]["path"]
    paper = read_paper(paper_path, log, work=work) if paper_path else {
        "path": None, "pages": [], "full_text": "", "sections": [], "figures": [],
        "tables": [], "chars": 0, "lang": "unknown"}

    # ---- figure assets
    fig_dir = os.path.join(work, "figures")
    assets = []
    for item in found["image"]:
        assets.append({"path": item["path"], "page": None, "bytes": item["bytes"], "method": "case-file"})
    if paper.get("path", "").lower().endswith(".pdf"):
        assets.extend(extract_pdf_images(paper["path"], os.path.join(fig_dir, "embedded"), log))
    case_figs = sorted(found["image"], key=lambda item: -item["bytes"])
    if not assets and paper.get("path", "").lower().endswith(".pdf"):
        assets.extend(render_pdf_pages(paper["path"], os.path.join(fig_dir, "pages"), log))

    contract = find_contract(case, flat)
    contract_docs = discover_contract_documents(found, roots, task_md, log)
    case_fields = dict(contract.get("fields") or {})
    field_sources = {name: contract.get("source") or "case.json" for name in case_fields}
    added_fields = []
    for document in contract_docs:
        for field_name in document.get("fields") or []:
            if field_name not in case_fields:
                case_fields[field_name] = "from %s" % document["name"]
                field_sources[field_name] = document["name"]
                added_fields.append(field_name)
    contract["fields"] = case_fields
    contract["field_sources"] = field_sources
    contract["documents"] = contract_docs
    if not contract.get("source") and case_fields:
        contract["source"] = "documents"
    log.add("contract.documents", count=len(contract_docs),
            docs=[{"name": d["name"], "origin": d["origin"], "fields": d["field_count"]}
                  for d in contract_docs],
            added_fields=added_fields[:30])
    brief = find_brief(case, flat)
    names = output_names(contract, brief)

    mode = "build"
    if roles.get("deck") and roles.get("template"):
        mode = "migrate" if roles["deck"] != roles["template"] else "reflow"
    elif roles.get("template") and not roles.get("deck"):
        mode = "build"

    bundle = {
        "schema": "case_bundle/v1",
        "case_id": str(
            pick(flat, ("case_id", "caseid", "id", "challenge_id", "task_id"), default="")
            or (os.path.splitext(os.path.basename(case_path))[0])
        ),
        "case_path": os.path.abspath(case_path),
        "work": os.path.abspath(work),
        "case_keys": sorted(k for k in flat if not k.startswith("__"))[:120],
        "brief": brief,
        "contract": contract,
        "output_names": names,
        "mode": mode,
        "roles": roles,
        "task_md": {key: value for key, value in task_md.items() if key != "text"},
        "found": {k: [{"path": i["path"], "name": i["name"], "origin": i["origin"],
                       "bytes": i["bytes"], "sha256": i.get("sha256")} for i in v]
                  for k, v in found.items()},
        "paper": paper,
        "figure_assets": assets,
        "generated_at": C.now_iso(),
    }
    C.write_json(os.path.join(work, "case_bundle.json"), bundle)
    log.add("bundle", mode=mode, has_paper=bool(paper.get("pages")),
            figures=len(paper.get("figures") or []), assets=len(assets),
            contract_fields=len((contract.get("fields") or {})))
    return bundle


def main(argv=None) -> int:
    C.utf8_stdout()
    parser = argparse.ArgumentParser(description="resolve a case and index its evidence")
    parser.add_argument("--case", required=True, help="path to /input/case.json")
    parser.add_argument("--work", default="/app/work", help="scratch directory")
    parser.add_argument("--print", action="store_true", help="print a short summary")
    args = parser.parse_args(argv)
    bundle = build_bundle(args.case, args.work)
    if args.print:
        paper = bundle["paper"]
        print(json.dumps({
            "case_id": bundle["case_id"],
            "mode": bundle["mode"],
            "template": (bundle["roles"].get("template") or "generated"),
            "deck": bundle["roles"].get("deck"),
            "paper": {"path": paper.get("name"), "pages": paper.get("page_count"),
                      "figures": len(paper.get("figures") or []),
                      "tables": len(paper.get("tables") or []),
                      "sections": len(paper.get("sections") or [])},
            "brief": bundle["brief"],
            "contract_fields": sorted((bundle["contract"].get("fields") or {}).keys()),
        }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
