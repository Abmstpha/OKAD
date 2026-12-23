"""Build the structural skeleton: a small graph whose edges are evidenced in code.

Files are ranked, not dumped. Only screens, routes, key modules, tables and outside
services become nodes. An edge that passes through other files is drawn end to end.
"""

from __future__ import annotations

import json
import posixpath
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from okad.deps import C_EXT, FileFacts, reverse, scan
from okad.model import LAYERS, Edge, EdgeKind, Node, StoryGraph

LIMITS = {"screen": 12, "route": 16, "module": 12, "service": 16, "store": 6, "entity": 12, "external": 10}
MAX_HOPS = 4
MAX_LINKS = 8

_COMPONENT_EXT = (".tsx", ".jsx", ".vue", ".svelte")
_WEB_EXT = (*_COMPONENT_EXT, ".ts", ".js")
_SERVICE_WORDS = set(["service", "services", "controller", "handler", "usecase", "interactor", "manager", "provider", "engine", "worker", "job", "agent"])
_STORE_WORDS = set(["repository", "repositories", "repo", "dao", "model", "models", "db", "database", "schema", "entity", "entities"])
_PLUMBING = set(
    ["types", "type", "utils", "util", "constants", "config", "cn", "helpers", "helper", "logger", "log", "i18n", "theme", "icons", "index", "styles", "env", "version", "setup", "settings"]
)
_ASIDE = re.compile(
    r"(?:^|/)(?:\w+_)?(?:tests?|examples?|bench(?:es|marks?)?|demos?|samples?|tutorials?|extern|external)/"
    r"|(?:^|/)test_[^/]*$|[_-](?:test|example|bench|benchmark|demo)\.\w+$|(?:^|/)(?-i:Test[A-Z])[^/]*$",
    re.IGNORECASE,
)
_PRIVATE_DIRS = {"detail", "details", "internal", "impl"}
_TOOLING_DIRS = {"scripts", "script", "tools", "tooling", "bin", "ops", "devtools"}
_UI_DIRS = {"components", "ui", "hooks", "styles", "icons", "assets", "i18n", "locales"}


@dataclass
class _Item:
    """One screen or route before grouping."""

    path: str
    files: list[str]
    methods: list[str]


def extract_skeleton(root: Path, detect: dict[str, Any]) -> StoryGraph:
    root = root.resolve()
    facts, tables = scan(root, detect)
    screens, routes = _entry_points(facts)
    nodes: list[Node] = []
    owners: dict[str, list[str]] = defaultdict(list)  # file -> node ids it implements
    files_of: dict[str, list[str]] = {}
    paths_of: dict[str, list[str]] = {}

    def add(node: Node, files: Iterable[str] = ()) -> None:
        nodes.append(node)
        files_of[node.id] = list(files)
        for f in files_of[node.id]:
            owners[f].append(node.id)

    for kind, layer, items in (("screen", "experience", screens), ("route", "interface", routes)):
        for prefix, group in _group_paths(items, LIMITS[kind]):
            node = _entry_node(kind, layer, prefix, group)
            add(node, dict.fromkeys(f for it in group for f in it.files))
            paths_of[node.id] = [it.path for it in group]

    entry_files = {f.split("#")[0] for it in (*screens, *routes) for f in it.files}
    is_app = bool(screens) or any(it.methods != ["CLI"] for it in routes)
    modules = [] if is_app else [rel for rel in _public_modules(facts) if rel not in entry_files]
    fill = not entry_files
    for rel in modules[: LIMITS["module"]]:
        files = [f for f in (rel, facts[rel].source) if f]
        add(Node(f"module:{rel}", _module_label(rel), "module", "interface", source=rel), files)
        entry_files.update(files)
    services, stores = _modules(facts, entry_files, has_tables=bool(tables), fill=fill)
    for kind, layer, picked in (("service", "application", services), ("store", "data", stores)):
        for rel in picked[: LIMITS[kind]]:
            label = _module_label(rel)
            add(Node(f"{kind}:{rel}", label, kind, layer, source=rel), [rel])  # type: ignore[arg-type]

    links = _links(facts, tables, files_of, owners, paths_of)
    table_nodes, external_nodes, edges = _edges(links, nodes)
    nodes += table_nodes + external_nodes
    _tell_apart(nodes)

    counts = {"routes": len(routes), "screens": len(screens), "modules": len(modules), "services": len(services),
              "tables": len(set(tables.values())), "stores": len(stores)}  # fmt: skip
    return StoryGraph(
        system_name=root.name,
        summary=", ".join([*(f"{v} {k}" for k, v in counts.items() if v), f"{len(edges)} links found in code."]),
        nodes=nodes,
        edges=edges,
        meta={"phase": "skeleton", **counts, "files": {f: sorted(x.imports) for f, x in facts.items() if "#" not in f}},
    )


