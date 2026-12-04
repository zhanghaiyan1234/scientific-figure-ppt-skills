#!/usr/bin/env python3
"""Assemble a case-bound result without converting requirements into claims.

python3 resultkit.py --case /input/case.json --summary summary.json \
  --out /app/output/result.json [--strict]

summary.json contains actual status, artifacts, sources, uncertainty,
limitations, checks and change_records. It may also contain explicit values for
fields named by output_contract. Both a mapping and a list of named contract
fields are accepted. Original requirements are retained only under
contract_specification. Missing actual values become null and unresolved, stop
success, and fail --strict. Other meaningful summary fields are preserved.
Machinery verifies containers, not scientific truth.
"""
from __future__ import annotations
import argparse,copy,json,re,struct,sys,zipfile
from pathlib import Path

ALIASES={
 "editable_source":"editable_source","editable_file":"editable_source","source_file":"editable_source",
 "editable_svg":"editable_source","editable_pptx":"editable_source",
 "preview":"preview","previews":"previews","export_png":"preview_png","png":"preview_png",
 "export_pdf":"preview_pdf","pdf":"preview_pdf","mapping":"evidence_mapping",
 "evidence":"sources","provenance":"sources","traceability":"sources",
 "uncertainties":"uncertainty","changes":"change_records","quality_checks":"checks"
}


def dump(path,obj):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")


def named_fields(oc):
    if isinstance(oc,dict):return dict(oc),[]
    fields={};items=[]
    if isinstance(oc,list):
        for item in oc:
            if isinstance(item,str):fields[item]=item
            elif isinstance(item,dict):
                name=item.get("name") or item.get("field") or item.get("key")
                if name:fields[str(name)]=item
                else:items.append(item)
            else:items.append(item)
    elif oc is not None:items.append(oc)
    return fields,items


def requirement_text(spec):
    """Extract requirement prose so it cannot be mistaken for an answer."""
    out=[]
    if isinstance(spec,str):out.append(spec)
    elif isinstance(spec,dict):
        for key in ("requirement","description","desc","text","ask","instruction"):
            value=spec.get(key)
            if isinstance(value,str):out.append(value)
    elif isinstance(spec,list):
        for item in spec:out.extend(requirement_text(item))
    return out


def canonical(value):
    return re.sub(r"[\s\W_]+","",str(value),flags=re.UNICODE).casefold() if not isinstance(value,(dict,list)) else None


def repeats_requirement(value,spec):
    texts=[]
    if isinstance(value,str):texts=[value]
    elif isinstance(value,dict):
        keys=[key for key in ("value","answer","content") if isinstance(value.get(key),str)]
        if keys:texts=[value[key] for key in keys]
        elif isinstance(value.get("description"),str):texts=[value["description"]]
    elif isinstance(value,list):texts=[item for item in value if isinstance(item,str)]
    return any(canonical(text) and any(canonical(text)==canonical(req) for req in requirement_text(spec)) for text in texts)


