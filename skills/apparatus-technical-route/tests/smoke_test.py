#!/usr/bin/env python3
"""Deterministic SYNTHETIC smoke checks; no network or source claims."""
from __future__ import annotations
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import exportkit  # noqa: E402
import figurekit  # noqa: E402
import validatekit  # noqa: E402


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def no_errors(report, label):
    require(not report.errors, f"{label}: {report.errors}")


def embedded_ir(path):
    return figurekit._metadata_json(ET.parse(path).getroot(), "figurekit:ir")


def main():
    with tempfile.TemporaryDirectory(prefix="figurekit-SYNTHETIC-") as temporary:
        work = Path(temporary)
        os.environ["MPLCONFIGDIR"] = str(work / "mpl-cache")
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        raw = {
            "title": "SYNTHETIC smoke figure",
            "canvas": {"width_px": 600, "height_px": 300, "auto_size": False},
            "entities": [
                {"id": "a", "label": "SYNTHETIC A", "x": 40, "y": 60, "w": 120, "h": 60},
                {"id": "b", "label": "SYNTHETIC B", "x": 340, "y": 60, "w": 120, "h": 60},
            ],
            "edges": [{"id": "e", "from": "a", "to": "b", "kind": "activation"}],
            "legend": "auto",
        }
        svg, png, pdf = work / "figure.svg", work / "figure.png", work / "figure.pdf"
        resolved_path, audit_path = work / "resolved.json", work / "audit.json"
        created = figurekit.create(raw, svg, png=png, pdf=pdf, resolved_path=resolved_path,
                                   audit_path=audit_path, dpi=72)
        require(created["exports"]["ok"], f"create/export failed: {created['exports']}")
        require(exportkit.png_info(png)["width"] > 0 and exportkit.pdf_info(pdf)["bytes"] > 0,
                "preview containers were not written")
        report, _ = validatekit.check_figure(raw, svg, require_source=False)
        no_errors(report, "create/validate")
        validatekit.check_previews(png, pdf, report)
        validatekit.check_audit(audit_path, report, svg)
        no_errors(report, "preview/audit validation")

        multiline = work / "multiline.svg"
        figurekit.edit_svg(svg, {"operations": [{"op": "set_text", "target": "node:a",
                                                "text": "SYNTHETIC\nKINASE"}]}, multiline)
        root = ET.parse(multiline).getroot()
        lines = ["".join(t.itertext()) for t in root.iter()
                 if (t.get("id") or "").startswith("entity-label:a:")]
        require(lines == ["SYNTHETIC", "KINASE"], f"stale/missing multiline labels: {lines}")
        edited_ir = embedded_ir(multiline)
        require(edited_ir["entities"][0]["label"] == "SYNTHETIC\nKINASE", "IR label was not synchronized")
        no_errors(validatekit.check_figure(edited_ir, multiline, require_source=False)[0], "multiline validation")

        directed = work / "directed.svg"
        figurekit.edit_svg(multiline, {"operations": [{"op": "update_edge", "target": "edge:e",
                           "edge": {"bidirectional": True, "dash": "2 2"}}]}, directed)
        directed_ir = embedded_ir(directed)
        legend = directed_ir["legend"][0]
        require(legend["glyph"] == "arrow" and legend["start_glyph"] == "arrow" and legend["dash"] == "2 2",
                f"auto legend did not refresh: {legend}")
        path = next(e for e in ET.parse(directed).getroot().iter() if e.get("id") == "edge-path:e")
        require("marker:arrow:" in path.get("marker-start", "") and path.get("stroke-dasharray") == "2 2",
                "rendered edge direction/dash did not refresh")
        no_errors(validatekit.check_figure(directed_ir, directed, require_source=False)[0], "legend validation")

        conditional = copy.deepcopy(raw)
        conditional["edges"] = [
            {"id": "up", "from": "a", "to": "b", "kind": "activation", "condition": " SYNTHETIC   Fed "},
            {"id": "down", "from": "a", "to": "b", "kind": "inhibition", "condition": "SYNTHETIC fasted"},
        ]
        conditional_report, _ = validatekit.check_figure(conditional, require_source=False)
        no_errors(conditional_report, "distinct conditional regulation")
        contradiction = copy.deepcopy(conditional)
        contradiction["edges"][1]["condition"] = "synthetic fed"
        contradiction_report, _ = validatekit.check_figure(contradiction, require_source=False)
        require(any(p["code"] == "semantic.contradiction" for p in contradiction_report.errors),
                "same-condition activation/inhibition was accepted")
        require(figurekit.canonical_kind("association") == "association" and
                not figurekit.RELATIONS["association"]["directed"], "association is not neutral/undirected")

        custom = work / "custom.svg"
        figurekit.edit_svg(directed, {"operations": [{"op": "add_svg", "layer": "labels",
                           "svg": "<text id='synthetic-custom' x='10' y='20'>SYNTHETIC CUSTOM</text>"}]}, custom)
        custom_ir = embedded_ir(custom)
        unsupported = exportkit.export_svg(custom, png_path=work / "custom.png",
                                           backend="synthetic-unavailable", fallback_ir=custom_ir)
        require(not unsupported["ok"] and unsupported["status"] == "incomplete" and
                unsupported["fallback_support"]["supported"] is False and not (work / "custom.png").exists(),
                f"custom geometry was silently replaced by IR fallback: {unsupported}")
        custom_report, _ = validatekit.check_figure(custom_ir, custom, require_source=False)
        require(any(p["code"] == "svg.ir_geometry_mismatch" for p in custom_report.errors),
                "validation missed custom geometry absent from IR")

        case = {"case_id": "SYNTHETIC-CASE", "output_contract": {
            "editable_source": {"description": "SYNTHETIC requirement, not an actual path"},
            "deliverable_summary": "SYNTHETIC REQUIREMENT TEXT; NEVER COPY AS RESULT"}}
        summary = {"case_id": "SYNTHETIC-CASE", "status": "success",
                   "artifacts": ["figure.svg", "figure.png"],
                   "coverage_ledger": {"SYNTHETIC": 1}, "visual_review": {"reviewed": False},
                   "exports": created["exports"], "validation": {"valid": True},
                   "versions": {"figurekit": "local"}, "editing_mode": "targeted-local"}
        case_path, summary_path = work / "case.json", work / "summary.json"
        case_path.write_text(json.dumps(case), encoding="utf-8")
        summary_path.write_text(json.dumps(summary), encoding="utf-8")
        result_path = work / "result.json"
        command = [sys.executable, str(SCRIPTS / "resultkit.py"), "--case", str(case_path),
                   "--summary", str(summary_path), "--out", str(result_path), "--strict"]
        completed = subprocess.run(command, capture_output=True, text=True,
                                   env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        require(completed.returncode == 1 and result_path.is_file(),
                f"strict unresolved contract did not fail with result.json: {completed.returncode} {completed.stderr}")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        require(result["deliverable_summary"] is None and result["status"] == "partial" and
                "deliverable_summary" in result["unresolved_contract_fields"], "requirement text became a result value")
        require(result["editable_source"] == "figure.svg" and result["missing_or_invalid_artifacts"] == [],
                "string artifacts were not normalized/resolved")
        for key in ("coverage_ledger", "visual_review", "exports", "validation", "versions", "editing_mode"):
            require(key in result, f"meaningful summary field dropped: {key}")
        summary["deliverable_summary"] = case["output_contract"]["deliverable_summary"]
        summary_path.write_text(json.dumps(summary), encoding="utf-8")
        echoed = subprocess.run(command, capture_output=True, text=True,
                                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        echo_result = json.loads(result_path.read_text(encoding="utf-8"))
        require(echoed.returncode == 1 and echo_result["deliverable_summary"] is None and
                echo_result["contract_fields_requirement_echo"] == ["deliverable_summary"],
                "copied requirement prose was accepted as an actual field")
        summary.pop("deliverable_summary")
        summary["case_id"] = "SYNTHETIC-WRONG-CASE"
        summary_path.write_text(json.dumps(summary), encoding="utf-8")
        mismatch_path = work / "mismatch-result.json"
        mismatch = subprocess.run(command[:-1] + ["--out", str(mismatch_path)], capture_output=True, text=True,
                                  env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        require(mismatch.returncode != 0 and mismatch_path.is_file() and
                json.loads(mismatch_path.read_text())["status"] == "failed", "case_id mismatch was not rejected")
    print("SYNTHETIC smoke: PASS (create/export/validate, multiline, legend, regulation, custom fallback, resultkit)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"SYNTHETIC smoke: FAIL: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