# ── Finding nodes ────────────────────────────────────────────────────────────


def _entry_points(facts: dict[str, FileFacts]) -> tuple[list[_Item], list[_Item]]:
    screens: dict[str, _Item] = {}
    routes: dict[str, _Item] = {}

    def put(into: dict[str, _Item], path: str, rel: str, methods: Iterable[str]) -> None:
        item = into.setdefault(path, _Item(path, [], []))
        item.files += [rel] * (rel not in item.files)
        item.methods += [m for m in methods if m not in item.methods]

    for rel, f in facts.items():
        if f"{rel}#0" in facts:
            continue  # its routes are listed one by one
        if found := _file_route(rel):
            kind, path = found
            put(screens if kind == "screen" else routes, path, rel, f.methods if kind == "route" else ())
        for method, path in f.routes:
            if method == "CLI" and _ASIDE.search(rel):
                continue
            put(routes, path if method != "CLI" else f"/cli{path}", rel, [method])
    return list(screens.values()), list(routes.values())


def _file_route(rel: str) -> tuple[str, str] | None:
    """Framework file conventions: Next, Nuxt, SvelteKit, Remix, plain pages/ folders."""
    base, ext = posixpath.splitext(rel)
    if ext not in _WEB_EXT:
        return None
    *dirs, stem = base.split("/")
    if "app" in dirs and stem in ("page", "route"):
        return ("screen" if stem == "page" else "route"), _clean_route(dirs[dirs.index("app") + 1 :])
    if "routes" in dirs and stem in ("+page", "+server"):
        return ("screen" if stem == "+page" else "route"), _clean_route(dirs[dirs.index("routes") + 1 :])
    if "server" in dirs and "api" in dirs and dirs.index("api") == dirs.index("server") + 1:
        return "route", _clean_route([*dirs[dirs.index("api") :], stem])
    for folder in ("pages", "routes", "screens", "views"):
        if folder not in dirs or _UI_DIRS & set(dirs[dirs.index(folder) :]) or stem.startswith("_"):
            continue
        tail = [*dirs[dirs.index(folder) + 1 :], stem]
        if folder == "pages" and tail[0] == "api":
            return "route", _clean_route(tail)
        if ext in _COMPONENT_EXT:
            return "screen", _clean_route(tail)
    return None


def _clean_route(segments: list[str]) -> str:
    kept = [s for s in segments if s != "index" and not s.startswith(("(", "@"))]
    return "/" + "/".join(re.sub(r"^\[+(?:\.\.\.)?(.+?)\]+$", r":\1", s) for s in kept)


def _public_modules(facts: dict[str, FileFacts]) -> list[str]:
    """What the outermost packages show their users, most used first."""
    fronts = {posixpath.dirname(rel) for rel, f in facts.items() if f.public - {rel}}
    public: set[str] = set()
    for rel, f in facts.items():
        if rel in f.public or not any(posixpath.dirname(rel).startswith(f"{front}/") for front in fronts):
            public |= f.public
    users = reverse({rel: f.imports for rel, f in facts.items()})
    hidden = _UI_DIRS | _PRIVATE_DIRS
    kept = [rel for rel in public if rel in facts and not _ASIDE.search(rel) and not hidden & set(rel.split("/"))]
    return sorted(kept, key=lambda rel: (-len(users.get(rel, ())), rel))


