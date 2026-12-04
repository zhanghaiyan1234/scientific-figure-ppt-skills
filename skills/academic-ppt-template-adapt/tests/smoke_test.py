#!/usr/bin/env python3
"""Synthetic smoke tests for deckkit/validateppt/exportoffice/resultkit.

Run:  python3 tests/smoke_test.py            (from the skill root or anywhere)
Exit code 0 only when every executed test passes. Tests that need python-pptx,
LibreOffice or pdftoppm are reported as BLOCKED (skipped) — never faked — when
the dependency is absent, and the summary names each blocked case.

No network, no real scientific content: every input is a synthetic fixture with
explicitly fictional text created under a temp directory that is removed again.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import deckkit  # noqa: E402  (dependency-optional import inside deckkit)
import resultkit  # noqa: E402  (dependency-free)

try:
    import pptx  # noqa: F401
    HAVE_PPTX = True
except ImportError:
    HAVE_PPTX = False

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False

if HAVE_PPTX:
    import validateppt as vp  # noqa: E402  (requires python-pptx)
else:
    vp = None


HAVE_LO = bool(shutil.which("libreoffice") or shutil.which("soffice"))
HAVE_PDFTOPPM = bool(shutil.which("pdftoppm"))

PAPER = "fictional-source"  # every string below is invented fixture text


def make_png(path: Path, color=(40, 90, 160), size=(240, 160)):
    from PIL import Image
    Image.new("RGB", size, color).save(path, "PNG")


def build_synthetic_template(path: Path):
    """python-pptx stock presentation, deliberately RENAMED as the 'template'.

    Its layout parts are ppt/slideLayouts/slideLayoutN.xml under master 0 and
    are the actual parts the deck must inherit.
    """
    from pptx import Presentation
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])  # example page to be removed
    slide.shapes.title.text = "Template example page (fictional)"
    prs.save(path)
    return path


def minimal_slide_spec(index=1, **over):
    spec = {"layout": "content", "layout_name": None, "layout_index": None,
            "title": f"Fixture claim title {index}",
            "claim": f"Fictional claim {index} used only to exercise the engine.",
            "body": [f"Fictional bullet {index} kept short for the fixture slot."],
            "notes": f"Fictional speaker note {index}: transition and caveat text, not repeated on the page.",
            "minutes": 1,
            "evidence": {"doc": PAPER, "page": index, "quote": f"Fictional quote {index}."}}
    spec.update(over)
    return spec


def build_spec(slides, template=None):
    spec = {"synthetic": True, "allow_missing_template": template is None,
            "title": "Smoke fixture deck", "audience": "internal fixture review",
            "time_min": 10, "sources": [{"doc": PAPER, "text": "Fictional quote 1. Fictional quote 2."}],
            "slides": slides}
    if template:
        spec["template"] = str(template)
    return spec


class Workspace(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="deckkit_smoke_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def require_pptx(self):
        if not HAVE_PPTX:
            self.skipTest("BLOCKED: python-pptx not installed; real PPTX build/diff/adapt/validate cannot run")

    def build(self, spec, name="deck.pptx"):
        self.require_pptx()
        out = self.tmp / name
        result = deckkit.build_deck(spec, out)
        return out, result


class TestLayoutResolution(Workspace):
    """Unit level: pure-python, dependency-independent."""

    class FakeLayout:
        def __init__(self, name, part):
            self.name = name
            self._part = part

        class _P:
            def __init__(self, part):
                self.partname = part

        @property
        def part(self):
            return self._P(self._part)

    class FakeMaster:
        def __init__(self, layouts):
            self.slide_layouts = layouts

    class FakePrs:
        def __init__(self, masters):
            self.slide_masters = masters

    def master(self, specs, prefix):
        return self.FakeMaster([self.FakeLayout(n, f"ppt/slideLayouts/{prefix}{i}.xml")
                                for i, n in enumerate(specs)])

    def test_null_layout_index_is_ignored(self):
        prs = self.FakePrs([self.master(["Title Slide", "Title and Content"], "L")])
        layout, rec = deckkit.resolve_layout(prs, {"layout_name": None, "layout_index": None,
                                                   "layout": "content"})
        self.assertEqual(layout.name, "Title and Content")
        self.assertFalse(rec["fallback"])
        self.assertEqual(rec["selection"], "alias")

    def test_null_layout_index_does_not_mean_zero(self):
        prs = self.FakePrs([self.master(["Aaa", "Bbb", "Ccc"], "L")])
        layout, rec = deckkit.resolve_layout(prs, {"layout_index": None, "layout": "title_only"})
        # title_only has no alias hit and must fall to the documented default
        # (index 5 clamped to last), NOT silently to index 0.
        self.assertNotEqual(layout.name, "Aaa")
        self.assertTrue(rec["fallback"])

    def test_bad_layout_index_type_rejected(self):
        prs = self.FakePrs([self.master(["x"], "L")])
        with self.assertRaises(deckkit.DeckKitError):
            deckkit.resolve_layout(prs, {"layout_index": "1"})
        with self.assertRaises(deckkit.DeckKitError):
            deckkit.resolve_layout(prs, {"layout_index": True})
        with self.assertRaises(deckkit.DeckKitError):
            deckkit.resolve_layout(prs, {"layout_index": 9})

    def test_explicit_name_across_masters_and_ambiguity(self):
        prs = self.FakePrs([self.master(["Content", "Dup"], "A"),
                            self.master(["Other", "Dup"], "B")])
        layout, rec = deckkit.resolve_layout(prs, {"layout_name": "Other"})
        self.assertEqual(rec["master_index"], 1)
        self.assertEqual(rec["layout_part"], "ppt/slideLayouts/B0.xml")
        with self.assertRaises(deckkit.DeckKitError):
            deckkit.resolve_layout(prs, {"layout_name": "Dup"})
        layout, rec = deckkit.resolve_layout(prs, {"layout_name": "Dup", "layout_master_index": 1})
        self.assertEqual(rec["master_index"], 1)
        layout, rec = deckkit.resolve_layout(prs, {"layout_part": "ppt/slideLayouts/A0.xml"})
        self.assertEqual(rec["resolved"], "Content")
        self.assertEqual(rec["selection"], "layout_part")

    def test_requested_and_actual_recorded(self):
        prs = self.FakePrs([self.master(["Title Slide", "Content"], "L")])
        _, rec = deckkit.resolve_layout(prs, {"layout_name": "Content"})
        for key in ("requested", "resolved", "layout_part", "master_index",
                    "master_layout_index", "layout_index", "selection"):
            self.assertIn(key, rec)


class TestTypographyMath(Workspace):
    def test_fit_body_default_keeps_inheritance(self):
        if not HAVE_PIL:
            self.skipTest("BLOCKED: Pillow not installed for the fake text frame helper import")

        class FakeTF:
            def __init__(self):
                self.paragraphs = [FakePara()]
                self.word_wrap = None
                self.margin_left = self.margin_right = self.margin_top = self.margin_bottom = 0

            def clear(self):
                # python-pptx clear() keeps one empty paragraph.
                self.paragraphs = [FakePara()]

            def add_paragraph(self):
                p = FakePara()
                self.paragraphs.append(p)
                return p

        class FakePara:
            def __init__(self):
                self._text = ""
                self.level = 0
                self.space_after = None
                self.runs = []

            @property
            def text(self):
                return self._text

            @text.setter
            def text(self, value):
                self._text = value
                run = type("R", (), {"font": type("F", (), {"size": None})()})()
                self.runs = [run]

        tf = FakeTF()
        info = deckkit.fit_body(tf, ["short line"], 5_000_000, 3_000_000)
        self.assertIsNone(info["font_size_pt"])
        self.assertFalse(info["local_size_override"])
        self.assertTrue(info["spacing_preserved"])
        self.assertTrue(all(r.font.size is None for p in tf.paragraphs for r in p.runs))
        self.assertIsNone(tf.paragraphs[0].space_after)

        tf2 = FakeTF()
        info2 = deckkit.fit_body(tf2, ["short line"], 5_000_000, 3_000_000, base_size=20)
        self.assertEqual(info2["font_size_pt"], 20)
        self.assertTrue(info2["local_size_override"])

        tf3 = FakeTF()
        info3 = deckkit.fit_body(tf3, ["x " * 110], 5_000_000, 1_200_000)  # overflow forces shrink
        self.assertTrue(info3["shrunk"])
        self.assertTrue(info3["local_size_override"])
        self.assertTrue(all(r.font.size is not None for p in tf3.paragraphs for r in p.runs))

        with self.assertRaises(deckkit.DeckKitError):
            deckkit.fit_body(FakeTF(), ["x " * 3000], 1_000_000, 300_000, min_size=16)


class TestBuildAndValidation(Workspace):
    def test_build_requires_template(self):
        self.require_pptx()
        spec = build_spec([minimal_slide_spec()])
        spec.pop("template", None)
        spec.pop("allow_missing_template", None)
        with self.assertRaises(deckkit.DeckKitError):
            deckkit.build_deck(spec, self.tmp / "nope.pptx")

    def test_null_selectors_build_real_inheritance(self):
        self.require_pptx()
        tpl = build_synthetic_template(self.tmp / "tpl.pptx")
        spec = build_spec([minimal_slide_spec(layout="title", layout_name=None, layout_index=None),
                           minimal_slide_spec(2, layout="content", layout_name=None, layout_index=None)],
                          template=tpl)
        out, result = self.build(spec)
        evidence = json.loads(Path(result["evidence"]).read_text())
        tpl_parts = set()
        with zipfile.ZipFile(tpl) as z:
            tpl_parts = {n for n in z.namelist() if n.startswith("ppt/slideLayouts/")}
        from pptx import Presentation
        prs = Presentation(str(out))
        for i, slide in enumerate(prs.slides, 1):
            part = str(slide.slide_layout.part.partname).lstrip("/")
            self.assertIn(part, tpl_parts, f"slide {i} inherited an orphan layout part")
            slide_rec = evidence["slides"][i - 1]
            rec = slide_rec["layout"]
            self.assertEqual(rec["layout_part"], part)
            self.assertFalse(rec["fallback"])
            self.assertEqual(slide_rec["layout_binding"]["selected_layout_part"], rec["layout_part"])
            self.assertEqual(slide_rec["layout_binding"]["actual_layout_part"], part)
            self.assertTrue(slide_rec["layout_binding"]["matches"])
        problems, warnings = [], []
        layouts = vp.layout_inheritance_checks(out, spec, evidence, tpl, problems, warnings)
        self.assertEqual(len(layouts), 2)
        self.assertEqual(problems, [])

    def test_validator_flags_orphan_layout(self):
        self.require_pptx()
        tpl = build_synthetic_template(self.tmp / "tpl2.pptx")
        spec = build_spec([minimal_slide_spec()], template=tpl)
        out, result = self.build(spec, "d2.pptx")
        evidence = json.loads(Path(result["evidence"]).read_text())
        # Sabotage: claim a layout part that is not in the template.
        evidence["slides"][0]["layout"]["layout_part"] = "ppt/slideLayouts/slideLayout99.xml"
        problems, warnings = [], []
        vp.layout_inheritance_checks(out, spec, evidence, tpl, problems, warnings)
        self.assertTrue(any("evidence map selected layout part" in p for p in problems))
        problems, warnings = [], []
        vp.layout_inheritance_checks(out, spec, evidence, None, problems, warnings)
        self.assertTrue(any("no spec.template" in w for w in warnings))

    def test_body_typography_inherited_in_output(self):
        self.require_pptx()
        tpl = build_synthetic_template(self.tmp / "tpl3.pptx")
        slide = minimal_slide_spec()
        slide["layout_name"] = "Title and Content"
        spec = build_spec([slide], template=tpl)
        out, result = self.build(spec, "d3.pptx")
        evidence = json.loads(Path(result["evidence"]).read_text())
        fit = evidence["slides"][0]["body_fit"]
        self.assertFalse(fit["local_size_override"])
        from pptx import Presentation
        prs = Presentation(str(out))
        for s in prs.slides:
            for sh in s.placeholders:
                if sh != s.shapes.title and sh.has_text_frame:
                    for p in sh.text_frame.paragraphs:
                        for r in p.runs:
                            self.assertIsNone(r.font.size, "body run must stay inherited")
                        self.assertIsNone(p.space_after, "body spacing must stay inherited")

    def test_picture_placeholder_caption_no_duplicate(self):
        self.require_pptx()
        if not HAVE_PIL:
            self.skipTest("BLOCKED: Pillow unavailable to synthesize a fixture PNG")
        tpl = build_synthetic_template(self.tmp / "tpl4.pptx")
        img = self.tmp / "fig.png"
        make_png(img)
        slide = minimal_slide_spec(layout="content", image=str(img),
                                   caption="Figure F1. Fictional fixture caption.", body=None)
        spec = build_spec([slide], template=tpl)
        out, result = self.build(spec, "d4.pptx")
        evidence = json.loads(Path(result["evidence"]).read_text())
        rec = evidence["slides"][0]["image"]
        self.assertTrue(rec["aspect_ratio_preserved"])
        self.assertEqual(rec["crop"], [0, 0, 0, 0])
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        prs = Presentation(str(out))
        s = prs.slides[0]
        caps = [sh for sh in s.shapes if sh.has_text_frame and
                "Fictional fixture caption" in sh.text]
        self.assertEqual(len(caps), 1, "caption must appear exactly once")
        pics = [sh for sh in s.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE]
        self.assertEqual(len(pics), 1)
        self.assertTrue(all(abs(c) < 1e-6 for c in
                            [pics[0].crop_left, pics[0].crop_top, pics[0].crop_right, pics[0].crop_bottom]))
        self.assertTrue(pics[0].width > 0 and pics[0].height > 0)
        self.assertAlmostEqual(pics[0].width / pics[0].height, 240 / 160, places=3)
        self.assertIsNone(evidence["slides"][0]["body_fit"])

    def test_real_caption_slots_and_placeholder_caption_edits(self):
        self.require_pptx()
        if not HAVE_PIL:
            self.skipTest("BLOCKED: Pillow unavailable to synthesize fixture PNGs")
        tpl = build_synthetic_template(self.tmp / "tpl_caption_slots.pptx")
        img = self.tmp / "caption_source.png"
        make_png(img, size=(320, 160))
        picture_slide = minimal_slide_spec(
            1, layout_name="Picture with Caption", body=None, image=str(img),
            caption="Original arbitrary picture caption without a prefix.")
        chart_slide = minimal_slide_spec(
            2, layout_name="Content with Caption", body=None,
            chart={"type": "column", "categories": ["A", "B"],
                   "series": [{"name": "Fixture series", "values": [1, 2]}],
                   "caption": "Original arbitrary chart caption without a prefix."})
        out, result = self.build(build_spec([picture_slide, chart_slide], template=tpl),
                                 "caption_slots.pptx")
        evidence_path = Path(result["evidence"])
        evidence = json.loads(evidence_path.read_text())
        self.assertEqual(evidence["slides"][0]["image"]["placement"], "picture_placeholder")
        self.assertEqual(evidence["slides"][0]["image"]["caption_target"], "placeholder_idx_2")
        self.assertEqual(evidence["slides"][1]["chart"]["caption_target"], "placeholder_idx_2")
        before = deckkit.inspect_deck(out)
        for i, old in enumerate(("Original arbitrary picture caption without a prefix.",
                                 "Original arbitrary chart caption without a prefix.")):
            self.assertEqual(sum(old in text for text in before["slides"][i]["text"]), 1,
                             "a real caption placeholder must be filled exactly once")
        res = deckkit.adapt_deck(out, {"edits": [
            {"slide": 1, "caption": "Updated arbitrary picture caption without a prefix."},
            {"slide": 2, "caption": "Updated arbitrary chart caption without a prefix."}]},
            self.tmp / "caption_slots_edited.pptx", evidence_path)
        after = deckkit.inspect_deck(res["pptx"])
        for i, pair in enumerate((("Original arbitrary picture", "Updated arbitrary picture"),
                                  ("Original arbitrary chart", "Updated arbitrary chart"))):
            joined = "\n".join(after["slides"][i]["text"])
            self.assertNotIn(pair[0], joined)
            self.assertEqual(joined.count(pair[1]), 1)
        updated_evidence = json.loads(Path(res["evidence"]).read_text())
        self.assertEqual(updated_evidence["slides"][0]["image"]["caption_target"], "placeholder_idx_2")
        self.assertEqual(updated_evidence["slides"][1]["chart"]["caption_target"], "placeholder_idx_2")
        # Replacing a placeholder-backed picture must reuse, not duplicate, its caption.
        replacement = self.tmp / "caption_replacement.png"
        make_png(replacement, color=(120, 40, 30), size=(160, 320))
        res2 = deckkit.adapt_deck(res["pptx"], {"edits": [{
            "slide": 1, "image": {"path": str(replacement),
                                  "caption": "Replacement picture caption in the same slot."}}]},
            self.tmp / "caption_slots_replaced.pptx", Path(res["evidence"]))
        replaced = deckkit.inspect_deck(res2["pptx"])
        joined = "\n".join(replaced["slides"][0]["text"])
        self.assertNotIn("Updated arbitrary picture", joined)
        self.assertEqual(joined.count("Replacement picture caption in the same slot."), 1)

    def test_unsupported_multi_slot_bodies_rejected(self):
        self.require_pptx()
        tpl = build_synthetic_template(self.tmp / "tpl5.pptx")
        slide = minimal_slide_spec(bodies=[{"placeholder_idx": 99, "body": ["x"]}])
        spec = build_spec([slide], template=tpl)
        with self.assertRaises(deckkit.DeckKitError):
            deckkit.build_deck(spec, self.tmp / "d5.pptx")

    def test_notes_only_adapt_and_caption_only_adapt(self):
        self.require_pptx()
        tpl = build_synthetic_template(self.tmp / "tpl6.pptx")
        spec = build_spec([minimal_slide_spec(), minimal_slide_spec(2)], template=tpl)
        out, result = self.build(spec, "d6.pptx")
        evidence = Path(result["evidence"])
        edits = {"edits": [{"slide": 1, "notes": "Entirely new fictional notes; not visible on the slide at all."}]}
        edits_path = self.tmp / "edits_notes.json"
        edits_path.write_text(json.dumps(edits), encoding="utf-8")
        adapted = self.tmp / "d6_adapted.pptx"
        res = deckkit.adapt_deck(out, edits, adapted, evidence)
        self.assertEqual(res["edited_slides"], [1])
        self.assertTrue(res["unchanged_slide_parts_byte_equal"])
        diff = deckkit.diff_decks(out, adapted)
        self.assertEqual(diff["summary"]["changed"], 1)
        change = diff["changes"][0]
        self.assertTrue(change["notes_changed"], "notes-only diff must count")
        self.assertTrue(change.get("notes_only"))
        # caption-only directive must not no-op
        img = self.tmp / "fig6.png"
        if HAVE_PIL:
            make_png(img)
            spec2 = build_spec([minimal_slide_spec(image=str(img),
                                                   caption="Figure F6. Original fictional caption.")],
                               template=tpl)
            out2, result2 = self.build(spec2, "d7.pptx")
            before = deckkit.inspect_deck(out2)
            cap_before = [t for s in before["slides"] for t in s["text"] if "Original fictional caption" in t]
            self.assertTrue(cap_before)
            res2 = deckkit.adapt_deck(out2, {"edits": [{"slide": 1,
                                                       "caption": "Figure F6. Updated fictional caption."}]},
                                      self.tmp / "d7_adapted.pptx", Path(result2["evidence"]))
            after = deckkit.inspect_deck(res2["pptx"])
            texts = [t for s in after["slides"] for t in s["text"]]
            joined = "\n".join(texts)
            self.assertIn("Updated fictional caption", joined)
            self.assertNotIn("Original fictional caption", joined,
                             "old caption must be replaced, not duplicated")
            self.assertEqual(sum("fictional caption" in t.lower() for t in texts), 1,
                             "exactly one caption object must remain")
            d2 = deckkit.diff_decks(out2, res2["pptx"])
            self.assertTrue(any(c.get("text_changed") for c in d2["changes"]))

    def test_evidence_source_hash_verified(self):
        self.require_pptx()
        tpl = build_synthetic_template(self.tmp / "tpl8.pptx")
        spec = build_spec([minimal_slide_spec()], template=tpl)
        out, result = self.build(spec, "d8.pptx")
        evidence = json.loads(Path(result["evidence"]).read_text())
        stale = dict(evidence)
        stale["pptx"] = str(out)
        stale["sha256"] = "0" * 64
        p = self.tmp / "stale_evidence.json"
        p.write_text(json.dumps(stale), encoding="utf-8")
        with self.assertRaises(deckkit.DeckKitError):
            deckkit.adapt_deck(out, {"edits": [{"slide": 1,
                                                "notes": "Fresh fictional notes to try on a stale map."}]},
                               self.tmp / "d8b.pptx", p)


class TestExportValidation(Workspace):
    def test_export_hash_and_validate_flow(self):
        self.require_pptx()
        if not (HAVE_LO and HAVE_PDFTOPPM):
            self.skipTest("BLOCKED: LibreOffice/pdftoppm unavailable; real export path cannot be exercised")
        import exportoffice
        tpl = build_synthetic_template(self.tmp / "tpl9.pptx")
        spec = build_spec([minimal_slide_spec(), minimal_slide_spec(2)], template=tpl)
        out, result = self.build(spec, "d9.pptx")
        report = exportoffice.export_deck(out, self.tmp / "prev", report_path=self.tmp / "export_report.json")
        self.assertEqual(report["status"], "success", json.dumps(report.get("errors"), ensure_ascii=False))
        self.assertEqual(report["pptx_sha256"], deckkit.sha256_file(out))
        self.assertTrue(all(Path(p).is_file() for p in report["png"]["paths"]))
        self.assertEqual(len(report["png"]["paths"]), 2)
        # stale preview rejection: touch deck (metadata), keep old export report
        from pptx import Presentation
        prs = Presentation(str(out))
        prs.core_properties.author = "changed after export"
        prs.save(out)
        problems, warnings = [], []
        vp.preview_checks(out, self.tmp / "export_report.json", None, None, problems, warnings)
        self.assertTrue(any("pptx_sha256" in p and "stale" in p for p in problems),
                        f"stale export must fail: {problems}")
        # fresh export now validates
        report = exportoffice.export_deck(out, self.tmp / "prev", report_path=self.tmp / "export_report.json")
        self.assertEqual(report["status"], "success")
        problems, warnings = [], []
        vp.preview_checks(out, self.tmp / "export_report.json", None, None, problems, warnings)
        self.assertEqual(problems, [])
        # missing preview files break the report even when hashes recorded
        (Path(report["png"]["paths"][0])).unlink()
        problems, warnings = [], []
        vp.preview_checks(out, self.tmp / "export_report.json", None, None, problems, warnings)
        self.assertTrue(any("reported preview absent" in p for p in problems))

    def test_full_validate_passes_on_clean_build(self):
        self.require_pptx()
        if not (HAVE_LO and HAVE_PDFTOPPM):
            self.skipTest("BLOCKED: LibreOffice/pdftoppm unavailable for full validation flow")
        import exportoffice
        tpl = build_synthetic_template(self.tmp / "tpl10.pptx")
        spec = build_spec([minimal_slide_spec()], template=tpl)
        spec_path = self.tmp / "deck10.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        resolved = deckkit.resolve_spec_paths(spec, spec_path)
        out = self.tmp / "d10.pptx"
        deckkit.build_deck(resolved, out)
        report = exportoffice.export_deck(out, self.tmp / "prev10",
                                          report_path=self.tmp / "export10.json")
        self.assertEqual(report["status"], "success")
        vreport = vp.validate(str(spec_path), str(out),
                              export_report_path=str(self.tmp / "export10.json"))
        self.assertEqual(vreport["problems"], [], json.dumps(vreport["problems"], ensure_ascii=False))
        self.assertTrue(vreport["ok"])
        self.assertIn("layout_inheritance", vreport)

    def test_report_without_hash_fails(self):
        self.require_pptx()
        tpl = build_synthetic_template(self.tmp / "tpl11.pptx")
        spec = build_spec([minimal_slide_spec()], template=tpl)
        out, result = self.build(spec, "d11.pptx")
        fake = {"status": "success", "pdf": {"ok": True, "path": str(out)},
                "png": {"ok": True, "paths": [str(out)]}}
        p = self.tmp / "fake_report.json"
        p.write_text(json.dumps(fake), encoding="utf-8")
        problems, warnings = [], []
        vp.preview_checks(out, p, None, None, problems, warnings)
        self.assertTrue(any("lacks pptx_sha256" in x for x in problems))


class TestResultKit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="resultkit_smoke_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, name, obj):
        p = self.tmp / name
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return p

    def test_case_id_mismatch_fails(self):
        case = self.write("case.json", {"case_id": "A", "output_contract": {"status": "s"}})
        summary = self.write("summary.json", {"case_id": "B", "status": "success", "artifacts": []})
        out = self.tmp / "result.json"
        rc = resultkit.main(["--case", str(case), "--summary", str(summary), "--out", str(out)])
        self.assertEqual(rc, 2)
        result = json.loads(out.read_text())
        self.assertEqual(result["status"], "failed")

    def test_requirement_text_not_substituted(self):
        case = self.write("case.json", {"case_id": "A", "output_contract": {
            "notes_summary": "Provide the ACTUAL notes summary for every slide"}})
        # summary echoes the requirement verbatim -> treated as unfilled
        summary = self.write("summary.json", {"case_id": "A", "status": "success",
                                              "artifacts": ["deck.pptx"],
                                              "notes_summary": "Provide the ACTUAL notes summary for every slide"})
        (self.tmp / "deck.pptx").write_bytes(b"not a real pptx")
        out = self.tmp / "result.json"
        rc = resultkit.main(["--case", str(case), "--summary", str(summary), "--out", str(out)])
        result = json.loads(out.read_text())
        self.assertIn("notes_summary", result["contract_fields_retained_verbatim"])
        self.assertIn("notes_summary", result["contract_fields_requirement_echo"])
        self.assertIsNone(result["notes_summary"], "requirement prose must not become a field value")
        self.assertEqual(result["contract_specification"]["notes_summary"],
                         "Provide the ACTUAL notes summary for every slide")
        self.assertIn("notes_summary", result["unresolved_contract_fields"])
        self.assertEqual(result["status"], "partial")  # success downgraded by echo
        self.assertEqual(rc, 0)  # non-strict still writes honest partial output
        self.assertEqual(resultkit.main(["--case", str(case), "--summary", str(summary),
                                         "--out", str(out), "--strict"]), 1)

    def test_unresolved_and_non_success(self):
        case = self.write("case.json", {"case_id": "A", "output_contract": {"x": "do x"}})
        summary = self.write("summary.json", {"case_id": "A", "status": "success", "artifacts": [],
                                              "unresolved_contract_fields": ["x"]})
        out = self.tmp / "result.json"
        resultkit.main(["--case", str(case), "--summary", str(summary), "--out", str(out)])
        self.assertEqual(json.loads(out.read_text())["status"], "partial")
        self.assertEqual(resultkit.main(["--case", str(case), "--summary", str(summary),
                                         "--out", str(out), "--strict"]), 1,
                         "explicit unresolved fields must block strict success")
        summary2 = self.write("s2.json", {"case_id": "A", "status": "weird", "artifacts": []})
        resultkit.main(["--case", str(case), "--summary", str(summary2), "--out", str(out)])
        r2 = json.loads(out.read_text())
        self.assertEqual(r2["status"], "partial")
        self.assertTrue(r2["resultkit_errors"])

    def test_missing_contract_value_is_null_and_unresolved(self):
        case = self.write("case_missing.json", {"case_id": "A", "output_contract": {
            "actual_summary": "Provide an actual summary", "other": "Provide the other value"}})
        summary = self.write("summary_missing.json", {
            "case_id": "A", "status": "success", "artifacts": [],
            "actual_summary": "A real, completed fixture summary."})
        out = self.tmp / "missing_result.json"
        rc = resultkit.main(["--case", str(case), "--summary", str(summary),
                             "--out", str(out), "--strict"])
        result = json.loads(out.read_text())
        self.assertEqual(rc, 1)
        self.assertEqual(result["actual_summary"], "A real, completed fixture summary.")
        self.assertIsNone(result["other"])
        self.assertNotEqual(result["other"], "Provide the other value")
        self.assertIn("other", result["unresolved_contract_fields"])

    def test_strict_success_and_standalone_string_artifact(self):
        if not HAVE_PIL:
            self.skipTest("BLOCKED: Pillow unavailable to create a valid PNG artifact")
        make_png(self.tmp / "single.png")
        case = self.write("case_success.json", {"case_id": "A", "output_contract": {
            "summary_text": "Provide an actual summary"}})
        summary = self.write("summary_success.json", {
            "case_id": "A", "status": "success", "artifacts": "single.png",
            "summary_text": "Actual completed fixture value."})
        out = self.tmp / "success_result.json"
        rc = resultkit.main(["--case", str(case), "--summary", str(summary),
                             "--out", str(out), "--strict"])
        result = json.loads(out.read_text())
        self.assertEqual(rc, 0, json.dumps(result))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["unresolved_contract_fields"], [])
        self.assertEqual(len(result["artifacts"]), 1)
        self.assertEqual(result["artifacts"][0]["role"], "preview_png")
        self.assertTrue(result["artifacts"][0]["verification"]["exists"])

    def test_summary_fields_preserved_and_string_artifacts(self):
        case = self.write("case.json", {"case_id": "A", "output_contract": {}})
        png = self.tmp / "slide-1.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 40)
        summary_doc = {
            "case_id": "A", "status": "partial", "artifacts": ["slide-1.png"],
            "template": {"path": "t.pptx", "sha256": "abc"},
            "layout_map": {"1": "Title Slide"}, "slot_mapping": {"1": "alias"},
            "editing_mode": "LOCAL", "preservation": {"byte_comparable": True},
            "visual_review": {"pages_reviewed": 1}, "page_counts": {"slides": 1},
            "validation": {"ok": True}, "export_report": {"status": "success"},
            "diff": {"changed": 1}, "version": "v002", "custom_audit_field": {"k": 1}}
        summary = self.write("summary.json", summary_doc)
        out = self.tmp / "result.json"
        resultkit.main(["--case", str(case), "--summary", str(summary), "--out", str(out)])
        r = json.loads(out.read_text())
        for field in ("template", "layout_map", "slot_mapping", "editing_mode", "preservation",
                      "visual_review", "page_counts", "validation", "export_report", "diff",
                      "version", "custom_audit_field"):
            self.assertIn(field, r, f"{field} must be preserved by default")
            self.assertEqual(r[field], summary_doc[field], f"{field} value must survive unchanged")
        self.assertEqual(r["artifacts"][0]["role"], "preview_png")  # string normalized
        self.assertTrue(r["artifacts"][0]["verification"]["exists"])


if __name__ == "__main__":
    if not HAVE_PPTX:
        print("WARNING: python-pptx unavailable — PPTX-dependent cases are BLOCKED "
              "(layout resolution/typography math and resultkit tests still run).", file=sys.stderr)
    if not HAVE_PIL:
        print("WARNING: Pillow unavailable — image tests BLOCKED.", file=sys.stderr)
    runner = unittest.TextTestRunner(verbosity=2)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = runner.run(suite)
    sys.exit(0 if res.wasSuccessful() else 1)
