#!/usr/bin/env python3
"""Source-bound, template-preserving academic PPTX toolkit.

Commands: inspect, build, adapt, diff, versions, rollback.  Content is supplied
as JSON; this module does not read a paper or infer scientific claims.  See
README.md beside this file for the schema.  Only python-pptx and Pillow are
required for building; LibreOffice is deliberately handled by exportoffice.py.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

try:  # python-pptx is required for real deck I/O, not for pure layout/fit logic.
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData, XyChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
    from pptx.util import Inches, Pt
    PPTX_AVAILABLE = True
    PPTX_IMPORT_ERROR = None
except ImportError as exc:  # pragma: no cover - exercised only without python-pptx
    PPTX_AVAILABLE = False
    PPTX_IMPORT_ERROR = str(exc)
    Presentation = CategoryChartData = XyChartData = None
    XL_CHART_TYPE = MSO_SHAPE_TYPE = PP_PLACEHOLDER = None

    def Inches(value):  # EMU constants are fixed by ECMA-376, not by python-pptx.
        return int(round(value * 914400))

    def Pt(value):
        return int(round(value * 12700))


class DeckKitError(ValueError):
    """An input or preservation error that must not produce a partial deck."""


def require_pptx():
    if not PPTX_AVAILABLE:
        raise DeckKitError("python-pptx is required for this operation but is not installed: "
                           f"{PPTX_IMPORT_ERROR}; install the declared runtime dependency instead of faking a deck")


LAYOUT_ALIASES = {
    "title": ("title slide", "title"),
    "section": ("section header", "section"),
    "content": ("title and content", "content with caption", "title and text"),
    "two_content": ("two content", "comparison"),
    "comparison": ("comparison", "two content"),
    "title_only": ("title only",),
    "blank": ("blank",),
    "picture": ("picture with caption", "content with caption"),
}
DEFAULT_LAYOUT_INDEX = {"title": 0, "content": 1, "section": 2,
                        "two_content": 3, "comparison": 4, "title_only": 5,
                        "blank": 6, "picture": 8}
SLIDE_RE = re.compile(r"ppt/slides/slide(\d+)\.xml$")
NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?%?")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: os.PathLike | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_json(path: os.PathLike | str) -> dict:
    with open(path, encoding="utf-8") as f:
        value = json.load(f)
    if not isinstance(value, dict):
        raise DeckKitError(f"JSON root must be an object: {path}")
    return value


def dump_json(value: dict, path: os.PathLike | str | None = None) -> None:
    text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def evidence_list(value) -> list[dict]:
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list) and all(isinstance(x, dict) for x in value):
        return value
    return []


def public_numbers(value) -> list[str]:
    """Collect displayed numeric tokens; figure/table locators are not claims."""
    found = []
    if isinstance(value, str):
        for match in NUMBER_RE.finditer(value):
            token = match.group(0)
            prefix = value[max(0, match.start() - 12):match.start()].lower()
            if re.search(r"(?:fig(?:ure)?|table|page|p\.)\s*$", prefix):
                continue
            found.append(token)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in {"page", "page_limit", "slide_count", "minutes", "time_min"}:
                found.extend(public_numbers(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            found.extend(public_numbers(item))
    return found


def normalized_text(value: str) -> str:
    return unicodedata.normalize("NFKC", value).replace("−", "-").replace("–", "-").replace(",", "")


def all_slides(spec: dict) -> list[dict]:
    slides = list(spec.get("slides") or []) + list(spec.get("qa_slides") or [])
    if not slides or not all(isinstance(s, dict) for s in slides):
        raise DeckKitError("spec.slides must contain slide objects (qa_slides are appended)")
    return slides


def preflight_spec(spec: dict) -> dict:
    """Fail on structural provenance and hard request-limit violations."""
    slides = all_slides(spec)
    request = spec.get("request") or {}
    if not isinstance(request, dict):
        raise DeckKitError("request must be an object")
    errors, warnings = [], []
    audience = request.get("audience", spec.get("audience"))
    time_min = request.get("time_min", spec.get("time_min"))
    if not isinstance(audience, str) or not audience.strip():
        errors.append("missing non-empty audience (top-level or request.audience)")
    if not isinstance(time_min, (int, float)) or isinstance(time_min, bool) or time_min <= 0:
        errors.append("time_min must be a positive number")
    exact = request.get("slide_count", spec.get("slide_count", spec.get("exact_slides")))
    maximum = request.get("page_limit", spec.get("page_limit", spec.get("max_slides")))
    if exact is not None and (not isinstance(exact, int) or isinstance(exact, bool) or exact < 1):
        errors.append("slide_count must be a positive integer")
    elif exact is not None and len(slides) != exact:
        errors.append(f"slide count {len(slides)} != requested exact count {exact}")
    if maximum is not None and (not isinstance(maximum, int) or isinstance(maximum, bool) or maximum < 1):
        errors.append("page_limit/max_slides must be a positive integer")
    elif maximum is not None and len(slides) > maximum:
        errors.append(f"slide count {len(slides)} exceeds page limit {maximum}")
    if request.get("audience") and spec.get("audience") and request["audience"] != spec["audience"]:
        errors.append("request.audience and top-level audience disagree")
    if request.get("time_min") and spec.get("time_min") and request["time_min"] != spec["time_min"]:
        errors.append("request.time_min and top-level time_min disagree")

    allocated = 0.0
    missing_minutes = []
    for i, slide in enumerate(slides, 1):
        if not str(slide.get("title") or "").strip():
            errors.append(f"slide {i}: title is required")
        if not str(slide.get("claim") or "").strip():
            errors.append(f"slide {i}: one explicit claim is required")
        notes = str(slide.get("notes") or "").strip()
        if len(notes) < 8:
            errors.append(f"slide {i}: explicit, meaningful speaker notes are required")
        visible = normalized_text(" ".join([str(slide.get("title") or "")] +
                                           [str(x.get("text", "")) if isinstance(x, dict) else str(x)
                                            for x in slide.get("body") or []]))
        if notes and normalized_text(notes) == visible.strip():
            errors.append(f"slide {i}: notes must not merely repeat slide text")
        evs = evidence_list(slide.get("evidence"))
        if not evs:
            errors.append(f"slide {i}: evidence object/list is required")
        for j, ev in enumerate(evs, 1):
            if not str(ev.get("doc") or "").strip():
                errors.append(f"slide {i} evidence {j}: doc is required")
            if not any(ev.get(k) not in (None, "", []) for k in
                       ("page", "figure", "table", "quote", "section", "source_text", "source_text_path")):
                errors.append(f"slide {i} evidence {j}: add page/figure/table/quote/section locator")
        image = slide.get("image")
        if image and not (image.get("caption") if isinstance(image, dict) else slide.get("caption")):
            errors.append(f"slide {i}: every image requires a caption")
        if image and slide.get("chart"):
            errors.append(f"slide {i}: choose image OR native chart, not both")
        minutes = slide.get("minutes")
        if minutes is None:
            missing_minutes.append(i)
        elif not isinstance(minutes, (int, float)) or isinstance(minutes, bool) or minutes < 0:
            errors.append(f"slide {i}: minutes must be a non-negative number")
        else:
            allocated += float(minutes)
    if missing_minutes:
        warnings.append(f"slides without explicit minutes: {missing_minutes}; timing is not fully allocated")
    if isinstance(time_min, (int, float)) and not isinstance(time_min, bool):
        if allocated > float(time_min) + 1e-9:
            errors.append(f"allocated minutes {allocated:g} exceed time limit {time_min:g}")
        if not missing_minutes and allocated <= 0:
            errors.append("slide minutes must allocate positive presentation time")
    if errors:
        raise DeckKitError("Spec preflight failed:\n - " + "\n - ".join(errors))
    return {"slide_count": len(slides), "audience": audience, "time_min": time_min,
            "allocated_minutes": allocated, "warnings": warnings,
            "slide_count_exact": exact, "page_limit": maximum}


def iter_template_layouts(prs) -> list[dict]:
    """Enumerate layouts across ALL masters, with stable part identity."""
    entries = []
    for mi, master in enumerate(prs.slide_masters):
        for li, layout in enumerate(master.slide_layouts):
            entries.append({"master_index": mi, "master_layout_index": li,
                            "global_index": len(entries), "layout": layout,
                            "name": layout.name,
                            "part": str(layout.part.partname).lstrip("/")})
    return entries


def _layout_record(entry, requested, selection, fallback=False, extra=None) -> dict:
    record = {"requested": requested, "resolved": entry["name"],
              "layout_part": entry["part"], "layout_partname": entry["part"],
              "master_index": entry["master_index"],
              "master_layout_index": entry["master_layout_index"],
              "layout_index": entry["global_index"],
              "selection": selection, "fallback": bool(fallback)}
    if extra:
        record.update(extra)
    return record


def _entry_for_index(entries, idx, master_index):
    if isinstance(idx, bool) or not isinstance(idx, int):
        raise DeckKitError(f"layout_index must be an integer or null (null means unspecified): {idx!r}")
    if master_index is not None:
        scoped = [e for e in entries if e["master_index"] == master_index]
        if not 0 <= idx < len(scoped):
            raise DeckKitError(f"layout_index {idx} out of range for master {master_index} "
                               f"({len(scoped)} layouts)")
        return scoped[idx]
    if not 0 <= idx < len(entries):
        raise DeckKitError(f"layout_index {idx} out of range across all masters ({len(entries)} layouts)")
    return entries[idx]


def resolve_layout(prs: "Presentation", slide_spec: dict) -> tuple[object, dict]:
    """Select a REAL template layout. Null selectors mean 'not specified'.

    Exact selection precedence: layout_part > layout_name > layout_index.
    All masters are searched; ambiguous names must be disambiguated with
    layout_master_index or layout_part so inheritance is never guessed.
    """
    entries = iter_template_layouts(prs)
    if not entries:
        raise DeckKitError("template has no slide layouts")
    requested_name = slide_spec.get("layout_name")
    requested_part = slide_spec.get("layout_part") or slide_spec.get("layout_partname")
    requested_index = slide_spec.get("layout_index")  # explicit null is ignored
    master_index = slide_spec.get("layout_master_index")
    if master_index is not None and (isinstance(master_index, bool) or not isinstance(master_index, int)
                                     or not any(e["master_index"] == master_index for e in entries)):
        raise DeckKitError(f"layout_master_index does not identify a template master: {master_index!r}")
    evidence_request = {"requested_layout_name": requested_name,
                        "requested_layout_index": requested_index,
                        "requested_layout_part": requested_part,
                        "requested_master_index": master_index}
    if requested_part is not None:
        wanted = str(requested_part).lstrip("/")
        matches = [e for e in entries if e["part"] == wanted]
        if len(matches) != 1:
            raise DeckKitError(f"layout_part {requested_part!r} does not identify exactly one template layout; "
                               f"matches={[e['part'] for e in matches]}")
        return matches[0]["layout"], _layout_record(matches[0], requested_part, "layout_part",
                                                    extra=evidence_request)
    if requested_name is not None:
        matches = [e for e in entries if e["name"] == requested_name and
                   (master_index is None or e["master_index"] == master_index)]
        if not matches:
            raise DeckKitError(f"exact template layout_name not found: {requested_name}")
        if len(matches) > 1:
            raise DeckKitError(f"layout_name {requested_name!r} is ambiguous across masters; supply "
                               f"layout_master_index or layout_part. Candidates="
                               f"{[(e['master_index'], e['part']) for e in matches]}")
        return matches[0]["layout"], _layout_record(matches[0], requested_name, "layout_name",
                                                    extra=evidence_request)
    if requested_index is not None:
        entry = _entry_for_index(entries, requested_index, master_index)
        return entry["layout"], _layout_record(entry, requested_index, "layout_index",
                                               extra=evidence_request)
    logical = slide_spec.get("layout", "content")
    aliases = LAYOUT_ALIASES.get(logical, (str(logical),))
    for alias in aliases:
        matches = [e for e in entries if alias.lower() in (e["name"] or "").lower() and
                   (master_index is None or e["master_index"] == master_index)]
        if matches:
            entry = matches[0]
            extra = dict(evidence_request)
            if len(matches) > 1:
                extra["alias_candidates"] = [e["part"] for e in matches]
            return entry["layout"], _layout_record(entry, logical, "alias",
                                                   fallback=alias != aliases[0], extra=extra)
    idx = DEFAULT_LAYOUT_INDEX.get(logical, min(1, len(entries) - 1))
    entry = entries[min(idx, len(entries) - 1)]
    return entry["layout"], _layout_record(entry, logical, "default_fallback", fallback=True,
                                           extra=evidence_request)


def remove_template_slides(prs: Presentation) -> int:
    """Remove template example slides, not masters/layouts/theme parts."""
    slide_ids = list(prs.slides._sldIdLst)  # python-pptx has no public delete API
    for slide_id in slide_ids:
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)
    return len(slide_ids)


def _same_shape(a, b) -> bool:
    return a is not None and b is not None and a._element is b._element


def placeholder(slide, role: str, explicit_idx=None):
    if explicit_idx is not None:
        for ph in slide.placeholders:
            if ph.placeholder_format.idx == explicit_idx:
                return ph
        raise DeckKitError(f"{role}_placeholder_idx {explicit_idx} is absent on this slide")
    if role == "title":
        return slide.shapes.title
    if role == "body":
        bodies = body_placeholders(slide)
        return bodies[0] if bodies else None
    title = slide.shapes.title
    candidates = []
    for ph in slide.placeholders:
        if title is not None and _same_shape(ph, title):
            continue
        try:
            phtype = ph.placeholder_format.type
        except ValueError:
            continue
        if role == "picture" and phtype == PP_PLACEHOLDER.PICTURE:
            candidates.append(ph)
    return candidates[0] if candidates else None


def body_placeholders(slide, explicit_idx=None) -> list:
    """All usable text body/content placeholders, ordered by placeholder idx.

    Comparison/two-content layouts legitimately have more than one. SUBTITLE is
    used only when no real body/content placeholder exists.
    """
    if explicit_idx is not None:
        ph = placeholder(slide, "body", explicit_idx)
        return [ph]
    title = slide.shapes.title
    bodies, subtitles = [], []
    for ph in slide.placeholders:
        if title is not None and _same_shape(ph, title):
            continue
        try:
            phtype = ph.placeholder_format.type
        except ValueError:
            continue
        if phtype in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT,
                      PP_PLACEHOLDER.VERTICAL_BODY, PP_PLACEHOLDER.VERTICAL_OBJECT):
            bodies.append(ph)
        elif phtype == PP_PLACEHOLDER.SUBTITLE:
            subtitles.append(ph)
    ordered = sorted(bodies, key=lambda p: p.placeholder_format.idx)
    return ordered or subtitles


def caption_placeholder(slide, used_shapes=(), explicit_idx=None):
    """A real template placeholder for a caption, never the body slot in use."""
    if explicit_idx is not None:
        ph = placeholder(slide, "body", explicit_idx)
        if any(_same_shape(ph, used) for used in used_shapes):
            raise DeckKitError(f"caption_placeholder_idx {explicit_idx} is already used for body text")
        return ph
    candidates = [ph for ph in body_placeholders(slide)
                  if not any(_same_shape(ph, used) for used in used_shapes)]
    if not candidates:
        return None
    # Caption slots are typically the smaller/lower text placeholder.
    return min(candidates, key=lambda p: (int(p.width) * int(p.height), p.placeholder_format.idx))


def char_em(ch: str) -> float:
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 1.0
    if ch.isspace():
        return 0.28
    if ch.isupper() or ch.isdigit():
        return 0.60
    if ch in "iljtf.,:;!|'":
        return 0.28
    return 0.52


def text_ems(text: str) -> float:
    return sum(char_em(c) for c in text)


def wrap_estimate(text: str, capacity_ems: float) -> int:
    """Deterministic Latin/CJK line estimate (does not claim renderer parity)."""
    if not text:
        return 1
    capacity_ems = max(1.0, capacity_ems)
    lines = 0
    for raw in text.splitlines() or [""]:
        current = 0.0
        count = 1
        for ch in raw:
            width = char_em(ch)
            if current + width > capacity_ems and current:
                count += 1
                current = width
            else:
                current += width
        lines += count
    return max(1, lines)


def body_paragraphs(body) -> list[dict]:
    if body is None:
        return []
    if isinstance(body, str):
        body = [body]
    if not isinstance(body, list):
        raise DeckKitError("body must be a string or list")
    result = []
    for item in body:
        if isinstance(item, str):
            result.append({"text": item, "level": 0})
        elif isinstance(item, dict) and str(item.get("text") or "").strip():
            level = item.get("level", 0)
            if not isinstance(level, int) or not 0 <= level <= 8:
                raise DeckKitError("body paragraph level must be an integer from 0 to 8")
            result.append({"text": str(item["text"]), "level": level})
        else:
            raise DeckKitError("each body item needs text (string or object)")
    return result


def fit_body(tf, body, width: int, height: int, base_size=None, min_size=None,
             estimate_size=18) -> dict:
    """Write body text while preserving template typography by default.

    base_size=None (the default) leaves run sizes and paragraph spacing
    INHERITED from the layout/master when the estimated inherited size fits.
    Explicit local sizes/space_after are written only when the caller requested
    a size or the text would overflow at the assumed inherited size. The
    inherited size itself cannot be read reliably by python-pptx, so
    estimate_size (documented default 18 pt) is used for estimation only and is
    recorded honestly in the returned evidence.
    """
    paragraphs = body_paragraphs(body)
    if min_size is None:
        min_size = 16
    if isinstance(min_size, bool) or not isinstance(min_size, (int, float)) or min_size < 14:
        raise DeckKitError("min_font_size must be numeric and >= 14 pt")
    if base_size is not None:
        if isinstance(base_size, bool) or not isinstance(base_size, (int, float)):
            raise DeckKitError("font_size must be numeric or null (null keeps inherited sizes)")
        if base_size < min_size:
            raise DeckKitError("font_size cannot be below min_font_size")
        estimate_base = float(base_size)
    else:
        if isinstance(estimate_size, bool) or not isinstance(estimate_size, (int, float)) or estimate_size < min_size:
            raise DeckKitError("estimate_size must be numeric and >= min_font_size")
        estimate_base = float(estimate_size)
    tf.clear()
    tf.word_wrap = True
    width_pt = max(1.0, (width - tf.margin_left - tf.margin_right) / 12700.0)
    height_pt = max(1.0, (height - tf.margin_top - tf.margin_bottom) / 12700.0)
    chosen = None
    estimates = []
    for size in range(int(math.ceil(estimate_base)), int(math.floor(min_size)) - 1, -1):
        if size < min_size:
            continue
        lines = 0
        for paragraph in paragraphs:
            # Indent reserves horizontal room; 1 em safety covers bullet glyphs.
            capacity = width_pt / size - 1.7 - 0.65 * paragraph["level"]
            lines += wrap_estimate(paragraph["text"], capacity)
        needed = lines * size * 1.22 + max(0, len(paragraphs) - 1) * 4
        estimates.append({"size_pt": size, "estimated_lines": lines, "needed_pt": round(needed, 1)})
        if needed <= height_pt:
            chosen = size
            break
    if chosen is None and paragraphs:
        raise DeckKitError("body cannot fit at readable minimum %.1f pt; split or shorten it. Estimates: %s" %
                           (min_size, json.dumps(estimates[-1], ensure_ascii=False)))
    chosen = chosen or int(math.ceil(estimate_base))
    # Explicit caller size always wins; otherwise only a real overflow fix
    # justifies overriding inherited size/spacing.
    apply_override = bool(paragraphs) and (base_size is not None or chosen < estimate_base)
    for i, item in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = item["text"]
        p.level = item["level"]
        if apply_override:
            p.space_after = Pt(4)
            for run in p.runs:
                # Size is local overflow control; font family and color still inherit.
                run.font.size = Pt(chosen)
    return {"font_size_pt": chosen if apply_override else None,
            "estimated_size_pt": chosen,
            "inherited_estimate_pt": estimate_base if base_size is None else None,
            "min_font_size_pt": min_size,
            "local_size_override": apply_override,
            "space_after_pt": 4 if apply_override else None,
            "spacing_preserved": not apply_override,
            "estimates": estimates, "shrunk": chosen < estimate_base}


def set_title(slide, text: str, explicit_idx=None, base_size=44, min_size=20) -> dict:
    ph = placeholder(slide, "title", explicit_idx)
    if ph is None:
        raise DeckKitError("selected layout has no title placeholder; choose a titled layout")
    if (isinstance(base_size, bool) or not isinstance(base_size, (int, float)) or
            isinstance(min_size, bool) or not isinstance(min_size, (int, float)) or
            min_size < 18 or base_size < min_size):
        raise DeckKitError("title sizes require base_size >= min_size >= 18 pt")
    tf = ph.text_frame
    tf.clear()
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    width_pt = max(1.0, (ph.width - tf.margin_left - tf.margin_right) / 12700.0)
    height_pt = max(1.0, (ph.height - tf.margin_top - tf.margin_bottom) / 12700.0)
    candidates = [float(base_size)] + [float(x) for x in range(int(math.ceil(base_size)) - 1,
                                                               int(math.floor(min_size)) - 1, -1)]
    chosen, lines = None, 0
    for size in candidates:
        if size < min_size or size > base_size:
            continue
        lines = wrap_estimate(text, width_pt / size - 0.4)
        if lines * size * 1.15 <= height_pt:
            chosen = size
            break
    if chosen is None:
        raise DeckKitError(f"title cannot fit at readable minimum {min_size} pt; shorten the CJK/Latin title")
    # Leave size inherited when the template's normal title size fits.  Apply a
    # local size only when fitting was actually needed or caller requested one.
    explicit = chosen < base_size or base_size != 44
    if explicit:
        for run in p.runs:
            run.font.size = Pt(chosen)
    return {"font_size_pt": chosen, "min_font_size_pt": min_size,
            "estimated_lines": lines, "shrunk": chosen < base_size,
            "local_size_override": explicit}


def set_notes(slide, notes: str) -> None:
    tf = slide.notes_slide.notes_text_frame
    tf.clear()
    tf.text = notes


def _box(shape) -> tuple[int, int, int, int]:
    return int(shape.left), int(shape.top), int(shape.width), int(shape.height)


def validate_image(path_value) -> tuple[str, tuple[int, int], str]:
    path = Path(path_value)
    if not path.is_file():
        raise DeckKitError(f"image not found: {path}")
    try:
        from PIL import Image
        with Image.open(path) as im:
            size = im.size
            im.verify()
    except Exception as exc:
        raise DeckKitError(f"invalid image {path}: {exc}") from exc
    if min(size) <= 0:
        raise DeckKitError(f"invalid image dimensions: {path}")
    return str(path), size, sha256_file(path)


def fit_caption_text(tf, caption: str, width: int, height: int, inherited_ok=False) -> dict:
    """Fit caption text into an existing text frame; 10 pt readable minimum.

    With inherited_ok=True (a real template caption placeholder) no local size
    is written while the estimated inherited 11 pt fits.
    """
    tf.clear()
    tf.word_wrap = True
    tf.paragraphs[0].text = caption
    width_pt = max(1.0, (width - tf.margin_left - tf.margin_right) / 12700.0)
    height_pt = max(1.0, (height - tf.margin_top - tf.margin_bottom) / 12700.0)
    chosen = None
    for size in (11, 10):
        if wrap_estimate(caption, width_pt / size - 0.3) * size * 1.15 <= height_pt:
            chosen = size
            break
    if chosen is None:
        raise DeckKitError("caption is too long for its readable 10 pt minimum; shorten the caption")
    override = not (inherited_ok and chosen == 11)
    if override:
        for run in tf.paragraphs[0].runs:
            run.font.size = Pt(chosen)
    return {"font_size_pt": chosen if override else None, "estimated_size_pt": chosen,
            "local_size_override": override}


def add_caption(slide, caption: str, box) -> object:
    x, y, w, h = box
    cap_h = min(Inches(0.48), max(Inches(0.28), h // 6))
    shape = slide.shapes.add_textbox(x, y + h - cap_h, w, cap_h)
    shape.name = "deckkit_caption"
    fit_caption_text(shape.text_frame, caption, w, cap_h)
    return shape


def insert_picture_contain(picture_ph, path: str, iw: int, ih: int):
    """Insert into a REAL picture placeholder without crop or distortion.

    python-pptx insert_picture crops to fill the placeholder; reset every crop
    and resize to contained aspect-preserving geometry inside the original box.
    """
    x, y, w, h = _box(picture_ph)
    pic = picture_ph.insert_picture(path)
    pic.crop_left = pic.crop_top = pic.crop_right = pic.crop_bottom = 0
    scale = min(w / iw, h / ih)
    draw_w, draw_h = max(1, int(iw * scale)), max(1, int(ih * scale))
    pic.left = x + (w - draw_w) // 2
    pic.top = y + (h - draw_h) // 2
    pic.width, pic.height = draw_w, draw_h
    return pic


def add_figure(slide, image_spec, caption, box, picture_ph=None, caption_ph=None,
               caption_shape=None) -> dict:
    if isinstance(image_spec, str):
        path, caption = image_spec, caption
        alt_text = caption
    elif isinstance(image_spec, dict):
        path = image_spec.get("path")
        caption = image_spec.get("caption", caption)
        alt_text = image_spec.get("alt_text", caption)
    else:
        raise DeckKitError("image must be a path or object")
    path, (iw, ih), digest = validate_image(path)
    x, y, w, h = box
    caption_target = None
    if caption_shape is not None:
        # Reuse the previous caption object on local replacement: no duplicates.
        cap_h = 0
    else:
        cap_h = min(Inches(0.48), max(Inches(0.28), h // 6)) if (caption and caption_ph is None) else 0
    available_h = max(1, h - cap_h)
    if picture_ph is not None:
        pic = insert_picture_contain(picture_ph, path, iw, ih)
        placement = "picture_placeholder"
    else:
        scale = min(w / iw, available_h / ih)
        draw_w, draw_h = max(1, int(iw * scale)), max(1, int(ih * scale))
        pic = slide.shapes.add_picture(path, x + (w - draw_w) // 2,
                                       y + (available_h - draw_h) // 2, draw_w, draw_h)
        placement = "free_picture_contained"
    pic.name = "deckkit_source_figure"
    pic._element.nvPicPr.cNvPr.set("descr", alt_text or "Source figure")
    if caption:
        if caption_shape is not None:
            fit_caption_text(caption_shape.text_frame, caption,
                             caption_shape.width, caption_shape.height,
                             inherited_ok=bool(getattr(caption_shape, "is_placeholder", False)))
            caption_target = (f"placeholder_idx_{caption_shape.placeholder_format.idx}"
                              if getattr(caption_shape, "is_placeholder", False) else caption_shape.name)
        elif caption_ph is not None:
            fit_caption_text(caption_ph.text_frame, caption, caption_ph.width,
                             caption_ph.height, inherited_ok=True)
            caption_target = f"placeholder_idx_{caption_ph.placeholder_format.idx}"
        else:
            cap_shape = add_caption(slide, caption, box)
            caption_target = cap_shape.name
    return {"path": path, "sha256": digest, "pixel_size": [iw, ih],
            "caption": caption, "aspect_ratio_preserved": True, "crop": [0, 0, 0, 0],
            "placement": placement, "caption_target": caption_target}


def _finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise DeckKitError(f"{label}: chart values must be finite real numbers (or null for categories)")
    return value


def chart_payload(chart: dict) -> tuple[object, str, dict]:
    if not isinstance(chart, dict):
        raise DeckKitError("chart must be an object containing supplied source data")
    kind = chart.get("type", "column")
    types = {"bar": XL_CHART_TYPE.BAR_CLUSTERED, "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
             "line": XL_CHART_TYPE.LINE_MARKERS, "pie": XL_CHART_TYPE.PIE,
             "scatter": XL_CHART_TYPE.XY_SCATTER}
    if kind not in types:
        raise DeckKitError(f"unsupported native chart type {kind}; use {sorted(types)}")
    series = chart.get("series")
    if not isinstance(series, list) or not series:
        raise DeckKitError("chart.series must contain actual supplied data; never substitute invented data")
    snapshot = {"type": kind, "categories": chart.get("categories"), "series": []}
    if kind == "scatter":
        data = XyChartData()
        for i, item in enumerate(series, 1):
            points = item.get("points")
            if not isinstance(points, list) or not points:
                raise DeckKitError("scatter series need points: [[x,y], ...]")
            s = data.add_series(str(item.get("name") or f"Series {i}"))
            clean = []
            for point in points:
                if not isinstance(point, (list, tuple)) or len(point) != 2:
                    raise DeckKitError("each scatter point must be [x,y]")
                x = _finite_number(point[0], "scatter x")
                y = _finite_number(point[1], "scatter y")
                s.add_data_point(x, y)
                clean.append([x, y])
            snapshot["series"].append({"name": item.get("name"), "points": clean})
    else:
        categories = chart.get("categories")
        if not isinstance(categories, list) or not categories:
            raise DeckKitError("category chart needs non-empty categories")
        data = CategoryChartData()
        data.categories = [str(x) for x in categories]
        snapshot["categories"] = list(categories)
        for i, item in enumerate(series, 1):
            values = item.get("values")
            if not isinstance(values, list) or len(values) != len(categories):
                raise DeckKitError("each series values list must exactly match categories length")
            clean = [None if x is None else _finite_number(x, "chart value") for x in values]
            if all(x is None for x in clean):
                raise DeckKitError("chart series cannot be entirely null")
            data.add_series(str(item.get("name") or f"Series {i}"), clean)
            snapshot["series"].append({"name": item.get("name"), "values": clean})
    for key in ("title", "x_axis_title", "y_axis_title", "caption"):
        if chart.get(key) is not None:
            snapshot[key] = chart[key]
    return data, types[kind], snapshot


def add_native_chart(slide, chart_spec: dict, box, caption_ph=None) -> dict:
    data, chart_type, snapshot = chart_payload(chart_spec)
    x, y, w, h = box
    caption = chart_spec.get("caption")
    # A real caption slot owns its own geometry. Reserve caption height only
    # when a separate textbox will share the chart's region.
    cap_h = min(Inches(0.48), max(Inches(0.28), h // 6)) if caption and caption_ph is None else 0
    frame = slide.shapes.add_chart(chart_type, x, y, w, h - cap_h, data)
    chart = frame.chart
    if chart_spec.get("title"):
        chart.has_title = True
        chart.chart_title.text_frame.text = str(chart_spec["title"])
    if chart_spec.get("x_axis_title") and chart_type != XL_CHART_TYPE.PIE:
        chart.category_axis.has_title = True
        chart.category_axis.axis_title.text_frame.text = str(chart_spec["x_axis_title"])
    if chart_spec.get("y_axis_title") and chart_type != XL_CHART_TYPE.PIE:
        chart.value_axis.has_title = True
        chart.value_axis.axis_title.text_frame.text = str(chart_spec["y_axis_title"])
    if caption:
        if caption_ph is not None:
            fit_caption_text(caption_ph.text_frame, str(caption), caption_ph.width,
                             caption_ph.height, inherited_ok=True)
            snapshot["caption_target"] = f"placeholder_idx_{caption_ph.placeholder_format.idx}"
        else:
            cap_shape = add_caption(slide, str(caption), box)
            snapshot["caption_target"] = cap_shape.name
    else:
        snapshot["caption_target"] = None
    snapshot["native_editable"] = True
    return snapshot


def evidence_sidecar_path(deck_path) -> Path:
    path = Path(deck_path)
    return path.with_name(path.stem + "_evidence.json")


def build_deck(spec: dict, out_path, base_dir=None) -> dict:
    request = preflight_spec(spec)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    template = spec.get("template")
    if not template and not spec.get("allow_missing_template"):
        raise DeckKitError(
            "spec.template is required: this workflow adapts content to a real supplied template. "
            "Set allow_missing_template: true ONLY for explicitly synthetic/default-stock-theme "
            "development fixtures; such decks are not template adaptations.")
    require_pptx()
    prs = Presentation(str(template)) if template else Presentation()
    changes = []
    if not template:
        changes.append({"what": "stock_default_theme_used",
                        "why": "allow_missing_template was explicitly set; no real template inheritance claimed"})
    removed = remove_template_slides(prs)
    if removed:
        changes.append({"what": "removed_template_example_slides", "count": removed,
                        "why": "masters/layouts/theme retained; example pages are not deck content"})
    mapping = {"schema_version": 3, "synthetic": bool(spec.get("synthetic", False)),
               "request": request, "title": spec.get("title"),
               "uncertainty": spec.get("uncertainty", []),
               "template": {"path": str(template) if template else None,
                            "sha256": sha256_file(template) if template else None,
                            "required": True,
                            "allow_missing_template": bool(spec.get("allow_missing_template")),
                            "stock_default_theme": not bool(template)},
               "slides": [], "change_records": changes, "warnings": list(request["warnings"])}
    for i, slide_spec in enumerate(all_slides(spec), 1):
        layout, layout_record = resolve_layout(prs, slide_spec)
        slide = prs.slides.add_slide(layout)
        title_fit = set_title(slide, str(slide_spec["title"]), slide_spec.get("title_placeholder_idx"),
                              slide_spec.get("title_font_size", 44), slide_spec.get("min_title_font_size", 20))
        if title_fit["shrunk"]:
            changes.append({"slide": i, "what": "title_font_fit", "after_pt": title_fit["font_size_pt"],
                            "minimum_pt": title_fit["min_font_size_pt"]})
        if slide_spec.get("subtitle"):
            sub = placeholder(slide, "body")
            if sub is None:
                raise DeckKitError(f"slide {i}: subtitle requested but no subtitle/body placeholder exists")
            fit_body(sub.text_frame, str(slide_spec["subtitle"]), sub.width, sub.height, 20, 16)
        if layout_record["fallback"]:
            changes.append({"slide": i, "what": "layout_fallback", **layout_record})
        body = body_paragraphs(slide_spec.get("body"))
        bodies_spec = slide_spec.get("bodies")
        if bodies_spec is not None:
            if body:
                raise DeckKitError(f"slide {i}: use body OR bodies (multi-slot comparison), not both")
            if not isinstance(bodies_spec, list) or not bodies_spec:
                raise DeckKitError(f"slide {i}: bodies must be a non-empty list of "
                                   "{placeholder_idx, body} slot objects")
        visual = slide_spec.get("image") or slide_spec.get("chart")
        caption_text = slide_spec.get("caption")
        if isinstance(slide_spec.get("image"), dict):
            caption_text = slide_spec["image"].get("caption", caption_text)
        if isinstance(slide_spec.get("chart"), dict):
            caption_text = slide_spec["chart"].get("caption", caption_text)
        used_text_slots = []
        body_fits = []
        fit = None
        if bodies_spec is not None:
            # Comparison/two-content: fill each requested REAL slot or fail.
            available = {ph.placeholder_format.idx: ph for ph in body_placeholders(slide)}
            for slot in bodies_spec:
                if not isinstance(slot, dict) or "body" not in slot:
                    raise DeckKitError(f"slide {i}: each bodies entry needs placeholder_idx and body")
                idx = slot.get("placeholder_idx")
                if idx not in available:
                    raise DeckKitError(f"slide {i}: unsupported slot combination; body placeholder idx {idx} "
                                       f"is absent on layout {layout_record['resolved']} "
                                       f"(available: {sorted(available)})")
                ph = available[idx]
                used_text_slots.append(ph)
                fit = fit_body(ph.text_frame, slot["body"], ph.width, ph.height,
                               slot.get("font_size", slide_spec.get("font_size")),
                               slot.get("min_font_size", slide_spec.get("min_font_size")))
                body_fits.append({"placeholder_idx": idx, **fit})
                if fit["shrunk"]:
                    changes.append({"slide": i, "what": "body_font_fit", "placeholder_idx": idx,
                                    "after_pt": fit["font_size_pt"], "minimum_pt": fit["min_font_size_pt"]})
            fit = None
            body_ph = None
        else:
            body_ph = placeholder(slide, "body", slide_spec.get("body_placeholder_idx")) if (body or visual) else None
            if body and body_ph is None:
                raise DeckKitError(f"slide {i}: unsupported slot combination; body text was supplied but layout "
                                   f"{layout_record['resolved']!r} has no text body placeholder. Choose a content/"
                                   "comparison layout or move the text to notes instead of dropping it.")
            if (body or visual) and body_ph is None and placeholder(slide, "picture") is None:
                raise DeckKitError(f"slide {i}: selected layout has no usable content/picture placeholder")
        picture_ph = placeholder(slide, "picture") if visual else None
        if picture_ph is not None and body_ph is not None and _same_shape(picture_ph, body_ph):
            picture_ph = None
        if body_ph is not None and body:
            used_text_slots.append(body_ph)
        # A picture-with-caption layout's real picture slot wins for visual-only
        # content; its text placeholder remains available for the caption. On a
        # content layout, the content slot supplies visual geometry and must NOT
        # also be overwritten with caption text.
        visual_slot = None
        if visual and picture_ph is not None and not body and bodies_spec is None:
            visual_slot = picture_ph
            region = _box(picture_ph)
        else:
            visual_slot = body_ph if visual else None
            region = _box(body_ph) if body_ph is not None else None
        if region is None and picture_ph is not None:
            region = _box(picture_ph)
        if region is None and visual:
            region = (int(prs.slide_width * 0.08), int(prs.slide_height * 0.23),
                      int(prs.slide_width * 0.84), int(prs.slide_height * 0.65))
        if body:
            if visual and region:
                x, y, w, h = region
                gap = int(w * 0.04)
                body_w = int((w - gap) * 0.47)
                body_ph.left, body_ph.top, body_ph.width, body_ph.height = x, y, body_w, h
                region = (x + body_w + gap, y, w - body_w - gap, h)
            fit = fit_body(body_ph.text_frame, body, body_ph.width, body_ph.height,
                           slide_spec.get("font_size"), slide_spec.get("min_font_size"))
            body_fits.append({"placeholder_idx": body_ph.placeholder_format.idx, **fit})
            if fit["shrunk"]:
                changes.append({"slide": i, "what": "body_font_fit", "after_pt": fit["font_size_pt"],
                                "minimum_pt": fit["min_font_size_pt"]})
        caption_ph = None
        if visual and caption_text:
            caption_exclusions = used_text_slots + ([visual_slot] if visual_slot is not None else [])
            caption_ph = caption_placeholder(slide, caption_exclusions,
                                             slide_spec.get("caption_placeholder_idx"))
        image_record, chart_record = None, None
        if slide_spec.get("image"):
            use_picture_ph = picture_ph if (picture_ph is not None and not body and bodies_spec is None) else None
            image_record = add_figure(slide, slide_spec["image"], slide_spec.get("caption"), region,
                                      picture_ph=use_picture_ph, caption_ph=caption_ph)
        elif slide_spec.get("chart"):
            chart_record = add_native_chart(slide, slide_spec["chart"], region, caption_ph=caption_ph)
        set_notes(slide, str(slide_spec["notes"]))
        slide_texts = [s.text for s in slide.shapes if getattr(s, "has_text_frame", False)]
        content_sha = sha256_bytes(("\n".join(slide_texts) + "\n\x00notes\x00\n" +
                                    str(slide_spec["notes"])).encode("utf-8"))
        mapping["slides"].append({"slide_index": i, "title": slide_spec["title"],
                                  "content_sha256": content_sha,
                                  "claim": slide_spec["claim"], "evidence": evidence_list(slide_spec["evidence"]),
                                  "layout": layout_record, "notes_present": True,
                                  "minutes": slide_spec.get("minutes"), "title_fit": title_fit,
                                  "body_fit": fit, "body_fits": body_fits,
                                  "uncertainty": slide_spec.get("uncertainty", []),
                                  "image": image_record, "chart": chart_record})
    prs.core_properties.title = str(spec.get("title") or "Academic presentation")
    prs.core_properties.subject = "Source-bound academic slides; mechanical provenance only"
    prs.core_properties.comments = "Built by deckkit.py; claims require human source verification."
    prs.save(out)
    # Bind every selection to the inheritance chain in the saved PPTX, not just
    # to the in-memory layout object requested before serialization.
    saved = Presentation(str(out))
    if len(saved.slides) != len(mapping["slides"]):
        raise DeckKitError("saved PPTX slide count differs from the evidence map")
    for slide, rec in zip(saved.slides, mapping["slides"]):
        actual_part = str(slide.slide_layout.part.partname).lstrip("/")
        selected_part = rec["layout"]["layout_part"]
        rec["layout_binding"] = {"selected_layout_part": selected_part,
                                 "actual_layout_part": actual_part,
                                 "actual_layout_name": slide.slide_layout.name,
                                 "matches": actual_part == selected_part}
        if actual_part != selected_part:
            raise DeckKitError(f"slide {rec['slide_index']}: saved layout inheritance {actual_part!r} "
                               f"does not match selected template layout {selected_part!r}")
    mapping["pptx"] = str(out)
    mapping["sha256"] = sha256_file(out)
    evidence = evidence_sidecar_path(out)
    dump_json(mapping, evidence)
    return {"pptx": str(out), "evidence": str(evidence), "slides": len(mapping["slides"]),
            "sha256": mapping["sha256"], "warnings": mapping["warnings"]}


def _notes_text(slide) -> str:
    if not slide.has_notes_slide:
        return ""
    tf = slide.notes_slide.notes_text_frame
    return tf.text if tf is not None else ""


def inspect_deck(path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise DeckKitError(f"PPTX not found: {path}")
    require_pptx()
    prs = Presentation(str(path))
    layouts = []
    masters = []
    for mi, master in enumerate(prs.slide_masters):
        masters.append({"master_index": mi, "layout_count": len(master.slide_layouts),
                        "shape_count": len(master.shapes),
                        "xml_sha256": sha256_bytes(master.element.xml.encode("utf-8"))})
        for li, layout in enumerate(master.slide_layouts):
            layouts.append({"master_index": mi, "layout_index": li, "name": layout.name,
                            "layout_part": str(layout.part.partname).lstrip("/"),
                            "shape_count": len(layout.shapes),
                            "placeholders": [{"idx": p.placeholder_format.idx,
                                              "type": str(p.placeholder_format.type),
                                              "name": p.name} for p in layout.placeholders]})
    slides = []
    for i, slide in enumerate(prs.slides, 1):
        texts = [shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False)]
        notes = _notes_text(slide)
        pictures = []
        for shape in slide.shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures.append({"name": shape.name, "sha256": sha256_bytes(shape.image.blob),
                                 "crop": [shape.crop_left, shape.crop_top, shape.crop_right, shape.crop_bottom]})
        slides.append({"slide_index": i, "layout": slide.slide_layout.name,
                       "layout_part": str(slide.slide_layout.part.partname).lstrip("/"),
                       "content_sha256": sha256_bytes(("\n".join(texts) + "\n\x00notes\x00\n" + notes).encode("utf-8")),
                       "title": slide.shapes.title.text if slide.shapes.title is not None else None,
                       "shape_count": len(slide.shapes), "text": texts,
                       "text_sha256": sha256_bytes("\n".join(texts).encode("utf-8")),
                       "xml_sha256": sha256_bytes(slide.element.xml.encode("utf-8")),
                       "placeholders": [{"idx": p.placeholder_format.idx,
                                         "type": str(p.placeholder_format.type), "name": p.name,
                                         "left": p.left, "top": p.top, "width": p.width,
                                         "height": p.height} for p in slide.placeholders],
                       "notes": {"present": bool(notes.strip()), "character_count": len(notes),
                                 "sha256": sha256_bytes(notes.encode("utf-8"))},
                       "pictures": pictures})
    themes = []
    with zipfile.ZipFile(path) as zf:
        slide_xml_hashes = {name: sha256_bytes(zf.read(name)) for name in zf.namelist() if SLIDE_RE.fullmatch(name)}
        for name in sorted(n for n in zf.namelist() if re.fullmatch(r"ppt/theme/theme\d+\.xml", n)):
            blob = zf.read(name)
            fonts = []
            try:
                root = ET.fromstring(blob)
                for element in root.iter():
                    if element.tag.endswith("}latin") and element.get("typeface"):
                        fonts.append(element.get("typeface"))
            except ET.ParseError:
                pass
            themes.append({"part": name, "sha256": sha256_bytes(blob),
                           "latin_typefaces": sorted(set(fonts))})
    return {"path": str(path), "sha256": sha256_file(path),
            "slide_size": {"width": prs.slide_width, "height": prs.slide_height},
            "counts": {"slides": len(prs.slides), "masters": len(prs.slide_masters),
                       "layouts": len(layouts), "themes": len(themes),
                       "notes_present": sum(s["notes"]["present"] for s in slides),
                       "notes_absent": sum(not s["notes"]["present"] for s in slides)},
            "slides": slides, "masters": masters, "layouts": layouts, "themes": themes,
            "slide_part_sha256": slide_xml_hashes}


def diff_decks(before_path, after_path) -> dict:
    before, after = inspect_deck(before_path), inspect_deck(after_path)
    bslides = {s["slide_index"]: s for s in before["slides"]}
    aslides = {s["slide_index"]: s for s in after["slides"]}
    changes = []
    for index in sorted(set(bslides) | set(aslides)):
        b, a = bslides.get(index), aslides.get(index)
        if b is None:
            changes.append({"slide_index": index, "status": "added"})
        elif a is None:
            changes.append({"slide_index": index, "status": "removed"})
        else:
            notes_changed = b["notes"]["sha256"] != a["notes"]["sha256"]
            text_changed = b["text_sha256"] != a["text_sha256"]
            xml_changed = b["xml_sha256"] != a["xml_sha256"]
            # Notes-only edits must count: the old slide-XML-only comparison
            # silently reported them as unchanged.
            if xml_changed or notes_changed or text_changed:
                changes.append({"slide_index": index, "status": "changed",
                                "title_before": b["title"], "title_after": a["title"],
                                "text_changed": text_changed, "xml_changed": xml_changed,
                                "notes_changed": notes_changed,
                                "notes_only": notes_changed and not xml_changed and not text_changed,
                                "pictures_before": b["pictures"], "pictures_after": a["pictures"],
                                "layout_before": b["layout"], "layout_after": a["layout"],
                                "layout_part_before": b.get("layout_part"),
                                "layout_part_after": a.get("layout_part")})
    bthemes = {x["part"]: x["sha256"] for x in before["themes"]}
    athemes = {x["part"]: x["sha256"] for x in after["themes"]}
    return {"before": before["path"], "after": after["path"],
            "before_sha256": before["sha256"], "after_sha256": after["sha256"],
            "summary": {"added": sum(x["status"] == "added" for x in changes),
                        "removed": sum(x["status"] == "removed" for x in changes),
                        "changed": sum(x["status"] == "changed" for x in changes),
                        "unchanged_slides": len(set(bslides) & set(aslides)) - sum(x["status"] == "changed" for x in changes)},
            "changes": changes, "theme_parts_equal": bthemes == athemes,
            "theme_parts_before": bthemes, "theme_parts_after": athemes}


def _load_evidence_for_adapt(deck_path, explicit=None) -> tuple[dict, Path]:
    path = Path(explicit) if explicit else evidence_sidecar_path(deck_path)
    if not path.is_file():
        raise DeckKitError("LOCAL adapt needs a complete evidence map; pass --evidence. "
                           "Source claims cannot be reconstructed by editing arbitrary slides blindly.")
    evidence = load_json(path)
    records = evidence.get("slides")
    if not isinstance(records, list):
        raise DeckKitError(f"invalid evidence map: {path}")
    return evidence, path


def _find_caption_shape(slide, wanted=None, previous_caption=None, target_hint=None,
                        explicit_idx=None, required=False):
    """Locate an existing caption without guessing the title or a used body slot.

    Evidence-map target/caption identity is preferred. Heuristics are only a
    compatibility fallback for externally authored decks.
    """
    shapes = [s for s in slide.shapes if getattr(s, "has_text_frame", False)
              and not _same_shape(s, slide.shapes.title)]
    target = None
    if explicit_idx is not None:
        matches = [s for s in shapes if getattr(s, "is_placeholder", False)
                   and s.placeholder_format.idx == explicit_idx]
        if len(matches) != 1:
            raise DeckKitError(f"caption_placeholder_idx {explicit_idx} does not identify one text placeholder")
        target = matches[0]
    elif wanted is not None:
        matches = [s for s in shapes if s.name == wanted]
        if len(matches) != 1:
            raise DeckKitError(f"caption shape {wanted!r} does not identify exactly one text object")
        target = matches[0]
    elif target_hint:
        match = re.fullmatch(r"placeholder_idx_(\d+)", str(target_hint))
        if match:
            idx = int(match.group(1))
            matches = [s for s in shapes if getattr(s, "is_placeholder", False)
                       and s.placeholder_format.idx == idx]
        else:
            matches = [s for s in shapes if s.name == target_hint]
        if len(matches) != 1:
            raise DeckKitError(f"evidence caption target {target_hint!r} is absent or ambiguous; "
                               "audit the map instead of adding a duplicate caption")
        target = matches[0]
    if target is None and previous_caption:
        old = str(previous_caption).strip()
        matches = [s for s in shapes if str(s.text or "").strip() == old]
        if len(matches) > 1:
            raise DeckKitError("previous caption text occurs in multiple objects; supply caption_shape_name")
        target = matches[0] if matches else None
    if target is None and not (explicit_idx is not None or wanted is not None or target_hint):
        named = [s for s in shapes if s.name == "deckkit_caption"]
        if len(named) == 1:
            target = named[0]
    if target is None and not (explicit_idx is not None or wanted is not None or target_hint):
        candidates = []
        for shape in shapes:
            text = str(shape.text or "").strip()
            if text and (text.startswith(("图", "表")) or
                         text.lower().startswith(("fig", "table", "figure", "plate"))):
                candidates.append(shape)
        if len(candidates) == 1:
            target = candidates[0]
        elif len(candidates) > 1:
            raise DeckKitError("multiple caption-like objects found; supply caption_shape_name")
    if target is None and not (explicit_idx is not None or wanted is not None or target_hint):
        pictures = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
        if pictures:
            below = [s for s in shapes if str(s.text or "").strip() and _below(pictures[-1], s)]
            if len(below) == 1:
                target = below[0]
    if target is None and required:
        raise DeckKitError("caption-only edit found no unambiguous caption placeholder/text object; "
                           "supply caption_placeholder_idx or caption_shape_name with an image edit")
    return target


def _replace_picture(slide, image_spec, caption, region, previous_record=None,
                     caption_placeholder_idx=None) -> dict:
    if not isinstance(image_spec, dict):
        image_spec = {"path": image_spec, "caption": caption}
    target_name = image_spec.get("shape_name")
    pictures = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE and
                (target_name is None or s.name == target_name)]
    if target_name and not pictures:
        raise DeckKitError(f"picture shape not found: {target_name}")
    old = pictures[0] if pictures else None
    if old is not None:
        region = _box(old)
    previous_record = previous_record or {}
    caption_shape = _find_caption_shape(
        slide, wanted=image_spec.get("caption_shape_name"),
        previous_caption=previous_record.get("caption"),
        target_hint=previous_record.get("caption_target"),
        explicit_idx=caption_placeholder_idx, required=False)
    result = add_figure(slide, image_spec, caption, region, caption_shape=caption_shape)
    new_pictures = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE][-1]
    if old is not None:
        # Keep the original z-order position; only this explicitly edited figure changes.
        old._element.addprevious(new_pictures._element)
        old._element.getparent().remove(old._element)
    return result


def _below(picture, shape) -> bool:
    try:
        return int(shape.top) >= int(picture.top) + int(picture.height) * 0.7 and \
            int(shape.top) <= int(picture.top) + int(picture.height) + 914400 * 2
    except (TypeError, ValueError):
        return False


def _related_notes_parts(zip_path, slide_number: int) -> set[str]:
    relname = f"ppt/slides/_rels/slide{slide_number}.xml.rels"
    result = set()
    with zipfile.ZipFile(zip_path) as zf:
        if relname not in zf.namelist():
            return result
        root = ET.fromstring(zf.read(relname))
        for rel in root:
            target = rel.get("Target", "")
            if "notesSlides/" in target:
                base = PurePosixPath("ppt/slides")
                normalized = os.path.normpath(str(base / target)).replace(os.sep, "/")
                result.add(normalized)
                result.add(str(PurePosixPath(normalized).parent / "_rels" /
                               (PurePosixPath(normalized).name + ".rels")))
                result.add(str(PurePosixPath(normalized)))
    return result


def restore_unedited_slide_parts(original, edited, output, edited_indices: set[int]) -> list[dict]:
    """Restore raw slide/notes parts; package-level metadata may still differ."""
    replace = {}
    with zipfile.ZipFile(original) as oz:
        original_names = set(oz.namelist())
        total = 0
        for name in original_names:
            match = SLIDE_RE.fullmatch(name)
            if match:
                total = max(total, int(match.group(1)))
        for i in range(1, total + 1):
            if i in edited_indices:
                continue
            names = {f"ppt/slides/slide{i}.xml", f"ppt/slides/_rels/slide{i}.xml.rels"}
            names |= _related_notes_parts(original, i)
            for name in names:
                if name in original_names:
                    replace[name] = oz.read(name)
    tmp = Path(str(output) + ".package_tmp")
    with zipfile.ZipFile(edited) as ez, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as oz:
        for info in ez.infolist():
            oz.writestr(info, replace.get(info.filename, ez.read(info.filename)))
    os.replace(tmp, output)
    report = []
    with zipfile.ZipFile(original) as original_zip, zipfile.ZipFile(output) as out_zip:
        for i in range(1, total + 1):
            if i in edited_indices:
                continue
            name = f"ppt/slides/slide{i}.xml"
            before, after = sha256_bytes(original_zip.read(name)), sha256_bytes(out_zip.read(name))
            report.append({"slide_index": i, "byte_comparable": before == after,
                           "before_sha256": before, "after_sha256": after})
    if not all(x["byte_comparable"] for x in report):
        raise DeckKitError("failed to preserve one or more unedited slide XML parts byte-for-byte")
    return report


def _edit_caption(slide, caption, previous_record=None, caption_placeholder_idx=None):
    """Apply a caption-only edit to the real caption object; never a no-op."""
    previous_record = previous_record or {}
    target = _find_caption_shape(
        slide, previous_caption=previous_record.get("caption"),
        target_hint=previous_record.get("caption_target"),
        explicit_idx=caption_placeholder_idx, required=True)
    fit = fit_caption_text(target.text_frame, str(caption), target.width, target.height,
                           inherited_ok=bool(getattr(target, "is_placeholder", False)))
    caption_target = (f"placeholder_idx_{target.placeholder_format.idx}"
                      if getattr(target, "is_placeholder", False) else target.name)
    return {"caption": str(caption), "caption_target": caption_target, **fit}


def adapt_deck(deck_path, directives: dict, out_path, evidence_path=None) -> dict:
    source = Path(deck_path)
    edits = directives.get("edits")
    if not isinstance(edits, list) or not edits:
        raise DeckKitError("adapt directives require a non-empty edits list")
    if directives.get("add_slides") or directives.get("delete_slides") or directives.get("reorder"):
        raise DeckKitError("adapt is LOCAL only: add/delete/reorder are intentionally unsupported")
    require_pptx()
    source_sha = sha256_file(source)
    prs = Presentation(str(source))
    if len({e.get("slide") for e in edits}) != len(edits):
        raise DeckKitError("duplicate slide directives are not allowed")
    evidence, evidence_source = _load_evidence_for_adapt(source, evidence_path)
    if len(evidence["slides"]) != len(prs.slides):
        raise DeckKitError("evidence map does not cover the input deck exactly")
    # Verify the evidence map actually describes THIS file version when it
    # claims to; a stale map must not silently authorize blind edits.
    evidence_hash_note = {"checked": False}
    map_sha = evidence.get("sha256")
    map_pptx = evidence.get("pptx")
    if map_sha:
        if map_pptx and Path(str(map_pptx)).resolve() == source.resolve():
            if str(map_sha) != source_sha:
                raise DeckKitError(f"evidence map sha256 {map_sha} does not match input deck {source_sha}; "
                                   "regenerate or audit the map against the actual file")
            evidence_hash_note = {"checked": True, "match": True, "map_pptx": str(map_pptx)}
        elif not map_pptx:
            evidence_hash_note = {"checked": True, "match": str(map_sha) == source_sha,
                                  "note": "map has no pptx path; hash compared against input deck"}
            if not evidence_hash_note["match"]:
                evidence_hash_note["note"] += " (mismatch recorded; map may describe a different deck version)"
        else:
            evidence_hash_note = {"checked": False,
                                  "note": f"map describes {map_pptx}, not this input; chained adaptation"}
    try:
        by_index = {int(x["slide_index"]): x for x in evidence["slides"]}
    except (KeyError, TypeError, ValueError) as exc:
        raise DeckKitError(f"evidence map has invalid slide_index records: {exc}") from exc
    if sorted(by_index) != list(range(1, len(prs.slides) + 1)):
        raise DeckKitError("evidence map slide indexes are not exactly 1..N")
    for index in range(1, len(prs.slides) + 1):
        rec = by_index.get(index)
        if not rec or not str(rec.get("claim") or "").strip() or not evidence_list(rec.get("evidence")):
            raise DeckKitError(f"evidence map lacks claim/evidence for slide {index}")
        for ev in evidence_list(rec.get("evidence")):
            if not ev.get("doc") or not any(ev.get(k) not in (None, "", []) for k in
                                            ("page", "figure", "table", "quote", "section", "source_text", "source_text_path")):
                raise DeckKitError(f"evidence map slide {index}: source doc or locator is missing")
    edited_indices, change_records = set(), []
    for directive in edits:
        index = directive.get("slide")
        if not isinstance(index, int) or isinstance(index, bool) or not 1 <= index <= len(prs.slides):
            raise DeckKitError(f"invalid slide index: {index}")
        allowed = {"slide", "title", "body", "notes", "image", "caption", "claim", "evidence",
                   "minutes", "uncertainty", "title_placeholder_idx", "body_placeholder_idx",
                   "caption_placeholder_idx", "font_size", "min_font_size", "title_font_size",
                   "min_title_font_size"}
        unknown = set(directive) - allowed
        if unknown:
            raise DeckKitError(f"slide {index}: non-local/unknown directives: {sorted(unknown)}")
        applied = []
        slide = prs.slides[index - 1]
        edited_indices.add(index)
        rec = by_index[index]
        before_title = slide.shapes.title.text if slide.shapes.title is not None else None
        if "title" in directive:
            rec["title_fit"] = set_title(slide, str(directive["title"]), directive.get("title_placeholder_idx"),
                                         directive.get("title_font_size", 44), directive.get("min_title_font_size", 20))
            rec["title"] = directive["title"]
            applied.append("title")
        if "body" in directive:
            ph = placeholder(slide, "body", directive.get("body_placeholder_idx"))
            if ph is None:
                raise DeckKitError(f"slide {index}: no body placeholder; LOCAL edit will not add arbitrary layout")
            fit = fit_body(ph.text_frame, directive["body"], ph.width, ph.height,
                           directive.get("font_size"), directive.get("min_font_size"))
            rec["body_fit"] = {"placeholder_idx": ph.placeholder_format.idx, **fit}
            applied.append("body")
        if "notes" in directive:
            if len(str(directive["notes"]).strip()) < 8:
                raise DeckKitError(f"slide {index}: meaningful notes required")
            set_notes(slide, str(directive["notes"]))
            applied.append("notes")
        if "image" in directive:
            image = directive["image"]
            caption = directive.get("caption", image.get("caption") if isinstance(image, dict) else None)
            if not caption:
                raise DeckKitError(f"slide {index}: replacement image requires a caption")
            default_box = (int(prs.slide_width * 0.1), int(prs.slide_height * 0.25),
                           int(prs.slide_width * 0.8), int(prs.slide_height * 0.6))
            rec["image"] = _replace_picture(slide, image, caption, default_box,
                                            previous_record=rec.get("image"),
                                            caption_placeholder_idx=directive.get("caption_placeholder_idx"))
            applied.append("image")
            if "caption" in directive:
                applied.append("caption")
        elif "caption" in directive:
            # Caption-only edits must change the visible caption, not no-op.
            caption_record = rec.get("image") if rec.get("image") is not None else rec.get("chart")
            caption_result = _edit_caption(slide, directive["caption"], caption_record,
                                           directive.get("caption_placeholder_idx"))
            if rec.get("image") is not None:
                rec["image"].update(caption_result)
            elif rec.get("chart") is not None:
                rec["chart"].update(caption_result)
            else:
                rec["image"] = caption_result
            applied.append("caption")
        for field in ("claim", "evidence", "minutes", "uncertainty"):
            if field in directive:
                rec[field] = (evidence_list(directive[field]) if field == "evidence" else directive[field])
                applied.append(field)
        if not rec.get("claim") or not evidence_list(rec.get("evidence")):
            raise DeckKitError(f"slide {index}: edit leaves claim/evidence incomplete")
        if not applied:
            raise DeckKitError(f"slide {index}: directive changes nothing supported; refusing silent no-op edit")
        change_records.append({"slide_index": index, "title_before": before_title,
                               "title_after": rec.get("title"),
                               "fields": sorted(set(applied))})
    for index in sorted(edited_indices):
        rec = by_index[index]
        for ev in evidence_list(rec.get("evidence")):
            if not ev.get("doc") or not any(ev.get(k) not in (None, "", []) for k in
                                            ("page", "figure", "table", "quote", "section", "source_text", "source_text_path")):
                raise DeckKitError(f"slide {index}: edited evidence needs doc and a source locator")
        minutes = rec.get("minutes")
        if minutes is not None and (isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or minutes < 0):
            raise DeckKitError(f"slide {index}: minutes must be a non-negative number")
    time_limit = (evidence.get("request") or {}).get("time_min")
    if isinstance(time_limit, (int, float)) and not isinstance(time_limit, bool):
        allocated = sum(float(x.get("minutes") or 0) for x in by_index.values())
        if allocated > float(time_limit) + 1e-9:
            raise DeckKitError(f"adapted timing {allocated:g} exceeds request limit {time_limit:g}")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    for index in edited_indices:
        slide = prs.slides[index - 1]
        texts = [s.text for s in slide.shapes if getattr(s, "has_text_frame", False)]
        notes = _notes_text(slide)
        by_index[index]["content_sha256"] = sha256_bytes(
            ("\n".join(texts) + "\n\x00notes\x00\n" + notes).encode("utf-8"))
    with tempfile.TemporaryDirectory(prefix="deckkit_adapt_") as td:
        original_snapshot = Path(td) / "original.pptx"
        raw = Path(td) / "edited.pptx"
        # This snapshot also makes same-path adapt comparisons refer to the
        # original bytes rather than to the file after atomic replacement.
        shutil.copy2(source, original_snapshot)
        prs.save(raw)
        preservation = restore_unedited_slide_parts(original_snapshot, raw, out, edited_indices)
    evidence["slides"] = [by_index[i] for i in range(1, len(prs.slides) + 1)]
    evidence.setdefault("change_records", []).extend(change_records)
    evidence["adaptation"] = {"source_pptx": str(source), "source_sha256": source_sha,
                              "edited_slides": sorted(edited_indices),
                              "unedited_slide_parts": preservation,
                              "evidence_source_hash": evidence_hash_note,
                              "slide_content_sha256": {str(i): rec.get("content_sha256")
                                                       for i, rec in by_index.items() if rec.get("content_sha256")},
                              "scope": "local edits only; package metadata can differ"}
    evidence["pptx"] = str(out)
    evidence["sha256"] = sha256_file(out)
    result_path = evidence_sidecar_path(out)
    dump_json(evidence, result_path)
    # Re-open after ZIP surgery so a seemingly successful but broken adapt never passes.
    reopened = Presentation(str(out))
    if len(reopened.slides) != len(prs.slides):
        raise DeckKitError("adapted PPTX failed slide-count verification")
    return {"pptx": str(out), "evidence": str(result_path), "slides": len(prs.slides),
            "edited_slides": sorted(edited_indices), "sha256": evidence["sha256"],
            "unchanged_slide_parts_byte_equal": all(x["byte_comparable"] for x in preservation),
            "preservation": preservation}


def version_root(deck_path) -> Path:
    deck = Path(deck_path)
    return deck.parent / ("." + deck.stem + ".deckkit_versions")


def initialize_adapt_history(source_path, out_path, evidence_path=None) -> str:
    """Snapshot the input BEFORE adaptation, including safe same-path edits."""
    root = version_root(out_path)
    index_path = root / "index.json"
    if index_path.is_file():
        versions = list_versions(out_path).get("versions") or []
        if not versions:
            raise DeckKitError(f"invalid empty version history: {index_path}")
        return versions[-1]["id"]
    if root.exists() and any(root.iterdir()):
        raise DeckKitError(f"incomplete version directory lacks index: {root}")
    root.mkdir(parents=True, exist_ok=True)
    v1 = root / "v001"
    v1.mkdir()
    shutil.copy2(source_path, v1 / "deck.pptx")
    ev_src = Path(evidence_path) if evidence_path else evidence_sidecar_path(source_path)
    if ev_src.is_file():
        shutil.copy2(ev_src, v1 / "evidence.json")
    metadata = {"id": "v001", "operation": "adapt_input",
                "created_utc": datetime.now(timezone.utc).isoformat(),
                "source_deck": str(source_path), "sha256": sha256_file(v1 / "deck.pptx"),
                "evidence_present": (v1 / "evidence.json").is_file()}
    dump_json(metadata, v1 / "metadata.json")
    dump_json({"versions": [metadata]}, index_path)
    return "v001"


def record_version(deck_path, operation: str, evidence_path=None) -> dict:
    deck = Path(deck_path)
    if not deck.is_file():
        raise DeckKitError(f"cannot version missing deck: {deck}")
    root = version_root(deck)
    root.mkdir(parents=True, exist_ok=True)
    index_path = root / "index.json"
    index = load_json(index_path) if index_path.exists() else {"versions": []}
    existing = index.get("versions", [])
    number = max([int(v["id"][1:]) for v in existing if re.fullmatch(r"v\d+", v.get("id", ""))] or [0]) + 1
    vid = f"v{number:03d}"
    dest = root / vid
    dest.mkdir()
    shutil.copy2(deck, dest / "deck.pptx")
    ev = Path(evidence_path) if evidence_path else evidence_sidecar_path(deck)
    if ev.is_file():
        shutil.copy2(ev, dest / "evidence.json")
    metadata = {"id": vid, "operation": operation, "created_utc": datetime.now(timezone.utc).isoformat(),
                "source_deck": str(deck), "sha256": sha256_file(deck),
                "evidence_present": ev.is_file()}
    dump_json(metadata, dest / "metadata.json")
    index["versions"] = existing + [metadata]
    dump_json(index, index_path)
    return metadata


def list_versions(deck_path) -> dict:
    path = version_root(deck_path) / "index.json"
    return load_json(path) if path.exists() else {"deck": str(deck_path), "versions": []}


def rollback(deck_path, version_id: str) -> dict:
    deck = Path(deck_path)
    snapshot = version_root(deck) / version_id / "deck.pptx"
    if not re.fullmatch(r"v\d+", version_id) or not snapshot.is_file():
        raise DeckKitError(f"unknown version {version_id}; inspect versions first")
    backup = record_version(deck, f"pre_rollback_{version_id}")
    shutil.copy2(snapshot, deck)
    ev_snapshot = snapshot.parent / "evidence.json"
    if ev_snapshot.is_file():
        shutil.copy2(ev_snapshot, evidence_sidecar_path(deck))
    return {"deck": str(deck), "restored_version": version_id,
            "backup_version": backup["id"], "sha256": sha256_file(deck)}


def resolve_spec_paths(spec: dict, spec_path) -> dict:
    spec = copy.deepcopy(spec)
    base = Path(spec_path).resolve().parent
    if spec.get("template"):
        spec["template"] = str((base / spec["template"]).resolve())
    for slide in all_slides(spec):
        image = slide.get("image")
        if isinstance(image, str):
            slide["image"] = str((base / image).resolve())
        elif isinstance(image, dict) and image.get("path"):
            image["path"] = str((base / image["path"]).resolve())
        for ev in evidence_list(slide.get("evidence")):
            if ev.get("source_text_path"):
                ev["source_text_path"] = str((base / ev["source_text_path"]).resolve())
    for source in spec.get("sources") or []:
        if source.get("text_path"):
            source["text_path"] = str((base / source["text_path"]).resolve())
    return spec


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("inspect", help="report slides/layouts/placeholders/masters/theme/notes and hashes")
    p.add_argument("pptx")
    p.add_argument("--json", dest="json_out")
    p = sub.add_parser("build", help="build from a source-bound JSON spec")
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--no-version", action="store_true")
    p = sub.add_parser("adapt", help="apply local per-slide edits and preserve untouched slide XML")
    p.add_argument("--deck", required=True)
    p.add_argument("--edits", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--evidence")
    p.add_argument("--no-version", action="store_true")
    p = sub.add_parser("diff", help="structural slide/notes/figure/theme diff")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--json", dest="json_out")
    p = sub.add_parser("versions", help="list content-addressed snapshots for a deck")
    p.add_argument("--deck", required=True)
    p = sub.add_parser("rollback", help="restore a snapshot; current state is backed up first")
    p.add_argument("--deck", required=True)
    p.add_argument("--version", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            result = inspect_deck(args.pptx)
            dump_json(result, args.json_out)
            if args.json_out:
                dump_json({"json": args.json_out, "sha256": result["sha256"]})
        elif args.command == "build":
            spec = resolve_spec_paths(load_json(args.spec), args.spec)
            result = build_deck(spec, args.out)
            if not args.no_version:
                result["version"] = record_version(args.out, "build", result["evidence"])["id"]
            dump_json(result)
        elif args.command == "adapt":
            input_version = None
            if not args.no_version:
                input_version = initialize_adapt_history(args.deck, args.out, args.evidence)
            result = adapt_deck(args.deck, load_json(args.edits), args.out, args.evidence)
            if not args.no_version:
                result["input_version"] = input_version
                result["version"] = record_version(args.out, "adapt", result["evidence"])["id"]
            dump_json(result)
        elif args.command == "diff":
            result = diff_decks(args.before, args.after)
            dump_json(result, args.json_out)
            if args.json_out:
                dump_json({"json": args.json_out, "summary": result["summary"]})
        elif args.command == "versions":
            dump_json(list_versions(args.deck))
        elif args.command == "rollback":
            dump_json(rollback(args.deck, args.version))
        return 0
    except (DeckKitError, FileNotFoundError, zipfile.BadZipFile) as exc:
        dump_json({"ok": False, "error": str(exc)})
        return 2


if __name__ == "__main__":
    sys.exit(main())
