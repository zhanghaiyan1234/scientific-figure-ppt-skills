#!/usr/bin/env python3
"""Assemble a case-bound result without converting requirements into claims.

python3 resultkit.py --case /input/case.json --summary summary.json \
  --out /app/output/result.json

summary.json contains actual status, artifacts, sources, uncertainty,
limitations, checks and change_records. It may also contain explicit values for
fields named by output_contract. Both a mapping and a list of named contract
fields are accepted. Original requirements are retained under
contract_specification. Requirement text is never silently substituted for an
actual value: fields with no supplied actual value are null, listed in
contract_fields_retained_verbatim and unresolved_contract_fields, and fail
--strict. Original requirement text remains only in contract_specification.
Explicit unresolved_contract_fields and any non-success status also stop
success/strict. Artifacts given as bare strings are normalized to objects.
Summary case_id must match the case. Provenance fields produced by the deck
pipeline (template, layout_map/slot_mapping, editing_mode, preservation,
visual_review, page_counts, validation, export_report, diff, version, ...) are
preserved by default when present in summary.json. Honest partial output is
still written on failure. Machinery verifies paths/PNG/PDF/SVG/PPTX containers,
not scientific truth.
"""
from __future__ import annotations
import argparse,json,os,re,struct,sys,zipfile
from pathlib import Path

ALIASES={
 "editable_source":"editable_source","editable_file":"editable_source","source_file":"editable_source",
 "editable_svg":"editable_source","editable_pptx":"editable_source",
 "preview":"preview","previews":"previews","export_png":"preview_png","png":"preview_png",
 "export_pdf":"preview_pdf","pdf":"preview_pdf","mapping":"evidence_mapping",
 "evidence":"sources","provenance":"sources","traceability":"sources",
 "uncertainties":"uncertainty","changes":"change_records","quality_checks":"checks",
 "slot_mapping":"layout_map","layout_mapping":"layout_map","selected_layout_map":"layout_map",
 "template_id":"template","template_identifier":"template","edit_mode":"editing_mode",
 "preview_validation":"validation","export":"export_report"
}

def dump(path,obj):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")

def named_fields(oc):
    if isinstance(oc,dict):return dict(oc),[]
    fields={};items=[]
    if isinstance(oc,list):
        for i,item in enumerate(oc):
            if isinstance(item,str):fields[item]=item
            elif isinstance(item,dict):
                name=item.get("name") or item.get("field") or item.get("key")
                if name:fields[str(name)]=item
                else:items.append(item)
            else:items.append(item)
    elif oc is not None:items.append(oc)
    return fields,items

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

def resolve_artifact(item,output_root):
    obj=dict(item) if isinstance(item,dict) else {"role":"other","path":str(item)}
    path=Path(obj.get("path") or "")
    actual=path if path.is_absolute() else output_root/path
    obj["verification"]=inspect_file(actual)
    obj["path"]=str(path)
    return obj

def normalize_artifact(item):
    """Bare artifact strings must not crash role/extension discovery later."""
    if isinstance(item,dict):
        obj=dict(item)
        if not obj.get("path") and obj.get("file"):obj["path"]=obj["file"]
        if not obj.get("path"):obj["path"]=""
        return obj
    if isinstance(item,str):
        low=item.lower()
        role=("editable_pptx" if low.endswith(".pptx") else "editable_svg" if low.endswith(".svg")
              else "preview_png" if low.endswith(".png") else "preview_pdf" if low.endswith(".pdf") else "other")
        return {"role":role,"path":item}
    return {"role":"other","path":str(item)}

def requirement_text(spec):
    """Extract the requirement sentence(s) a contract field carries, if any."""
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
    """True when a supplied 'actual' value is just the requirement text copied."""
    reqs=requirement_text(spec)
    texts=[]
    if isinstance(value,str):texts=[value]
    elif isinstance(value,dict):
        actual_keys=[key for key in ("value","answer","content") if isinstance(value.get(key),str)]
        if actual_keys:
            texts=[value[key] for key in actual_keys]
        elif isinstance(value.get("description"),str):
            texts=[value["description"]]
    elif isinstance(value,list):texts=[x for x in value if isinstance(x,str)]
    for text in texts:
        cv=canonical(text)
        if cv and any(cv and cv==canonical(r) for r in reqs):return True
    return False

