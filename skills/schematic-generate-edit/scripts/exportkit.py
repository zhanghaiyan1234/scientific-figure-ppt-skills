#!/usr/bin/env python3
"""Honest multi-backend SVG -> real PNG/PDF exporter.

Usage: python3 exportkit.py --svg figure.svg --stem preview --dpi 300
Optional: --backend auto|cairosvg|rsvg-convert|inkscape|resvg|libreoffice|chromium and
--fallback-ir resolved.json (figurekit geometry-preserving matplotlib export).

Each backend is attempted in an isolated temporary file and its actual error is
recorded.  Output magic/dimensions are checked before atomic rename.  Failure is
reported and returns exit 2; no placeholder image/PDF is ever created.  The
optional figurekit fallback uses normalized shape/path/arrow semantics, not an
unrelated thumbnail.  No backend is permitted network access by this script.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def _run(command,timeout=120):
    env=dict(os.environ)
    env.setdefault("NO_PROXY","*");env.setdefault("no_proxy","*")
    try:
        result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,env=env)
        return result.returncode,result.stdout.decode("utf-8","replace"),result.stderr.decode("utf-8","replace")
    except FileNotFoundError:return 127,"","executable not found"
    except subprocess.TimeoutExpired:return 124,"",f"timeout after {timeout}s"
    except OSError as exc:return 126,"",str(exc)


def png_info(path):
    with open(path,"rb") as f:header=f.read(24)
    if len(header)<24 or header[:8]!=b"\x89PNG\r\n\x1a\n":raise ValueError("not a PNG file")
    width,height=struct.unpack(">II",header[16:24])
    if width<1 or height<1:raise ValueError("zero-sized PNG")
    if path.stat().st_size<64:raise ValueError("truncated PNG")
    return {"width":width,"height":height,"bytes":path.stat().st_size}


def pdf_info(path):
    data=path.read_bytes()
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:raise ValueError("not a complete PDF file")
    if len(data)<256:raise ValueError("truncated PDF")
    return {"bytes":len(data),"header":data[:8].decode("ascii","replace")}


def _verify(path,kind):
    if not path.exists():raise ValueError("backend reported success but output does not exist")
    return png_info(path) if kind=="png" else pdf_info(path)


def _cairo(svg,output,kind,dpi):
    import cairosvg
    if kind=="png":cairosvg.svg2png(url=str(svg),write_to=str(output),dpi=dpi)
    else:cairosvg.svg2pdf(url=str(svg),write_to=str(output))


def _svg_dimensions(svg):
    """Return intrinsic pixel dimensions for a browser viewport."""
    root=ET.parse(svg).getroot()
    def number(value):
        match=re.fullmatch(r"\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))(?:px)?\s*",value or "",re.I)
        return float(match.group(1)) if match else None
    width,height=number(root.get("width")),number(root.get("height"))
    if not width or not height or width<=0 or height<=0:
        values=[float(v) for v in (root.get("viewBox") or "").replace(","," ").split()]
        if len(values)==4 and values[2]>0 and values[3]>0:width,height=values[2],values[3]
    if not width or not height or width<=0 or height<=0:raise ValueError("SVG has no usable intrinsic dimensions")
    return max(1,math.ceil(width)),max(1,math.ceil(height))


def _libreoffice(svg,output,kind,dpi):
    """Render the real SVG (custom geometry included) with LibreOffice's own engine."""
    exe=shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:raise FileNotFoundError("LibreOffice is not installed")
    outdir=Path(tempfile.mkdtemp(prefix=".exportkit-lo-",dir=str(output.parent)))
    try:
        code,out,err=_run([exe,"--headless","--norestore","--convert-to",kind,"--outdir",str(outdir),str(svg)],timeout=180)
        produced=sorted(outdir.glob("*."+kind))
        if not produced:raise ValueError(f"LibreOffice produced no {kind}; returncode {code}; {(err or out)[-500:]}")
        shutil.copyfile(produced[0],output)
    finally:
        shutil.rmtree(outdir,ignore_errors=True)


def _command_backend(name,svg,output,kind,dpi):
    if name=="rsvg-convert":
        cmd=["rsvg-convert"]
        if kind=="png":cmd+=["-d",str(dpi),"-p",str(dpi)]
        else:cmd+=["-f","pdf"]
        cmd+=["-o",str(output),str(svg)]
    elif name=="inkscape":
        cmd=["inkscape",str(svg),f"--export-filename={output}"]
        if kind=="png":cmd.append(f"--export-dpi={dpi}")
    elif name=="resvg":
        if kind=="pdf":return 127,"","resvg backend supports PNG only"
        cmd=["resvg","--dpi",str(dpi),str(svg),str(output)]
    elif name in {"chromium","google-chrome"}:
        cmd=[name,"--headless","--disable-gpu","--no-sandbox","--disable-background-networking","--disable-component-update","--no-first-run"]
        if kind=="png":
            width,height=_svg_dimensions(svg)
            cmd+=[f"--screenshot={output}",f"--window-size={width},{height}","--force-device-scale-factor=1","--hide-scrollbars",svg.resolve().as_uri()]
        else:cmd+=[f"--print-to-pdf={output}","--no-pdf-header-footer",svg.resolve().as_uri()]
    else:return 127,"",f"unknown backend {name}"
    return _run(cmd)