def inspect_file(path):
    if not path.is_file():return {"exists":False}
    result={"exists":True,"bytes":path.stat().st_size}
    ext=path.suffix.lower()
    try:
        if ext==".png":
            with path.open("rb") as f:h=f.read(24)
            if h[:8]!=b"\x89PNG\r\n\x1a\n":raise ValueError("invalid PNG signature")
            result["width_px"],result["height_px"]=struct.unpack(">II",h[16:24])
        elif ext==".pdf":
            data=path.read_bytes()
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:raise ValueError("incomplete PDF")
        elif ext==".svg":
            import xml.etree.ElementTree as ET
            root=ET.parse(path).getroot()
            if root.tag.rsplit("}",1)[-1]!="svg":raise ValueError("not an SVG")
            result["editable_text_elements"]=sum(e.tag.rsplit("}",1)[-1]=="text" for e in root.iter())
        elif ext==".pptx":
            with zipfile.ZipFile(path) as z:
                if z.testzip() is not None or "[Content_Types].xml" not in z.namelist():raise ValueError("invalid PPTX ZIP container")
                result["slide_xml_count"]=len([n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$",n)])
    except Exception as exc:
        result.update(exists=False,error=str(exc))
    return result


def normalize_artifacts(value):
    """Normalize strings before any path/role comprehensions."""
    if value is None:return []
    if isinstance(value,(str,dict)):value=[value]
    if not isinstance(value,list):raise ValueError("summary.artifacts must be an array, string, object, or null")
    return [dict(item) if isinstance(item,dict) else {"role":"other","path":str(item)} for item in value]


def resolve_artifact(item,output_root):
    obj=dict(item)
    path=Path(obj.get("path") or "")
    actual=path if path.is_absolute() else output_root/path
    obj["verification"]=inspect_file(actual)
    obj["path"]=str(path)
    return obj


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case",default="/input/case.json");ap.add_argument("--summary",required=True)
    ap.add_argument("--out",default="/app/output/result.json");ap.add_argument("--strict",action="store_true")
    args=ap.parse_args(argv)
    try:
        case=json.loads(Path(args.case).read_text(encoding="utf-8"))
        summary=json.loads(Path(args.summary).read_text(encoding="utf-8"))
        if not isinstance(case,dict) or not isinstance(summary,dict):raise ValueError("case and summary roots must be objects")
        artifacts=normalize_artifacts(summary.get("artifacts",[]))
    except (OSError,json.JSONDecodeError,ValueError) as exc:
        failure={"status":"failed","error":str(exc),"scientific_truth_certified":False}
        try:dump(args.out,failure)
        except OSError:pass
        print(json.dumps(failure,ensure_ascii=False),file=sys.stderr);return 2

    case_id=case.get("case_id") or case.get("id")
    if "case_id" in summary and summary["case_id"]!=case_id:
        failure=copy.deepcopy(summary)
        failure.update(case_id=case_id,summary_case_id=summary["case_id"],status="failed",
                       error="summary case_id does not match case",scientific_truth_certified=False)
        dump(args.out,failure)
        print(json.dumps({"wrote":args.out,"case_id":case_id,"status":"failed","error":failure["error"]},ensure_ascii=False),file=sys.stderr)
        return 2

    # Preserve coverage/visual review/export/validation/version/editing fields and
    # future summary metadata by default instead of dropping them via a whitelist.
    result=copy.deepcopy(summary)
    additional=result.pop("additional_actual_fields",None)
    if isinstance(additional,dict):result.update(copy.deepcopy(additional))
    result["case_id"]=case_id
    result["artifacts"]=artifacts
    output_root=Path(args.out).resolve().parent;oc=case.get("output_contract",{})
    contract,other=named_fields(oc)
    editable=next((a.get("path") for a in artifacts if a.get("role") in {"editable_source","editable_svg","editable_pptx"} or str(a.get("path","")).lower().endswith((".svg",".pptx"))),None)
    pngs=[a.get("path") for a in artifacts if str(a.get("path","")).lower().endswith(".png")]
    pdfs=[a.get("path") for a in artifacts if str(a.get("path","")).lower().endswith(".pdf")]
    mapping=next((a.get("path") for a in artifacts if a.get("role") in {"mapping","evidence_mapping"} or "mapping" in str(a.get("path",""))),None)
    defaults={"editable_source":editable,"preview":pngs+pdfs,"preview_png":pngs[0] if len(pngs)==1 else pngs,
              "preview_pdf":pdfs[0] if len(pdfs)==1 else pdfs,"evidence_mapping":mapping,
              "sources":summary.get("sources",[]),"uncertainty":summary.get("uncertainty",[]),
              "change_records":summary.get("change_records",[]),"checks":summary.get("checks",{}),
              "limitations":summary.get("limitations",[]),"status":summary.get("status","partial")}
    supplied_unresolved=summary.get("unresolved_contract_fields",[])
    if not isinstance(supplied_unresolved,list):supplied_unresolved=[str(supplied_unresolved)]
    unresolved=[];actual_fields=[];verbatim=[];echo=[]
    def mark_unresolved(key):
        if key not in unresolved:unresolved.append(key)
    for key in supplied_unresolved:mark_unresolved(str(key))
    for key,spec in contract.items():
        alias=ALIASES.get(key,key)
        value=None;found=False
        if key in summary:value=summary[key];found=True
        elif alias in summary:value=summary[alias];found=True
        elif defaults.get(alias) not in (None,[],""):value=defaults[alias];found=True
        if found and value not in (None,"",[]) and not repeats_requirement(value,spec):
            result[key]=value;actual_fields.append(key)
        else:
            # Missing values and copied requirement prose are not actual results.
            result[key]=None;verbatim.append(key);mark_unresolved(key)
            if found and repeats_requirement(value,spec):echo.append(key)
    status=summary.get("status","partial")
    if status not in {"success","partial","failed","stuck"}:status="partial"
    if unresolved and status=="success":status="partial"
    for key,empty in (("sources",[]),("uncertainty",[]),("change_records",[]),("limitations",[]),("checks",{})):
        result[key]=summary.get(key,empty)
    result["status"]=status
    result["contract_specification"]=oc
    result["contract_fields_preserved"]=list(contract)
    result["contract_fields_filled_with_actual_values"]=actual_fields
    result["contract_fields_retained_verbatim"]=verbatim
    result["contract_fields_requirement_echo"]=echo
    result["contract_fields_unresolved"]=list(unresolved)
    result["unresolved_contract_fields"]=list(unresolved)
    if other:result["additional_contract_items"]=other
    result["scientific_truth_certified"]=False
    result["certification_boundary"]="File and mechanical checks do not prove scientific meaning, statistical appropriateness, or presentation quality."
    result["artifacts"]=[resolve_artifact(a,output_root) for a in artifacts]
    missing=[a.get("path") for a in result["artifacts"] if not a.get("verification",{}).get("exists")]
    result["missing_or_invalid_artifacts"]=missing
    if missing and result["status"]=="success":result["status"]="partial"
    if not result["artifacts"] and result["status"]=="success":result["status"]="partial"
    dump(args.out,result)
    print(json.dumps({"wrote":args.out,"case_id":result["case_id"],"status":result["status"],
                      "unresolved_contract_fields":unresolved,"missing_or_invalid_artifacts":missing},ensure_ascii=False))
    if args.strict and (missing or unresolved or result["status"]!="success"):return 1
    return 0


if __name__=="__main__":sys.exit(main())