def _group_paths(items: list[_Item], limit: int) -> list[tuple[str, list[_Item]]]:
    """Split paths by prefix, biggest group first, until `limit` groups cover everything."""
    if len(items) <= limit:
        return [(it.path, [it]) for it in sorted(items, key=lambda i: i.path)]
    done: list[tuple[str, list[_Item]]] = []
    open_groups: list[tuple[tuple[str, ...], list[_Item]]] = [((), items)]
    while open_groups:
        open_groups.sort(key=lambda g: len(g[1]))
        prefix, members = open_groups.pop()
        children: dict[tuple[str, ...], list[_Item]] = defaultdict(list)
        for it in members:
            children[tuple(it.path.strip("/").split("/")[: len(prefix) + 1])].append(it)
        room = limit - len(done) - len(open_groups)
        if len(members) == 1:
            done.append((members[0].path, members))
        elif children.keys() == {prefix} or (room < 3 and len(children) > room):
            done.append(("/" + "/".join((*prefix, "*")), members))
        else:
            ranked = sorted(children.items(), key=lambda c: (-len(c[1]), c[0]))
            if len(ranked) > room:
                rest = [it for _, group in ranked[room - 1 :] for it in group]
                done.append(("/" + "/".join((*prefix, "*")), rest))
                ranked = ranked[: room - 1]
            open_groups += ranked
    return sorted(done, key=lambda g: g[0])


def _entry_node(kind: str, layer: str, prefix: str, group: list[_Item]) -> Node:
    methods = list(dict.fromkeys(m for it in group for m in it.methods if m not in ("ANY", "ALL")))
    single = len(group) == 1
    if prefix.startswith("/cli/"):
        prefix = prefix[4:]
        label = f"{prefix[1:]} command"
    elif kind == "screen":
        label = _humanize(re.sub(r"/[:*][^/]*", "", prefix).rsplit("/", 1)[-1])
        if not single:
            label = f"{'Other' if prefix == '/*' else label} ({len(group)} screens)"
    else:
        label = f"{','.join(methods)} {prefix}".strip() if single else f"{prefix} ({len(group)} routes)"
    nid = f"{kind}:{','.join(methods)}:{prefix}" if single and methods else f"{kind}:{prefix}"
    meta: dict[str, Any] = {"path": prefix}
    if methods:
        meta["method"] = ",".join(methods)
    if not single:
        meta["count"] = len(group)
        # The map draws one box, and `okad explain` can still name what is inside it.
        meta["paths"] = [" ".join(filter(None, (",".join(it.methods), it.path))) for it in sorted(group, key=lambda i: i.path)]
    return Node(nid, label, kind, layer, source=group[0].files[0].split("#")[0], meta=meta)  # type: ignore[arg-type]


def _modules(
    facts: dict[str, FileFacts], entry: set[str], *, has_tables: bool, fill: bool
) -> tuple[list[str], list[str]]:
    """Rank the remaining files: how many files use them, what they reach, what they are called."""
    users = reverse({f: x.imports for f, x in facts.items()})
    entry_users = reverse({f: x.imports for f, x in facts.items() if f.split("#")[0] in entry})
    services: list[tuple[float, str]] = []
    stores: list[tuple[float, str]] = []
    others: list[tuple[float, str]] = []
    # What the screens and routes reach. A database helper that only tooling uses is not a store of the app.
    reached: set[str] = set()
    queue = [f for f in facts if f.split("#")[0] in entry]
    while queue:
        new = [t for t in facts[queue.pop()].imports if t in facts and t not in reached]
        reached.update(new)
        queue += new
    for rel, f in facts.items():
        base, ext = posixpath.splitext(rel)
        *dirs, stem = base.split("/")
        words = set(_words(stem))
        if rel.split("#")[0] in entry or not f.has_logic or ext in _COMPONENT_EXT or (ext not in C_EXT and _UI_DIRS & set(dirs)):
            continue
        fan_in = len(users.get(rel, ()))
        near = words | set(_words(dirs[-1] if dirs else ""))
        score = min(fan_in, 8) + 2 * min(len(entry_users.get(rel, ())), 20) + 3 * len(f.services) + min(len(f.imports), 5)
        if near & _STORE_WORDS:
            # Files that only declare tables are covered by the table nodes.
            if (not (has_tables and f.defines) or f.services) and not (reached and rel not in reached and _TOOLING_DIRS & set(dirs)):
                stores.append((score, rel))
        elif near & _SERVICE_WORDS:
            services.append((score + 8, rel))
        elif fan_in >= 2 and not words & _PLUMBING:
            services.append((score, rel))
        else:
            others.append((score, rel))
    if fill and len(services) + len(stores) < 5:
        services += others  # a project this small is easiest to read file by file

    def ranked(found: list[tuple[float, str]]) -> list[str]:
        return [rel for _, rel in sorted(found, key=lambda s: (-s[0], s[1]))]

    return ranked(services), ranked(stores)


# ── Finding edges ────────────────────────────────────────────────────────────

