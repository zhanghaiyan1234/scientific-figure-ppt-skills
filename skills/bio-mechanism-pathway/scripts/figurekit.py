#!/usr/bin/env python3
"""Source-bound, layered scientific figure renderer and SVG editor.

No network or Graphviz is used.  The JSON IR accepts ``entities`` (alias
``nodes``), ``groups``/``compartments``, and ``edges``/``relations``.  Every
source record is retained in metadata; absent evidence is reported, never
invented.  Coordinates may be omitted: a deterministic SCC/topological layout
is used and containment boxes are fitted around their members.

Commands
--------
  python3 figurekit.py create --ir figure.json --out figure.svg \
      --resolved resolved.json --png figure.png --pdf figure.pdf
  python3 figurekit.py render --ir figure.json --out figure.svg
  python3 figurekit.py inspect --svg figure.svg
  python3 figurekit.py edit --svg in.svg --patch changes.json --out out.svg

IR essentials (coordinates are top-left SVG coordinates)::

  {"canvas":{"width_px":900,"height_px":600,"auto_size":true},
   "entities":[{"id":"a","label":"Kinase A","shape":"rounded",
                "group":"cytosol","source":{"path":"paper.pdf","page":4}}],
   "groups":[{"id":"cytosol","label":"Cytosol","kind":"compartment"}],
   "edges":[{"id":"e1","from":"a","to":"b","kind":"activation",
             "source":{"path":"paper.pdf","page":4,"quote":"..."}}],
   "legend":"auto"}

Relations: activation, inhibition, binding, association, modification, transport,
containment, flow and sequence.  Positive/negative, contains and conversion
are explicit aliases.  Optional edge fields: route (straight/orthogonal/curved),
source_port/target_port (side name, named entity port, or {x,y}), label_offset
({x,y}), bidirectional and directed.  Group hierarchy comes from group.parent,
entity.group, group.members, or containment edges.  kind=membrane draws a double
boundary; membership is evidence supplied by the caller, not inferred biology.

Edit patches contain ``operations``: set_text, set_attr, set_style, move,
remove, update_entity, add_entity, update_edge, add_edge, add_group, add_note,
and add_svg.  Text/style/move/remove work on arbitrary grouped SVG by ``id``.
Semantic additions require figurekit metadata, avoiding guesses about foreign
geometry.  Editing performs targeted XML mutations and retains untouched XML
subtrees rather than redrawing the whole figure.

SVG is the editable authority.  PNG/PDF export first tries SVG backends through
exportkit; for a resolved figurekit IR a matplotlib fallback reproduces shapes,
routes, ports, arrowheads, inhibition bars and legends.  Audit JSON includes
hashes, operations, warnings and uncertainty.  Validation of source meaning or
biological truth remains a human responsibility.
"""
from __future__ import annotations

import argparse
import copy
import datetime as _dt
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
SCHEMA = "figurekit.ir.v2"
AUDIT_SCHEMA = "figurekit.audit.v2"


class FigureError(ValueError):
    """An input cannot be resolved without guessing."""


def _now():
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _json_dump(obj, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2,
                               sort_keys=True) + "\n", encoding="utf-8")


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _num(value, name, default=None):
    if value is None and default is not None:
        return float(default)
    if isinstance(value, bool):
        raise FigureError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise FigureError(f"{name} must be a finite number: {value!r}")
    if not math.isfinite(result):
        raise FigureError(f"{name} must be finite")
    return result


def _fmt(value):
    if abs(value) < 0.0000005:
        value = 0.0
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _esc(value):
    # Character references preserve newlines/tabs in XML attributes; literal
    # newlines would otherwise be normalized to spaces by compliant parsers.
    return (html.escape(str(value if value is not None else ""), quote=True)
            .replace("\r","&#13;").replace("\n","&#10;").replace("\t","&#9;"))


def _safe_id(value):
    value = re.sub(r"[^A-Za-z0-9_.:-]+", "_", str(value))
    return value or "item"


def _q(tag):
    return f"{{{SVG_NS}}}{tag}"


# color, target glyph, dash, directed by default
RELATIONS = {
    "activation":  {"color": "#c0392b", "end": "arrow", "start": "none", "dash": "", "directed": True},
    "inhibition":  {"color": "#1f4e79", "end": "bar", "start": "none", "dash": "", "directed": True},
    "binding":     {"color": "#4d4d4d", "end": "none", "start": "none", "dash": "", "directed": False},
    "association": {"color": "#5d6d7e", "end": "none", "start": "none", "dash": "", "directed": False},
    "modification": {"color": "#7d3c98", "end": "arrow", "start": "none", "dash": "7 4", "directed": True},
    "transport":   {"color": "#16805a", "end": "open", "start": "none", "dash": "", "directed": True},
    "containment": {"color": "#666666", "end": "none", "start": "diamond", "dash": "3 3", "directed": True},
    "flow":        {"color": "#3f618c", "end": "arrow", "start": "none", "dash": "", "directed": True},
    "sequence":    {"color": "#333333", "end": "arrow", "start": "none", "dash": "", "directed": True},
}
ALIASES = {
    "positive": "activation", "causal": "activation", "activates": "activation",
    "negative": "inhibition", "barrier": "inhibition", "inhibits": "inhibition",
    "complex": "binding", "binds": "binding", "associates": "association",
    "phosphorylation": "modification", "modifies": "modification",
    "translocation": "transport", "transports": "transport",
    "contains": "containment", "contains_": "containment",
    "conversion": "flow", "produces": "flow", "next": "sequence",
}


def canonical_kind(kind):
    value = str(kind or "").strip().lower()
    value = ALIASES.get(value, value)
    if value not in RELATIONS:
        raise FigureError(f"unknown relation kind {kind!r}; use an explicit supported semantics")
    return value


def _text_lines(label, max_chars=None):
    """Wrap without splitting explicit newlines; CJK gets conservative width."""
    label = str(label or "")
    if not max_chars:
        return label.split("\n") if label else [""]
    output = []
    for raw in label.split("\n"):
        words = raw.split()
        if not words:
            output.append("")
            continue
        line = ""
        for word in words:
            candidate = (line + " " + word).strip()
            if line and len(candidate) > max_chars:
                output.append(line)
                line = word
            else:
                line = candidate
        # Long unspaced strings (including many CJK labels) are split honestly.
        while len(line) > max_chars:
            output.append(line[:max_chars])
            line = line[max_chars:]
        if line:
            output.append(line)
    return output or [""]


def _normalize(raw):
    if not isinstance(raw, dict):
        raise FigureError("IR root must be a JSON object")
    ir = copy.deepcopy(raw)
    ir["schema"] = ir.get("schema", SCHEMA)
    ir["entities"] = ir.get("entities", ir.pop("nodes", [])) or []
    ir["groups"] = ir.get("groups", ir.pop("compartments", [])) or []
    ir["edges"] = ir.get("edges", ir.pop("relations", [])) or []
    if not all(isinstance(ir[k], list) for k in ("entities", "groups", "edges")):
        raise FigureError("entities, groups and edges must be arrays")
    canvas = ir.setdefault("canvas", {})
    canvas["width_px"] = _num(canvas.get("width_px"), "canvas.width_px", 1200)
    canvas["height_px"] = _num(canvas.get("height_px"), "canvas.height_px", 800)
    if canvas["width_px"] <= 0 or canvas["height_px"] <= 0:
        raise FigureError("canvas dimensions must be positive")
    canvas.setdefault("background", "#ffffff")
    canvas.setdefault("font_family", "Arial, Helvetica, sans-serif")
    canvas.setdefault("padding", 48)
    canvas.setdefault("auto_size", True)

    ids = set()
    for collection, prefix in ((ir["entities"], "entity"), (ir["groups"], "group"),
                               (ir["edges"], "edge")):
        for i, item in enumerate(collection):
            if not isinstance(item, dict):
                raise FigureError(f"{prefix}[{i}] must be an object")
            ident = str(item.get("id") or "").strip()
            if not ident:
                raise FigureError(f"{prefix}[{i}] has no id")
            if ident in ids:
                raise FigureError(f"duplicate id {ident!r} across entities/groups/edges")
            ids.add(ident)
            item["id"] = ident
    for i, node in enumerate(ir["entities"]):
        if not str(node.get("label", "")).strip():
            raise FigureError(f"entity {node['id']!r} has an empty label")
        node["shape"] = str(node.get("shape", "rounded")).lower()
        if node["shape"] == "circle":
            node["shape"] = "ellipse"
        if node["shape"] not in {"rect", "rectangle", "rounded", "ellipse", "diamond", "hexagon", "membrane"}:
            raise FigureError(f"entity {node['id']} unsupported shape {node['shape']}")
        fs = _num(node.get("font_size"), f"entity {node['id']} font_size", 13)
        # Keep the complete source label, but avoid the former unbounded one-line
        # default.  The resolved IR and SVG data-label retain the unabridged text.
        max_chars = node.get("max_chars", 24)
        try:
            max_chars = int(max_chars)
        except (TypeError, ValueError):
            raise FigureError(f"entity {node['id']} max_chars must be a positive integer")
        if max_chars < 1:
            raise FigureError(f"entity {node['id']} max_chars must be a positive integer")
        node["max_chars"] = max_chars
        lines = _text_lines(node["label"], max_chars)
        widest = max((sum(1.0 if ord(c) > 0x2e7f else 0.58 for c in s) for s in lines), default=4)
        default_w = max(96, min(260, widest * fs + 28))
        default_h = max(48, len(lines) * fs * 1.25 + 22)
        node["w"] = _num(node.get("w"), f"entity {node['id']} width", default_w)
        node["h"] = _num(node.get("h"), f"entity {node['id']} height", default_h)
        if node["w"] <= 0 or node["h"] <= 0:
            raise FigureError(f"entity {node['id']} dimensions must be positive")
        node["font_size"] = fs
        node.setdefault("fill", "#f5f7fa")
        node.setdefault("stroke", "#333333")
        node.setdefault("text_fill", "#111111")
        node["stroke_width"] = _num(node.get("stroke_width"), "stroke_width", 1.4)
        if node.get("x") is not None:
            node["x"] = _num(node["x"], f"entity {node['id']} x")
        if node.get("y") is not None:
            node["y"] = _num(node["y"], f"entity {node['id']} y")
    for group in ir["groups"]:
        group.setdefault("kind", "compartment")
        group.setdefault("shape", "membrane" if group.get("kind") == "membrane" else "rounded")
        group.setdefault("label", group["id"])
        group.setdefault("fill", "#fafafa")
        group.setdefault("stroke", "#7d8790")
        group["padding"] = _num(group.get("padding"), "group padding", 28)
        for key, default in (("x", None), ("y", None), ("w", 220), ("h", 140)):
            if group.get(key) is not None or default is not None:
                group[key] = _num(group.get(key), f"group {group['id']} {key}", default)
    entity_ids = {n["id"] for n in ir["entities"]}
    for i, edge in enumerate(ir["edges"]):
        edge["kind"] = canonical_kind(edge.get("kind"))
        edge["from"] = str(edge.get("from") or "")
        edge["to"] = str(edge.get("to") or "")
        if edge["from"] not in ids or edge["to"] not in ids:
            raise FigureError(f"edge {edge['id']} has missing endpoint {edge['from']!r}->{edge['to']!r}")
        if edge["from"] not in entity_ids and edge["from"] not in {g["id"] for g in ir["groups"]}:
            raise FigureError(f"edge {edge['id']} invalid source")
        edge.setdefault("id", f"edge_{i}")
        edge["color"] = str(edge.get("color") or RELATIONS[edge["kind"]]["color"])
        edge["stroke_width"] = _num(edge.get("stroke_width"), "edge stroke_width", 1.8)
        edge["route"] = str(edge.get("route", "straight")).lower()
        if edge["route"] not in {"straight", "orthogonal", "curved"}:
            raise FigureError(f"edge {edge['id']} unsupported route")
        if edge["kind"] == "containment":
            edge["directed"] = bool(edge.get("directed", True))
        else:
            edge["directed"] = bool(edge.get("directed", RELATIONS[edge["kind"]]["directed"]))
    return ir


