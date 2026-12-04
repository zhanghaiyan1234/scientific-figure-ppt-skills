#!/usr/bin/env python3
"""Mechanical structural/provenance/geometry/data-map validation (not truth).

  python3 validatekit.py --ir figure.json --svg figure.svg --audit figure.audit.json
  python3 validatekit.py --ir chart.json --chart --svg chart.svg \
      --mapping chart_mapping.json --png chart.png --pdf chart.pdf

Figure checks include IDs, evidence records, missing endpoints, containment
hierarchy/cycles, explicit feedback cycles, contradictory activation/inhibition,
legend-to-actual-relation colors/glyphs, route endpoints and exact shape-border
ports, real editable text and numeric text baselines.  Chart checks resolve the
source tables again, require exact decimal equality, full point/source-cell
coverage, matching input hashes, unit/axis/fit rules and legend-series mapping.
CJK font discovery is a warning, not a visual certification.  PNG/PDF headers
and dimensions are checked.  Exit 1 denotes errors, 2 invalid invocation/input.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


class Report:
    def __init__(self):
        self.problems=[]
    def add(self,severity,code,message,location=None):
        self.problems.append({"severity":severity,"code":code,"message":message,"location":location})
    def error(self,code,message,location=None):self.add("error",code,message,location)
    def warning(self,code,message,location=None):self.add("warning",code,message,location)
    def info(self,code,message,location=None):self.add("info",code,message,location)
    @property
    def errors(self):return [p for p in self.problems if p["severity"]=="error"]
    @property
    def warnings(self):return [p for p in self.problems if p["severity"]=="warning"]


def _load(path):
    with open(path,encoding="utf-8") as f:return json.load(f)


def _sha(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()


def _dec(value):return Decimal(str(value))


def _exact(a,b):
    try:return _dec(a)==_dec(b)
    except Exception:return False


def _resolve_path(path,base):
    p=Path(path)
    return (Path(base)/p).resolve() if not p.is_absolute() else p


def _source_record(source,ir):
    if isinstance(source,str):
        sources=ir.get("sources",{})
        if isinstance(sources,dict):return sources.get(source)
        if isinstance(sources,list):return next((s for s in sources if s.get("id")==source),None)
    return source


def _check_evidence(item,kind,ir,report,base,require_source=True):
    loc=f"{kind}:{item.get('id')}"
    source=_source_record(item.get("source"),ir)
    if not source:
        if require_source:report.error("source.missing",f"{kind} {item.get('id')} has no evidence record",loc)
        else:report.warning("source.missing",f"{kind} {item.get('id')} has no evidence record",loc)
        return
    if not isinstance(source,dict):report.error("source.invalid",f"{loc} source must be object or top-level source id",loc);return
    identifying={"path","document","doi","url","citation","dataset"}
    if not any(source.get(k) for k in identifying):report.error("source.unidentified",f"{loc} source lacks document/path/DOI/citation",loc)
    if not any(source.get(k) for k in ("page","loc","quote","cell","row","figure","section","table")):
        report.warning("source.no_locator",f"{loc} evidence has no page/section/cell/quote locator",loc)
    path=source.get("path")
    if path and not re.match(r"^(?:https?|doi):",str(path)):
        resolved=_resolve_path(path,base)
        if not resolved.is_file():report.error("input.missing",f"{loc} source file not found: {resolved}",loc)
        elif source.get("sha256") and source["sha256"]!=_sha(resolved):report.error("input.hash",f"{loc} source SHA256 differs from current file",loc)
    if source.get("page") is not None:
        try:
            if int(source["page"])<1:raise ValueError
        except Exception:report.error("source.page",f"{loc} page must be positive",loc)


def _point_segment_distance(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1];length2=dx*dx+dy*dy
    if length2==0:return math.hypot(p[0]-a[0],p[1]-a[1])
    t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length2))
    return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)


def on_border(node,p,tolerance=0.015):
    """Independent numerical shape-boundary check in SVG coordinate units."""
    x,y,w,h=(float(node[k]) for k in ("x","y","w","h"));px,py=float(p[0]),float(p[1]);cx,cy=x+w/2,y+h/2
    if px<x-tolerance or px>x+w+tolerance or py<y-tolerance or py>y+h+tolerance:return False
    shape=node["shape"]
    if shape=="ellipse":return abs(((px-cx)/(w/2))**2+((py-cy)/(h/2))**2-1)<1e-4
    if shape=="diamond":return abs(abs(px-cx)/(w/2)+abs(py-cy)/(h/2)-1)<1e-4
    if shape=="hexagon":
        pts=[(x+w*.25,y),(x+w*.75,y),(x+w,y+h/2),(x+w*.75,y+h),(x+w*.25,y+h),(x,y+h/2)]
        return min(_point_segment_distance((px,py),a,b) for a,b in zip(pts,pts[1:]+pts[:1]))<=tolerance
    r=min(float(node.get("rx",9 if shape in {"rounded","membrane"} else 0)),w/2,h/2)
    if r==0:return min(abs(px-x),abs(px-x-w),abs(py-y),abs(py-y-h))<=tolerance
    sides=((abs(py-y)<=tolerance and x+r-tolerance<=px<=x+w-r+tolerance) or
           (abs(py-y-h)<=tolerance and x+r-tolerance<=px<=x+w-r+tolerance) or
           (abs(px-x)<=tolerance and y+r-tolerance<=py<=y+h-r+tolerance) or
           (abs(px-x-w)<=tolerance and y+r-tolerance<=py<=y+h-r+tolerance))
    if sides:return True
    for ccx in (x+r,x+w-r):
        for ccy in (y+r,y+h-r):
            if abs(math.hypot(px-ccx,py-ccy)-r)<=tolerance:return True
    return False


def _svg_root(path,report):
    if not path:return None
    try:
        root=ET.parse(path).getroot()
        if root.tag.rsplit("}",1)[-1]!="svg":report.error("svg.root","root element is not svg",path)
        return root
    except Exception as exc:report.error("svg.parse",f"SVG cannot be parsed: {exc}",path);return None


def _svg_common(root,report):
    ns="{http://www.w3.org/2000/svg}"
    ids=[]
    for e in root.iter():
        if e.get("id"):ids.append(e.get("id"))
    duplicates=sorted({x for x in ids if ids.count(x)>1})
    for ident in duplicates:report.error("svg.duplicate_id",f"duplicate SVG id {ident}",ident)
    texts=[e for e in root.iter() if e.tag.rsplit("}",1)[-1]=="text"]
    if not texts:report.error("svg.text","SVG has no editable <text> elements")
    for i,text in enumerate(texts):
        try:
            x=float(text.get("x","0"));y=float(text.get("y","0"))
            if not math.isfinite(x) or not math.isfinite(y):raise ValueError
        except Exception:report.error("svg.baseline",f"text {text.get('id',i)} lacks finite x/y baseline",text.get("id"))
        for axis in ("x","y"):
            if text.get(axis) and any(v in text.get(axis).lower() for v in ("nan","inf")):report.error("svg.baseline",f"invalid {axis} baseline",text.get("id"))
    all_text="".join(root.itertext())
    if re.search(r"[\u2e80-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]",all_text):
        try:
            from exportkit import check_fonts
            for warning in check_fonts(all_text)["warnings"]:report.warning("font.cjk",warning)
        except Exception as exc:report.warning("font.cjk",f"CJK font discovery unavailable: {exc}")
    return {e.get("id"):e for e in root.iter() if e.get("id")}


def _check_svg_label_bounds(root,report):
    """Conservatively flag text whose estimated ink box leaves the viewBox."""
    try:
        viewbox=[float(v) for v in (root.get("viewBox") or "").replace(","," ").split()]
        if len(viewbox)==4:
            vx,vy,vw,vh=viewbox
        else:
            vx=vy=0.0;vw=float(root.get("width"));vh=float(root.get("height"))
        if vw<=0 or vh<=0:return
    except (TypeError,ValueError):
        return
    for i,text in enumerate(e for e in root.iter() if e.tag.rsplit("}",1)[-1]=="text"):
        value="".join(text.itertext())
        if not value.strip():continue
        ident=text.get("id",f"text[{i}]")
        try:
            x=float(text.get("x","0"));y=float(text.get("y","0"))
            size=float(re.match(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)",text.get("font-size","12")).group())
        except (TypeError,ValueError,AttributeError):
            continue
        # This is deliberately a layout heuristic, not font certification.
        width=sum(size*(1.0 if ord(c)>0x2e7f else .62) for c in value)
        anchor=text.get("text-anchor","start")
        left=x-width/2 if anchor=="middle" else x-width if anchor=="end" else x
        top=y-size*1.15;bottom=y+size*.35
        if left<vx-.5 or left+width>vx+vw+.5 or top<vy-.5 or bottom>vy+vh+.5:
            report.error("canvas.label_bounds",
                         f"label likely lies outside canvas: {value[:100]!r} "
                         f"estimated box=({left:.1f},{top:.1f},{width:.1f},{bottom-top:.1f}) "
                         f"viewBox=({vx},{vy},{vw},{vh})",ident)


def _normalized_context(value):
    if isinstance(value,str):return " ".join(value.strip().lower().split())
    if isinstance(value,list):return [_normalized_context(v) for v in value]
    if isinstance(value,dict):return {str(k):_normalized_context(value[k]) for k in sorted(value)}
    return value


def _regulation_contexts(edge):
    """Return normalized condition/context alternatives for contradiction checks."""
    def values(singular,plural):
        found=[]
        for key in (singular,plural):
            if key not in edge:continue
            raw=edge[key]
            for value in raw if isinstance(raw,list) else [raw]:
                normalized=_normalized_context(value)
                if normalized not in (None,"",[],{}):found.append(normalized)
        return found
    conditions=values("condition","conditions");contexts=values("context","contexts")
    if not conditions and not contexts:return frozenset()
    combinations=([{"condition":c,"context":x} for c in conditions for x in contexts] if conditions and contexts else
                  [{"condition":c} for c in conditions] if conditions else [{"context":x} for x in contexts])
    return frozenset(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":")) for v in combinations)


def check_figure(raw,svg_path=None,base_dir=".",require_source=True,report=None):
    report=report or Report()
    try:
        import figurekit
        resolved=figurekit.resolve_ir(raw)
    except Exception as exc:
        report.error("figure.resolve",str(exc));return report,None
    ids={x["id"] for x in resolved["entities"]};groups={x["id"] for x in resolved["groups"]}
    for group in resolved["groups"]:_check_evidence(group,"group",raw,report,base_dir,require_source)
    for entity in resolved["entities"]:_check_evidence(entity,"entity",raw,report,base_dir,require_source)
    for edge in resolved["edges"]:
        _check_evidence(edge,"edge",raw,report,base_dir,require_source)
        if edge["from"] not in ids|groups or edge["to"] not in ids|groups:report.error("edge.endpoint","missing endpoint",edge["id"])
        if edge["from"]==edge["to"] and edge["kind"]=="transport":report.error("semantic.transport_self","transport cannot connect a compartment to itself",edge["id"])
        if edge["kind"]=="binding" and edge["directed"] and (edge.get("end_glyph") or edge.get("bidirectional")):
            report.warning("semantic.binding_directed","binding is normally undirected; justify explicit directionality",edge["id"])
        if edge["kind"]=="containment" and edge["from"] not in groups:report.error("semantic.containment_parent","containment source must be group",edge["id"])
    for i,first in enumerate(resolved["edges"]):
        for second in resolved["edges"][i+1:]:
            if (first["from"],first["to"])!=(second["from"],second["to"]):continue
            if {first["kind"],second["kind"]}!={"activation","inhibition"}:continue
            first_contexts=_regulation_contexts(first);second_contexts=_regulation_contexts(second)
            overlap=first_contexts&second_contexts
            if not first_contexts or not second_contexts or overlap:
                detail=f"; overlapping normalized condition/context: {sorted(overlap)}" if overlap else "; both edges need nonempty conditions/contexts"
                report.error("semantic.contradiction",
                             f"same ordered pair has activation and inhibition without provably distinct contexts{detail}",
                             second["id"])
            else:
                report.info("semantic.conditional_regulation",
                            f"activation/inhibition retained under distinct normalized conditions/contexts: {first['id']}/{second['id']}",
                            second["id"])
    feedback=resolved.get("layout",{}).get("feedback_components",[])
    for component in feedback:report.info("graph.feedback_cycle","directed feedback cycle retained (not inherently invalid): "+", ".join(component))
    used=[];used_signatures=[]
    for edge in resolved["edges"]:
        if edge["kind"] not in used:used.append(edge["kind"])
        signature=figurekit._edge_legend_signature(edge)
        if signature not in used_signatures:used_signatures.append(signature)
    legend=resolved.get("legend",[])
    item_signatures=[(i.get("kind"),i.get("color"),i.get("glyph"),i.get("start_glyph","none"),i.get("dash","")) for i in legend if i.get("kind")]
    for signature in used_signatures:
        if item_signatures.count(signature)!=1:
            report.error("legend.coverage",f"actual relation visual signature {signature} has {item_signatures.count(signature)} matching legend entries; exactly one required")
    for item in legend:
        if item.get("kind") and item["kind"] not in used:report.error("legend.extra",f"legend relation {item['kind']} is not used",item.get("id"))
    for signature in set(item_signatures):
        if item_signatures.count(signature)>1:report.error("legend.duplicate",f"duplicate legend visual signature: {signature}")
    canvas=resolved["canvas"];cw,ch=canvas["width_px"],canvas["height_px"]
    all_objects=resolved["entities"]+resolved["groups"]
    for obj in all_objects:
        if obj["x"]<0 or obj["y"]<0 or obj["x"]+obj["w"]>cw+.001 or obj["y"]+obj["h"]>ch+.001:
            report.error("canvas.bounds",f"object lies outside canvas: {obj['id']}",obj["id"])
    parents=resolved.get("layout",{}).get("containment_parents",{})
    def nested(a,b):
        seen=set();cur=parents.get(b)
        while cur and cur not in seen:
            if cur==a:return True
            seen.add(cur);cur=parents.get(cur)
        return False
    for i,a in enumerate(all_objects):
        for b in all_objects[i+1:]:
            if nested(a["id"],b["id"]) or nested(b["id"],a["id"]):continue
            overlap_x=min(a["x"]+a["w"],b["x"]+b["w"])-max(a["x"],b["x"])
            overlap_y=min(a["y"]+a["h"],b["y"]+b["h"])-max(a["y"],b["y"])
            if overlap_x>.001 and overlap_y>.001:
                report.error("geometry.overlap",
                             f"non-nested objects overlap ({overlap_x:.2f} x {overlap_y:.2f} px): "
                             f"{a['id']} and {b['id']}; incidental overlap does not imply containment",
                             f"{a['id']}|{b['id']}")
    relation_ids={f"edge:{e['id']}" for e in resolved["edges"]}
    objects={n["id"]:n for n in resolved["entities"]+resolved["groups"]}
    for geo in resolved["resolved_edges"]:
        edge=next(e for e in resolved["edges"] if e["id"]==geo["id"])
        if not on_border(objects[edge["from"]],geo["source"]):report.error("port.source_border",f"source port {geo['source']} is not on shape border",geo["id"])
        if not on_border(objects[edge["to"]],geo["target"]):report.error("port.target_border",f"target port {geo['target']} is not on shape border",geo["id"])
    root=_svg_root(svg_path,report);by_id=_svg_common(root,report) if root is not None else {}
    if root is not None:
        _check_svg_label_bounds(root,report)
        required_layers=set()
        if resolved["entities"]:required_layers.add("nodes")
        if resolved["groups"]:required_layers.add("groups")
        if resolved["edges"]:required_layers.add("edges")
        if resolved.get("title"):required_layers.add("labels")
        for name in required_layers:
            if f"layer:{name}" not in by_id:report.error("svg.layer",f"missing layer:{name}")
        expected_node_ids={f"node:{n['id']}" for n in resolved["entities"]}
        actual_node_ids={ident for ident,e in by_id.items() if e.tag.rsplit("}",1)[-1]=="g" and ident.startswith("node:")}
        for ident in expected_node_ids-actual_node_ids:report.error("svg.node_group",f"missing selectable entity group {ident}",ident)
        for ident in actual_node_ids-expected_node_ids:report.error("svg.extra_node",f"SVG entity is absent from IR: {ident}",ident)
        for node in resolved["entities"]:
            group=by_id.get(f"node:{node['id']}")
            if group is None:continue
            if group.get("data-label")!=node["label"]:
                report.error("svg.node_label_metadata","SVG node data-label differs from resolved IR",node["id"])
            rendered=[]
            for text in group.iter():
                if text.tag.rsplit("}",1)[-1]!="text" or "entity-label" not in (text.get("class") or "").split():continue
                match=re.fullmatch(rf"entity-label:{re.escape(node['id'])}:(\d+)",text.get("id") or "")
                if not match:
                    report.error("svg.node_label_id","entity label has an invalid or mismatched line ID",text.get("id"));continue
                rendered.append((int(match.group(1)),"".join(text.itertext())))
            rendered.sort()
            actual_lines=[value for _,value in rendered]
            expected_lines=figurekit._text_lines(node["label"],int(node["max_chars"]) if node.get("max_chars") else None)
            if actual_lines!=expected_lines or [i for i,_ in rendered]!=list(range(len(rendered))):
                report.error("svg.node_label",f"visible SVG label lines {actual_lines!r} differ from resolved IR lines {expected_lines!r}",node["id"])
        expected_group_ids={f"group:{g['id']}" for g in resolved["groups"]}
        actual_group_ids={ident for ident,e in by_id.items() if e.tag.rsplit("}",1)[-1]=="g" and ident.startswith("group:")}
        for ident in expected_group_ids^actual_group_ids:report.error("svg.group",f"IR/SVG compartment mismatch: {ident}",ident)
        for eid in relation_ids-by_id.keys():report.error("svg.edge_group",f"missing selectable edge group {eid}",eid)
        for edge,geo in zip(resolved["edges"],resolved["resolved_edges"]):
            group=by_id.get(f"edge:{edge['id']}")
            if group is None:continue
            if group.get("data-from")!=edge["from"] or group.get("data-to")!=edge["to"] or group.get("data-kind")!=edge["kind"]:
                report.error("svg.edge_semantics","SVG data endpoints/kind differ from IR",edge["id"])
            if group.get("data-directed")!=str(bool(edge["directed"])).lower():
                report.error("svg.edge_direction","SVG data-directed differs from IR",edge["id"])
            path=next((e for e in group.iter() if e.tag.rsplit("}",1)[-1]=="path" and e.get("class")=="edge-path"),None)
            if path is None:report.error("svg.edge_path","relation has no selectable path",edge["id"]);continue
            coords=[path.get(k) for k in ("data-x1","data-y1","data-x2","data-y2")]
            expected=geo["source"]+geo["target"]
            try:
                if any(abs(float(a)-b)>.002 for a,b in zip(coords,expected)):report.error("svg.port_geometry","rendered ports differ from resolved geometry",edge["id"])
            except Exception:report.error("svg.port_geometry","rendered path lacks exact numeric port metadata",edge["id"])
            signature=figurekit._edge_legend_signature(edge)
            for attribute,expected_glyph in (("marker-end",signature[2]),("marker-start",signature[3])):
                marker=path.get(attribute,"")
                if expected_glyph=="none" and marker:
                    report.error("svg.semantic_marker",f"expected no {attribute}, got {marker}",edge["id"])
                if expected_glyph!="none" and not marker.startswith(f"url(#marker:{expected_glyph}:"):
                    report.error("svg.semantic_marker",f"{edge['kind']} requires {expected_glyph} at {attribute}, got {marker}",edge["id"])
            expected_dash=" ".join(str(signature[4] or "").split());actual_dash=" ".join((path.get("stroke-dasharray") or "").split())
            if actual_dash!=expected_dash:report.error("svg.semantic_dash",f"edge dash {actual_dash!r} differs from IR {expected_dash!r}",edge["id"])
            if (path.get("stroke") or "").lower()!=str(signature[1]).lower():report.error("svg.semantic_color","edge stroke differs from IR",edge["id"])
        for item in legend:
            ident=item.get("id");group=by_id.get(ident)
            if group is None:
                report.error("svg.legend_item",f"missing legend item {ident}",ident);continue
            if group.get("data-kind")!=(item.get("kind") or "") or group.get("data-glyph")!=item.get("glyph") or (group.get("data-color") or "").lower()!=str(item.get("color","")).lower():
                report.error("svg.legend_semantics","SVG legend metadata differs from resolved IR",ident)
            if item.get("glyph")=="swatch":continue
            line=next((e for e in group.iter() if e.tag.rsplit("}",1)[-1]=="line" and e.get("class")=="legend-line"),None)
            if line is None:report.error("svg.legend_line","legend item has no line",ident);continue
            for attribute,glyph in (("marker-end",item.get("glyph","none")),("marker-start",item.get("start_glyph","none"))):
                marker=line.get(attribute,"")
                if glyph=="none" and marker:report.error("svg.legend_direction",f"unexpected {attribute} in legend",ident)
                if glyph!="none" and not marker.startswith(f"url(#marker:{glyph}:"):report.error("svg.legend_direction",f"legend requires {glyph} at {attribute}, got {marker}",ident)
            expected_dash=" ".join(str(item.get("dash") or "").split());actual_dash=" ".join((line.get("stroke-dasharray") or "").split())
            if actual_dash!=expected_dash:report.error("svg.legend_dash","legend dash differs from resolved IR",ident)
        support=figurekit.svg_fallback_support(svg_path,resolved)
        if not support["supported"]:
            report.error("svg.ir_geometry_mismatch","SVG contains visible geometry or formatting not represented by resolved IR: "+"; ".join(support["reasons"]),svg_path)
    return report,resolved


def _point_key(p):
    return (p.get("panel"),p.get("series"),p.get("point"),tuple(p.get("cell",[])) if p.get("cell") is not None else None)


def check_chart(raw,mapping_path=None,svg_path=None,base_dir=".",report=None):
    report=report or Report()
    try:
        import chartkit
        resolved,expected=chartkit.resolve_chart(raw,base_dir)
    except Exception as exc:report.error("chart.resolve",str(exc));return report,None,None
    if mapping_path:
        try:mapping=_load(mapping_path)
        except Exception as exc:report.error("mapping.read",str(exc),str(mapping_path));return report,resolved,None
        if mapping.get("schema")!="chartkit.mapping.v2":report.error("mapping.schema","missing/unknown chart mapping schema",str(mapping_path))
        exp_points=[p for panel in expected["panels"] for p in panel["points"]]
        got_points=[p for panel in mapping.get("panels",[]) for p in panel.get("points",[])]
        exp_index={_point_key(p):p for p in exp_points};got_index={_point_key(p):p for p in got_points}
        if len(exp_index)!=len(exp_points) or len(got_index)!=len(got_points):report.error("mapping.duplicate_points","mapping point keys are not unique")
        for key in exp_index.keys()-got_index.keys():report.error("mapping.missing",f"source data point {key} has no rendered mapping")
        for key in got_index.keys()-exp_index.keys():report.error("mapping.extra",f"mapping point {key} has no source-backed IR point")
        for key in exp_index.keys()&got_index.keys():
            a,b=exp_index[key],got_index[key];loc=f"panel {key[0]} point {key}"
            for field in ("value","x","y","yerr"):
                if field in a and (field not in b or not _exact(a[field],b[field])):report.error("numeric.exactness",f"{field} rendered={b.get(field)!r} source resolved={a[field]!r}",loc)
            if not b.get("numeric_exact"):report.error("numeric.flag",f"point not flagged numerically exact",loc)
            source=b.get("source")
            if not source:report.error("mapping.source",f"missing value/cell source row",loc)
            elif source.get("kind")=="cell" and not all(source.get(k) is not None for k in ("row","column","cell","sha256")):
                report.error("mapping.cell",f"external source lacks row/column/cell/hash",loc)
            if "source_value" in a and not _exact(a["source_value"],b.get("source_value")):report.error("numeric.source",f"source_value changed",loc)
        # resolve_chart supplies series colors only after rendering; compare ID/labels here.
        actual_legend={(x.get("panel"),x.get("series_id"),x.get("label")) for x in mapping.get("legend",[])}
        for item in actual_legend:
            if item[2] and not any(item[0]==p["id"] and any(s["id"]==item[1] and s["label"]==item[2] for s in p["series"]) for p in expected["panels"]):
                report.error("legend.series",f"legend entry does not map to actual series: {item}")
        mapped_ids={(x.get("panel"),x.get("series_id"),x.get("label")) for x in mapping.get("legend",[])}
        expected_ids={(p["id"],s["id"],s["label"]) for p in expected["panels"] for s in p["series"] if p["kind"] in {"line","scatter"} or len(p["series"])>1}
        for item in expected_ids-mapped_ids:report.error("legend.coverage",f"series absent from legend mapping: {item}")
        for doc in mapping.get("inputs",[]):
            if doc.get("resolved_path"):
                path=Path(doc["resolved_path"])
                if not path.is_file():report.error("input.missing",f"chart input no longer exists: {path}")
                elif doc.get("sha256")!=_sha(path):report.error("input.hash",f"chart input hash mismatch: {path}")
    root=_svg_root(svg_path,report)
    if root is not None:_svg_common(root,report)
    return report,resolved,None


def check_previews(png,pdf,report):
    if png:
        try:
            from exportkit import png_info
            info=png_info(Path(png))
            if info["width"]<100 or info["height"]<100:report.warning("preview.small",f"PNG dimensions unexpectedly small: {info}")
        except Exception as exc:report.error("preview.png",str(exc),png)
    if pdf:
        try:
            from exportkit import pdf_info
            pdf_info(Path(pdf))
        except Exception as exc:report.error("preview.pdf",str(exc),pdf)


def check_audit(audit_path,report,svg_path=None):
    if not audit_path:return
    try:audit=_load(audit_path)
    except Exception as exc:report.error("audit.read",str(exc),audit_path);return
    operation=audit.get("operation")
    if operation not in {"create","edit"}:report.error("audit.operation","audit operation must be create/edit",audit_path)
    if operation=="edit" and not audit.get("changes"):report.error("audit.changes","edit audit has no change records",audit_path)
    if audit.get("scientific_truth_certified") is not False:report.error("audit.truth","audit must not certify scientific truth",audit_path)
    output=audit.get("output") or audit.get("outputs")
    if svg_path and isinstance(output,dict) and "svg" in output and isinstance(output["svg"],dict):output=output["svg"]
    if svg_path and isinstance(output,dict) and "path" in output:
        if output.get("sha256") and Path(svg_path).is_file() and output["sha256"]!=_sha(svg_path):report.error("audit.output_hash","audit output SHA256 differs from SVG",svg_path)
    if operation=="edit" and "unchanged_structure_ids" not in audit:report.warning("audit.preservation","edit audit has no unchanged-structure record",audit_path)


def validate(args):
    report=Report();raw=_load(args.ir);base=args.base_dir or str(Path(args.ir).resolve().parent)
    resolved=None
    if args.chart:report,resolved,_=check_chart(raw,args.mapping,args.svg,base,report)
    else:report,resolved=check_figure(raw,args.svg,base,not args.no_require_source,report)
    check_previews(args.png,args.pdf,report);check_audit(args.audit,report,args.svg)
    result={"schema":"validatekit.report.v2","valid":not report.errors,"error_count":len(report.errors),"warning_count":len(report.warnings),
            "problem_count":len(report.problems),"problems":report.problems,"mechanical_checks_only":True,
            "scientific_truth_certified":False,"note":"valid means mechanical checks passed; source interpretation, statistics and biological/scientific truth are not certified"}
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ir",required=True);parser.add_argument("--svg");parser.add_argument("--chart",action="store_true");parser.add_argument("--mapping")
    parser.add_argument("--audit");parser.add_argument("--png");parser.add_argument("--pdf");parser.add_argument("--base-dir");parser.add_argument("--out")
    parser.add_argument("--no-require-source",action="store_true")
    args=parser.parse_args(argv)
    try:
        result=validate(args)
        text=json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True)
        if args.out:Path(args.out).write_text(text+"\n",encoding="utf-8")
        print(text);return 1 if not result["valid"] else 0
    except Exception as exc:
        result={"valid":False,"error":f"{type(exc).__name__}: {exc}","scientific_truth_certified":False}
        print(json.dumps(result,ensure_ascii=False),file=sys.stderr);return 2


if __name__=="__main__":sys.exit(main())