_Link = tuple[str, str, str]  # source id, target id, edge kind


def _links(
    facts: dict[str, FileFacts],
    tables: dict[str, str],
    files_of: dict[str, list[str]],
    owners: dict[str, list[str]],
    paths_of: dict[str, list[str]],
) -> dict[_Link, tuple[int, int]]:
    """Walk imports out from every node. Value is (fewest hops, how many files agree)."""
    route_match = _PathIndex({n: p for n, p in paths_of.items() if n.startswith("route:")})
    screen_match = _PathIndex({n: p for n, p in paths_of.items() if n.startswith("screen:")})
    declared = {f: {tables[t.lower()] for t in x.defines if t.lower() in tables} for f, x in facts.items() if x.defines}
    found: dict[_Link, tuple[int, int]] = {}

    def based(call: str, rel: str) -> list[str]:
        """The route behind a path that a client completes with its base, when only one fits.

        The base must come from this file or one it imports: another client may talk to another site.
        """
        near = {rel.split("#")[0], *facts[rel].imports}
        near |= {target for f in near if f in facts for target, _ in facts[f].reexports}
        bases = {base for f in near if f in facts for base in facts[f].bases}
        fits = {target for base in bases for target in route_match.find(base + call)}
        return list(fits) if len(fits) == 1 else []

    def link(source: str, target: str, kind: str, hops: int) -> None:
        if source != target:
            best, seen = found.get((source, target, kind), (hops, 0))
            found[source, target, kind] = (min(best, hops), seen + 1)

    for nid, files in files_of.items():
        own = set(files)
        for start in files:
            seen, layer = {start}, [start]
            for hops in range(MAX_HOPS + 1):
                following: list[str] = []
                for rel in layer:
                    f = facts[rel]
                    for call in f.calls:
                        for target in route_match.find(call) or (based(call, rel) if call in f.client_calls else ()):
                            link(nid, target, "calls", hops)
                    if nid.startswith("screen:"):
                        for path in f.navigates:
                            for target in screen_match.find(path):
                                link(nid, target, "navigates", hops)
                    for name in f.services:
                        link(nid, f"external:{name}", "calls", hops)
                    for name, write in f.table_refs:
                        if name in tables:
                            link(nid, f"table:{tables[name]}", "writes" if write else "reads", hops)
                    for target in f.imports:
                        if target in seen or target not in facts:
                            continue
                        seen.add(target)
                        # Stop at the next node: it carries its own edges from there on.
                        if target in owners and target not in own:
                            for owner in owners[target][:1]:
                                link(nid, owner, "depends_on", hops)
                        elif len(names := declared.get(target, ())) in range(1, 4):
                            for name in names:
                                link(nid, f"table:{name}", "depends_on", hops)
                        else:
                            following.append(target)
                layer = following
    return found


class _PathIndex:
    """Match a URL used in code to the node that serves it."""

    def __init__(self, paths_of: dict[str, list[str]]) -> None:
        self.by_size: dict[int, list[tuple[list[str], str]]] = defaultdict(list)
        for nid, paths in paths_of.items():
            for path in paths:
                segments = path.strip("/").split("/")
                self.by_size[len(segments)].append((segments, nid))
        self.cache: dict[str, list[str]] = {}

    def find(self, path: str) -> list[str]:
        if path not in self.cache:
            want = path.strip("/").split("/")
            scored = [
                (sum(a == b for a, b in zip(want, have, strict=True)), nid)
                for have, nid in self.by_size.get(len(want), [])
                if all(a == b or b[:1] in (":", "{", "<", "*") for a, b in zip(want, have, strict=True))
            ]
            self.cache[path] = [max(scored)[1]] if scored else []
        return self.cache[path]


