# Design

## Pipeline

```text
 codebase
    │
    ▼
 detect  ──►  corpus summary (code/docs counts)
    │
    ▼
 skeleton ──►  capped structural seeds (routes, screens, services, stores)
    │
    ▼
 story draft (host LLM via /okad skill)
    │         journeys · requests · data_flows · role-labeled nodes
    ▼
 finalize ──►  merge + elegance cap
    │
    ├── story.json
    ├── story.html
    └── STORY_REPORT.md
```

## Core types

Defined in `src/okad/model.py`:

| Type | Role |
|------|------|
| `Node` | A thing with `kind`, `layer`, human `label`, optional `source` |
| `Edge` | Story-significant relation + `confidence` |
| `Journey` | Ordered UX steps |
| `RequestPath` | Method + route + ordered internal steps |
| `DataFlow` | Origin → through → destination (+ optional shape) |
| `StoryGraph` | The whole map |

### Node kinds

`journey | screen | action | route | handler | module | service | store | entity | external | layer | system`

### Edge kinds

`navigates | triggers | calls | reads | writes | transforms | returns | contains | depends_on`

### Layers

`experience | interface | application | data | infra`

## Caps (non-negotiable)

| Stage | Cap | Why |
|-------|-----|-----|
| Skeleton | 12 screens, 16 routes, 12 public modules, 16 services, 18 data, 10 outside | Most connected parts win; routes and screens are grouped, not cut |
| Links per skeleton node | 8 | Closest and strongest first |
| Final story nodes | ~60 | Viz stays readable |
| Journeys | aim 3–7 | Narrative focus |
| Request paths | aim 5–15 | Cover the real API surface |
| Data flows | aim 3–8 | Show movement, not schema dump |

Priority when capping: everything the story authored or references stays, then skeleton nodes by number of links.

## Confidence

| Value | Meaning |
|-------|---------|
| `extracted` | Read directly in the file (import, URL, SQL, route decorator, …) |
| `inferred` | Reached through other files, or suggested by the model |
| `ambiguous` | Plausible but unsure — still useful, marked honestly |

## How links are found

`deps.py` reads each file as text and records its imports, routes, URLs, table names and SDKs.
`extract.py` picks the nodes, then walks imports outward from each one and stops at the next node,
so a link that passes through helper files is drawn end to end.

- **Shared route files** are split into statements, so each route only gets what its handler uses.
- **Index files** that re-export are looked through to the file that defines the name.
- **Common distant targets** (reached by a third of the map) are left out: they say nothing about one node.
- **Libraries and tools** have no screens or HTTP routes, so the map starts at their commands and public modules
  (`module`): headers under `include/`, what `lib.rs` makes public, and what a package's `__init__.py` or index file
  re-exports. Programs in tests, examples, benchmarks and vendored code are not listed as commands.

This is pattern matching, not a compiler. Dynamic imports, dependency injection and URLs built at
runtime can be missed. The model can add those as `inferred`.

## Viz views

`story.html` ships its own deterministic layout with **zero libraries** and no network access.
Nodes are HTML cards; links are one SVG overlay. Each link starts at a knot and ends in an arrow,
its colour is the kind of link, and dashes always mean "inferred".

1. **System** — one column per layer, read left to right, or the part of it one journey uses
2. **Journeys / Requests / Data flow** — numbered steps across layer bands
3. **Agents** — system, orchestrators, subagents, their order and tools

Empty views are hidden. Views have their own links: `story.html#architecture/j-<id>`, `#requests/…`.

## Extension points

- `deps.py` — add languages, frameworks and services  
- `extract.py` — change what becomes a node, **without** removing caps  
- `viz.py` — new view tabs, keep self-contained HTML  
- `skill/SKILL.md` — improve agent authoring instructions  
- `merge.py` — validation / normalization of drafts  

See also [schema.md](schema.md).