# Summary fields that describe how the deck was actually made. They survive into
# the result whether or not the contract names them.
PRESERVED_SUMMARY_FIELDS=("template","template_identifier","layout_map","slot_mapping","editing_mode",
                          "preservation","visual_review","page_counts","validation","export_report",
                          "diff","version","adaptation","build","inspection","evidence_map","layout_bindings")
INTERNAL_KEYS={"case_id","status","artifacts","sources","uncertainty","change_records","limitations","checks",
               "contract_specification","contract_fields_preserved","contract_fields_filled_with_actual_values",
               "contract_fields_retained_verbatim","contract_fields_requirement_echo","unresolved_contract_fields",
               "additional_contract_items","scientific_truth_certified","certification_boundary",
               "missing_or_invalid_artifacts","resultkit_errors","case_id_mismatch","summary_fields_preserved"}

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case",default="/input/case.json");ap.add_argument("--summary",required=True)
    ap.add_argument("--out",default="/app/output/result.json");ap.add_argument("--strict",action="store_true")
    args=ap.parse_args(argv)
    try:
        case=json.loads(Path(args.case).read_text(encoding="utf-8"))
        summary=json.loads(Path(args.summary).read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"failed","error":str(exc)},ensure_ascii=False),file=sys.stderr);return 2
    if not isinstance(case,dict):case={"_raw":case}
    if not isinstance(summary,dict):ap.error("summary root must be an object")
    output_root=Path(args.out).resolve().parent;oc=case.get("output_contract",{})
    contract,other=named_fields(oc);result={"case_id":case.get("case_id") or case.get("id")}
    errors=[]
    summary_case=summary.get("case_id") or summary.get("id")
    if summary_case is not None and result["case_id"] is not None and str(summary_case)!=str(result["case_id"]):
        errors.append(f"summary case_id {summary_case!r} does not match case {result['case_id']!r}")
        result["case_id_mismatch"]={"case":result["case_id"],"summary":summary_case}
    raw_artifacts=summary.get("artifacts",[])
    if raw_artifacts is None:raw_artifacts=[]
    elif not isinstance(raw_artifacts,list):raw_artifacts=[raw_artifacts]
    result["artifacts"]=[normalize_artifact(a) for a in raw_artifacts if a is not None]
    artifacts=result["artifacts"]
    editable=next((a.get("path") for a in artifacts if a.get("role") in {"editable_source","editable_svg","editable_pptx"} or str(a.get("path","")).lower().endswith((".svg",".pptx"))),None)
    pngs=[a.get("path") for a in artifacts if str(a.get("path","")).lower().endswith(".png")]
    pdfs=[a.get("path") for a in artifacts if str(a.get("path","")).lower().endswith(".pdf")]
    mapping=next((a.get("path") for a in artifacts if a.get("role") in {"mapping","evidence_mapping"} or "mapping" in str(a.get("path",""))),None)
    defaults={"editable_source":editable,"preview":pngs+pdfs,"preview_png":pngs[0] if len(pngs)==1 else pngs,
              "preview_pdf":pdfs[0] if len(pdfs)==1 else pdfs,"evidence_mapping":mapping,
              "sources":summary.get("sources",[]),"uncertainty":summary.get("uncertainty",[]),
              "change_records":summary.get("change_records",[]),"checks":summary.get("checks",{}),
              "limitations":summary.get("limitations",[]),"status":summary.get("status","partial"),
              "template":summary.get("template") or summary.get("template_identifier"),
              "layout_map":summary.get("layout_map") or summary.get("slot_mapping"),
              "editing_mode":summary.get("editing_mode"),"preservation":summary.get("preservation"),
              "visual_review":summary.get("visual_review"),"page_counts":summary.get("page_counts"),
              "validation":summary.get("validation"),"export_report":summary.get("export_report"),
              "diff":summary.get("diff"),"version":summary.get("version")}
    additional_actual=summary.get("additional_actual_fields",{})
    if not isinstance(additional_actual,dict):
        errors.append("additional_actual_fields must be an object; ignored");additional_actual={}
    actual_fields=[];verbatim=[];echo=[]
    unresolved=summary.get("unresolved_contract_fields",[])
    if not isinstance(unresolved,list):unresolved=[str(unresolved)]
    unresolved=[str(x) for x in unresolved]
    for key,spec in contract.items():
        alias=ALIASES.get(key,key)
        candidate=None
        if key in summary:candidate=summary[key]
        elif alias in summary:candidate=summary[alias]
        elif key in additional_actual:candidate=additional_actual[key]
        elif defaults.get(alias) not in (None,[],""):candidate=defaults[alias]
        if candidate is None or candidate == "" or candidate == []:
            # Keep the required key, but never place requirement prose in its
            # value as though it were an actual result.
            result[key]=None;verbatim.append(key)
        elif repeats_requirement(candidate,spec):
            # A copied requirement sentence is not an actual value.
            result[key]=None;verbatim.append(key);echo.append(key)
        else:
            result[key]=candidate;actual_fields.append(key)
    unresolved=list(dict.fromkeys(unresolved+verbatim))
    status=summary.get("status","partial")
    if status not in {"success","partial","failed","stuck"}:
        errors.append(f"unknown summary status {status!r} treated as partial");status="partial"
    if unresolved and status=="success":
        status="partial"
        errors.append("success downgraded: unresolved_contract_fields present")
    if echo and status=="success":status="partial"
    for field in ("artifacts","sources","uncertainty","change_records","limitations","checks"):
        if field=="artifacts":continue  # already normalized above
        result[field]=summary.get(field,defaults.get(field,[] if field!="checks" else {}))
    result["status"]=status
    result["contract_specification"]=oc
    result["contract_fields_preserved"]=list(contract)
    result["contract_fields_filled_with_actual_values"]=actual_fields
    result["contract_fields_retained_verbatim"]=verbatim
    if echo:result["contract_fields_requirement_echo"]=echo
    result["unresolved_contract_fields"]=unresolved
    if other:result["additional_contract_items"]=other
    result["scientific_truth_certified"]=False
    result["certification_boundary"]="File and mechanical checks do not prove scientific meaning, statistical appropriateness, or presentation quality."
    # Preserve pipeline evidence fields by default; contract/managed keys win.
    preserved=[]
    for key in PRESERVED_SUMMARY_FIELDS:
        if key in summary and key not in INTERNAL_KEYS:
            result[key]=summary[key];preserved.append(key)
    for key,value in summary.items():
        if key not in INTERNAL_KEYS and key not in result:
            result[key]=value;preserved.append(key)
    result["summary_fields_preserved"]=sorted(set(preserved))
    for key,value in additional_actual.items():
        if key not in INTERNAL_KEYS and key not in contract:
            result[key]=value
    result["artifacts"]=[resolve_artifact(a,output_root) for a in result["artifacts"]]
    missing=[a.get("path") for a in result["artifacts"] if not a.get("verification",{}).get("exists")]
    result["missing_or_invalid_artifacts"]=missing
    if missing and result["status"]=="success":result["status"]="partial"
    if not result["artifacts"] and result["status"]=="success":result["status"]="partial"
    if errors and result["status"]=="success":result["status"]="partial"
    if result.get("case_id_mismatch"):result["status"]="failed"
    if errors:result["resultkit_errors"]=errors
    dump(args.out,result)
    print(json.dumps({"wrote":args.out,"case_id":result["case_id"],"status":result["status"],
                      "unresolved_contract_fields":unresolved,"missing_or_invalid_artifacts":missing,
                      "contract_fields_retained_verbatim":verbatim,"resultkit_errors":errors},ensure_ascii=False))
    if args.strict and (missing or unresolved or verbatim or errors or result["status"]!="success"):return 1
    return 2 if result.get("case_id_mismatch") else 0
if __name__=="__main__":sys.exit(main())