def _tarjan(nodes, adjacency):
    index, stack, on_stack = [0], [], set()
    indices, low, components = {}, {}, []
    def visit(v):
        indices[v] = low[v] = index[0]
        index[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in adjacency.get(v, []):
            if w not in indices:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], indices[w])
        if low[v] == indices[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            components.append(sorted(comp))
    for node in sorted(nodes):
        if node not in indices:
            visit(node)
    return components


def _auto_layout(ir):
    """Deterministic layered layout; SCCs prevent feedback loops hanging layout."""
    nodes = {n["id"]: n for n in ir["entities"]}
    groups = {g["id"]: g for g in ir["groups"]}
    # Remember caller-supplied origins before defaults make every box explicit.
    # Post-layout packing never translates an assembly containing such an origin.
    explicit_node_axes = {n["id"]: {a for a in ("x", "y") if n.get(a) is not None}
                          for n in ir["entities"]}
    explicit_group_axes = {g["id"]: {a for a in ("x", "y") if g.get(a) is not None}
                           for g in ir["groups"]}
    adjacency = {n: set() for n in nodes}
    for e in ir["edges"]:
        if e["from"] in nodes and e["to"] in nodes and e["kind"] != "containment" and e["directed"]:
            if e["from"] != e["to"]:
                adjacency[e["from"]].add(e["to"])
    components = _tarjan(nodes.keys(), adjacency)
    component_of = {n: i for i, comp in enumerate(components) for n in comp}
    cadj = {i: set() for i in range(len(components))}
    for a, targets in adjacency.items():
        for b in targets:
            if component_of[a] != component_of[b]:
                cadj[component_of[a]].add(component_of[b])
    indegree = {i: 0 for i in cadj}
    for targets in cadj.values():
        for t in targets:
            indegree[t] += 1
    ready = sorted(i for i, d in indegree.items() if d == 0)
    rank = {i: 0 for i in cadj}
    while ready:
        cur = ready.pop(0)
        for target in sorted(cadj[cur]):
            rank[target] = max(rank[target], rank[cur] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort()
    parent_of = {}
    for n in ir["entities"]:
        if n.get("group") or n.get("compartment"):
            parent_of[n["id"]] = n.get("group", n.get("compartment"))
    for g in ir["groups"]:
        if g.get("parent"):
            parent_of[g["id"]] = g["parent"]
        for member in g.get("members", []) or []:
            if member in parent_of and parent_of[member] != g["id"]:
                raise FigureError(f"{member} has conflicting containment parents")
            parent_of[member] = g["id"]
    for e in ir["edges"]:
        if e["kind"] == "containment":
            if e["from"] not in groups:
                raise FigureError(f"containment edge {e['id']} source must be a group/compartment")
            if e["to"] in parent_of and parent_of[e["to"]] != e["from"]:
                raise FigureError(f"{e['to']} has conflicting containment parents")
            parent_of[e["to"]] = e["from"]
    for ident in list(nodes) + list(groups):
        if ident in parent_of and parent_of[ident] not in groups:
            raise FigureError(f"{ident} refers to missing group {parent_of[ident]}")
    # Detect hierarchy cycles explicitly.
    for ident in parent_of:
        seen, cur = set(), ident
        while cur in parent_of:
            if cur in seen:
                raise FigureError(f"containment hierarchy cycle involving {ident}")
            seen.add(cur)
            cur = parent_of[cur]
    def top_group(nid):
        cur, seen = parent_of.get(nid), set()
        while cur in parent_of and cur not in seen:
            seen.add(cur)
            cur = parent_of[cur]
        return cur or ""
    max_rank = max(rank.values(), default=0)
    columns = {r: [] for r in range(max_rank + 1)}
    for comp_index, comp in enumerate(components):
        for nid in comp:
            columns[rank[comp_index]].append(nid)
    for col in columns.values():
        col.sort(key=lambda n: (top_group(n), parent_of.get(n, ""), n))
    padding = _num(ir["canvas"].get("padding"), "canvas padding", 48)
    title_reserved = 42 if ir.get("title") else 0
    top_bound = padding + title_reserved
    max_w = max((n["w"] for n in nodes.values()), default=160)
    gap_x = _num(ir["canvas"].get("rank_gap"), "rank_gap", 110)
    gap_y = _num(ir["canvas"].get("node_gap"), "node_gap", 40)
    auto_columns = {r: [nid for nid in col if "x" not in nodes[nid] or "y" not in nodes[nid]]
                    for r, col in columns.items()}
    for r, col in auto_columns.items():
        y = padding + 42 + title_reserved
        x = padding + r * (max_w + gap_x)
        for nid in col:
            n = nodes[nid]
            n["x"] = x if n.get("x") is None else n["x"]
            n["y"] = y if n.get("y") is None else n["y"]
            y += n["h"] + gap_y
    # Any isolated partially specified coordinate is already handled; ensure all.
    for i, n in enumerate(ir["entities"]):
        n.setdefault("x", padding)
        n.setdefault("y", padding + i * (n["h"] + gap_y))

    members = {gid: [] for gid in groups}
    for child, parent in parent_of.items():
        members[parent].append(child)
    def group_depth(gid):
        depth, cur = 0, gid
        while cur in parent_of:
            depth += 1
            cur = parent_of[cur]
        return depth
    empty_auto_top = []
    for gid in sorted(groups, key=lambda g: (-group_depth(g), g)):
        g = groups[gid]
        boxes = []
        for member in members[gid]:
            obj = nodes.get(member) or groups.get(member)
            if obj is not None:
                boxes.append((obj["x"], obj["y"], obj["w"], obj["h"]))
        if boxes:
            x0 = min(b[0] for b in boxes) - g["padding"]
            y0 = min(b[1] for b in boxes) - g["padding"] - 18
            x1 = max(b[0] + b[2] for b in boxes) + g["padding"]
            y1 = max(b[1] + b[3] for b in boxes) + g["padding"]
            # Explicit origins are respected, but boxes grow to contain evidence.
            if g.get("x") is not None:
                x1 = max(x1, g["x"] + g["w"])
                x0 = min(x0, g["x"])
            if g.get("y") is not None:
                y1 = max(y1, g["y"] + g["h"])
                y0 = min(y0, g["y"])
            g.update(x=x0, y=y0, w=x1-x0, h=y1-y0)
        else:
            auto_origin = not explicit_group_axes[gid]
            if auto_origin and gid in parent_of:
                # An empty nested compartment remains inside its explicit parent
                # assembly.  Put it after direct siblings instead of over them.
                siblings = [m for m in members[parent_of[gid]] if m != gid]
                sibling_boxes = []
                for member in siblings:
                    obj = nodes.get(member) or groups.get(member)
                    if obj is not None:
                        sibling_boxes.append((obj["x"], obj["y"], obj["w"], obj["h"]))
                if sibling_boxes:
                    g["x"] = max(x+w for x, y, w, h in sibling_boxes) + 24
                    g["y"] = min(y for x, y, w, h in sibling_boxes)
                else:
                    g["x"], g["y"] = padding, top_bound
            else:
                g.setdefault("x", padding)
                g.setdefault("y", top_bound)
            if auto_origin and gid not in parent_of:
                empty_auto_top.append(gid)
    has_explicit_origins = any(explicit_node_axes.values()) or any(explicit_group_axes.values())
    if ir["canvas"].get("auto_size",True) and (nodes or groups) and not has_explicit_origins:
        boxes=[(n["x"],n["y"]) for n in nodes.values()]+[(g["x"],g["y"]) for g in groups.values()]
        shift_x=max(0,padding-min(x for x,y in boxes));shift_y=max(0,padding-min(y for x,y in boxes))
        if shift_x or shift_y:
            for obj in list(nodes.values())+list(groups.values()):obj["x"]+=shift_x;obj["y"]+=shift_y

    # Fit first, then translate wholly automatic top-level assemblies without
    # changing containment.  This avoids the large overlapping rectangles that
    # independent same-rank chains used to produce.  Explicit origins anchor an
    # entire assembly and are never silently moved.
    def subtree_objects(gid):
        result = []
        for member in members[gid]:
            if member in groups:
                result.extend(subtree_objects(member))
            elif member in nodes:
                result.append(nodes[member])
        return [groups[gid]] + result

    roots = []
    for gid in sorted(groups):
        if gid in parent_of:
            continue
        contents = subtree_objects(gid)
        automatic = all(not (explicit_group_axes.get(o["id"], set()) if o["id"] in groups
                             else explicit_node_axes.get(o["id"], set())) for o in contents)
        roots.append({"kind": "group", "id": gid, "objects": contents,
                      "automatic": automatic, "empty": gid in empty_auto_top,
                      "box": (groups[gid]["x"], groups[gid]["y"], groups[gid]["w"], groups[gid]["h"])})
    for nid in sorted(nodes):
        if nid in parent_of:
            continue
        n = nodes[nid]
        roots.append({"kind": "node", "id": nid, "objects": [n],
                      "automatic": not explicit_node_axes[nid], "empty": False,
                      "box": (n["x"], n["y"], n["w"], n["h"])})
    group_gap = 24.0
    placed = [r["box"] for r in roots if not r["automatic"]]

    def clear_of(box, obstacles):
        x, y, w, h = box
        for ox, oy, ow, oh in obstacles:
            if (x < ox+ow+group_gap and x+w+group_gap > ox and
                    y < oy+oh+group_gap and y+h+group_gap > oy):
                return False
        return True

    def translate_root(root, x, y):
        old_x, old_y, w, h = root["box"]
        dx, dy = x-old_x, y-old_y
        for obj in root["objects"]:
            obj["x"] += dx
            obj["y"] += dy
        root["box"] = (x, y, w, h)
        return root["box"]

    def place_root(root, x, y):
        w, h = root["box"][2:]
        y = max(y, top_bound) if not root["empty"] else y
        while not clear_of((x, y, w, h), placed):
            # Only automatic roots reach here.  Vertical displacement preserves
            # rank x-coordinates and all internal geometry.
            candidates = [oy+oh+group_gap for ox, oy, ow, oh in placed
                          if not clear_of((x, y, w, h), [(ox, oy, ow, oh)])]
            if not candidates:
                break
            y = min(candidates)
        placed.append(translate_root(root, x, y))

    occupied = [r for r in roots if r["automatic"] and not r["empty"]]
    occupied.sort(key=lambda r: (r["kind"] != "group", r["box"][0], r["box"][1], r["id"]))
    for root in occupied:
        place_root(root, root["box"][0], root["box"][1])

    # Empty top-level compartments form a separate right-hand stack.  They do
    # not acquire members merely because a transport edge points at them.
    empty_roots = [r for r in roots if r["automatic"] and r["empty"]]
    if empty_roots:
        right = max((x+w for x, y, w, h in placed), default=padding)
        next_y = top_bound
        for root in sorted(empty_roots, key=lambda r: r["id"]):
            place_root(root, right+group_gap, next_y)
            next_y = root["box"][1]+root["box"][3]+group_gap

    content_right=content_bottom=0
    if ir["canvas"].get("auto_size", True):
        all_boxes = [(n["x"], n["y"], n["w"], n["h"]) for n in nodes.values()]
        all_boxes += [(g["x"], g["y"], g["w"], g["h"]) for g in groups.values()]
        if all_boxes:
            content_right=max(x+w for x,y,w,h in all_boxes);content_bottom=max(y+h for x,y,w,h in all_boxes)
            has_legend=("legend" not in ir or ir.get("legend")=="auto" or ir.get("auto_legend") or ir.get("legend_mode")=="auto") and bool(ir["edges"])
            reserved=250 if has_legend else 0
            right = content_right + padding + reserved
            bottom = content_bottom + padding
            ir["canvas"]["width_px"] = max(ir["canvas"]["width_px"], right, padding*2+300+reserved)
            ir["canvas"]["height_px"] = max(ir["canvas"]["height_px"], bottom, padding*2+180)
    ir["layout"] = {"method": "scc_topological_layers_packed_assemblies", "direction": "left_to_right",
                    "content_right":content_right,"content_bottom":content_bottom,
                    "legend_reserved_px":250 if ir.get("legend_mode")=="auto" or "legend" not in ir else 0,
                    "title_reserved_px": title_reserved, "assembly_gap_px": group_gap,
                    "auto_empty_compartments": sorted(empty_auto_top),
                    "component_count": len(components), "feedback_components": [c for c in components if len(c)>1],
                    "containment_parents": parent_of}
    return ir


def _cross(a, b):
    return a[0]*b[1] - a[1]*b[0]


def _ray_polygon(cx, cy, dx, dy, points):
    origin, direction = (cx, cy), (dx, dy)
    best = None
    for a, b in zip(points, points[1:] + points[:1]):
        segment = (b[0]-a[0], b[1]-a[1])
        denom = _cross(direction, segment)
        if abs(denom) < 1e-12:
            continue
        delta = (a[0]-cx, a[1]-cy)
        t = _cross(delta, segment) / denom
        u = _cross(delta, direction) / denom
        if t > 1e-9 and -1e-9 <= u <= 1+1e-9:
            if best is None or t < best:
                best = t
    if best is None:
        raise FigureError("could not intersect shape boundary")
    return cx + dx*best, cy + dy*best


def _ray_border(node, toward):
    cx, cy = node["x"]+node["w"]/2, node["y"]+node["h"]/2
    dx, dy = toward[0]-cx, toward[1]-cy
    if abs(dx)+abs(dy) < 1e-12:
        raise FigureError(f"zero-length edge at entity {node['id']}")
    w, h, shape = node["w"], node["h"], node["shape"]
    if shape in {"diamond", "hexagon"}:
        if shape == "diamond":
            points = [(cx,node["y"]),(node["x"]+w,cy),(cx,node["y"]+h),(node["x"],cy)]
        else:
            points = [(node["x"]+w*.25,node["y"]),(node["x"]+w*.75,node["y"]),
                      (node["x"]+w,cy),(node["x"]+w*.75,node["y"]+h),
                      (node["x"]+w*.25,node["y"]+h),(node["x"],cy)]
        return _ray_polygon(cx, cy, dx, dy, points)
    if shape == "ellipse":
        t = 1.0 / math.sqrt((dx/(w/2))**2 + (dy/(h/2))**2)
        return cx+dx*t, cy+dy*t
    tx = (w/2)/abs(dx) if abs(dx)>1e-12 else float("inf")
    ty = (h/2)/abs(dy) if abs(dy)>1e-12 else float("inf")
    t = min(tx, ty)
    x, y = cx+dx*t, cy+dy*t
    r = min(_num(node.get("rx"), "rx", 9 if shape in {"rounded","membrane"} else 0), w/2, h/2)
    if r and abs(x-cx) > w/2-r+1e-9 and abs(y-cy) > h/2-r+1e-9:
        ccx = cx + math.copysign(w/2-r, dx)
        ccy = cy + math.copysign(h/2-r, dy)
        ox, oy = cx-ccx, cy-ccy
        aa = dx*dx+dy*dy
        bb = 2*(ox*dx+oy*dy)
        cc = ox*ox+oy*oy-r*r
        roots = [z for z in ((-bb-math.sqrt(max(0,bb*bb-4*aa*cc)))/(2*aa),
                             (-bb+math.sqrt(max(0,bb*bb-4*aa*cc)))/(2*aa)) if z > 0]
        candidates = [(cx+dx*z,cy+dy*z) for z in roots]
        candidates = [(xx,yy) for xx,yy in candidates
                      if node["x"]-1e-6<=xx<=node["x"]+w+1e-6 and node["y"]-1e-6<=yy<=node["y"]+h+1e-6]
        if candidates:
            return min(candidates, key=lambda p:(p[0]-cx)**2+(p[1]-cy)**2)
    return x, y


def _side_port(node, side, fraction=0.5):
    f = _num(fraction, "port fraction")
    if not 0 <= f <= 1:
        raise FigureError("port fraction must be in [0,1]")
    side = {"n":"top","s":"bottom","w":"left","e":"right", "north":"top", "south":"bottom", "west":"left", "east":"right"}.get(side, side)
    x,y,w,h = node["x"],node["y"],node["w"],node["h"]
    # For non-rectilinear shapes, cardinal ports are exact mid-side rays.
    if node["shape"] not in {"rect","rectangle","rounded","membrane"} and abs(f-.5)>1e-9:
        raise FigureError("fractional side ports on non-rectangular shapes are ambiguous")
    if side == "left":
        return (x, y+h*f) if node["shape"] in {"rect","rectangle","rounded","membrane"} else _ray_border(node,(x-w,y+h/2))
    if side == "right":
        return (x+w, y+h*f) if node["shape"] in {"rect","rectangle","rounded","membrane"} else _ray_border(node,(x+2*w,y+h/2))
    if side == "top":
        return (x+w*f, y) if node["shape"] in {"rect","rectangle","rounded","membrane"} else _ray_border(node,(x+w/2,y-h))
    if side == "bottom":
        return (x+w*f, y+h) if node["shape"] in {"rect","rectangle","rounded","membrane"} else _ray_border(node,(x+w/2,y+2*h))
    raise FigureError(f"unknown port side {side!r}")


def _port(node, spec, toward):
    if spec is None:
        return _ray_border(node, toward)
    if isinstance(spec, str):
        ports = node.get("ports", {}) or {}
        if spec in ports:
            return _port(node, ports[spec], toward)
        return _side_port(node, spec.lower())
    if isinstance(spec, (list,tuple)) and len(spec)==2:
        return _side_port(node, str(spec[0]).lower(), spec[1])
    if isinstance(spec, dict):
        if "x" in spec and "y" in spec:
            return _num(spec["x"], "port x"), _num(spec["y"], "port y")
        return _side_port(node, str(spec.get("side", "right")).lower(), spec.get("fraction", .5))
    raise FigureError(f"invalid port specification {spec!r}")


def _path_length(points):
    return sum(math.hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(points,points[1:]))


def _edge_geometry(edge, objects):
    source, target = objects[edge["from"]], objects[edge["to"]]
    sc = (source["x"]+source["w"]/2, source["y"]+source["h"]/2)
    tc = (target["x"]+target["w"]/2, target["y"]+target["h"]/2)
    p1 = _port(source, edge.get("source_port", edge.get("from_port")), tc)
    p2 = _port(target, edge.get("target_port", edge.get("to_port")), sc)
    route = edge.get("route", "straight")
    if route == "orthogonal":
        middle = _num(edge.get("bend"), "edge bend", (p1[0]+p2[0])/2)
        points = [p1, (middle,p1[1]), (middle,p2[1]), p2]
        d = "M " + " L ".join(f"{_fmt(x)} {_fmt(y)}" for x,y in points)
        middle_point = ((middle+p1[0])/2 if abs(p1[0]-p2[0])<1e-8 else middle,
                        (p1[1]+p2[1])/2)
    elif route == "curved":
        dx,dy=p2[0]-p1[0],p2[1]-p1[1]
        length=math.hypot(dx,dy)
        bend=_num(edge.get("bend"),"edge bend",min(70,length*.18))
        normal=(-dy/(length or 1),dx/(length or 1))
        control=((p1[0]+p2[0])/2+normal[0]*bend,(p1[1]+p2[1])/2+normal[1]*bend)
        d=f"M {_fmt(p1[0])} {_fmt(p1[1])} Q {_fmt(control[0])} {_fmt(control[1])} {_fmt(p2[0])} {_fmt(p2[1])}"
        points=[p1,p2]
        middle_point=((p1[0]+2*control[0]+p2[0])/4,(p1[1]+2*control[1]+p2[1])/4)
    else:
        points=[p1,p2]
        d=f"M {_fmt(p1[0])} {_fmt(p1[1])} L {_fmt(p2[0])} {_fmt(p2[1])}"
        middle_point=((p1[0]+p2[0])/2,(p1[1]+p2[1])/2)
    dx,dy=p2[0]-p1[0],p2[1]-p1[1]
    length=math.hypot(dx,dy) or 1
    offset=edge.get("label_offset",{})
    if isinstance(offset,(int,float)):
        offset={"y":-float(offset)}
    offx=_num(offset.get("x"),"label_offset.x",-dy/length*float(edge.get("label_distance",12)))
    offy=_num(offset.get("y"),"label_offset.y",dx/length*float(edge.get("label_distance",12))-5)
    if edge.get("label"):
        lx,ly=middle_point[0]+offx,middle_point[1]+offy
    else:
        lx,ly=middle_point
    return {"id":edge["id"],"from":edge["from"],"to":edge["to"],"kind":edge["kind"],
            "source":[p1[0],p1[1]],"target":[p2[0],p2[1]],"path_d":d,
            "route":route,"path_length":_path_length(points),"label_position":[lx,ly],
            "label_offset":[offx,offy]}


def _edge_legend_signature(edge):
    relation=RELATIONS[edge["kind"]]
    end=edge.get("end_glyph",relation["end"] if edge["directed"] else "none")
    start=end if edge.get("bidirectional") else edge.get("start_glyph",relation["start"])
    return (edge["kind"],edge["color"],end,start,edge.get("dash",relation["dash"]))


def _auto_legend(ir):
    signatures=[]
    for edge in ir["edges"]:
        signature=_edge_legend_signature(edge)
        if signature not in signatures:signatures.append(signature)
    totals={kind:sum(1 for s in signatures if s[0]==kind) for kind,_,_,_,_ in signatures}
    counters={};result=[]
    for kind,color,end,start,dash in signatures:
        counters[kind]=counters.get(kind,0)+1
        suffix=f" {counters[kind]}" if totals[kind]>1 else ""
        result.append({"id":f"legend:{kind}"+(f":{counters[kind]}" if totals[kind]>1 else ""),"kind":kind,
                       "label":kind.replace("_"," ").title()+suffix,"color":color,"glyph":end,
                       "start_glyph":start,"dash":dash,"directed":end!="none"})
    return result


def resolve_ir(raw):
    """Return a deep, normalized copy with auto-layout, paths and actual legend."""
    ir = _auto_layout(_normalize(raw))
    objects = {x["id"]:x for x in ir["entities"]+ir["groups"]}
    ir["resolved_edges"] = [_edge_geometry(e,objects) for e in ir["edges"]]
    auto_legend = ir.get("legend_mode") == "auto" or "legend" not in ir or ir.get("legend") == "auto" or ir.get("auto_legend")
    if auto_legend:
        ir["legend_mode"] = "auto"
        ir["legend"] = _auto_legend(ir)
    elif ir["legend"] is None:
        ir["legend"] = []
        ir["legend_mode"] = "explicit"
    else:
        ir["legend_mode"] = "explicit"
    # Explicit legends retain source text but default their glyph from semantics.
    for i,item in enumerate(ir["legend"]):
        if not isinstance(item,dict):
            raise FigureError("legend items must be objects")
        kind = canonical_kind(item.get("kind")) if item.get("kind") else None
        if kind:
            item["kind"] = kind
            item.setdefault("glyph",RELATIONS[kind]["end"])
            item.setdefault("start_glyph",RELATIONS[kind]["start"])
            item.setdefault("dash",RELATIONS[kind]["dash"])
            item.setdefault("color",next((e["color"] for e in ir["edges"] if e["kind"]==kind),RELATIONS[kind]["color"]))
        item.setdefault("id",f"legend:{_safe_id(kind or item.get('label') or i)}")
        item.setdefault("label",kind.title() if kind else "Unspecified")
        item.setdefault("color","#555555")
        item.setdefault("glyph","swatch")
    return ir


class SVGRenderer:
    def __init__(self, ir):
        self.ir = ir
        self.canvas = ir["canvas"]
        self.w, self.h = self.canvas["width_px"], self.canvas["height_px"]
        self.font = self.canvas["font_family"]
        self.defs = []
        self.layers = {name:[] for name in ("background","groups","edges","edge-labels","nodes","labels","legend","notes")}
        self._markers = {}

    def _marker(self, glyph, color, ident):
        if not glyph or glyph == "none":
            return None
        key=(glyph,color)
        if key in self._markers:
            return self._markers[key]
        mid=f"marker:{glyph}:{_sha_bytes((glyph+color).encode())[:8]}"
        self._markers[key]=mid
        if glyph == "arrow":
            body=f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{_esc(color)}"/>'
            ref=9
        elif glyph == "open":
            body=f'<path d="M 1 1 L 9 5 L 1 9" fill="none" stroke="{_esc(color)}" stroke-width="1.6"/>'
            ref=9
        elif glyph == "bar":
            body=f'<path d="M 2 0 L 2 10" fill="none" stroke="{_esc(color)}" stroke-width="1.8"/>'
            ref=2
        elif glyph == "diamond":
            body=f'<path d="M 1 5 L 5 1 L 9 5 L 5 10 z" fill="{_esc(color)}"/>'
            ref=1
        else:
            raise FigureError(f"unsupported marker glyph {glyph}")
        self.defs.append(f'<marker id="{mid}" viewBox="0 0 10 10" refX="{ref}" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse" markerUnits="strokeWidth">{body}</marker>')
        return mid

    def _shape(self,node,extra=""):
        x,y,w,h=(node[k] for k in ("x","y","w","h"))
        fill,stroke=_esc(node.get("fill","#f5f7fa")),_esc(node.get("stroke","#333"))
        sw=_fmt(node.get("stroke_width",1.4))
        dash=' stroke-dasharray="6 4"' if node.get("dashed") else ""
        common=f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash} {extra}'
        shape=node["shape"]
        if shape == "ellipse":
            body=f'<ellipse class="shape" cx="{_fmt(x+w/2)}" cy="{_fmt(y+h/2)}" rx="{_fmt(w/2)}" ry="{_fmt(h/2)}" {common}/>'
        elif shape in {"diamond","hexagon"}:
            if shape=="diamond":
                pts=[(x+w/2,y),(x+w,y+h/2),(x+w/2,y+h),(x,y+h/2)]
            else:
                pts=[(x+w*.25,y),(x+w*.75,y),(x+w,y+h/2),(x+w*.75,y+h),(x+w*.25,y+h),(x,y+h/2)]
            points=" ".join(f"{_fmt(a)},{_fmt(b)}" for a,b in pts)
            body=f'<polygon class="shape" points="{points}" {common}/>'
        else:
            rx=min(_num(node.get("rx"),"rx",9 if shape in {"rounded","membrane"} else 0),w/2,h/2)
            body=f'<rect class="shape" x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="{_fmt(rx)}" {common}/>'
            if shape == "membrane":
                inset=min(4,w/5,h/5)
                body+=f'<rect class="membrane-inner" x="{_fmt(x+inset)}" y="{_fmt(y+inset)}" width="{_fmt(w-2*inset)}" height="{_fmt(h-2*inset)}" rx="{_fmt(max(0,rx-inset))}" fill="none" stroke="{stroke}" stroke-width="{sw}"/>'
        return body

    def group(self,group):
        n=dict(group)
        n["shape"]="membrane" if group.get("kind")=="membrane" else group.get("shape","rounded")
        n.setdefault("stroke_width",1.25)
        n.setdefault("rx",12)
        body=self._shape(n,'data-role="compartment"')
        body+=self.text(f"group-label:{group['id']}",group["x"]+10,group["y"]+20,
                        group.get("label",""),12,anchor="start",bold=True,css="group-label")
        return f'<g id="group:{_esc(group["id"])}" class="group" data-group-id="{_esc(group["id"])}" data-kind="{_esc(group.get("kind","compartment"))}" data-x="{_fmt(group["x"])}" data-y="{_fmt(group["y"])}" data-w="{_fmt(group["w"])}" data-h="{_fmt(group["h"])}">{body}</g>'

    def text(self,ident,x,y,value,size=12,fill="#222222",anchor="start",bold=False,css=""):
        weight=' font-weight="bold"' if bold else ""
        cls=f' class="{_esc(css)}"' if css else ""
        return f'<text id="{_esc(ident)}"{cls} x="{_fmt(x)}" y="{_fmt(y)}" text-anchor="{anchor}" font-family="{_esc(self.font)}" font-size="{_fmt(size)}" fill="{_esc(fill)}"{weight}>{_esc(value)}</text>'

    def node(self,node):
        body=self._shape(node)
        lines=_text_lines(node["label"],int(node["max_chars"]) if node.get("max_chars") else None)
        fs=node["font_size"]
        line_h=fs*1.25
        start=node["y"]+node["h"]/2-(len(lines)-1)*line_h/2+fs*.35
        for i,line in enumerate(lines):
            body+=self.text(f"entity-label:{node['id']}:{i}",node["x"]+node["w"]/2,start+i*line_h,
                            line,fs,node.get("text_fill","#111"),"middle",False,"entity-label")
        ports=[]
        for name,spec in (node.get("ports",{}) or {}).items():
            p=_port(node,spec,(node["x"]+node["w"]/2,node["y"]+node["h"]/2-1))
            ports.append(f'<circle id="port:{_esc(node["id"])}:{_esc(name)}" class="port" data-port="{_esc(name)}" cx="{_fmt(p[0])}" cy="{_fmt(p[1])}" r="2.2" fill="{_esc(node["stroke"])}"/>')
        return f'<g id="node:{_esc(node["id"])}" class="node entity" data-entity-id="{_esc(node["id"])}" data-label="{_esc(node["label"])}" data-shape="{_esc(node["shape"])}" data-x="{_fmt(node["x"])}" data-y="{_fmt(node["y"])}" data-w="{_fmt(node["w"])}" data-h="{_fmt(node["h"])}">{body}{"".join(ports)}</g>'

    def edge(self,edge,geometry,include_label=True):
        p1,p2=geometry["source"],geometry["target"]
        relation=RELATIONS[edge["kind"]]
        end=edge.get("end_glyph",relation["end"] if edge["directed"] else "none")
        start=edge.get("start_glyph",relation["start"])
        if edge.get("bidirectional"):
            start=end
        end_id=self._marker(end,edge["color"],edge["id"]+":end")
        start_id=self._marker(start,edge["color"],edge["id"]+":start")
        markers=(f' marker-end="url(#{end_id})"' if end_id else "")+(f' marker-start="url(#{start_id})"' if start_id else "")
        dash=edge.get("dash",relation["dash"])
        dash_attr=f' stroke-dasharray="{_esc(dash)}"' if dash else ""
        path=f'<path id="edge-path:{_esc(edge["id"])}" class="edge-path" d="{geometry["path_d"]}" fill="none" stroke="{_esc(edge["color"])}" stroke-width="{_fmt(edge["stroke_width"])}" stroke-linecap="round" stroke-linejoin="round"{dash_attr}{markers} data-x1="{_fmt(p1[0])}" data-y1="{_fmt(p1[1])}" data-x2="{_fmt(p2[0])}" data-y2="{_fmt(p2[1])}"/>'
        label=""
        if include_label and edge.get("label"):
            x,y=geometry["label_position"]
            label=self.text(f"edge-label:{edge['id']}",x,y,edge["label"],edge.get("font_size",11),
                            edge.get("text_fill","#222222"),"middle",False,"edge-label")
            label=label[:-7]+' paint-order="stroke" stroke="#ffffff" stroke-width="3" stroke-linejoin="round">'+_esc(edge["label"])+"</text>" if False else label
        attrs=(f'data-edge-id="{_esc(edge["id"])}" data-from="{_esc(edge["from"])}" data-to="{_esc(edge["to"])}" data-kind="{_esc(edge["kind"])}" data-directed="{str(edge["directed"]).lower()}"')
        return f'<g id="edge:{_esc(edge["id"])}" class="edge relation" {attrs}>{path}{label}</g>'

    def legend_item(self,item,x,y):
        color=item["color"]
        glyph=item.get("glyph","swatch")
        if glyph == "swatch":
            body=f'<rect class="legend-swatch" x="{_fmt(x)}" y="{_fmt(y)}" width="34" height="14" rx="2" fill="{_esc(color)}" stroke="#666666" stroke-width=".6"/>'
        else:
            end_id=self._marker(glyph,color,str(item["id"])+":end")
            start_id=self._marker(item.get("start_glyph","none"),color,str(item["id"])+":start")
            markers=(f' marker-end="url(#{end_id})"' if end_id else "")+(f' marker-start="url(#{start_id})"' if start_id else "")
            dash=f' stroke-dasharray="{_esc(item.get("dash"))}"' if item.get("dash") else ""
            body=f'<line class="legend-line" x1="{_fmt(x)}" y1="{_fmt(y+7)}" x2="{_fmt(x+34)}" y2="{_fmt(y+7)}" stroke="{_esc(color)}" stroke-width="1.8"{dash}{markers}/>'
        body+=self.text(f"legend-label:{item['id']}",x+44,y+12,item["label"],11,css="legend-label")
        return f'<g id="{_esc(item["id"])}" class="legend-item" data-kind="{_esc(item.get("kind",""))}" data-glyph="{_esc(glyph)}" data-color="{_esc(color)}">{body}</g>'

    def legend_elements(self):
        c=self.canvas;legend=self.ir.get("legend",[]);elements=[]
        if not legend:return elements
        default_lx=min(self.w-230,self.ir.get("layout",{}).get("content_right",0)+30) if self.ir.get("layout",{}).get("content_right") else self.w-230
        lx=_num(c.get("legend_x"),"legend_x",max(20,default_lx))
        default_ly=58+self.ir.get("layout",{}).get("title_reserved_px",0)
        ly=_num(c.get("legend_y"),"legend_y",default_ly)
        width=210;height=34+24*len(legend)
        elements.append(f'<rect id="legend-background" x="{_fmt(lx-12)}" y="{_fmt(ly-24)}" width="{_fmt(width)}" height="{_fmt(height)}" rx="7" fill="#ffffff" fill-opacity=".92" stroke="#c7c7c7"/>')
        elements.append(self.text("legend-title",lx,ly,"Legend",12,bold=True))
        for i,item in enumerate(legend):elements.append(self.legend_item(item,lx,ly+16+i*24))
        return elements

    def build(self):
        c=self.canvas
        self.layers["background"].append(f'<rect id="canvas-background" x="0" y="0" width="{_fmt(self.w)}" height="{_fmt(self.h)}" fill="{_esc(c["background"])}"/>')
        # Parent compartments precede nested compartments for predictable paint order.
        parents=self.ir.get("layout",{}).get("containment_parents",{})
        def depth(g):
            d,cur=0,g["id"]
            while cur in parents:
                d+=1;cur=parents[cur]
            return d
        for group in sorted(self.ir["groups"],key=lambda g:(depth(g),g["id"])):
            self.layers["groups"].append(self.group(group))
        for edge,geometry in zip(self.ir["edges"],self.ir["resolved_edges"]):
            # Containment is already encoded by nesting, but remains an explicit selectable relation.
            self.layers["edges"].append(self.edge(edge,geometry))
        for node in self.ir["entities"]:
            self.layers["nodes"].append(self.node(node))
        if self.ir.get("title"):
            self.layers["labels"].append(self.text("figure-title",self.w/2,30,self.ir["title"],17,anchor="middle",bold=True,css="figure-title"))
        self.layers["legend"].extend(self.legend_elements())
        for i,note in enumerate(self.ir.get("notes",[]) or []):
            self.layers["notes"].append(self.text(note.get("id",f"note:{i}"),_num(note.get("x"),"note x",20),
                _num(note.get("y"),"note y",self.h-18),note.get("text",""),note.get("font_size",9),
                note.get("fill","#555555"),note.get("anchor","start"),False,"note"))
        metadata=(f'<metadata id="figurekit:ir">{_esc(json.dumps(self.ir,ensure_ascii=False,sort_keys=True,separators=(",",":")))}</metadata>'
                  f'<metadata id="figurekit:provenance">{_esc(json.dumps({"sources":self.ir.get("sources",[]),"uncertainty":self.ir.get("uncertainty",[]),"numeric_policy":"no implicit numeric data in figures"},ensure_ascii=False,sort_keys=True))}</metadata>')
        defs=f'<defs>{"".join(self.defs)}</defs>'
        layers="".join(f'<g id="layer:{name}" class="layer">{"".join(self.layers[name])}</g>' for name in self.layers if self.layers[name])
        return (f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="{SVG_NS}" width="{_fmt(self.w)}" height="{_fmt(self.h)}" viewBox="0 0 {_fmt(self.w)} {_fmt(self.h)}" role="img" aria-label="{_esc(self.ir.get("title","Scientific figure"))}" data-figurekit="2">'
                f'{defs}{metadata}{layers}</svg>\n')

    def render(self):
        return self.build()


def render_svg(ir):
    return SVGRenderer(ir).render()


def svg_fallback_support(svg_path, ir):
    """Report whether IR-only preview geometry represents the actual SVG.

    The comparison ignores non-graphical metadata and unreferenced, stale marker
    definitions left by targeted edits.  Referenced markers and every visible
    element/attribute remain significant, so add_svg and foreign local edits
    cannot be silently replaced by an IR-only rendering.
    """
    try:
        resolved = resolve_ir(ir)
        actual = ET.parse(svg_path).getroot()
        expected = ET.fromstring(render_svg(resolved))
    except Exception as exc:
        return {"supported": False, "reasons": [f"cannot compare SVG with resolved IR: {type(exc).__name__}: {exc}"]}

    def local(element):
        return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else "comment"

    def visible(element):
        return local(element) not in {"metadata", "defs"}

    def fingerprint(element, include_defs=False):
        if not include_defs and not visible(element):
            return None
        # Empty layers are an editing serialization detail, not drawn geometry.
        if local(element) == "g" and (element.get("id") or "").startswith("layer:"):
            if not list(element) and not (element.text or "").strip():
                return None
        children = [fingerprint(child, include_defs) for child in list(element)]
        return (element.tag, tuple(sorted(element.attrib.items())),
                (element.text or "").strip(), tuple(c for c in children if c is not None))

    def referenced_markers(root):
        references = set()
        def walk(element):
            if not visible(element):
                return
            for value in element.attrib.values():
                references.update(re.findall(r"url\(#([^\)]+)\)", value))
            for child in list(element):
                walk(child)
        walk(root)
        definitions = {e.get("id"): e for defs in root.findall(_q("defs")) for e in list(defs) if e.get("id")}
        missing = sorted(references - definitions.keys())
        markers = sorted((ident, fingerprint(definitions[ident], True))
                         for ident in references if ident in definitions)
        return markers, missing

    reasons = []
    actual_fingerprint = fingerprint(actual)
    expected_fingerprint = fingerprint(expected)
    if actual_fingerprint != expected_fingerprint:
        reasons.append("visible SVG geometry/text/attributes differ from the resolved IR rendering")
    actual_markers, actual_missing = referenced_markers(actual)
    expected_markers, expected_missing = referenced_markers(expected)
    if actual_markers != expected_markers:
        reasons.append("referenced SVG marker definitions differ from the resolved IR rendering")
    for ident in actual_missing + expected_missing:
        reasons.append(f"referenced marker definition is missing: {ident}")
    payload = {"supported": not reasons, "reasons": reasons}
    if reasons:
        payload["actual_graphic_sha256"] = _sha_bytes(repr(actual_fingerprint).encode())
        payload["expected_graphic_sha256"] = _sha_bytes(repr(expected_fingerprint).encode())
    return payload


def _mpl_color(value):
    return value or "#333333"


def render_matplotlib(ir,png_path=None,pdf_path=None,dpi=300):
    """Preview fallback using the *same resolved geometry*, not an SVG thumbnail."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle,FancyBboxPatch,Ellipse,Polygon,FancyArrowPatch,PathPatch
    from matplotlib.path import Path as MplPath
    c=ir["canvas"];w=c["width_px"];h=c["height_px"]
    fig=plt.figure(figsize=(w/100,h/100),dpi=100,facecolor=c["background"])
    ax=fig.add_axes([0,0,1,1]);ax.set_xlim(0,w);ax.set_ylim(h,0);ax.axis("off");ax.set_facecolor(c["background"])
    def shape_patch(n):
        x,y,ww,hh=(n[k] for k in ("x","y","w","h"));shape=n["shape"]
        common=dict(facecolor=n.get("fill","#f5f7fa"),edgecolor=n.get("stroke","#333"),linewidth=n.get("stroke_width",1.4),linestyle="--" if n.get("dashed") else "-")
        if shape=="ellipse":return Ellipse((x+ww/2,y+hh/2),ww,hh,**common)
        if shape in {"diamond","hexagon"}:
            pts=([(x+ww/2,y),(x+ww,y+hh/2),(x+ww/2,y+hh),(x,y+hh/2)] if shape=="diamond" else
                 [(x+ww*.25,y),(x+ww*.75,y),(x+ww,y+hh/2),(x+ww*.75,y+hh),(x+ww*.25,y+hh),(x,y+hh/2)])
            return Polygon(pts,closed=True,**common)
        if shape in {"rounded","membrane"}:
            return FancyBboxPatch((x,y),ww,hh,boxstyle=f"round,pad=0,rounding_size={min(9,ww/2,hh/2)}",**common)
        return Rectangle((x,y),ww,hh,**common)
    parents=ir.get("layout",{}).get("containment_parents",{})
    def depth(g):
        d,cur=0,g["id"]
        while cur in parents:d+=1;cur=parents[cur]
        return d
    for g in sorted(ir["groups"],key=lambda g:(depth(g),g["id"])):
        n=dict(g);n["shape"]="membrane" if g.get("kind")=="membrane" else g.get("shape","rounded")
        ax.add_patch(shape_patch(n))
        if g.get("kind")=="membrane":
            inset=min(4,n["w"]/5,n["h"]/5)
            ax.add_patch(Rectangle((n["x"]+inset,n["y"]+inset),n["w"]-2*inset,n["h"]-2*inset,fill=False,edgecolor=n.get("stroke","#777"),linewidth=1))
        ax.text(g["x"]+10,g["y"]+20,g.get("label",""),fontsize=12,fontweight="bold",ha="left",va="baseline",color="#333333")
    for e,geo in zip(ir["edges"],ir["resolved_edges"]):
        p1,p2=geo["source"],geo["target"];rel=RELATIONS[e["kind"]]
        color=e["color"];lw=e["stroke_width"];ls=(0,(4,3)) if e.get("dash",rel["dash"]) else "-"
        end=rel["end"] if e["directed"] else "none"
        if geo["route"]=="orthogonal":
            nums=re.findall(r"-?\d+(?:\.\d+)?",geo["path_d"]);coords=list(map(float,nums));pts=list(zip(coords[::2],coords[1::2]))
            ax.add_patch(PathPatch(MplPath(pts[:-1] if end in {"arrow","open"} else pts),fill=False,edgecolor=color,lw=lw,linestyle=ls))
            if end in {"arrow","open"}:
                ax.add_patch(FancyArrowPatch(pts[-2],pts[-1],arrowstyle="-|>" if end=="arrow" else "->",mutation_scale=15,color=color,linewidth=lw,linestyle=ls,shrinkA=0,shrinkB=0,zorder=3))
        else:
            style={"arrow":"-|>","open":"->","none":"-","bar":"-"}.get(end,"-|>")
            patch=FancyArrowPatch(p1,p2,arrowstyle=style,mutation_scale=15,color=color,linewidth=lw,linestyle=ls,
                                  connectionstyle=f"arc3,rad={min(.25,float(e.get('bend',40))/300)}" if geo["route"]=="curved" else "arc3,rad=0",
                                  shrinkA=0,shrinkB=0,zorder=3)
            ax.add_patch(patch)
        if end=="bar":
            dx,dy=p2[0]-p1[0],p2[1]-p1[1];length=math.hypot(dx,dy) or 1
            nx,ny=-dy/length*7,dx/length*7
            ax.plot([p2[0]-nx,p2[0]+nx],[p2[1]-ny,p2[1]+ny],color=color,lw=lw,solid_capstyle="butt",zorder=4)
        start_glyph=_edge_legend_signature(e)[3]
        if start_glyph=="diamond":
            ax.add_patch(Polygon([(p1[0],p1[1]-5),(p1[0]+5,p1[1]),(p1[0],p1[1]+5),(p1[0]-5,p1[1])],closed=True,facecolor=color,edgecolor=color,zorder=4))
        elif start_glyph=="bar":
            dx,dy=p2[0]-p1[0],p2[1]-p1[1];length=math.hypot(dx,dy) or 1
            nx,ny=-dy/length*7,dx/length*7
            ax.plot([p1[0]-nx,p1[0]+nx],[p1[1]-ny,p1[1]+ny],color=color,lw=lw,solid_capstyle="butt",zorder=4)
        elif start_glyph in {"arrow","open"}:
            reverse_start=pts[1] if geo["route"]=="orthogonal" else p2
            ax.add_patch(FancyArrowPatch(reverse_start,p1,arrowstyle="-|>" if start_glyph=="arrow" else "->",mutation_scale=15,color=color,linewidth=lw,linestyle=ls,shrinkA=0,shrinkB=0,zorder=3))
        if e.get("label"):
            x,y=geo["label_position"]
            ax.text(x,y,e["label"],fontsize=e.get("font_size",11),ha="center",va="baseline",color=e.get("text_fill","#222222"),zorder=7,
                    bbox=dict(facecolor="white",edgecolor="none",pad=.6))
    for n in ir["entities"]:
        ax.add_patch(shape_patch(n))
        if n["shape"]=="membrane":
            ax.add_patch(Rectangle((n["x"]+4,n["y"]+4),n["w"]-8,n["h"]-8,fill=False,edgecolor=n.get("stroke","#333"),linewidth=n.get("stroke_width",1.4)))
        lines=_text_lines(n["label"],int(n["max_chars"]) if n.get("max_chars") else None)
        ax.text(n["x"]+n["w"]/2,n["y"]+n["h"]/2,"\n".join(lines),fontsize=n["font_size"],ha="center",va="center",color=n.get("text_fill","#111"),linespacing=1.25,zorder=5)
    if ir.get("title"):
        ax.text(w/2,30,ir["title"],fontsize=17,fontweight="bold",ha="center",va="baseline")
    legend=ir.get("legend",[])
    if legend:
        default_lx=min(w-230,ir.get("layout",{}).get("content_right",0)+30) if ir.get("layout",{}).get("content_right") else w-230
        lx=_num(c.get("legend_x"),"legend_x",max(20,default_lx))
        ly=_num(c.get("legend_y"),"legend_y",58+ir.get("layout",{}).get("title_reserved_px",0))
        ax.add_patch(Rectangle((lx-12,ly-24),210,34+24*len(legend),facecolor="white",edgecolor="#c7c7c7",alpha=.94,zorder=8))
        ax.text(lx,ly,"Legend",fontsize=12,fontweight="bold",zorder=9)
        for i,item in enumerate(legend):
            yy=ly+23+i*24;color=item["color"]
            if item.get("glyph")=="swatch":ax.add_patch(Rectangle((lx,yy-7),34,14,facecolor=color,edgecolor="#666",zorder=9))
            else:
                glyph=item.get("glyph","none");ax.plot([lx,lx+34],[yy,yy],color=color,lw=1.8,linestyle=(0,(4,3)) if item.get("dash") else "-",zorder=9)
                if glyph in {"arrow","open"}:ax.add_patch(FancyArrowPatch((lx,yy),(lx+34,yy),arrowstyle="-|>" if glyph=="arrow" else "->",mutation_scale=12,color=color,lw=1.8,zorder=10))
                if glyph=="bar":ax.plot([lx+34,lx+34],[yy-7,yy+7],color=color,lw=1.8,zorder=10)
                start=item.get("start_glyph","none")
                if start in {"arrow","open"}:ax.add_patch(FancyArrowPatch((lx+34,yy),(lx,yy),arrowstyle="-|>" if start=="arrow" else "->",mutation_scale=12,color=color,lw=1.8,zorder=10))
                if start=="bar":ax.plot([lx,lx],[yy-7,yy+7],color=color,lw=1.8,zorder=10)
                if start=="diamond":ax.add_patch(Polygon([(lx,yy-5),(lx+5,yy),(lx,yy+5),(lx-5,yy)],closed=True,facecolor=color,edgecolor=color,zorder=10))
            ax.text(lx+44,yy-4,item["label"],fontsize=11,ha="left",va="baseline",zorder=9)
    for i,note in enumerate(ir.get("notes",[]) or []):
        ax.text(_num(note.get("x"),"note x",20),_num(note.get("y"),"note y",h-18),note.get("text",""),fontsize=note.get("font_size",9),color=note.get("fill","#555"))
    outputs={}
    if png_path:
        Path(png_path).parent.mkdir(parents=True,exist_ok=True);fig.savefig(png_path,dpi=dpi,facecolor=fig.get_facecolor(),metadata={"Software":"figurekit matplotlib fallback"});outputs["png"]=str(png_path)
    if pdf_path:
        matplotlib.rcParams["pdf.fonttype"]=42
        Path(pdf_path).parent.mkdir(parents=True,exist_ok=True);fig.savefig(pdf_path,facecolor=fig.get_facecolor(),metadata={"Creator":"figurekit matplotlib fallback"});outputs["pdf"]=str(pdf_path)
    plt.close(fig)
    return outputs


def _export_previews(ir,svg_path,png,pdf,dpi):
    if not png and not pdf:
        return {}
    try:
        from exportkit import export_svg
    except ImportError:
        from scripts.exportkit import export_svg
    return export_svg(svg_path,png_path=png,pdf_path=pdf,dpi=dpi,fallback_ir=ir)


def create(raw,out_path,png=None,pdf=None,resolved_path=None,audit_path=None,dpi=300):
    ir=resolve_ir(raw)
    out=Path(out_path);out.parent.mkdir(parents=True,exist_ok=True)
    svg=render_svg(ir);out.write_text(svg,encoding="utf-8")
    if resolved_path:_json_dump(ir,resolved_path)
    exports=_export_previews(ir,str(out),png,pdf,dpi)
    warnings=[]
    for e in ir["edges"]:
        if e["kind"]=="transport" and e["from"]==e["to"]:warnings.append(f"transport edge {e['id']} has identical endpoints")
    if not ir["edges"]:warnings.append("no relations supplied; figure is not evidence of biological connectivity")
    audit={"schema":AUDIT_SCHEMA,"operation":"create","created_utc":_now(),
           "inputs":{"ir_sha256":_sha_bytes(json.dumps(raw,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode())},"output":{"path":str(out),"sha256":sha256_file(out)},
           "resolved_sha256":_sha_bytes(json.dumps(ir,ensure_ascii=False,sort_keys=True).encode()),
           "entity_ids":[n["id"] for n in ir["entities"]],"edge_ids":[e["id"] for e in ir["edges"]],
           "sources":ir.get("sources",[]),"uncertainty":ir.get("uncertainty",[]),
           "warnings":warnings,"changes":[{"what":"create figure","after":"generated normalized geometry and layered SVG"}],
           "exports":exports,"scientific_truth_certified":False}
    if audit_path:_json_dump(audit,audit_path)
    return {"svg":str(out),"resolved":str(resolved_path) if resolved_path else None,
            "audit":str(audit_path) if audit_path else None,"exports":exports,
            "warnings":warnings,"uncertainty":ir.get("uncertainty",[]),"ir":ir}


def _find(root,ident):
    if ident.startswith("#"):ident=ident[1:]
    for element in root.iter():
        if element.get("id")==ident:return element
    raise FigureError(f"SVG id not found: {ident}")


def _maybe_find(root,ident):
    try:return _find(root,ident)
    except FigureError:return None


def _metadata_json(root,ident):
    node=_maybe_find(root,ident)
    if node is None or not (node.text or "").strip():return None
    try:return json.loads(node.text)
    except json.JSONDecodeError:return None


def _shape_elements(element):
    return [x for x in element.iter() if x.tag.rsplit("}",1)[-1] in {"rect","ellipse","polygon","path","line","circle"}]


def _set_metadata(root,ident,obj):
    node=_maybe_find(root,ident)
    if node is None:
        node=ET.Element(_q("metadata"),{"id":ident})
        root.insert(0,node)
    node.text=json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"))


def _remove_element(root,element):
    for parent in root.iter():
        if element in list(parent):parent.remove(element);return True
    return False


def _set_foreign_text(text, value):
    """Replace all prior text children, retaining the text element's styling."""
    for child in list(text):
        text.remove(child)
    lines = str(value).split("\n")
    text.text = lines[0] if len(lines) == 1 else None
    if len(lines) > 1:
        for index, line in enumerate(lines):
            attributes = {"x": text.get("x", "0")}
            if index:
                attributes["dy"] = "1.25em"
            span = ET.SubElement(text, _q("tspan"), attributes)
            span.text = line


def _sync_ir_fragments(root,ir,node_ids=(),edge_ids=(),group_ids=()):
    """Replace only affected self-generated groups; all other subtrees stay intact."""
    renderer=SVGRenderer(ir)
    edges_by_id={e["id"]:e for e in ir["edges"]};geo_by_id={g["id"]:g for g in ir["resolved_edges"]}
    affected_edges=set(edge_ids)
    for e in ir["edges"]:
        if e["from"] in node_ids or e["to"] in node_ids or e["from"] in group_ids or e["to"] in group_ids:
            affected_edges.add(e["id"])
    for gid in group_ids:
        old=_maybe_find(root,f"group:{gid}")
        if old is not None:
            new=ET.fromstring(renderer.group(next(g for g in ir["groups"] if g["id"]==gid)))
            for parent in root.iter():
                if old in list(parent):parent[list(parent).index(old)]=new;break
    for nid in node_ids:
        old=_maybe_find(root,f"node:{nid}")
        if old is not None:
            new=ET.fromstring(renderer.node(next(n for n in ir["entities"] if n["id"]==nid)))
            for parent in root.iter():
                if old in list(parent):parent[list(parent).index(old)]=new;break
    for eid in affected_edges:
        if eid not in edges_by_id:continue
        old=_maybe_find(root,f"edge:{eid}")
        if old is not None:
            new=ET.fromstring(renderer.edge(edges_by_id[eid],geo_by_id[eid]))
            for parent in root.iter():
                if old in list(parent):parent[list(parent).index(old)]=new;break
    # Add marker definitions newly referenced by fragments without replacing definitions.
    defs=root.find(_q("defs"))
    if defs is None:defs=ET.Element(_q("defs"));root.insert(0,defs)
    existing={d.get("id") for d in defs}
    for marker in renderer.defs:
        element=ET.fromstring(marker)
        if element.get("id") not in existing:defs.append(element)
    return affected_edges


def _append_layer(root,name,fragment):
    layer=_maybe_find(root,f"layer:{name}")
    if layer is None:
        layer=ET.Element(_q("g"),{"id":f"layer:{name}","class":"layer"});root.append(layer)
    layer.append(ET.fromstring(fragment))


def edit_svg(svg_path,patch,out_path,png=None,pdf=None,audit_path=None,dpi=300):
    original_bytes=Path(svg_path).read_bytes()
    root=ET.fromstring(original_bytes)
    original_ids={e.get("id") for e in root.iter() if e.get("id")}
    operations=patch.get("operations",patch.get("changes",[])) if isinstance(patch,dict) else patch
    if not isinstance(operations,list) or not operations:raise FigureError("edit patch requires a non-empty operations array")
    ir=_metadata_json(root,"figurekit:ir")
    touched=set();changes=[];fallback_ir=copy.deepcopy(ir)
    original_relation_signature=[(e["id"],*_edge_legend_signature(e)) for e in (ir or {}).get("edges",[])] if ir is not None else []
    geometry_revision=False
    for index,op in enumerate(operations):
        if not isinstance(op,dict):raise FigureError(f"operation {index} is not an object")
        action=str(op.get("op",op.get("action",""))).lower()
        target=op.get("target") or op.get("id")
        before=None
        if target:
            element=_maybe_find(root,target)
            before=ET.tostring(element,encoding="unicode") if element is not None else None
        if action in {"set_text","update_text"}:
            element=_find(root,target)
            value=str(op.get("text",""))
            semantic_node=None
            if ir is not None:
                if target.startswith("node:"):
                    semantic_node=target.split(":",1)[1]
                else:
                    match=re.fullmatch(r"entity-label:(.+):\d+",target)
                    if match:semantic_node=match.group(1)
            node=next((n for n in (ir or {}).get("entities",[]) if n["id"]==semantic_node),None)
            if node is not None:
                # Regenerate every label line and its data-label together; editing
                # only the first <text> used to leave stale visible lines behind.
                node["label"]=value
                resolved=resolve_ir(ir)
                affected=_sync_ir_fragments(root,resolved,[node["id"]])
                touched.add(f"node:{node['id']}")
                touched.update(f"edge:{eid}" for eid in affected)
                fallback_ir=resolved
            else:
                texts=[x for x in element.iter() if x.tag.rsplit("}",1)[-1]=="text"]
                if element.tag.rsplit("}",1)[-1]=="text":texts=[element]
                if not texts:raise FigureError(f"{target} contains no editable text")
                text_index=int(op.get("text_index",0))
                if text_index<0 or text_index>=len(texts):raise FigureError(f"text_index out of range for {target}")
                _set_foreign_text(texts[text_index],value)
                touched.add(element.get("id"))
                if ir is not None:
                    for edge in ir["edges"]:
                        if target==f"edge:{edge['id']}":edge["label"]=value
                    if target=="figure-title":ir["title"]=value
                    fallback_ir=resolve_ir(ir)
        elif action in {"set_attr","set_attributes","set_style"}:
            element=_find(root,target)
            attributes=dict(op.get("attributes",{}))
            if action=="set_attr" and op.get("name"):attributes[op["name"]]=op.get("value","")
            if action=="set_style":
                for k in ("fill","stroke","stroke_width","color","text_fill","dashed"):
                    if k in op:attributes[{"stroke_width":"stroke-width","color":"stroke","text_fill":"fill"}.get(k,k)]=op[k]
            selector=op.get("selector","shape" if action=="set_style" else "self")
            candidates=[element]
            if selector=="shape":candidates=_shape_elements(element)
            elif selector=="text":candidates=[x for x in element.iter() if x.tag.rsplit("}",1)[-1]=="text"]
            elif selector=="descendants":candidates=list(element.iter())
            if not candidates:raise FigureError(f"no {selector} elements under {target}")
            for candidate in candidates:
                for key,value in attributes.items():
                    if value is None:candidate.attrib.pop(key,None)
                    else:candidate.set(key,str(value).lower() if isinstance(value,bool) else str(value))
            touched.add(element.get("id"))
            if ir is not None:
                rawid=target.split(":",1)[1] if ":" in target else target
                for n in ir["entities"]:
                    if target==f"node:{n['id']}":
                        for key,value in op.items():
                            if key in {"fill","stroke","stroke_width","text_fill","dashed"}:n[key]=value
                        if "color" in op:n["fill"]=op["color"]
                for e in ir["edges"]:
                    if target==f"edge:{e['id']}":
                        if "color" in op:e["color"]=op["color"]
                        if "stroke" in op:e["color"]=op["stroke"]
                        if "stroke_width" in op:e["stroke_width"]=op["stroke_width"]
                        if "dashed" in op:e["dash"]="6 4" if op["dashed"] else ""
                fallback_ir=resolve_ir(ir)
        elif action=="move":
            element=_find(root,target);dx=_num(op.get("dx"),"move dx",0);dy=_num(op.get("dy"),"move dy",0)
            nid=target.split(":",1)[1] if target.startswith("node:") else None
            if ir is not None and nid and any(n["id"]==nid for n in ir["entities"]):
                node=next(n for n in ir["entities"] if n["id"]==nid)
                node["x"]=node.get("x",0)+dx;node["y"]=node.get("y",0)+dy
                resolved=resolve_ir(ir);affected=_sync_ir_fragments(root,resolved,[nid])
                geometry_revision=True
                touched.add(target);touched.update(f"edge:{x}" for x in affected);fallback_ir=resolved
            else:
                transform=element.get("transform","").strip()
                element.set("transform",(transform+" " if transform else "")+f"translate({_fmt(dx)} {_fmt(dy)})")
                touched.add(element.get("id"))
                changes.append({"operation":index,"warning":"foreign/group transform applied; incident edges were not inferred"})
        elif action in {"update_entity","add_entity","update_edge","add_edge","add_group","add_note"}:
            if ir is None:raise FigureError(f"{action} requires figurekit:ir metadata; use add_svg for foreign SVG")
            if action in {"update_entity","add_entity"}:
                item=copy.deepcopy(op.get("entity",op.get("value",{})))
                if not item and target:item={k:v for k,v in op.items() if k not in {"op","action","target"}}
                if target and "id" not in item:item["id"]=target.split(":",1)[-1]
                if not item.get("id"):raise FigureError(f"{action} lacks entity.id")
                existing=next((n for n in ir["entities"] if n["id"]==item["id"]),None)
                if action=="add_entity" and existing:raise FigureError(f"entity already exists: {item['id']}")
                if existing:existing.update(item)
                else:ir["entities"].append(item)
                resolved=resolve_ir(ir)
                if existing:_sync_ir_fragments(root,resolved,[item["id"]])
                else:_append_layer(root,"nodes",SVGRenderer(resolved).node(next(n for n in resolved["entities"] if n["id"]==item["id"])))
                geometry_revision=True
                touched.add(f"node:{item['id']}");fallback_ir=resolved
            elif action in {"update_edge","add_edge"}:
                item=copy.deepcopy(op.get("edge",op.get("value",{})))
                if target and "id" not in item:item["id"]=target.split(":",1)[-1]
                if not item.get("id"):raise FigureError(f"{action} lacks edge.id")
                existing=next((e for e in ir["edges"] if e["id"]==item["id"]),None)
                if action=="add_edge" and existing:raise FigureError(f"edge already exists: {item['id']}")
                if existing:existing.update(item)
                else:ir["edges"].append(item)
                resolved=resolve_ir(ir)
                if existing:_sync_ir_fragments(root,resolved,[],[item["id"]])
                else:
                    edge=next(e for e in resolved["edges"] if e["id"]==item["id"]);geo=next(g for g in resolved["resolved_edges"] if g["id"]==item["id"])
                    _append_layer(root,"edges",SVGRenderer(resolved).edge(edge,geo))
                touched.add(f"edge:{item['id']}");fallback_ir=resolved
            elif action=="add_group":
                item=copy.deepcopy(op.get("group",op.get("value",{})))
                if not item.get("id"):raise FigureError("add_group lacks group.id")
                ir["groups"].append(item);resolved=resolve_ir(ir)
                _append_layer(root,"groups",SVGRenderer(resolved).group(next(g for g in resolved["groups"] if g["id"]==item["id"])))
                geometry_revision=True
                touched.add(f"group:{item['id']}");fallback_ir=resolved
            else:
                item=copy.deepcopy(op.get("note",op.get("value",{})))
                if not item.get("text"):raise FigureError("add_note lacks text")
                ir.setdefault("notes",[]).append(item);resolved=resolve_ir(ir);renderer=SVGRenderer(resolved);note=ir["notes"][-1]
                fragment=renderer.text(note.get("id",f"note:{len(ir['notes'])-1}"),_num(note.get("x"),"note x",20),_num(note.get("y"),"note y",resolved["canvas"]["height_px"]-18),note["text"],note.get("font_size",9),note.get("fill","#555"),css="note")
                _append_layer(root,"notes",fragment);touched.add(note.get("id",f"note:{len(ir['notes'])-1}"));fallback_ir=resolved
        elif action=="add_svg":
            fragment=op.get("svg")
            if not fragment:raise FigureError("add_svg requires an XML fragment string")
            layer_name=op.get("layer","labels")
            element=ET.fromstring(fragment);_append_layer(root,layer_name,fragment)
            touched.add(element.get("id"))
        elif action=="remove":
            element=_find(root,target);cascade=bool(op.get("cascade",False))
            related=[]
            if target.startswith("node:"):
                nid=target.split(":",1)[1]
                related=[e for e in root.iter(_q("g")) if e.get("class") and "edge" in e.get("class") and nid in {e.get("data-from"),e.get("data-to")}]
                if related and not cascade:raise FigureError(f"removing {target} would orphan {len(related)} edges; set cascade=true explicitly")
            _remove_element(root,element);touched.add(target)
            for edge in related:_remove_element(root,edge);touched.add(edge.get("id"))
            if ir is not None:
                rawid=target.split(":",1)[1] if ":" in target else target
                if target.startswith("node:"):
                    ir["entities"]=[n for n in ir["entities"] if n["id"]!=rawid]
                    ir["edges"]=[e for e in ir["edges"] if rawid not in {e["from"],e["to"]}]
                    geometry_revision=True
                elif target.startswith("edge:"):ir["edges"]=[e for e in ir["edges"] if e["id"]!=rawid]
                elif target.startswith("group:"):
                    ir["groups"]=[g for g in ir["groups"] if g["id"]!=rawid]
                    geometry_revision=True
                fallback_ir=resolve_ir(ir) if ir["entities"] or ir["groups"] else fallback_ir
        else:raise FigureError(f"unsupported edit operation {action!r}")
        after_element=_maybe_find(root,target) if target else None
        changes.append({"operation":index,"op":action,"target":target,"before_sha256":_sha_bytes(before.encode()) if before else None,
                        "after_sha256":_sha_bytes(ET.tostring(after_element)) if after_element is not None else None,
                        "source":op.get("source"),"reason":op.get("reason")})
    if ir is not None:
        fallback_ir=fallback_ir or resolve_ir(ir)
        if geometry_revision:
            # Automatic containment fitting can shift the global margin. Synchronize
            # every geometry-dependent fragment, while leaving text/style/defs intact.
            group_ids=[g["id"] for g in fallback_ir["groups"]]
            node_ids=[n["id"] for n in fallback_ir["entities"]]
            edge_ids=[e["id"] for e in fallback_ir["edges"]]
            _sync_ir_fragments(root,fallback_ir,node_ids,edge_ids,group_ids)
            touched.update(f"group:{g}" for g in group_ids)
            touched.update(f"node:{n}" for n in node_ids);touched.update(f"edge:{e}" for e in edge_ids)
            root.set("width",_fmt(fallback_ir["canvas"]["width_px"]));root.set("height",_fmt(fallback_ir["canvas"]["height_px"]))
            root.set("viewBox",f"0 0 {_fmt(fallback_ir['canvas']['width_px'])} {_fmt(fallback_ir['canvas']['height_px'])}")
            background=_maybe_find(root,"canvas-background")
            if background is not None:
                background.set("width",_fmt(fallback_ir["canvas"]["width_px"]));background.set("height",_fmt(fallback_ir["canvas"]["height_px"]))
                touched.add("canvas-background")
        final_relation_signature=[(e["id"],*_edge_legend_signature(e)) for e in fallback_ir["edges"]]
        renderer=SVGRenderer(fallback_ir)
        if fallback_ir.get("legend_mode")=="auto" or final_relation_signature!=original_relation_signature:
            old_layer=_maybe_find(root,"layer:legend")
            if old_layer is not None:
                touched.update(e.get("id") for e in old_layer.iter() if e.get("id"))
                for child in list(old_layer):old_layer.remove(child)  # preserve id/class attributes
            else:
                old_layer=ET.Element(_q("g"),{"id":"layer:legend","class":"layer"});root.append(old_layer)
            for fragment in renderer.legend_elements():
                element=ET.fromstring(fragment);old_layer.append(element)
                touched.update(e.get("id") for e in element.iter() if e.get("id"))
        renderer.build()  # populate all marker definitions referenced by new/changed fragments
        defs=root.find(_q("defs"))
        if defs is None:defs=ET.Element(_q("defs"));root.insert(0,defs)
        existing={d.get("id") for d in defs}
        for fragment in renderer.defs:
            marker=ET.fromstring(fragment)
            if marker.get("id") not in existing:defs.append(marker);existing.add(marker.get("id"))
        _set_metadata(root,"figurekit:ir",fallback_ir)
    final_ids={e.get("id") for e in root.iter() if e.get("id")}
    audit={"schema":AUDIT_SCHEMA,"operation":"edit","created_utc":_now(),
           "inputs":{"svg":{"path":str(svg_path),"sha256":_sha_bytes(original_bytes)},
                     "patch_sha256":_sha_bytes(json.dumps(patch,ensure_ascii=False,sort_keys=True).encode())},
           "uncertainty":patch.get("uncertainty",[]) if isinstance(patch,dict) else [],
           "sources":patch.get("sources",[]) if isinstance(patch,dict) else [],
           "changes":changes,"touched_ids":sorted(x for x in touched if x),
           "unchanged_structure_ids":sorted(i for i in original_ids if i in final_ids and i not in touched),
           "scientific_truth_certified":False}
    out=Path(out_path);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(ET.tostring(root,encoding="utf-8",xml_declaration=True)+b"\n")
    audit["output"]={"path":str(out),"sha256":sha256_file(out)}
    exports=_export_previews(fallback_ir,str(out),png,pdf,dpi) if fallback_ir is not None else _export_previews(None,str(out),png,pdf,dpi)
    audit["exports"]=exports
    _set_metadata(root,"figurekit:audit",{k:v for k,v in audit.items() if k not in {"exports"}})
    out.write_bytes(ET.tostring(root,encoding="utf-8",xml_declaration=True)+b"\n")
    audit["output"]["sha256"]=sha256_file(out)
    if audit_path:_json_dump(audit,audit_path)
    return {"svg":str(out),"audit":str(audit_path) if audit_path else None,"exports":exports,
            "unchanged_structure_count":len(audit["unchanged_structure_ids"]),"changes":changes,"uncertainty":audit["uncertainty"]}


def inspect_svg(path):
    data=Path(path).read_bytes();root=ET.fromstring(data)
    ids=[]
    for e in root.iter():
        if e.get("id"):ids.append(e.get("id"))
    def group_info(prefix):
        output=[]
        for e in root.iter(_q("g")):
            if (e.get("id") or "").startswith(prefix):
                item={"id":e.get("id"),"class":e.get("class"),"attributes":dict(e.attrib),
                      "text":" | ".join("".join(t.itertext()) for t in e.iter(_q("text")))}
                path_el=next((p for p in e.iter(_q("path")) if p.get("class")=="edge-path"),None)
                if path_el is not None:item["path"]={"d":path_el.get("d"),"source":[path_el.get("data-x1"),path_el.get("data-y1")],"target":[path_el.get("data-x2"),path_el.get("data-y2")],"marker_end":path_el.get("marker-end"),"marker_start":path_el.get("marker-start")}
                output.append(item)
        return output
    return {"schema":"figurekit.inspection.v2","path":str(path),"sha256":_sha_bytes(data),
            "root":{"tag":root.tag,"width":root.get("width"),"height":root.get("height"),"viewBox":root.get("viewBox"),"figurekit":root.get("data-figurekit")},
            "id_count":len(ids),"duplicate_ids":sorted({i for i in ids if ids.count(i)>1}),
            "entities":group_info("node:"),"groups":group_info("group:"),"edges":group_info("edge:"),
            "text_count":len(list(root.iter(_q("text")))),"layers":[e.get("id") for e in root.iter(_q("g")) if (e.get("id") or "").startswith("layer:")],
            "has_ir_metadata":_metadata_json(root,"figurekit:ir") is not None,
            "audit":_metadata_json(root,"figurekit:audit"),
            "scientific_truth_certified":False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    sub=parser.add_subparsers(dest="command")
    for name in ("create","render"):
        p=sub.add_parser(name);p.add_argument("--ir",required=True);p.add_argument("--out",required=True);p.add_argument("--resolved");p.add_argument("--png");p.add_argument("--pdf");p.add_argument("--audit");p.add_argument("--dpi",type=int,default=300)
    p=sub.add_parser("inspect");p.add_argument("--svg",required=True);p.add_argument("--out")
    p=sub.add_parser("edit");p.add_argument("--svg",required=True);p.add_argument("--patch",required=True);p.add_argument("--out",required=True);p.add_argument("--png");p.add_argument("--pdf");p.add_argument("--audit");p.add_argument("--resolved",help="write the edited embedded IR for independent validation");p.add_argument("--dpi",type=int,default=300)
    # Backward-compatible creation form.
    parser.add_argument("--ir",dest="legacy_ir");parser.add_argument("--out",dest="legacy_out");parser.add_argument("--png",dest="legacy_png");parser.add_argument("--pdf",dest="legacy_pdf")
    args=parser.parse_args(argv)
    try:
        if args.command in {"create","render"}:
            result=create(_load_json(args.ir),args.out,args.png,args.pdf,args.resolved,args.audit,args.dpi)
            result.pop("ir",None)
        elif args.command=="inspect":
            result=inspect_svg(args.svg)
            if args.out:_json_dump(result,args.out)
        elif args.command=="edit":
            result=edit_svg(args.svg,_load_json(args.patch),args.out,args.png,args.pdf,args.audit,args.dpi)
            if args.resolved:
                edited_root=ET.parse(args.out).getroot();edited_ir=_metadata_json(edited_root,"figurekit:ir")
                if edited_ir is None:raise FigureError("cannot write --resolved: this foreign SVG has no figurekit IR")
                _json_dump(edited_ir,args.resolved);result["resolved_ir"]=args.resolved
        elif args.legacy_ir and args.legacy_out:
            result=create(_load_json(args.legacy_ir),args.legacy_out,args.legacy_png,args.legacy_pdf);result.pop("ir",None)
        else:parser.error("choose create, render, inspect or edit")
        print(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True))
    except (FigureError,OSError,ET.ParseError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"scientific_truth_certified":False},ensure_ascii=False),file=sys.stderr)
        return 2
    exports=result.get("exports")
    if isinstance(exports,dict) and exports.get("requested") and not exports.get("ok"):
        # SVG/audit remain available as honest partial output, but the command
        # must not report overall success when a requested preview is incomplete.
        return 2
    return 0


if __name__=="__main__":
    sys.exit(main())
