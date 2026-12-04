# Figure IR and source-preserving SVG editing

The editable primary authority is `figure.svg`, backed by `figure.json`,
`figure.resolved.json`, an exported preview and its audit. SVG retains explicit
layers, selectable groups, IDs, actual `<text>` elements and figurekit metadata.
Use `python3 /skills/weekly-skill/scripts/figurekit.py ...` for these commands.

## Create/render

```json
{
  "schema": "figurekit.ir.v2",
  "title": "Requested figure subject",
  "canvas": {"width_px": 1100, "height_px": 720, "auto_size": true,
             "font_family": "Arial, Helvetica, sans-serif", "padding": 48},
  "sources": {"paper": {"path": "material.pdf", "sha256": "hash",
              "page": 7, "figure": "Figure 3", "quote": "verbatim evidence"}},
  "entities": [
    {"id":"input", "label":"Exact input name", "shape":"rounded", "source":"paper"},
    {"id":"enzyme", "label":"Exact enzyme name", "group":"cytosol", "source":"paper"},
    {"id":"output", "label":"Exact output name", "group":"nucleus", "source":"paper"}
  ],
  "groups": [
    {"id":"cytosol", "label":"Cytosol", "kind":"compartment", "source":"paper"},
    {"id":"nucleus", "label":"Nucleus", "kind":"membrane", "source":"paper"}
  ],
  "edges": [
    {"id":"r1", "from":"input", "to":"enzyme", "kind":"activation",
     "route":"orthogonal", "label":"P", "source":"paper"}
  ],
  "legend":"auto",
  "notes":[{"id":"caveat", "text":"Optional source-qualified annotation"}],
  "uncertainty":[]
}
```

```bash
S=/skills/weekly-skill/scripts
python3 "$S/figurekit.py" create --ir figure.json --out figure.svg \
  --resolved figure.resolved.json --audit figure.audit.json \
  --png figure.png --pdf figure.pdf --dpi 300
python3 "$S/validatekit.py" --ir figure.json --svg figure.svg \
  --audit figure.audit.json --png figure.png --pdf figure.pdf \
  --out validation.json
```

Aliases `nodes`, `compartments`, `relations` are accepted for entities, groups,
edges. Coordinates are top-left x/y in viewBox units; omit both x and y to allow
automatic layout. `auto_size` may enlarge the canvas. Use explicit coordinates
for dense diagrams and poorly resolved routes; inspect before export release.

Entities support `rect`, `rectangle`, `rounded`, `ellipse` (`circle` normalizes),
`diamond`, `hexagon` and `membrane`. Groups are explicit compartments, not a
visual synonym for an association. `entity.group`, `group.members`,
`group.parent` or `from=group` containment edges define hierarchy. A double
membrane boundary is an available visual convention only when the source calls
for it; transport alone does **not** assign membership. Long labels wrap with
`max_chars` (default 24) and retain the complete name in metadata.

Relations are `activation` (closed arrow), `inhibition` (T-bar), `binding`
(undirected line), neutral undirected `association` (distinct from binding),
`modification` (dashed arrow), `transport` (open arrow), `containment` (source
diamond/hierarchy), `flow` and `sequence`. Aliases include positive/negative,
complex/binds, associates, phosphorylation, translocation,
contains/conversion/produces/next as listed in `figurekit.py`. Do not select a
relation merely to obtain a desired color.
Edge attributes include `color`, `stroke_width`, `dash`, `directed`,
`bidirectional`, `end_glyph`, `start_glyph`, `label`, `font_size` and
`label_offset: {x,y}`. `source_port`/`target_port` accept a side name (`left`,
`right`, `top`, `bottom`), a named port declared in `entity.ports`, or
`{x,y}` near a shape-border port. Routes are `straight`, `orthogonal`, `curved`.

Auto legend derives unique relation/glyph/start/dash/color signatures actually
drawn. Add a labeled legend key if category shapes/fills have a separate
scientific meaning; preserve exactly one meaningful visual mapping. No implicit
numeric dataset is created for diagrams.

## Inspect and edit actual SVG

```bash
python3 "$S/figurekit.py" inspect --svg existing.svg --out inspection.json
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out edited.svg --resolved edited.resolved.json --audit edit.audit.json \
  --png edited.png --pdf edited.pdf
python3 "$S/validatekit.py" --ir edited.resolved.json --svg edited.svg \
  --audit edit.audit.json --png edited.png --pdf edited.pdf \
  --out edited.validation.json
```

Patch structure:

```json
{"uncertainty": [], "sources":[{"path":"material.pdf","page":7}],
 "operations":[
   {"op":"set_text", "target":"node:a", "text":"Source-corrected label",
    "source":{"path":"material.pdf","page":7}, "reason":"quoted correction"},
   {"op":"set_style", "target":"node:a", "fill":"#e8f1f8", "stroke":"#33546d"},
   {"op":"move", "target":"node:a", "dx":35, "dy":18},
   {"op":"update_edge", "target":"edge:r1",
    "edge":{"source_port":"east","target_port":"west","route":"orthogonal"}},
   {"op":"add_svg", "layer":"labels",
    "svg":"<text id='source-note' x='30' y='40'>Source Figure 3</text>"}
 ]}
```

Supported operations are `set_text`, `set_attr`, `set_style`, `move`, `remove`,
`update_entity`, `add_entity`, `update_edge`, `add_edge`, `add_group`,
`add_note`, `add_svg`. Foreign grouped SVG/text/style/move edits work without
figurekit IR. Semantic additions require embedded IR rather than guessing
geometry. `remove` of a node with incident relations must explicitly set
`cascade: true`; never leave orphaned arrow claims. Small source edits should
not regenerate unrelated foreign XML. For geometry updates, the engine
synchronizes all codependent nodes/groups/edges and legend; a generated legend
may be repositioned as part of that synchronization.

Inspect `root`, arrays of entities/groups/edges/layers and `has_ir_metadata`
before choosing patch operations; never invent an ID based only on a visible
label. View text IDs (`entity-label:<id>:<line>`) before editing a single span.
Use unique new fragment IDs. `set_attr name=... value=...` is for arbitrary XML;
`set_style` updates actual fill/stroke/text fill, not a fake top-level color.

Audit `changes`, `touched_ids`, `unchanged_structure_ids`, input/output hashes
and export backend. Validation the edited IR against the edited SVG, **not the
stale original IR**. No XML equality assertion certifies scientific correctness.

## Export independently when necessary

```bash
python3 "$S/exportkit.py" --svg edited.svg --stem edited --dpi 300 \
  --fallback-ir edited.resolved.json --report export_report.json
```

Real PNG/PDF signatures are checked. If no SVG backend exists but resolved IR is
available, the fallback preserves shape, ports, routes, markers and legends only
when the actual visible SVG still matches the canonical IR rendering. Arbitrary
`add_svg`/foreign geometry makes IR-only fallback incomplete/unsupported rather
than silently dropping that geometry; use a real SVG backend. It is a real
preview backend, not proof of an identical editor appearance.