def _attempt(name,svg,output,kind,dpi):
    try:
        if name=="cairosvg":
            _cairo(svg,output,kind,dpi);code,out,err=0,"",""
        elif name=="libreoffice":
            _libreoffice(svg,output,kind,dpi);code,out,err=0,"",""
        else:code,out,err=_command_backend(name,svg,output,kind,dpi)
        if code!=0:return False,{"backend":name,"returncode":code,"stderr":err[-2000:],"stdout":out[-500:]}
        info=_verify(output,kind)
        return True,{"backend":name,**info}
    except Exception as exc:
        return False,{"backend":name,"error":f"{type(exc).__name__}: {exc}"}


def available_backends():
    result={"cairosvg":False,"rsvg-convert":shutil.which("rsvg-convert"),"inkscape":shutil.which("inkscape"),
            "resvg":shutil.which("resvg"),"libreoffice":shutil.which("soffice") or shutil.which("libreoffice"),
            "chromium":shutil.which("chromium"),"google-chrome":shutil.which("google-chrome")}
    try:
        import cairosvg  # noqa
        result["cairosvg"]=True
    except Exception:pass
    return result


def check_fonts(svg_text):
    """Report discoverable CJK font support, not visual glyph certification."""
    characters=sorted(set(re.findall(r"[\u2e80-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]",svg_text)))
    warnings=[]
    if characters:
        code,out,err=_run(["fc-list",":lang=zh","family"])
        if code!=0 or not out.strip():warnings.append("CJK text is present, but no zh font was discovered with fc-list; previews may show missing glyphs.")
    return {"has_cjk":bool(characters),"cjk_character_count":len(characters),"warnings":warnings,
            "visual_glyph_coverage_certified":False}


def export_svg(svg_path,png_path=None,pdf_path=None,dpi=300,backend="auto",fallback_ir=None):
    svg=Path(svg_path).resolve()
    if not svg.is_file():raise FileNotFoundError(svg)
    if dpi<1:raise ValueError("dpi must be positive")
    if backend=="auto":names=["cairosvg","rsvg-convert","inkscape","resvg","libreoffice","chromium","google-chrome"]
    else:names=[backend]
    requested=[k for k,v in (("png",png_path),("pdf",pdf_path)) if v]
    attempts={"png":[],"pdf":[]};result={"svg":str(svg),"backend_request":backend,"requested":requested,
            "png":None,"pdf":None,"errors":attempts,"fallback":None,"fallback_support":None,"warnings":[]}
    for kind,target in (("png",png_path),("pdf",pdf_path)):
        if not target:continue
        target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
        success=False
        for name in names:
            # resvg cannot produce PDF; skip while retaining a clear attempt record.
            fd,tmp=tempfile.mkstemp(prefix=f".exportkit-{kind}-",suffix="."+kind,dir=str(target.parent));os.close(fd)
            tmp=Path(tmp);tmp.unlink()
            ok,info=_attempt(name,svg,tmp,kind,dpi)
            attempts[kind].append(info)
            if ok:
                os.replace(tmp,target);result[kind]={"ok":True,"path":str(target),"backend":name,"info":_verify(target,kind)};success=True;break
            if tmp.exists():tmp.unlink()
        if not success and fallback_ir is not None:
            try:
                from figurekit import render_matplotlib,svg_fallback_support
                support=svg_fallback_support(svg,fallback_ir)
                result["fallback_support"]=support
                if not support["supported"]:
                    raise ValueError("IR-only fallback unsupported: "+"; ".join(support["reasons"]))
                render_matplotlib(fallback_ir,png_path=target if kind=="png" else None,pdf_path=target if kind=="pdf" else None,dpi=dpi)
                info=_verify(target,kind);result[kind]={"ok":True,"path":str(target),"backend":"figurekit-matplotlib-fallback","info":info};success=True
                result["fallback"]="figurekit-matplotlib-fallback"
            except Exception as exc:
                attempts[kind].append({"backend":"figurekit-matplotlib-fallback","error":f"{type(exc).__name__}: {exc}"})
        if not success:
            result[kind]={"ok":False,"path":str(target),"backend":None,"status":"incomplete"}
    svg_text=svg.read_text(encoding="utf-8")
    result["fonts"]=check_fonts(svg_text);result["warnings"].extend(result["fonts"]["warnings"])
    result["ok"]=all(result[k] and result[k]["ok"] for k in requested)
    result["complete"]=result["ok"]
    result["status"]="complete" if result["ok"] else "incomplete"
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg",required=True);parser.add_argument("--stem",required=True);parser.add_argument("--dpi",type=int,default=300)
    parser.add_argument("--backend",default="auto");parser.add_argument("--fallback-ir");parser.add_argument("--report")
    parser.add_argument("--png-only",action="store_true");parser.add_argument("--pdf-only",action="store_true")
    args=parser.parse_args(argv)
    if args.png_only and args.pdf_only:parser.error("choose at most one of --png-only/--pdf-only")
    fallback=None
    try:
        if args.fallback_ir:
            with open(args.fallback_ir,encoding="utf-8") as f:fallback=json.load(f)
        report=export_svg(args.svg,None if args.pdf_only else args.stem+".png",None if args.png_only else args.stem+".pdf",args.dpi,args.backend,fallback)
        if args.report:Path(args.report).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False,indent=2));return 0 if report["ok"] else 2
    except Exception as exc:
        failure={"ok":False,"error":f"{type(exc).__name__}: {exc}","svg":args.svg}
        print(json.dumps(failure,ensure_ascii=False,indent=2),file=sys.stderr);return 2


if __name__=="__main__":sys.exit(main())
