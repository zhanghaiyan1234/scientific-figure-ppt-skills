#!/usr/bin/env python3
"""Mechanical QA for source-bound academic PPTX decks.

Checks request/page/time constraints, evidence coverage, numeric strings against
available source text, actual PPTX structure, notes, template part preservation,
estimated overflow/crop/fonts, and real PDF/PNG preview presence.  Passing these
checks is NOT scientific certification: a person must read the cited source and
confirm that each quote actually entails its claim.

Usage: python validateppt.py --spec deck.json --pptx deck.pptx \
           --export-report export_report.json --out validation.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import zipfile
from functools import lru_cache
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

from deckkit import (DeckKitError, all_slides, dump_json, evidence_list, evidence_sidecar_path,
                     inspect_deck, normalized_text, preflight_spec, public_numbers,
                     resolve_spec_paths, sha256_file, wrap_estimate)
from exportoffice import pdf_page_count


@lru_cache(maxsize=32)
def font_match(font_name: str):
    exe = shutil.which("fc-match")
    if not exe or not font_name.strip():
        return None
    try:
        run = subprocess.run([exe, "-f", "%{family}\n", font_name], capture_output=True,
                             timeout=10, check=False, text=True)
        return run.stdout.strip().split("\n")[0] if run.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def read_limited(path, limit=12_000_000):
    with open(path, "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"source text exceeds {limit} byte safety limit: {path}")
    return data.decode("utf-8", "replace")


class SourceResolver:
    """Resolve only text the caller supplied or locally extractable PDF text."""
    def __init__(self, spec, base_dir, warnings):
        self.spec = spec
        self.base_dir = Path(base_dir)
        self.warnings = warnings
        self.cache = {}
        self.by_doc = {str(x.get("doc")): x for x in spec.get("sources") or [] if isinstance(x, dict)}

    def _pdf_text(self, path, page, key):
        exe = shutil.which("pdftotext")
        if not exe:
            return None
        cmd = [exe, "-layout"]
        if isinstance(page, int) and not isinstance(page, bool) and page > 0:
            cmd += ["-f", str(page), "-l", str(page)]
        cmd += [str(path), "-"]
        try:
            run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 timeout=45, check=False)
            if run.returncode != 0:
                self.warnings.append(f"pdftotext could not read {path}: {run.stderr.decode('utf-8', 'replace')[-300:]}")
                return None
            return run.stdout.decode("utf-8", "replace")
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.warnings.append(f"PDF text extraction unavailable for {path}: {exc}")
            return None

    def text_for(self, ev):
        doc = str(ev.get("doc") or "")
        page = ev.get("page")
        key = (doc, str(page), str(ev.get("source_text_path") or ""))
        if key in self.cache:
            return self.cache[key]
        text = None
        if ev.get("source_text"):
            text = str(ev["source_text"])
        elif ev.get("quote") and not ev.get("source_text_path"):
            # Quotes are useful, page-specific grounding; not whole-source verification.
            text = str(ev["quote"])
        source = self.by_doc.get(doc, {})
        if text is None and source.get("text"):
            text = str(source["text"])
        text_path = ev.get("source_text_path") or source.get("text_path")
        if text is None and text_path:
            try:
                text = read_limited(Path(text_path))
            except (OSError, ValueError) as exc:
                self.warnings.append(str(exc))
        if text is None and doc:
            path = Path(doc)
            if not path.is_absolute():
                path = self.base_dir / path
            if path.is_file() and path.suffix.lower() in (".txt", ".md", ".csv", ".tsv"):
                try:
                    text = read_limited(path)
                except (OSError, ValueError) as exc:
                    self.warnings.append(str(exc))
            elif path.is_file() and path.suffix.lower() == ".pdf":
                text = self._pdf_text(path, page, key)
        self.cache[key] = text
        return text


def numeric_grounding(spec, base_dir, slides, warnings):
    resolver = SourceResolver(spec, base_dir, warnings)
    report = []
    for i, slide_spec in enumerate(slides, 1):
        visible = {"title": slide_spec.get("title"), "claim": slide_spec.get("claim"),
                   "body": slide_spec.get("body"), "caption": slide_spec.get("caption"),
                   "chart": slide_spec.get("chart")}
        tokens = list(dict.fromkeys(public_numbers(visible)))
        if not tokens:
            report.append({"slide_index": i, "tokens": [], "status": "no_numeric_claims"})
            continue
        evs = evidence_list(slide_spec.get("evidence"))
        texts = [resolver.text_for(ev) for ev in evs]
        available = [t for t in texts if t]
        if not available:
            warnings.append(f"slide {i}: numeric claims {tokens} not mechanically grounded; provide quote/source_text/text-readable doc")
            report.append({"slide_index": i, "tokens": tokens, "status": "not_checkable"})
            continue
        haystack = normalized_text("\n".join(available))
        unconfirmed = [t for t in tokens if normalized_text(t) not in haystack]
        status = "grounded_strings" if not unconfirmed else "unconfirmed_strings"
        if unconfirmed:
            warnings.append(f"slide {i}: numeric strings absent from supplied source excerpt/text: {unconfirmed}; inspect units and rounding manually")
        report.append({"slide_index": i, "tokens": tokens, "unconfirmed": unconfirmed,
                       "status": status, "source_excerpt_available": True})
    return report


def template_parts(path):
    result = {}
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if (name.startswith("ppt/theme/") or name.startswith("ppt/slideMasters/") or
                    name.startswith("ppt/slideLayouts/")) and name.endswith((".xml", ".rels")):
                from deckkit import sha256_bytes
                result[name] = sha256_bytes(zf.read(name))
    return result


def effective_run_size(paragraph, default):
    sizes = [r.font.size.pt for r in paragraph.runs if r.font.size is not None]
    return max(sizes) if sizes else default


def actual_pptx_checks(pptx, spec, inspection, problems, warnings):
    prs = Presentation(str(pptx))
    slides = all_slides(spec)
    if len(prs.slides) != len(slides):
        problems.append(f"PPTX slide count {len(prs.slides)} != spec count {len(slides)}")
    fit_records = []
    for i, slide in enumerate(prs.slides, 1):
        if not _safe_notes(slide).strip():
            problems.append(f"slide {i}: speaker notes absent in actual PPTX")
        if i <= len(slides):
            expected_title = str(slides[i - 1].get("title") or "")
            actual_title = slide.shapes.title.text if slide.shapes.title is not None else ""
            if actual_title != expected_title:
                problems.append(f"slide {i}: title differs from spec (for adapted decks, supply the adapted spec)")
            # Visible body/caption content from the spec must actually exist on the slide.
            slide_text = normalized_text("\n".join(s.text for s in slide.shapes
                                                   if getattr(s, "has_text_frame", False)))
            body_items = slides[i - 1].get("body") or []
            if isinstance(body_items, str):
                body_items = [body_items]
            for item in list(body_items) + [x for slot in (slides[i - 1].get("bodies") or [])
                                            if isinstance(slot, dict) for x in (slot.get("body") or [])]:
                text = item.get("text") if isinstance(item, dict) else str(item)
                if text and normalized_text(str(text)).strip() not in slide_text:
                    problems.append(f"slide {i}: spec body text missing from actual slide: {str(text)[:60]!r}")
            cap = slides[i - 1].get("caption")
            if not cap and isinstance(slides[i - 1].get("image"), dict):
                cap = slides[i - 1]["image"].get("caption")
            if not cap and isinstance(slides[i - 1].get("chart"), dict):
                cap = slides[i - 1]["chart"].get("caption")
            if cap and normalized_text(str(cap)).strip() not in slide_text:
                problems.append(f"slide {i}: spec caption missing from actual slide: {str(cap)[:60]!r}")
        for shape in slide.shapes:
            if shape.left < -1000 or shape.top < -1000 or shape.left + shape.width > prs.slide_width + 1000 or shape.top + shape.height > prs.slide_height + 1000:
                warnings.append(f"slide {i}: shape {shape.name} extends outside slide bounds; inspect preview for clipping")
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                crops = [shape.crop_left, shape.crop_top, shape.crop_right, shape.crop_bottom]
                if any(abs(x) > 0.001 for x in crops):
                    warnings.append(f"slide {i}: picture {shape.name} has crop values {crops}; source content may be hidden")
            if not getattr(shape, "has_text_frame", False) or not shape.text.strip():
                continue
            tf = shape.text_frame
            is_title = slide.shapes.title is not None and shape == slide.shapes.title
            is_body = False
            if shape.is_placeholder:
                try:
                    is_body = shape.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT,
                                                                PP_PLACEHOLDER.VERTICAL_BODY, PP_PLACEHOLDER.VERTICAL_OBJECT,
                                                                PP_PLACEHOLDER.SUBTITLE)
                except ValueError:
                    pass
            default = 44 if is_title else (18 if is_body else 11)
            needed_pt, lines = 0.0, 0
            width_pt = max(1.0, (shape.width - tf.margin_left - tf.margin_right) / 12700)
            for p in tf.paragraphs:
                size = effective_run_size(p, default)
                if is_body and size < 14:
                    problems.append(f"slide {i}: body text below readable 14 pt minimum ({size:g} pt)")
                elif not is_body and not is_title and size < 10:
                    warnings.append(f"slide {i}: caption/other text below 10 pt ({size:g} pt)")
                n = wrap_estimate(p.text, width_pt / size - 1.2 - 0.6 * p.level)
                lines += n
                needed_pt += n * size * 1.22 + (4 if is_body else 0)
            available_pt = max(1.0, (shape.height - tf.margin_top - tf.margin_bottom) / 12700)
            ratio = needed_pt / available_pt
            fit_records.append({"slide_index": i, "shape": shape.name, "estimated_lines": lines,
                                "estimated_fill": round(ratio, 3)})
            if ratio > 1.08:
                warnings.append(f"slide {i}: possible text overflow in {shape.name}; estimated {ratio:.2f}x box height; inspect PNG")
        if slide.has_notes_slide:
            notes = normalized_text(_safe_notes(slide)).strip()
            visible = normalized_text("\n".join(s.text for s in slide.shapes if getattr(s, "has_text_frame", False))).strip()
            if notes and notes == visible:
                problems.append(f"slide {i}: notes merely duplicate visible text")
    return fit_records


def _safe_notes(slide):
    tf = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
    return tf.text if tf is not None else ""


def layout_inheritance_checks(pptx, spec, mapping, template, problems, warnings):
    """Every actual slide must inherit a REAL selected template layout part."""
    prs = Presentation(str(pptx))
    actual = []
    for i, slide in enumerate(prs.slides, 1):
        try:
            part = str(slide.slide_layout.part.partname).lstrip("/")
        except Exception:
            part = None
        actual.append({"slide_index": i, "layout_part": part, "layout_name": slide.slide_layout.name})
    if not template:
        warnings.append("no spec.template: layout inheritance cannot be verified against a real template")
        return actual
    tpl_prs = Presentation(str(template))
    template_parts_set = set()
    for master in tpl_prs.slide_masters:
        for layout in master.slide_layouts:
            template_parts_set.add(str(layout.part.partname).lstrip("/"))
    records = (mapping or {}).get("slides") or []
    by_index = {}
    for rec in records:
        if isinstance(rec, dict):
            by_index[rec.get("slide_index")] = rec
    for entry in actual:
        i = entry["slide_index"]
        if entry["layout_part"] not in template_parts_set:
            problems.append(f"slide {i}: actual layout part {entry['layout_part']!r} is not any layout of the "
                            "supplied template (orphan/default inheritance, e.g. python-pptx stock layout)")
        rec = by_index.get(i) or {}
        lay = rec.get("layout") or {}
        selected = lay.get("layout_part") or lay.get("layout_partname")
        if selected and selected != entry["layout_part"]:
            problems.append(f"slide {i}: evidence map selected layout part {selected!r} but actual slide "
                            f"inherits {entry['layout_part']!r}")
        elif not selected and lay:
            warnings.append(f"slide {i}: evidence layout record lacks layout_part identity; cannot tie the "
                            "record to the actual inheritance chain")
        if lay.get("fallback"):
            problems.append(f"slide {i}: layout resolution recorded fallback={lay!r}; exact layout_name/"
                            "layout_index/layout_part is required for template adaptation")
    return actual


def preview_checks(pptx, export_report_path, pdf_path, preview_dir, problems, warnings):
    report = None
    if export_report_path:
        path = Path(export_report_path)
        if not path.is_file():
            problems.append(f"export report missing: {path}")
            return None
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"invalid export report: {exc}")
            return None
        if report.get("status") != "success" or not report.get("pdf", {}).get("ok") or not report.get("png", {}).get("ok"):
            problems.append(f"export status is not success: {report.get('status')}")
        # The export must be for THIS exact deck bytes: stale previews from an
        # earlier version must never validate a newer PPTX.
        reported_sha = report.get("pptx_sha256")
        actual_sha = sha256_file(pptx)
        if not reported_sha:
            problems.append("export report lacks pptx_sha256; cannot bind previews to this deck version — re-export")
        elif reported_sha != actual_sha:
            problems.append(f"export report pptx_sha256 {reported_sha} != actual PPTX {actual_sha}; previews are "
                            "stale for this deck version")
        reported_pptx = report.get("pptx")
        if reported_pptx and Path(reported_pptx).resolve() != Path(pptx).resolve():
            warnings.append(f"export report names a different pptx path: {reported_pptx}")
        pdf = report.get("pdf", {}).get("path")
        pngs = report.get("png", {}).get("paths") or []
        png_hashes = report.get("png", {}).get("sha256") or {}
        for p, h in png_hashes.items():
            if Path(p).is_file() and sha256_file(p) != h:
                problems.append(f"preview changed after export (hash mismatch): {p}")
    else:
        pdf = str(pdf_path) if pdf_path else None
        pngs = sorted(str(p) for p in Path(preview_dir).glob("slide-*.png")) if preview_dir else []
    if not pdf or not Path(pdf).is_file():
        problems.append("real PDF preview missing")
        return report
    try:
        with open(pdf, "rb") as f:
            if f.read(4) != b"%PDF":
                problems.append(f"preview lacks PDF signature: {pdf}")
    except OSError as exc:
        problems.append(f"PDF unreadable: {exc}")
    expected = len(Presentation(str(pptx)).slides)
    pages, warning = pdf_page_count(Path(pdf))
    if warning:
        warnings.append(warning)
    elif pages != expected:
        problems.append(f"PDF page count {pages} != slide count {expected}")
    if len(pngs) != expected:
        problems.append(f"PNG preview count {len(pngs)} != slide count {expected}")
    if not pngs:
        problems.append("PNG previews missing")
    for path in pngs:
        if not Path(path).is_file():
            problems.append(f"reported preview absent: {path}")
            continue
        try:
            from PIL import Image
            with Image.open(path) as im:
                im.verify()
            with Image.open(path) as im:
                if min(im.size) < 2:
                    problems.append(f"degenerate PNG dimensions: {path}")
        except Exception as exc:
            problems.append(f"PNG preview unreadable {path}: {exc}")
    return report


def validate(spec_path, pptx_path, evidence_path=None, export_report_path=None,
             pdf_path=None, preview_dir=None, skip_preview=False) -> dict:
    raw_spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    spec = resolve_spec_paths(raw_spec, spec_path)
    problems, warnings = [], []
    try:
        request = preflight_spec(spec)
    except DeckKitError as exc:
        request = None
        problems.append(str(exc))
    if not spec.get("template") and not spec.get("allow_missing_template"):
        problems.append("spec.template missing without allow_missing_template:true; this is not a template "
                        "adaptation workflow deck")
    inspection = inspect_deck(pptx_path)
    slides = all_slides(spec)
    fit = actual_pptx_checks(pptx_path, spec, inspection, problems, warnings)
    numeric = numeric_grounding(spec, Path(spec_path).resolve().parent, slides, warnings)

    ev_path = Path(evidence_path) if evidence_path else evidence_sidecar_path(pptx_path)
    mapping = None
    if not ev_path.is_file():
        problems.append(f"evidence mapping missing: {ev_path}")
    else:
        mapping = json.loads(ev_path.read_text(encoding="utf-8"))
        records = mapping.get("slides") or []
        indexes = [r.get("slide_index") for r in records]
        if indexes != list(range(1, len(slides) + 1)):
            problems.append(f"evidence map slide indexes {indexes} do not cover 1..{len(slides)}")
        by_index = {r.get("slide_index"): r for r in records}
        for i, slide_spec in enumerate(slides, 1):
            rec = by_index.get(i)
            if not rec:
                continue
            if not rec.get("claim") or not evidence_list(rec.get("evidence")):
                problems.append(f"evidence map slide {i}: claim/evidence incomplete")
            if rec.get("claim") != slide_spec.get("claim"):
                problems.append(f"evidence map slide {i}: claim differs from spec")
            for ev in evidence_list(rec.get("evidence")):
                if not ev.get("doc") or not any(ev.get(k) not in (None, "", []) for k in
                                                ("page", "figure", "table", "quote", "section", "source_text", "source_text_path")):
                    problems.append(f"evidence map slide {i}: evidence lacks doc or locator")
        if mapping.get("sha256") and mapping["sha256"] != inspection["sha256"]:
            problems.append("evidence map SHA256 does not match actual PPTX")
        adaptation = mapping.get("adaptation") or {}
        edited_slides = set()
        for index in (adaptation.get("edited_slides") or []):
            try:
                edited_slides.add(int(index))
            except (TypeError, ValueError):
                pass
        for i, slide in enumerate(inspection["slides"], 1):
            rec = by_index.get(i)
            if not rec or not rec.get("content_sha256") or not slide.get("content_sha256"):
                continue
            if i in edited_slides and rec["content_sha256"] != slide["content_sha256"]:
                warnings.append(f"slide {i}: evidence content hash predates a later local edit; re-audit the map")
                continue
            if rec["content_sha256"] != slide["content_sha256"]:
                problems.append(f"slide {i}: visible/notes content differs from evidence map record (spec/"
                                "adaptation must be re-recorded, not patched post hoc)")
    actual_layouts = layout_inheritance_checks(pptx_path, spec, mapping, spec.get("template"),
                                               problems, warnings)

    template = spec.get("template")
    if template:
        try:
            before, after = template_parts(template), template_parts(pptx_path)
            missing = sorted(set(before) - set(after))
            changed = sorted(k for k in set(before) & set(after) if before[k] != after[k])
            added = sorted(set(after) - set(before))
            if missing or changed:
                problems.append(f"template master/layout/theme parts not preserved; missing={missing}, changed={changed}")
            if added:
                warnings.append(f"template-related parts added by PowerPoint package writer: {added}")
        except (OSError, zipfile.BadZipFile) as exc:
            problems.append(f"cannot compare template parts: {exc}")

    explicit_fonts = set()
    prs = Presentation(str(pptx_path))
    for slide in prs.slides:
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                for p in shape.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name:
                            explicit_fonts.add(r.font.name)
    theme_fonts = {font for theme in inspection["themes"] for font in theme["latin_typefaces"]}
    for font in sorted(explicit_fonts | theme_fonts):
        matched = font_match(font)
        if matched is None:
            warnings.append(f"font availability not checked (fc-match unavailable): {font}")
        else:
            requested_names = {re.sub(r"\s+", "", font).casefold()}
            matched_names = {re.sub(r"\s+", "", x).casefold() for x in matched.split(",")}
            if not (requested_names & matched_names):
                warnings.append(f"font substitution possible: requested '{font}', fontconfig selected '{matched}'; inspect previews")

    export_report = None
    if not skip_preview:
        if export_report_path is None and pdf_path is None:
            candidate = Path(pptx_path).resolve().parent / "export_report.json"
            if candidate.is_file():
                export_report_path = candidate
            else:
                problems.append("final preview evidence absent: pass --export-report or --pdf/--preview-dir")
        export_report = preview_checks(pptx_path, export_report_path, pdf_path, preview_dir, problems, warnings)
    return {"ok": not problems, "status": "pass" if not problems and not warnings else
            ("pass_with_warnings" if not problems else "fail"),
            "pptx": str(pptx_path), "sha256": inspection["sha256"], "request": request,
            "layout_inheritance": actual_layouts,
            "problems": problems, "warnings": warnings, "numeric_grounding": numeric,
            "text_fit_estimates": fit, "evidence_map": str(ev_path) if mapping else None,
            "preview_report_present": export_report is not None,
            "science_certification": False,
            "scope": "Mechanical structure/provenance/render checks only; source interpretation and scientific validity require human review."}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--evidence")
    parser.add_argument("--export-report")
    parser.add_argument("--pdf")
    parser.add_argument("--preview-dir")
    parser.add_argument("--skip-preview-check", action="store_true",
                        help="intermediate builds only; final delivery must include real previews")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        report = validate(args.spec, args.pptx, args.evidence, args.export_report,
                          args.pdf, args.preview_dir, args.skip_preview_check)
    except Exception as exc:
        report = {"ok": False, "status": "error", "problems": [str(exc)],
                  "science_certification": False}
    if args.out:
        dump_json(report, args.out)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
