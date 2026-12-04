#!/usr/bin/env python3
"""Render PPTX to a real PDF and PDF-derived PNG previews.

LibreOffice runs with an isolated temporary user profile (avoids stale profile
locks), a timeout, captured diagnostics, staging, and page-count checks.  No
Pillow imitation is presented as a PowerPoint render.  If either stage fails,
the JSON report is explicitly partial/failed and names the failed dependency.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run_command(cmd, timeout):
    started = time.monotonic()
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout, check=False)
        return {"returncode": result.returncode,
                "stdout": result.stdout.decode("utf-8", "replace")[-8000:],
                "stderr": result.stderr.decode("utf-8", "replace")[-8000:],
                "seconds": round(time.monotonic() - started, 3)}
    except FileNotFoundError:
        return {"returncode": None, "error": f"executable not found: {cmd[0]}",
                "seconds": round(time.monotonic() - started, 3)}
    except subprocess.TimeoutExpired as exc:
        return {"returncode": None, "error": f"timeout after {timeout}s",
                "stdout": (exc.stdout or b"").decode("utf-8", "replace")[-4000:],
                "stderr": (exc.stderr or b"").decode("utf-8", "replace")[-4000:],
                "seconds": round(time.monotonic() - started, 3)}


def pdf_page_count(path, timeout=30):
    exe = shutil.which("pdfinfo")
    if not exe:
        return None, "pdfinfo unavailable; PDF byte signature checked but page count not independently verified"
    run = run_command([exe, str(path)], timeout)
    if run.get("returncode") != 0:
        return None, f"pdfinfo failed: {run.get('error') or run.get('stderr')}"
    match = re.search(r"^Pages:\s+(\d+)\s*$", run.get("stdout", ""), re.MULTILINE)
    if not match:
        return None, "pdfinfo did not report a page count"
    return int(match.group(1)), None


def export_deck(pptx_path, outdir, dpi=120, timeout=300, report_path=None) -> dict:
    pptx = Path(pptx_path).resolve()
    out = Path(outdir).resolve()
    report = {"pptx": str(pptx), "pptx_sha256": sha256_file(pptx) if pptx.is_file() else None,
              "status": "failed", "ok": False,
              "pdf": {"ok": False, "path": None, "backend": None},
              "png": {"ok": False, "paths": [], "backend": None},
              "warnings": [], "errors": []}
    if not pptx.is_file() or pptx.suffix.lower() != ".pptx":
        report["errors"].append(f"input PPTX not found or wrong extension: {pptx}")
        finish_report(report, report_path)
        return report
    if not isinstance(dpi, int) or isinstance(dpi, bool) or not 72 <= dpi <= 300:
        report["errors"].append("dpi must be an integer from 72 to 300")
        finish_report(report, report_path)
        return report
    out.mkdir(parents=True, exist_ok=True)
    try:
        from pptx import Presentation
        expected_pages = len(Presentation(str(pptx)).slides)
    except Exception as exc:
        report["errors"].append(f"input PPTX does not open: {exc}")
        finish_report(report, report_path)
        return report
    report["expected_pages"] = expected_pages
    pdf_target = out / (pptx.stem + ".pdf")
    # Never let previews from a previous run of a DIFFERENT deck version pass:
    # clear the parts this exporter owns before starting.
    if pdf_target.is_file():
        pdf_target.unlink()
    for stale in out.glob("slide-*.png"):
        if re.fullmatch(r"slide-\d+(-\d+)?\.png", stale.name):
            stale.unlink()
    libreoffice = shutil.which("libreoffice") or shutil.which("soffice")
    pdftoppm = shutil.which("pdftoppm")
    with tempfile.TemporaryDirectory(prefix="exportoffice_") as td:
        stage = Path(td)
        if not libreoffice:
            report["errors"].append("LibreOffice/soffice unavailable; PPTX remains editable but no real PDF was produced")
        else:
            profile = stage / "lo_profile"
            cmd = [libreoffice, f"-env:UserInstallation={profile.as_uri()}", "--headless",
                   "--nologo", "--nodefault", "--nolockcheck", "--nofirststartwizard",
                   "--convert-to", "pdf:impress_pdf_Export", "--outdir", str(stage), str(pptx)]
            run = run_command(cmd, timeout)
            report["pdf"].update({"backend": libreoffice, "command": run})
            staged_pdf = stage / (pptx.stem + ".pdf")
            if run.get("returncode") != 0 or not staged_pdf.is_file():
                report["errors"].append("LibreOffice PDF conversion failed: " +
                                        (run.get("error") or run.get("stderr") or run.get("stdout") or "no output PDF"))
            elif staged_pdf.stat().st_size < 100 or staged_pdf.read_bytes()[:4] != b"%PDF":
                report["errors"].append("LibreOffice output is empty or lacks a PDF signature")
            else:
                pages, warning = pdf_page_count(staged_pdf)
                report["pdf"]["page_count"] = pages
                if warning:
                    report["warnings"].append(warning)
                if pages is not None and pages != expected_pages:
                    report["errors"].append(f"PDF has {pages} pages, PPTX has {expected_pages}; export rejected")
                else:
                    shutil.copy2(staged_pdf, pdf_target)
                    report["pdf"].update({"ok": True, "path": str(pdf_target),
                                          "bytes": pdf_target.stat().st_size,
                                          "sha256": sha256_file(pdf_target)})
        if report["pdf"]["ok"]:
            if not pdftoppm:
                report["errors"].append("pdftoppm unavailable; real PDF exists but PNG previews are missing")
            else:
                prefix = stage / "slide"
                run = run_command([pdftoppm, "-png", "-r", str(dpi), str(pdf_target), str(prefix)], timeout)
                report["png"].update({"backend": pdftoppm, "dpi": dpi, "command": run})
                staged_pngs = sorted(stage.glob("slide-*.png"),
                                     key=lambda p: int(re.search(r"(\d+)$", p.stem).group(1)))
                if run.get("returncode") != 0 or not staged_pngs:
                    report["errors"].append("pdftoppm PNG rendering failed: " +
                                            (run.get("error") or run.get("stderr") or "no PNG output"))
                elif len(staged_pngs) != expected_pages:
                    report["errors"].append(f"PNG count {len(staged_pngs)} != slide count {expected_pages}")
                else:
                    # Check that every preview is a decodable, non-empty raster.
                    try:
                        from PIL import Image
                        dimensions = []
                        for image_path in staged_pngs:
                            with Image.open(image_path) as im:
                                im.verify()
                            with Image.open(image_path) as im:
                                if min(im.size) < 2:
                                    raise ValueError(f"degenerate preview dimensions: {im.size}")
                                dimensions.append(list(im.size))
                    except Exception as exc:
                        report["errors"].append(f"PNG verification failed: {exc}")
                        staged_pngs = []
                    if staged_pngs:
                        final_paths = []
                        png_hashes = {}
                        for staged in staged_pngs:
                            target = out / staged.name
                            shutil.copy2(staged, target)
                            final_paths.append(str(target))
                            png_hashes[str(target)] = sha256_file(target)
                        # Remove only stale previews owned by this naming convention.
                        for old in out.glob("slide-*.png"):
                            if str(old) not in final_paths and re.fullmatch(r"slide-\d+(-\d+)?\.png", old.name):
                                old.unlink()
                        report["png"].update({"ok": True, "paths": final_paths, "dimensions": dimensions,
                                              "sha256": png_hashes})
    if report["pdf"]["ok"]:
        after = sha256_file(pptx)
        if after != report["pptx_sha256"]:
            report["warnings"].append("PPTX changed during export; previews may not match final bytes — re-export")
    report["exported_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if report["pdf"]["ok"] and report["png"]["ok"]:
        report["status"] = "success"
        report["ok"] = True
    elif report["pdf"]["ok"]:
        report["status"] = "partial"
    else:
        report["status"] = "failed"
    report["status_note"] = ("PPTX, real PDF and verified PNG previews produced" if report["ok"] else
                             "PPTX was not replaced; inspect errors and produced paths. No synthetic render fallback used.")
    finish_report(report, report_path or out / "export_report.json")
    return report


def finish_report(report, path):
    if path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
        report["report_path"] = str(target)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--dpi", type=int, default=120)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--report")
    parser.add_argument("--allow-partial", action="store_true",
                        help="exit 0 when PDF succeeds but PNGs fail; report remains partial")
    args = parser.parse_args(argv)
    report = export_deck(args.pptx, args.outdir, args.dpi, args.timeout, args.report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["ok"] or (args.allow_partial and report["status"] == "partial"):
        return 0
    return 2 if report["status"] == "partial" else 3


if __name__ == "__main__":
    sys.exit(main())
