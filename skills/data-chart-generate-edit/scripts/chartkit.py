#!/usr/bin/env python3
"""Deterministic source-cell to chart-glyph engine (CSV/TSV/JSON/XLSX).

Every external numeric value is parsed strictly, compared with ``values`` when
both it and ``source_values`` are present, and recorded with file hash, sheet,
one-based data row, physical file row, column and cell address.  Missing values
are errors; they are never converted to zero.  Inline data is supported but is
explicitly marked as such in the mapping.

Examples
--------
  python3 chartkit.py render --ir chart.json --stem output/figure
  python3 chartkit.py profile --source table.csv --out profile.json
  python3 chartkit.py --ir chart.json --stem output/figure   # compatible form

Series sources can be written directly as ``values``/``x``/``y`` references::

  {"data":{"path":"measurements.csv"},
   "panels":[{"kind":"bar","categories":{"column":"condition"},
      "series":[{"id":"drug","label":"Drug","values":{"column":"response"}}]}]}

or through ``series.source`` with ``column``, ``x_column``/``y_column`` and
optional ``rows`` (one-based data rows) and ``where`` (exact cell filters).  A
source path/sheet overrides the top-level data table.  JSON accepts an array of
records, {records:[...]}, or a dictionary of equal-length columns.  XLSX uses
openpyxl when available and records Excel addresses.  Supplying both arrays and
sources performs an exact decimal equality check rather than a tolerance-based
visual approximation.

Kinds: bar, barh (both grouped), line, scatter, box, heatmap; multiple panels
are composed in one figure.  A line/scatter series may request
``fit:{"type":"linear"}``; coefficients are labelled derived, never source
observations.  ``xlabel``/``ylabel`` accept ``x_label``/``y_label`` and
``x_title``/``y_title`` aliases; explicit axis units are shown once.  Units
and axis limits/log scales are checked mechanically.
Outputs are editable-text SVG, real PNG and PDF, ``*_mapping.json`` and
``*_audit.json``.  These checks do not certify scientific interpretation.
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["svg.fonttype"] = "none"
matplotlib.rcParams["svg.hashsalt"] = "chartkit-v2"
matplotlib.rcParams["pdf.fonttype"] = 42
matplotlib.rcParams["ps.fonttype"] = 42
import matplotlib.pyplot as plt
from matplotlib.colors import to_hex
import numpy as np

SCHEMA = "chartkit.ir.v2"
MAPPING_SCHEMA = "chartkit.mapping.v2"


class ChartError(ValueError):
    pass


def _now():
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def _sha(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
    return h.hexdigest()


def _canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"))


def _dump(obj,path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False)+"\n",encoding="utf-8")


def _decimal(value,where="value"):
    if value is None or isinstance(value,bool):
        raise ChartError(f"{where}: missing or non-numeric value {value!r}")
    if isinstance(value,float) and not math.isfinite(value):
        raise ChartError(f"{where}: non-finite values are not allowed")
    text=str(value).strip()
    if not text:raise ChartError(f"{where}: empty numeric cell")
    try:d=Decimal(text)
    except InvalidOperation:raise ChartError(f"{where}: invalid numeric value {value!r}")
    if not d.is_finite():raise ChartError(f"{where}: non-finite values are not allowed")
    return d


def _number(value,where="value"):
    result=float(_decimal(value,where))
    if not math.isfinite(result):raise ChartError(f"{where}: outside finite float range")
    return result


def _exact(a,b):
    try:return _decimal(a)==_decimal(b)
    except ChartError:return False


def _col_num(index):
    result=""
    n=index+1
    while n:
        n,rem=divmod(n-1,26);result=chr(65+rem)+result
    return result


def _is_ref(value):
    return isinstance(value,dict) and any(k in value for k in ("column","columns","path","data","x_column","y_column"))


def _source_doc(ref,base):
    data=ref.get("data")
    if data is not None:
        return {"kind":"inline_table","path":None,"sha256":hashlib.sha256(_canonical(data).encode()).hexdigest(),"table":data}
    path=ref.get("path")
    if path is None:raise ChartError("table source has neither path nor inline data")
    resolved=Path(path)
    if not resolved.is_absolute():resolved=Path(base)/resolved
    resolved=resolved.resolve()
    if not resolved.is_file():raise ChartError(f"source data file not found: {resolved}")
    fmt=str(ref.get("format",resolved.suffix.lstrip("."))).lower()
    return {"kind":"file","path":str(path),"resolved_path":str(resolved),"sha256":_sha(resolved),"format":fmt}


def _read_table(ref,base,cache):
    doc=_source_doc(ref,base)
    sheet=ref.get("sheet")
    key=(doc["sha256"],sheet,doc.get("format"))
    if key in cache:return cache[key]
    records=[];rows=[]
    if doc["kind"]=="inline_table":
        data=doc["table"]
        if isinstance(data,dict) and "records" in data:data=data["records"]
        if isinstance(data,dict):
            lengths={len(v) for v in data.values() if isinstance(v,list)}
            if len(lengths)!=1 or any(not isinstance(v,list) for v in data.values()):
                raise ChartError("inline column table must contain equal-length arrays")
            count=next(iter(lengths),0);records=[{k:v[i] for k,v in data.items()} for i in range(count)]
        elif isinstance(data,list):
            records=data
        else:
            raise ChartError("JSON/inline table must be records or equal-length columns")
        if not all(isinstance(r,dict) for r in records):
            raise ChartError("every table row must be a record object")
        columns=[]
        for row in records:
            for name in row:
                if name not in columns:columns.append(name)
        rows=[{"row":i+1,"file_row":i+1,"values":row,"cell":lambda i,c:f"$[{i}].{c}"} for i,row in enumerate(records)]
        doc.update(format="json",columns=columns)
    elif doc["format"] in {"csv","tsv","txt"}:
        delimiter="\t" if doc["format"]=="tsv" else str(ref.get("delimiter","," if doc["format"]=="csv" else "\t"))
        with open(doc["resolved_path"],encoding=ref.get("encoding","utf-8-sig"),newline="") as f:
            reader=csv.DictReader(f,delimiter=delimiter)
            if not reader.fieldnames or any(h is None or not str(h).strip() for h in reader.fieldnames):
                raise ChartError(f"{doc['path']}: header row is missing/empty")
            if len(set(reader.fieldnames))!=len(reader.fieldnames):raise ChartError("duplicate column headers")
            if None in reader.fieldnames:raise ChartError("unnamed CSV column")
            for i,row in enumerate(reader):
                if None in row:raise ChartError(f"row {i+1}: more fields than header")
                line_number=reader.line_num
                records.append({"row":i+1,"file_row":line_number,"values":row,
                                "cell":lambda ri,c,cols=reader.fieldnames,line=line_number:f"{_col_num(cols.index(c))}{line}"})
        doc["columns"]=list(reader.fieldnames);rows=records
    elif doc["format"]=="json":
        with open(doc["resolved_path"],encoding="utf-8-sig") as f:data=json.load(f)
        if isinstance(data,dict) and "records" in data:data=data["records"]
        if isinstance(data,dict):
            if not data or any(not isinstance(v,list) for v in data.values()):raise ChartError("JSON column table must contain arrays")
            lengths={len(v) for v in data.values()}
            if len(lengths)!=1:raise ChartError("JSON columns have unequal lengths")
            data=[{k:v[i] for k,v in data.items()} for i in range(next(iter(lengths)))]
        if not isinstance(data,list) or not all(isinstance(r,dict) for r in data):raise ChartError("JSON table must be an array of record objects")
        columns=[]
        for row in data:
            for name in row:
                if name not in columns:columns.append(name)
        rows=[{"row":i+1,"file_row":i+1,"values":row,"cell":lambda i,c:f"$[{i}].{c}"} for i,row in enumerate(data)]
        doc["columns"]=columns
    elif doc["format"] in {"xlsx","xlsm"}:
        try:import openpyxl
        except ImportError:raise ChartError("XLSX input requires optional openpyxl; no values were substituted")
        workbook=openpyxl.load_workbook(doc["resolved_path"],read_only=True,data_only=True)
        if sheet is None:
            if len(workbook.sheetnames)>1:workbook.close();raise ChartError(f"XLSX has multiple sheets; specify sheet explicitly: {workbook.sheetnames}")
            sheet=workbook.sheetnames[0]
        if sheet not in workbook.sheetnames:workbook.close();raise ChartError(f"XLSX sheet not found: {sheet}")
        ws=workbook[sheet];iterator=ws.iter_rows(values_only=False)
        try:header=next(iterator)
        except StopIteration:workbook.close();raise ChartError("XLSX sheet is empty")
        columns=[str(c.value).strip() if c.value is not None else "" for c in header]
        if not columns or any(not c for c in columns) or len(set(columns))!=len(columns):workbook.close();raise ChartError("XLSX header is empty or duplicated")
        for i,excel_row in enumerate(iterator):
            if all(c.value is None for c in excel_row):continue
            values={columns[j]:excel_row[j].value if j<len(excel_row) else None for j in range(len(columns))}
            rows.append({"row":len(rows)+1,"file_row":excel_row[0].row if excel_row else i+2,"values":values,
                         "cell":lambda ri,c,ex=excel_row,cols=columns:f"{_col_num(cols.index(c))}{ex[0].row}"})
        workbook.close();doc["sheet"]=sheet;doc["columns"]=columns
    else:raise ChartError(f"unsupported data format {doc['format']!r}")
    table={"document":{k:v for k,v in doc.items() if k!="table"},"columns":doc.get("columns",[]),"rows":rows}
    cache[key]=table
    return table


def _default_ref(context):
    data=context.get("data",{})
    if isinstance(data,dict):return {k:v for k,v in data.items() if k in {"path","format","sheet","delimiter","encoding","data"}}
    if isinstance(data,(str,list)):return {"path":data} if isinstance(data,str) else {"data":data}
    if data is None:return {}
    raise ChartError("top-level data must be path, records or source object")


def _select(ref,context,column=None,numeric=True,where=None):
    if isinstance(ref,str):ref={"column":ref}
    base=_default_ref(context);base.update({k:v for k,v in ref.items() if k not in {"column","rows","where"}})
    table=_read_table(base,context["base_dir"],context["cache"])
    column=column or ref.get("column")
    if not column:raise ChartError("source reference lacks column")
    if column not in table["columns"]:raise ChartError(f"column {column!r} not present; available={table['columns']}")
    rows=table["rows"]
    filters=ref.get("where",where) or {}
    for key,expected in filters.items():
        if key not in table["columns"]:raise ChartError(f"filter column {key!r} absent")
        rows=[r for r in rows if str(r["values"].get(key))==str(expected)]
    if ref.get("rows") is not None:
        requested=ref["rows"]
        if not isinstance(requested,list) or any(isinstance(r,bool) or not isinstance(r,int) or r<1 for r in requested):
            raise ChartError("source rows must be one-based positive integer data-row numbers")
        by_row={r["row"]:r for r in rows}
        missing=[r for r in requested if r not in by_row]
        if missing:raise ChartError(f"source data rows not found after filtering: {missing}")
        rows=[by_row[r] for r in requested]
    if not rows:raise ChartError(f"source selection for {column!r} returned no rows")
    values=[];sources=[]
    for row in rows:
        raw=row["values"].get(column)
        value=_number(raw,f"row {row['row']} column {column}") if numeric else str(raw if raw is not None else "")
        if not numeric and raw is None:raise ChartError(f"row {row['row']} column {column}: missing category")
        values.append(value)
        src=dict(table["document"]);src.pop("columns",None);src.pop("format",None)
        src.update({"kind":"cell","row":row["row"],"file_row":row["file_row"],"column":column,
                    "cell":row["cell"](row["row"]-1,column),"raw":raw,"source_value":value})
        sources.append(src)
    return values,sources


def _inline_sources(values,location):
    return [{"kind":"inline","location":f"{location}[{i}]","raw":v,"source_value":v} for i,v in enumerate(values)]


def _resolve_vector(value,context,location,numeric=True,source=None,column=None):
    ref=value if _is_ref(value) else source if source is not None else None
    if ref is not None:
        selected,sources=_select(ref,context,column=column,numeric=numeric)
        if value is not None and not _is_ref(value):
            if not isinstance(value,list) or len(value)!=len(selected):raise ChartError(f"{location}: values/source_values lengths differ")
            converted=[]
            for i,(actual,expected) in enumerate(zip(value,selected)):
                if numeric:
                    converted.append(_number(actual,f"{location}[{i}]"))
                    if not _exact(actual,expected):raise ChartError(f"{location}[{i}]={actual!r} != source {expected!r}")
                else:
                    converted.append(str(actual))
                    if str(actual)!=str(expected):raise ChartError(f"{location}[{i}] differs from source")
            return converted,sources,selected
        return selected,sources,selected
    if not isinstance(value,(list,tuple)):raise ChartError(f"{location}: supply an array or explicit source reference")
    if numeric:values=[_number(v,f"{location}[{i}]") for i,v in enumerate(value)]
    else:values=[str(v) for v in value]
    return values,_inline_sources(value,location),values


def _length_check(series_name,names):
    lengths={k:len(v) for k,v in names.items() if v is not None}
    if len(set(lengths.values()))>1:raise ChartError(f"series {series_name}: unequal array lengths {lengths}; zip/truncation is forbidden")


def _verify_declared(values,declared,location):
    if declared is None:return
    if not isinstance(declared,(list,tuple)) or len(declared)!=len(values):
        raise ChartError(f"{location}: values/source_values lengths differ")
    for i,(rendered,source) in enumerate(zip(values,declared)):
        if not _exact(rendered,source):raise ChartError(f"{location}[{i}]={rendered!r} != source {source!r}")


def _axis_check(spec,kind,series,x_values,y_values):
    for axis in ("x","y"):
        lim=spec.get(f"{axis}lim")
        if lim is not None:
            if not isinstance(lim,list) or len(lim)!=2:raise ChartError(f"{axis}lim must contain two numbers")
            lo,hi=_number(lim[0]),_number(lim[1])
            if lo>=hi:raise ChartError(f"{axis}lim must be increasing")
            vals=x_values if axis=="x" else y_values
            if vals and not spec.get("allow_clipped") and (min(vals)<lo or max(vals)>hi):
                raise ChartError(f"{axis}lim clips source values [{min(vals)},{max(vals)}]; use allow_clipped explicitly")
        if spec.get(f"log{axis}"):
            vals=x_values if axis=="x" else y_values
            if (kind=="bar" and axis=="y") or (kind=="barh" and axis=="x"):raise ChartError("log-scaled bars have no honest zero baseline; use dot/line chart")
            if any(v<=0 for v in vals):raise ChartError(f"log{axis} requires strictly positive source values")
    units=spec.get("units",{}) or {}
    for s in series:
        for axis in ("x","y"):
            a=s.get(f"{axis}_unit");b=units.get(axis) or (spec.get(f"{axis}_unit") if axis=="x" else spec.get("y_unit"))
            if a and b and str(a)!=str(b):raise ChartError(f"series {s.get('id',s.get('label'))}: {axis} unit {a!r} conflicts with axis unit {b!r}")


def resolve_chart(raw,base_dir=None):
    """Resolve every vector and return (IR, mapping skeleton, input inventory)."""
    if not isinstance(raw,dict):raise ChartError("chart IR root must be object")
    ir=json.loads(json.dumps(raw,ensure_ascii=False))
    context={"base_dir":str(Path(base_dir).resolve()) if base_dir else str(Path.cwd()),"cache":{},"data":ir.get("data")}
    panels=ir.get("panels") or [ir]
    if not isinstance(panels,list) or not panels:raise ChartError("panels must be a non-empty array")
    mapping={"schema":MAPPING_SCHEMA,"chart":ir.get("title"),"numeric_policy":"strict decimal source equality; finite IEEE float rendering",
             "row_convention":"rows are one-based data records; file_row includes header/physical line",
             "panels":[],"legend":[],"inputs":[],"warnings":[],"fits":[]}
    warnings=[]
    for pi,spec in enumerate(panels):
        if not isinstance(spec,dict):raise ChartError(f"panel {pi} is not object")
        kind=str(spec.get("kind",ir.get("kind","bar"))).lower();spec["kind"]=kind
        if kind not in {"bar","barh","line","scatter","box","heatmap"}:raise ChartError(f"panel {pi}: unsupported kind {kind}")
        spec["id"]=str(spec.get("id") or f"panel_{pi}");pmap={"panel":pi,"id":spec["id"],"kind":kind,"points":[],"series":[]}
        series=spec.get("series",[]) or []
        if kind=="heatmap":
            matrix_ref=spec.get("matrix")
            if _is_ref(matrix_ref):
                columns=matrix_ref.get("columns")
                if not columns:raise ChartError("heatmap matrix source requires columns array")
                vectors=[];source_columns=[]
                for ci,column in enumerate(columns):
                    vals,src=_select(matrix_ref,context,column=column)
                    vectors.append(vals);source_columns.append(src)
                rows=list(map(list,zip(*vectors)));cell_sources=[]
                for ri in range(len(rows)):cell_sources.append([source_columns[ci][ri] for ci in range(len(columns))])
            else:
                if not isinstance(matrix_ref,list) or not matrix_ref:raise ChartError("heatmap requires non-empty matrix array/source")
                rows=[];cell_sources=[]
                for ri,row in enumerate(matrix_ref):
                    if not isinstance(row,list):raise ChartError("heatmap matrix rows must be arrays")
                    vals,src,_=_resolve_vector(row,context,f"panels[{pi}].matrix[{ri}]")
                    rows.append(vals);cell_sources.append(src)
            if rows and (not rows[0] or any(len(r)!=len(rows[0]) for r in rows)):raise ChartError("heatmap matrix must be rectangular and non-empty")
            declared_matrix=spec.get("source_values")
            if declared_matrix is not None:
                if not isinstance(declared_matrix,list) or len(declared_matrix)!=len(rows):raise ChartError("heatmap matrix/source_values row counts differ")
                for ri,(actual,declared) in enumerate(zip(rows,declared_matrix)):_verify_declared(actual,declared,f"panels[{pi}].source_values[{ri}]")
            spec["matrix"]=rows;spec["source_values"]=json.loads(json.dumps(rows))
            rl=spec.get("row_labels",[str(i+1) for i in range(len(rows))]);cl=spec.get("col_labels",[str(i+1) for i in range(len(rows[0]))])
            if len(rl)!=len(rows) or len(cl)!=len(rows[0]):raise ChartError("heatmap label counts do not match matrix")
            if "row_labels" not in spec or "col_labels" not in spec:warnings.append(f"panel {pi}: absent heatmap labels rendered as ordinal indices")
            spec["row_labels"]=[str(v) for v in rl];spec["col_labels"]=[str(v) for v in cl]
            for ri,row in enumerate(rows):
                for ci,value in enumerate(row):
                    src=cell_sources[ri][ci]
                    pmap["points"].append({"panel":pi,"row":ri,"col":ci,"cell":[ri,ci],"value":value,"source_value":src["source_value"],
                                           "numeric_exact":_exact(value,src["source_value"]),"glyph":"cell_color","source":src})
            _axis_check(spec,kind,[],[],[v for row in rows for v in row])
        else:
            categories=[];category_sources=[]
            if kind in {"bar","barh"}:
                if "categories" in spec:
                    categories,category_sources,_=_resolve_vector(spec["categories"],context,f"panels[{pi}].categories",numeric=False)
                else:
                    first=series[0] if series else {}
                    vv=first.get("values",[])
                    if _is_ref(vv):vv,_ssrc=_select(vv,context)
                    categories=[str(i+1) for i in range(len(vv))]
                    category_sources=_inline_sources(categories,f"panels[{pi}].derived_categories")
                    warnings.append(f"panel {pi}: categories absent; ordinal indices are not source labels")
                spec["categories"]=categories
            x_all=[];y_all=[]
            for si,s in enumerate(series):
                if not isinstance(s,dict):raise ChartError(f"panel {pi} series {si} must be object")
                s["id"]=str(s.get("id") or f"series_{si}")
                label=str(s.get("label") or s["id"]);s["label"]=label;loc=f"panels[{pi}].series[{si}]"
                source=s.get("source") if isinstance(s.get("source"),dict) else None
                smap={"panel":pi,"series":si,"id":s["id"],"label":label}
                if kind in {"bar","barh","box"}:
                    declared_values=s.get("source_values")
                    vals,vsrc,source_values=_resolve_vector(s.get("values",[]),context,loc+".values",True,source,s.get("value_column") or (source or {}).get("column"))
                    _verify_declared(vals,declared_values,loc+".source_values")
                    s["values"]=vals;s["source_values"]=source_values
                    if kind in {"bar","barh"} and len(vals)!=len(categories):raise ChartError(f"{label}: {len(vals)} values for {len(categories)} categories")
                    _length_check(label,{"values":vals})
                    for j,v in enumerate(vals):
                        pmap["points"].append({"panel":pi,"series":si,"series_id":s["id"],"point":j,
                                               "category":categories[j] if kind in {"bar","barh"} else label,"category_source":category_sources[j] if kind in {"bar","barh"} else None,
                                               "value":v,"source_value":vsrc[j]["source_value"],"numeric_exact":_exact(v,vsrc[j]["source_value"]),
                                               "glyph":"bar_height" if kind=="bar" else "bar_length" if kind=="barh" else "box_observation","source":vsrc[j]})
                    if kind=="barh":x_all.extend(vals)
                    else:y_all.extend(vals)
                    if s.get("yerr") is not None:
                        errs,esrc,_=_resolve_vector(s["yerr"],context,loc+".yerr",True)
                        _length_check(label,{"values":vals,"yerr":errs})
                        if any(e<0 for e in errs):raise ChartError(f"{label}: negative error bar")
                        s["yerr"]=errs
                        for j,e in enumerate(errs):pmap["points"][len(pmap["points"])-len(vals)+j]["yerr"]=e;pmap["points"][len(pmap["points"])-len(vals)+j]["yerr_source"]=esrc[j]
                elif kind in {"line","scatter"}:
                    xref=s.get("x",[])
                    yref=s.get("y",[])
                    if source:
                        if not xref:xref=source
                        if not yref:yref=source
                    xs,xsrc,_=_resolve_vector(xref,context,loc+".x",True,source,s.get("x_column") or (source or {}).get("x_column"))
                    ys,ysrc,_=_resolve_vector(yref,context,loc+".y",True,source,s.get("y_column") or (source or {}).get("y_column") or (source or {}).get("column"))
                    _length_check(label,{"x":xs,"y":ys})
                    _verify_declared(xs,s.get("source_x"),loc+".source_x")
                    _verify_declared(ys,s.get("source_values"),loc+".source_values")
                    s["x"]=xs;s["y"]=ys;s["source_x"]=[z["source_value"] for z in xsrc];s["source_values"]=[z["source_value"] for z in ysrc]
                    for j,(xv,yv) in enumerate(zip(xs,ys)):
                        pmap["points"].append({"panel":pi,"series":si,"series_id":s["id"],"point":j,"x":xv,"y":yv,
                                               "source_x":xsrc[j]["source_value"],"source_value":ysrc[j]["source_value"],
                                               "numeric_exact":_exact(xv,xsrc[j]["source_value"]) and _exact(yv,ysrc[j]["source_value"]),
                                               "glyph":"line_point" if kind=="line" else "scatter_point","x_source":xsrc[j],"source":ysrc[j]})
                    x_all.extend(xs);y_all.extend(ys)
                    fit=s.get("fit")
                    if fit:
                        if fit.get("type","linear")!="linear":raise ChartError(f"{label}: only explicit linear fit is supported")
                        if len(xs)<2 or len(set(xs))<2:raise ChartError(f"{label}: linear fit needs two distinct x values")
                        coefficients=np.linalg.lstsq(np.column_stack([np.asarray(xs),np.ones(len(xs))]),np.asarray(ys),rcond=None)[0]
                        fitmap={"panel":pi,"series":si,"series_id":s["id"],"type":"linear","method":"ordinary_least_squares",
                                "slope":float(coefficients[0]),"intercept":float(coefficients[1]),"derived":True,"n":len(xs),
                                "x_unit":s.get("x_unit") or (spec.get("units",{}) or {}).get("x"),"y_unit":s.get("y_unit") or (spec.get("units",{}) or {}).get("y")}
                        s["fit_result"]=fitmap;mapping["fits"].append(fitmap)
                else:raise ChartError(f"internal unsupported kind {kind}")
                pmap["series"].append(smap)
            _axis_check(spec,kind,series,x_all,y_all)
        mapping["panels"].append(pmap)
    for table in context["cache"].values():
        doc=table["document"]
        if doc not in mapping["inputs"]:mapping["inputs"].append(doc)
    if not mapping["inputs"]:warnings.append("all observations are inline IR values; no external source file was verified")
    mapping["warnings"]=warnings
    ir["panels"]=panels
    return ir,mapping


def numeric_profile(source,base_dir=None):
    """Return deterministic table/column summary without filling missing cells."""
    context={"base_dir":str(Path(base_dir).resolve()) if base_dir else str(Path.cwd()),"cache":{}}
    ref={"path":source} if isinstance(source,(str,os.PathLike)) else dict(source)
    table=_read_table(ref,context["base_dir"],context["cache"])
    columns=[]
    for column in table["columns"]:
        raw=[r["values"].get(column) for r in table["rows"]]
        numeric=[];invalid=[];missing=0
        for i,value in enumerate(raw):
            if value is None or str(value).strip()=="":missing+=1;continue
            try:numeric.append({"row":i+1,"value":_decimal(value)})
            except ChartError:invalid.append(i+1)
        item={"name":column,"count":len(raw),"missing":missing,"numeric_count":len(numeric),"non_numeric_count":len(invalid),"invalid_numeric_rows":invalid}
        if len(numeric)+missing==len(raw) and numeric:
            values=[v["value"] for v in numeric]
            item.update(min=str(min(values)),max=str(max(values)),mean=str(sum(values)/Decimal(len(values))))
        columns.append(item)
    return {"schema":"chartkit.profile.v2","source":table["document"],"row_count":len(table["rows"]),"columns":columns,
            "note":"profile describes cells only; scientific units/outliers require domain review"}


def _axis_label(spec,axis):
    """Support public aliases and append an explicit, non-duplicate unit."""
    label=None
    for key in (f"{axis}label",f"{axis}_label",f"{axis}_title"):
        if spec.get(key) is not None:
            label=spec[key]
            break
    label=str(label or "")
    units=spec.get("units",{}) or {}
    unit=units.get(axis) or spec.get(f"{axis}_unit")
    if not unit:
        supplied={str(s.get(f"{axis}_unit")).strip() for s in spec.get("series",[]) or []
                  if s.get(f"{axis}_unit") is not None and str(s.get(f"{axis}_unit")).strip()}
        if len(supplied)==1:
            unit=next(iter(supplied))
    if not label or unit is None or not str(unit).strip():
        return label
    unit=str(unit).strip()
    stripped=label.rstrip()
    # Labels such as "Time (s)" or "Time [s]" already carry the unit.
    for opening,closing in (("(",")"),("[","]")):
        if stripped.endswith(closing):
            start=stripped.rfind(opening)
            if start>=0 and stripped[start+1:-1].strip()==unit:
                return label
    return f"{label} ({unit})"


def _apply_style(ax,spec):
    ax.set_title(str(spec.get("title","")),fontsize=11,pad=8)
    ax.set_xlabel(_axis_label(spec,"x"),fontsize=10);ax.set_ylabel(_axis_label(spec,"y"),fontsize=10)
    if spec.get("xlim"):ax.set_xlim(float(spec["xlim"][0]),float(spec["xlim"][1]))
    if spec.get("ylim"):ax.set_ylim(float(spec["ylim"][0]),float(spec["ylim"][1]))
    if spec.get("logx"):ax.set_xscale("log")
    if spec.get("logy"):ax.set_yscale("log")
    ax.tick_params(axis="x",rotation=float(spec.get("xtick_rotation",0)))
    ax.tick_params(axis="y",rotation=float(spec.get("ytick_rotation",0)))
    if spec.get("grid"):ax.grid(True,alpha=.25,zorder=0)
    for spine in ax.spines.values():spine.set_linewidth(.8)


def _draw_panel(ax,spec,pmap,mapping,figure):
    kind=spec["kind"];_apply_style(ax,spec);series=spec.get("series",[])
    handles=[]
    if kind in {"bar","barh"}:
        categories=spec["categories"];positions=np.arange(len(categories));count=max(1,len(series))
        width=float(spec.get("bar_width",.76))/count
        for si,s in enumerate(series):
            vals=s["values"];offset=(si-(count-1)/2)*width
            if kind=="bar":
                artists=ax.bar(positions+offset,vals,width,label=s["label"],color=s.get("color"),alpha=float(s.get("alpha",.9)),zorder=2)
                if s.get("yerr") is not None:ax.errorbar(positions+offset,vals,yerr=s["yerr"],fmt="none",ecolor="#333",capsize=3,elinewidth=1,zorder=3)
            else:
                artists=ax.barh(positions+offset,vals,width,label=s["label"],color=s.get("color"),alpha=float(s.get("alpha",.9)),zorder=2)
                if s.get("yerr") is not None:ax.errorbar(vals,positions+offset,xerr=s["yerr"],fmt="none",ecolor="#333",capsize=3,elinewidth=1,zorder=3)
            handles.append((artists,s,pmap))
        ax.set_xticks(positions) if kind=="bar" else ax.set_yticks(positions)
        if kind=="bar":ax.set_xticklabels(categories)
        else:ax.set_yticklabels(categories);ax.invert_yaxis()
    elif kind in {"line","scatter"}:
        for s in series:
            if kind=="line":
                artist,=ax.plot(s["x"],s["y"],label=s["label"],color=s.get("color"),marker=s.get("marker","o"),markersize=float(s.get("markersize",4)),linestyle=s.get("linestyle","-"),linewidth=float(s.get("linewidth",1.5)),zorder=3)
            else:
                artist=ax.scatter(s["x"],s["y"],label=s["label"],color=s.get("color"),s=float(s.get("markersize",22)),alpha=float(s.get("alpha",.9)),zorder=3)
            handles.append((artist,s,pmap))
            if s.get("fit"):
                result=s["fit_result"];x0,x1=min(s["x"]),max(s["x"])
                ax.plot([x0,x1],[result["slope"]*x0+result["intercept"],result["slope"]*x1+result["intercept"]],color=artist.get_color() if kind=="line" else s.get("color","#555"),linestyle="--",linewidth=1,label="_nolegend_",zorder=2)
    elif kind=="box":
        data=[s["values"] for s in series]
        if not data or any(len(v)==0 for v in data):raise ChartError("box plots require at least one observation per series")
        result=ax.boxplot(data,tick_labels=[s["label"] for s in series],showfliers=True,patch_artist=True)
        for si,(patch,s) in enumerate(zip(result["boxes"],series)):
            color=s.get("color","#8fb6d9");patch.set_facecolor(color);patch.set_alpha(float(s.get("alpha",.65)))
            handles.append((patch,s,pmap))
            values=s["values"]
            stats={"panel":spec["id"],"series":si,"series_id":s["id"],"n":len(values),"minimum":float(np.min(values)),"q1":float(np.percentile(values,25)),
                   "median":float(np.percentile(values,50)),"q3":float(np.percentile(values,75)),"maximum":float(np.max(values)),
                   "quartile_method":"linear percentile (numpy); whiskers are matplotlib 1.5*IQR fences","derived":True}
            pmap.setdefault("box_statistics",[]).append(stats)
    elif kind=="heatmap":
        rows=spec["matrix"];cmap=spec.get("cmap","viridis")
        vmin=float(spec["vmin"]) if spec.get("vmin") is not None else min(map(min,rows));vmax=float(spec["vmax"]) if spec.get("vmax") is not None else max(map(max,rows))
        if vmin>=vmax:vmax=vmin+1.0
        image=ax.imshow(rows,aspect="auto",cmap=cmap,vmin=vmin,vmax=vmax,interpolation="nearest")
        colorbar=figure.colorbar(image,ax=ax)
        if spec.get("colorbar_label"):colorbar.set_label(spec["colorbar_label"])
        ax.set_xticks(range(len(spec["col_labels"])),labels=spec["col_labels"],rotation=45,ha="right")
        ax.set_yticks(range(len(spec["row_labels"])),labels=spec["row_labels"])
        for point in pmap["points"]:
            value=point["value"];point["normalized_color_value"]=(value-vmin)/(vmax-vmin);point["color_rgba"]=to_hex(image.cmap(image.norm(value)),keep_alpha=True)
        pmap["color_scale"]={"glyph":"cell_color","cmap":cmap,"vmin_input":spec.get("vmin"),"vmax_input":spec.get("vmax"),
                             "normalization_min":vmin,"normalization_max":vmax,"colorbar":True,
                             "constant_range_expanded":vmin==vmax-1.0 and min(map(min,rows))==max(map(max,rows))}
    # Legend reads back artist colors actually used, including matplotlib defaults.
    if kind!="heatmap" and len(handles)>1 or kind in {"line","scatter"} and handles:
        legend=ax.legend(fontsize=8,frameon=False)
        for artist,s,pm in handles:
            if kind=="scatter":color=to_hex(artist.get_facecolor()[0]) if len(artist.get_facecolor()) else "#000000"
            elif kind in {"bar","barh","box"}:
                if hasattr(artist,"patches"):artist=artist.patches[0]
                color=to_hex(artist.get_facecolor())
            else:color=artist.get_color()
            item={"panel":spec["id"],"series_id":s["id"],"label":s["label"],"color":color,"glyph":{"bar":"bar","barh":"bar","box":"box","line":"line_point","scatter":"scatter_point"}[kind]}
            mapping["legend"].append(item)
            sm=next(z for z in pm["series"] if z["id"]==s["id"]);sm.update(color=color,legend_label=s["label"])


def build(raw,stem,base_dir=None):
    stem=Path(stem);stem.parent.mkdir(parents=True,exist_ok=True)
    ir,mapping=resolve_chart(raw,base_dir if base_dir is not None else (Path(raw.get("__ir_dir__")) if isinstance(raw,dict) and raw.get("__ir_dir__") else None))
    panels=ir["panels"];count=len(panels);cols=int(ir.get("cols") or min(count,2))
    if cols<1:raise ChartError("cols must be positive")
    rows=(count+cols-1)//cols
    fig,axes=plt.subplots(rows,cols,figsize=(float(ir.get("panel_width",4.8))*cols,float(ir.get("panel_height",3.6))*rows),squeeze=False)
    flat=list(axes.ravel())
    for i,spec in enumerate(panels):_draw_panel(flat[i],spec,mapping["panels"][i],mapping,fig)
    for ax in flat[count:]:ax.set_visible(False)
    if ir.get("title"):fig.suptitle(str(ir["title"]),fontsize=14)
    fig.tight_layout(rect=[0,0,1,.96] if ir.get("title") else None)
    metadata={"Date":None,"Creator":"chartkit.v2"}
    outputs={"svg":str(stem)+".svg","png":str(stem)+".png","pdf":str(stem)+".pdf"}
    fig.savefig(outputs["svg"],metadata=metadata)
    fig.savefig(outputs["png"],dpi=int(ir.get("dpi",300)),metadata={"Software":"chartkit.v2"})
    fig.savefig(outputs["pdf"],metadata=metadata)
    plt.close(fig)
    mapping["outputs"]={k:{"path":p,"sha256":_sha(p)} for k,p in outputs.items()}
    mapping["resolved_ir_sha256"]=hashlib.sha256(_canonical(ir).encode()).hexdigest()
    mapping_path=str(stem)+"_mapping.json";_dump(mapping,mapping_path);mapping["mapping"]=mapping_path
    audit={"schema":"chartkit.audit.v2","operation":"create","created_utc":_now(),"ir_sha256":hashlib.sha256(_canonical(raw).encode()).hexdigest(),
           "resolved_ir_sha256":mapping["resolved_ir_sha256"],"inputs":mapping["inputs"],"outputs":mapping["outputs"],
           "mapping":{"path":mapping_path,"sha256":_sha(mapping_path)},"warnings":mapping["warnings"],
           "uncertainty":ir.get("uncertainty",[]),"numeric_policy":mapping["numeric_policy"],
           "scientific_truth_certified":False}
    audit_path=str(stem)+"_audit.json";_dump(audit,audit_path)
    return {**outputs,"mapping":mapping_path,"audit":audit_path,"warnings":mapping["warnings"],
            "point_count":sum(len(p["points"]) for p in mapping["panels"]),"uncertainty":ir.get("uncertainty",[])}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    sub=parser.add_subparsers(dest="command")
    p=sub.add_parser("render");p.add_argument("--ir",required=True);p.add_argument("--stem",required=True)
    p=sub.add_parser("profile");p.add_argument("--source",required=True);p.add_argument("--sheet");p.add_argument("--format");p.add_argument("--out")
    parser.add_argument("--ir",dest="legacy_ir");parser.add_argument("--stem",dest="legacy_stem")
    args=parser.parse_args(argv)
    try:
        if args.command=="render" or (args.legacy_ir and args.legacy_stem):
            path=args.ir if args.command=="render" else args.legacy_ir;stem=args.stem if args.command=="render" else args.legacy_stem
            with open(path,encoding="utf-8") as f:raw=json.load(f)
            result=build(raw,stem,Path(path).resolve().parent)
        elif args.command=="profile":
            src={"path":args.source}
            if args.sheet:src["sheet"]=args.sheet
            if args.format:src["format"]=args.format
            result=numeric_profile(src,Path.cwd())
            if args.out:_dump(result,args.out)
        else:parser.error("use render or profile")
        print(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False))
    except (ChartError,OSError,json.JSONDecodeError,ValueError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"scientificTruthCertified":False},ensure_ascii=False),file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":sys.exit(main())
