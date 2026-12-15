#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for academic-deck-adapter.

Design rules for this module:
  * standard library first; every third-party import is optional and guarded;
  * every helper is pure or takes explicit paths (no hidden global state);
  * nothing here calls the network.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata

# --------------------------------------------------------------------------- #
# io / json
# --------------------------------------------------------------------------- #


def utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime())


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read().lstrip("\ufeff")


def write_text(path: str, text: str) -> str:
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


def read_json(path: str, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_json(path: str, obj) -> str:
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    return path


def ensure_dir(path: str) -> str:
    if path:
        os.makedirs(path, exist_ok=True)
    return path


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def rel(path: str, base: str) -> str:
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except ValueError:
        return path.replace("\\", "/")


def file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


# --------------------------------------------------------------------------- #
# text normalisation and tokenisation
# --------------------------------------------------------------------------- #

_QUOTES = {
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
    "\u00ab": '"', "\u00bb": '"', "\u2039": "'", "\u203a": "'",
}
_DASHES = {"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-"}


def normalize(text: str) -> str:
    """Aggressive-but-safe normalisation used for quote verification."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(_QUOTES.get(ch, ch) for ch in text)
    text = "".join(_DASHES.get(ch, ch) for ch in text)
    text = text.replace("\u00ad", "")
    text = re.sub(r"-\s*\n\s*(?=[a-z])", "", text)      # de-hyphenate line breaks
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def compact(text: str) -> str:
    """Normalise to alphanumerics + CJK only.

    This is what quote verification compares: PDF extraction inserts hyphens,
    line breaks and ligatures that carry no meaning, so punctuation and spaces
    are removed on both sides before the substring test.
    """
    return re.sub(r"[^0-9a-z\u3400-\u4dbf\u4e00-\u9fff]+", "", normalize(text).lower())


def clean(text: str) -> str:
    """Display-safe clean-up: whitespace only, typography left untouched."""
    if not text:
        return ""
    text = str(text).replace("\u00a0", " ").replace("\u3000", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    return text.strip()


def tokens(text: str) -> list:
    """Word tokens (Latin) plus single CJK characters, lower-cased."""
    norm = normalize(text).lower()
    latin = re.findall(r"[a-z0-9]+(?:[._%-][a-z0-9]+)*", norm)
    cjk = re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", norm)
    return latin + cjk


def token_recall(reference: list, candidate: list) -> float:
    """Multiset recall of candidate against reference (0..1)."""
    if not reference:
        return 1.0 if not candidate else 0.0
    from collections import Counter

    ref = Counter(reference)
    got = Counter(candidate)
    hit = sum(min(count, got.get(tok, 0)) for tok, count in ref.items())
    return hit / float(sum(ref.values()))


def clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    if space > limit * 0.55:
        cut = cut[:space]
    return cut.rstrip(" ,;:，；：") + "\u2026"


def is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (
        0x2E80 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0xFF00 <= code <= 0xFF60
        or 0x20000 <= code <= 0x2FA1F
    )


def join_lines(lines) -> str:
    """Join wrapped lines: no space between CJK characters, space elsewhere."""
    out = ""
    for raw in lines:
        line = str(raw).strip()
        if not line:
            continue
        if not out:
            out = line
            continue
        if is_cjk(out[-1]) or is_cjk(line[0]):
            out += line
        else:
            out += " " + line
    return out


# --------------------------------------------------------------------------- #
# subprocess
# --------------------------------------------------------------------------- #


def which(cmd: str, extra=()) -> str | None:
    found = shutil.which(cmd)
    if found:
        return found
    for candidate in extra:
        if candidate and os.path.exists(candidate):
            return candidate
    return None


SOFFICE_HINTS = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice",
    "/usr/lib/libreoffice/program/soffice",
    "/opt/libreoffice/program/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)


def soffice() -> str | None:
    return which("soffice", SOFFICE_HINTS) or which("libreoffice", SOFFICE_HINTS)


def run(cmd, timeout=600, env=None, cwd=None, max_out=8000):
    """Run a command, never raise. Returns dict(rc, out, err, missing).

    ``max_out`` bounds the captured stdout (tail only) so a chatty tool cannot
    blow up memory; callers that parse the output as data must raise it.
    """
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            env=env,
            cwd=cwd,
        )
        return {
            "rc": proc.returncode,
            "out": proc.stdout.decode("utf-8", "replace")[-max_out:],
            "err": proc.stderr.decode("utf-8", "replace")[-4000:],
            "missing": False,
            "cmd": [str(part) for part in cmd],
        }
    except FileNotFoundError:
        return {"rc": 127, "out": "", "err": "executable not found", "missing": True,
                "cmd": [str(part) for part in cmd]}
    except subprocess.TimeoutExpired:
        return {"rc": 124, "out": "", "err": "timeout after %ss" % timeout, "missing": False,
                "cmd": [str(part) for part in cmd]}
    except Exception as exc:                                  # pragma: no cover
        return {"rc": 1, "out": "", "err": "%s: %s" % (type(exc).__name__, exc),
                "missing": False, "cmd": [str(part) for part in cmd]}


# --------------------------------------------------------------------------- #
# logging
# --------------------------------------------------------------------------- #


class RunLog:
    """Append-only JSONL log; the file itself is the audit trail."""

    def __init__(self, path: str | None = None, reset: bool = False):
        self.path = path
        self.rows = []
        if path:
            ensure_dir(os.path.dirname(os.path.abspath(path)))
            try:
                if reset or not os.path.exists(path):
                    open(path, "w", encoding="utf-8").close()
            except OSError:
                self.path = None

    def add(self, event: str, **fields) -> dict:
        row = {"ts": now_iso(), "event": event}
        row.update(fields)
        self.rows.append(row)
        if self.path:
            try:
                with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            except OSError:
                self.path = None
        return row


# --------------------------------------------------------------------------- #
# font metrics (PIL optional, analytic fallback)
# --------------------------------------------------------------------------- #

_FONT_CACHE: dict = {}
_FONT_DIRS_LINUX = ("/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"))
_FONT_DIRS_WIN = (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),)

_FONT_ALIASES = {
    "arial": ("arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"),
    "helvetica": ("Arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"),
    "calibri": ("calibri.ttf", "carlito-regular.ttf", "LiberationSans-Regular.ttf"),
    "cambria": ("cambria.ttc", "caladea-regular.ttf", "LiberationSerif-Regular.ttf"),
    "times new roman": ("times.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"),
    "georgia": ("georgia.ttf", "DejaVuSerif.ttf"),
    "segoe ui": ("segoeui.ttf", "DejaVuSans.ttf"),
    "verdana": ("verdana.ttf", "DejaVuSans.ttf"),
    "tahoma": ("tahoma.ttf", "DejaVuSans.ttf"),
    "trebuchet ms": ("trebuc.ttf", "DejaVuSans.ttf"),
    "noto sans": ("NotoSans-Regular.ttf", "DejaVuSans.ttf"),
    "noto sans cjk sc": ("NotoSansCJKsc-Regular.otf", "NotoSansCJK-Regular.ttc", "wqy-zenhei.ttc"),
    "source han sans": ("SourceHanSans-Regular.otf", "NotoSansCJK-Regular.ttc"),
    "microsoft yahei": ("msyh.ttc", "msyh.ttf", "NotoSansCJK-Regular.ttc", "wqy-zenhei.ttc"),
    "simhei": ("simhei.ttf", "NotoSansCJK-Regular.ttc", "wqy-zenhei.ttc"),
    "simsun": ("simsun.ttc", "NotoSerifCJK-Regular.ttc"),
    "pingfang sc": ("PingFang.ttc", "NotoSansCJK-Regular.ttc"),
}


def _font_files() -> dict:
    """basename(lower) -> absolute path, scanned once."""
    if _FONT_CACHE.get("files"):
        return _FONT_CACHE["files"]
    index = {}
    dirs = _FONT_DIRS_WIN if os.name == "nt" else _FONT_DIRS_LINUX
    for root_dir in dirs:
        if not os.path.isdir(root_dir):
            continue
        for dirpath, _dirnames, filenames in os.walk(root_dir):
            for name in filenames:
                if name.lower().endswith((".ttf", ".ttc", ".otf")):
                    index.setdefault(name.lower(), os.path.join(dirpath, name))
    _FONT_CACHE["files"] = index
    return index


def find_font_file(name: str) -> str | None:
    if not name:
        return None
    key = name.strip().lower()
    index = _font_files()
    for alias in _FONT_ALIASES.get(key, ()):
        if alias.lower() in index:
            return index[alias.lower()]
    for basename, path in index.items():
        stem = re.sub(r"[^a-z0-9]", "", os.path.splitext(basename)[0])
        if stem and re.sub(r"[^a-z0-9]", "", key).startswith(stem[:12]):
            return path
    return None


def _pil_font(font_file: str | None, size_pt: float):
    try:
        from PIL import ImageFont  # type: ignore
    except Exception:
        return None
    if not font_file:
        return None
    key = (font_file, round(size_pt * 4))
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    try:
        font = ImageFont.truetype(font_file, max(6, int(round(size_pt * 4))))  # 4x for precision
    except Exception:
        font = None
    _FONT_CACHE[key] = font
    return font


def text_width_pt(text: str, size_pt: float, font_file: str | None = None) -> float:
    """Width of `text` in points at `size_pt`.

    CJK glyphs are counted as 1.0 em (correct for every CJK font in practice);
    Latin runs are measured with PIL when a real font file is available, else
    with a conservative per-character table.  The analytic path never fails,
    which keeps layout decisions deterministic even on a font-less machine.
    """
    if not text:
        return 0.0
    width = 0.0
    latin = []
    font = _pil_font(font_file, size_pt)
    scale = 0.25  # PIL was asked for size*4

    def flush() -> None:
        nonlocal width, latin
        if not latin:
            return
        chunk = "".join(latin)
        latin = []
        if font is not None:
            try:
                width += font.getlength(chunk) * scale
                return
            except Exception:
                pass
        for ch in chunk:
            if ch in " ":
                width += size_pt * 0.28
            elif ch in "iljtfr.,;:'!|":
                width += size_pt * 0.29
            elif ch in "mwMW@%":
                width += size_pt * 0.86
            elif ch.isupper():
                width += size_pt * 0.66
            else:
                width += size_pt * 0.52

    for ch in text:
        if is_cjk(ch):
            flush()
            width += size_pt * 1.0
        elif ch == "\t":
            flush()
            width += size_pt * 1.6
        else:
            latin.append(ch)
    flush()
    return width


def wrap_lines(text: str, size_pt: float, max_width_pt: float, font_file: str | None = None) -> list:
    """Greedy wrap that understands CJK (break anywhere) and Latin words."""
    text = (text or "").replace("\u00a0", " ")
    if not text.strip():
        return [""]
    tokens_ = []
    buf = ""
    for ch in text:
        if is_cjk(ch):
            if buf:
                tokens_.append(buf)
                buf = ""
            tokens_.append(ch)
        elif ch == " ":
            if buf:
                tokens_.append(buf)
                buf = ""
            tokens_.append(" ")
        else:
            buf += ch
    if buf:
        tokens_.append(buf)

    lines, current = [], ""
    for token in tokens_:
        candidate = current + token
        if current and text_width_pt(candidate.strip(), size_pt, font_file) > max_width_pt:
            lines.append(current.rstrip())
            current = "" if token == " " else token
        else:
            current = candidate
    if current.strip() or not lines:
        lines.append(current.rstrip())
    return lines


def text_height_pt(text: str, size_pt: float, max_width_pt: float,
                   font_file: str | None = None, line_factor: float = 1.20,
                   space_before_pt: float = 0.0, space_after_pt: float = 0.0,
                   newline_breaks: bool = True) -> dict:
    """Estimate rendered height of one paragraph (points) plus line count."""
    segments = str(text).split("\n") if newline_breaks else [str(text)]
    total_lines = 0
    for segment in segments:
        total_lines += max(1, len(wrap_lines(segment, size_pt, max_width_pt, font_file)))
    height = total_lines * size_pt * line_factor + space_before_pt + space_after_pt
    return {"height_pt": height, "lines": total_lines}


# --------------------------------------------------------------------------- #
# geometry helpers (EMU based, 914400 EMU per inch, 12700 EMU per point)
# --------------------------------------------------------------------------- #

EMU_PER_INCH = 914400
EMU_PER_PT = 12700


def emu_to_pt(value) -> float:
    return float(value) / EMU_PER_PT


def pt_to_emu(value: float) -> int:
    return int(round(float(value) * EMU_PER_PT))


def inches(value) -> float:
    return float(value) / EMU_PER_INCH


def safe_float(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def round_pt(value: float) -> float:
    return round(float(value) * 2.0) / 2.0      # half-point ladder


def json_safe(obj, depth=0):
    """Convert nested objects to JSON-friendly primitives."""
    if depth > 8:
        return str(obj)
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): json_safe(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [json_safe(v, depth + 1) for v in obj]
    return str(obj)