def _edges(links: dict[_Link, tuple[int, int]], nodes: list[Node]) -> tuple[list[Node], list[Node], list[Edge]]:
    """Keep the most used tables and services, then the closest links of every node."""
    kept = {n.id for n in nodes}
    made: dict[str, list[Node]] = {"table": [], "external": []}
    for prefix, kind, layer, limit in (
        ("table", "entity", "data", LIMITS["entity"]),
        ("external", "external", "infra", LIMITS["external"]),
    ):
        uses = Counter(t for _, t, _ in links if t.startswith(prefix + ":"))
        for nid, _ in sorted(uses.items(), key=lambda u: (-u[1], u[0]))[:limit]:
            made[prefix].append(Node(nid, nid.split(":", 1)[1], kind, layer))  # type: ignore[arg-type]
            kept.add(nid)

    # One edge per pair: a write says more than a read, and a read more than an import.
    # A distant target that a third of the map reaches says nothing about any one node.
    crowd = Counter(t for (_, t, _), (hops, _) in links.items() if hops)
    common = {t for t, n in crowd.items() if n > max(5, len(nodes) // 3)}
    strength: dict[str, int] = {"writes": 0, "reads": 1, "calls": 2, "navigates": 3, "depends_on": 4}
    best: dict[tuple[str, str], tuple[str, int, int]] = {}
    for (source, target, kind), (hops, seen) in links.items():
        if source not in kept or target not in kept or (hops and target in common):
            continue
        old = best.get((source, target))
        if old is None or strength[kind] < strength[old[0]]:
            best[source, target] = (kind, hops, seen)

    by_source: dict[str, list[tuple[int, int, int, str, str]]] = defaultdict(list)
    for (source, target), (kind, hops, seen) in best.items():
        by_source[source].append((hops, strength[kind], -seen, target, kind))
    edges = []
    for source, found in by_source.items():
        for hops, _, _, target, kind in sorted(found)[:MAX_LINKS]:
            confidence = "extracted" if hops == 0 else "inferred"
            edges.append(Edge(f"{source}>{target}", source, target, _edge_kind(kind), confidence=confidence))  # type: ignore[arg-type]
    return made["table"], made["external"], edges


def _edge_kind(kind: str) -> EdgeKind:
    return kind  # type: ignore[return-value]


# ── Output for the host model ────────────────────────────────────────────────


def skeleton_brief(graph: StoryGraph) -> str:
    """The whole skeleton in as few tokens as possible: one line per node, links inline."""
    number = {n.id: i for i, n in enumerate(graph.nodes, 1)}
    mark = {"writes": "w", "reads": "r"}
    out: dict[str, list[str]] = defaultdict(list)
    for e in graph.edges:
        far = "~" if e.confidence == "inferred" else ""
        out[e.source].append(f"{number[e.target]}{mark.get(e.kind, '')}{far}")
    lines = [
        f"# {graph.system_name}: {graph.summary}",
        "`number id @file > linked numbers`; r/w = reads/writes, ~ = through other files, xN = N grouped. Reuse the ids.",
    ]
    for layer in (x["id"] for x in LAYERS):
        items = [n for n in graph.nodes if n.layer == layer]
        if items:
            lines.append(f"\n## {layer}")
        for n in items:
            count = f" x{n.meta['count']}" if "count" in n.meta else ""
            source = f" @{n.source}" if n.source and n.source not in n.id else ""
            links = " > " + " ".join(out[n.id]) if out[n.id] else ""
            lines.append(f"{number[n.id]} {n.id}{count}{source}{links}")
    return "\n".join(lines) + "\n"


def write_skeleton(graph: StoryGraph, out_dir: Path) -> None:
    """Write skeleton.json, skeleton.md for the model, and deps.json for `okad deps`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files = graph.meta.pop("files", {})
    (out_dir / "deps.json").write_text(json.dumps(files, separators=(",", ":")), encoding="utf-8")
    (out_dir / "skeleton.json").write_text(json.dumps(graph.to_dict(), separators=(",", ":")), encoding="utf-8")
    (out_dir / "skeleton.md").write_text(skeleton_brief(graph), encoding="utf-8")


# ── Names ────────────────────────────────────────────────────────────────────


def _words(value: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", value)]


def _module_label(rel: str) -> str:
    base = posixpath.splitext(rel)[0]
    *dirs, stem = base.split("/")
    if stem in ("index", "__init__", "main", "mod") and dirs:
        stem = dirs[-1]
    return _humanize(stem)


def _tell_apart(nodes: list[Node]) -> None:
    """Two parts called "Db" become "Db (apps/web)" and "Db (packages/data)"."""
    repeated = {label for label, n in Counter(n.label for n in nodes).items() if n > 1}
    for n in nodes:
        if n.label in repeated and n.source and "/" in n.source:
            n.label += f" ({'/'.join(n.source.split('/')[:-1][:2])})"


def _humanize(value: str) -> str:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", re.sub(r"[-_./+$]+", " ", value)).strip()
    return text[:1].upper() + text[1:] if text else "Home"
