#!/usr/bin/env python3
"""Derive a new chart-input column without losing the source-cell lineage.

python3 derive_values.py --source measurements.csv --operation neglog10 \
  --column pvalue --output-column minus_log10_p --outdir work/derived
Other operations: log10, log2, ln, ratio, percent_change. Ratio operators take
--column numerator,denominator. Results are computed, never observations;
intermediate rounding is the ordinary finite double calculation in the map.
Only numeric finite values are accepted. No missing values are imputed.
"""
from __future__ import annotations
import argparse,csv,hashlib,json,math,sys
from pathlib import Path

def sha256(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()

def number(raw,where):
    if raw is None or str(raw).strip()=="" or str(raw).lower() in {"nan","inf","-inf"}:
        raise ValueError(f"{where}: missing or non-finite source numeric cell: {raw!r}")
    try:value=float(raw)
    except ValueError:raise ValueError(f"{where}: nonnumeric source cell {raw!r}")
    if not math.isfinite(value):raise ValueError(f"{where}: non-finite source value")
    return value

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source",required=True);ap.add_argument("--operation",required=True,
        choices=["log10","neglog10","log2","ln","ratio","percent_change"])
    ap.add_argument("--column",required=True,help="one input column, or numerator,denominator")
    ap.add_argument("--output-column",required=True);ap.add_argument("--outdir",required=True)
    ap.add_argument("--output-unit",help="explicit unit only when justified by source and operation")
    ap.add_argument("--delimiter");ap.add_argument("--encoding",default="utf-8-sig")
    args=ap.parse_args(argv)
    source=Path(args.source).resolve();out=Path(args.outdir).resolve()
    if not source.is_file():ap.error(f"source does not exist: {source}")
    input_hash=sha256(source);delimiter=args.delimiter or ("\t" if source.suffix.lower()==".tsv" else ",")
    if not args.output_column.strip() or args.output_column in {"nan","inf"}:ap.error("invalid derived column name")
    columns=[x.strip() for x in args.column.split(",") if x.strip()]
    unary=args.operation in {"log10","neglog10","log2","ln"}
    expected=1 if unary else 2
    if len(columns)!=expected:ap.error(f"{args.operation} expects {expected} source column(s)")
    try:
        with source.open(encoding=args.encoding,newline="") as f:
            reader=csv.DictReader(f,delimiter=delimiter)
            fields=list(reader.fieldnames or []);loaded=[(reader.line_num,row) for row in reader];rows=[row for _,row in loaded]
        if len(set(fields))!=len(fields) or not fields:ap.error("CSV/TSV needs one unique header per column")
        missing=[c for c in columns if c not in fields]
        if missing:ap.error(f"columns not in source: {missing}")
        if not rows:ap.error("source contains no data rows")
        records=[]
        for index,row in enumerate(rows,1):
            physical_row=loaded[index-1][0]
            values=[number(row[c],f"data row {index}, {c}") for c in columns]
            a=values[0]
            if args.operation=="log10":
                if a<=0:raise ValueError(f"row {index}: log10 requires value>0")
                result=math.log10(a);formula="log10(x)"
            elif args.operation=="neglog10":
                if a<=0:raise ValueError(f"row {index}: neglog10 requires value>0")
                result=-math.log10(a);formula="-log10(x)"
            elif args.operation=="log2":
                if a<=0:raise ValueError(f"row {index}: log2 requires value>0")
                result=math.log2(a);formula="log2(x)"
            elif args.operation=="ln":
                if a<=0:raise ValueError(f"row {index}: ln requires value>0")
                result=math.log(a);formula="ln(x)"
            else:
                b=values[1]
                if b==0:raise ValueError(f"row {index}: zero denominator cannot define the requested ratio")
                result=a/b if args.operation=="ratio" else (a-b)/b*100
                formula="numerator/denominator" if args.operation=="ratio" else "(numerator-denominator)/denominator*100"
            if not math.isfinite(result):raise ValueError(f"row {index}: derived value is non-finite")
            records.append({"source_data_row":index,"source_file_rows":[physical_row]*len(columns),
                            "source_columns":columns,"raw_values":[row[c] for c in columns],
                            "operation":args.operation,"formula":formula,"derived_value":str(result)})
        out.mkdir(parents=True,exist_ok=True);table=out/"derived.csv"
        with table.open("w",encoding="utf-8",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=fields+[args.output_column]);writer.writeheader()
            for row,record in zip(rows,records):
                writer.writerow({**row,args.output_column:record["derived_value"]})
        report={"schema":"derive_values.lineage.v2","source":{"path":str(source),"sha256":input_hash,
                "columns":fields,"data_rows":len(records)},"operation":args.operation,"formula":formula,
                "output_column":args.output_column,"output_unit":args.output_unit,
                "calculation":"Python finite double; result serialized with str(float); derived, not raw observation",
                "rows":records,"table":{"path":str(table),"sha256":sha256(table)},
                "scientific_interpretation_certified":False}
        (out/"derivation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        print(json.dumps({"table":str(table),"lineage":str(out/"derivation.json"),"rows":len(records),
                          "warning":"Derived values need independent unit/statistical-interpretation review."},ensure_ascii=False))
        return 0
    except (OSError,csv.Error,ValueError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"failed","error":str(exc)},ensure_ascii=False),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
