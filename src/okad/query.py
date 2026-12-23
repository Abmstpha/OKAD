"""Answer questions from a story graph in as few tokens as possible."""

from __future__ import annotations

import json
import re
from collections import defaultdict, deque
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path

from okad.deps import reach, reverse
from okad.model import Edge, Node, StoryGraph

_STOP = set(["a", "an", "and", "are", "do", "does", "for", "from", "how", "in", "into", "is", "it", "of", "on", "or", "the", "this", "to", "what", "when", "where", "which", "who", "why", "with", "work", "works"])


def query(question: str, graph: StoryGraph, budget: int = 600) -> str:
    """Best matching stories and nodes with their direct links, cut to `budget` tokens."""
    words = _words(question)
    names = _names(graph)
    lines: list[str] = []

    stories = [(_score(words, name, text), line) for name, text, line in _stories(graph, names)]
    lines += [line for score, line in sorted(stories, key=lambda s: -s[0])[:3] if score]

    scored = [(_score(words, n.label, f"{n.id} {n.summary} {n.source or ''} {' '.join(_held(n))}"), n) for n in graph.nodes if n.kind != "layer"]
    top = [n for score, n in sorted(scored, key=lambda s: (-s[0], s[1].id))[:5] if score]
    links = _links(graph)
    lines += [_describe(n, links, names) for n in top]
    if not lines:
        return "No match in the map. Try `okad deps <file>` or other words."
    return _trim(lines, budget)


def path_between(a: str, b: str, graph: StoryGraph) -> str:
    """Shortest chain of links from one node to another."""
    source, target = _resolve(graph, a), _resolve(graph, b)
    if source is None or target is None:
        return f"Not in the map: {a if source is None else b}"
    links = _links(graph)
    for forward_only in (True, False):
        came: dict[str, tuple[str, str]] = {}
        queue = deque([source.id])
        while queue and target.id not in came:
            here = queue.popleft()
            for other, kind, forward in links[here]:
                if other != source.id and other not in came and (forward or not forward_only):
                    came[other] = (here, f"-{kind}->" if forward else f"<-{kind}-")
                    queue.append(other)
        if target.id in came or source.id == target.id:
            names, parts, here = _names(graph), [], target.id
            while here != source.id:
                previous, arrow = came[here]
                parts += [names[here], arrow]
                here = previous
            return " ".join(reversed([*parts, names[source.id]]))
    return f"No path between {source.label} and {target.label}."


def explain(name: str, graph: StoryGraph) -> str:
    """One node or story, with everything it touches."""
    names = _names(graph)
    if node := _resolve(graph, name):
        inside = [j.name for j in graph.journeys if any(s.node_id == node.id for s in j.steps)]
        text = _describe(node, _links(graph), names, limit=20, whole=True)
        return text + (f"\n  in journeys: {', '.join(inside)}" if inside else "")
    for title, _, line in _stories(graph, names):
        if name.lower() in title.lower():
            return line
    return f"Nothing named like {name!r} in the map."


def file_deps(target: str, deps_path: Path) -> str:
    """What a file imports, what imports it, and how far a change to it reaches."""
    imports: dict[str, list[str]] = json.loads(deps_path.read_text(encoding="utf-8"))
    users = reverse(imports)
    known = sorted({*imports, *users})
    wanted = target.removeprefix("./")
    hits = [wanted] if wanted in known else [f for f in known if wanted.lower() in f.lower()]
    if len(hits) != 1:
        return "\n".join([f"{len(hits)} files match {target!r}" + (":" if hits else "."), *hits[:15]])
    file = hits[0]
    affected = reach(file, users)
    lines = [file]
    for title, files in (("imports", imports.get(file, [])), ("used by", sorted(users.get(file, ())))):
        listed = ", ".join(files[:25]) + (" …" if len(files) > 25 else "")
        lines.append(f"{title} ({len(files)}): {listed}" if files else f"{title}: none")
    lines.append(f"a change here can affect {len(affected)} files")
    return "\n".join(lines)


def _names(graph: StoryGraph) -> dict[str, str]:
    return defaultdict(str, {n.id: n.label for n in graph.nodes})


def _links(graph: StoryGraph) -> dict[str, list[tuple[str, str, bool]]]:
    """node id -> [(other id, kind, is outgoing)], including the steps of authored stories."""
    ids = {n.id for n in graph.nodes}
    pairs: dict[tuple[str, str], str] = {}
    e: Edge
    for e in graph.edges:
        if e.kind != "contains":
            pairs.setdefault((e.source, e.target), e.kind)
    chains = [[s.node_id for s in j.steps] for j in graph.journeys]
    chains += [r.steps for r in graph.requests]
    chains += [[d.origin, *d.through, d.destination] for d in graph.data_flows]
    for chain in chains:
        for a, b in pairwise(chain):
            if a != b and (b, a) not in pairs:
                pairs.setdefault((a, b), "then")
    links: dict[str, list[tuple[str, str, bool]]] = defaultdict(list)
    for (a, b), kind in pairs.items():
        if a in ids and b in ids:
            links[a].append((b, kind, True))
            links[b].append((a, kind, False))
    return links


def _stories(graph: StoryGraph, names: dict[str, str]) -> Iterator[tuple[str, str, str]]:
    """(title, searchable text, one-line rendering) for journeys, requests, flows and agents."""

    def chain(ids: list[str]) -> str:
        return " > ".join(names[i] or i for i in ids)

    for j in graph.journeys:
        steps = chain([s.node_id for s in j.steps])
        yield j.name, f"{j.summary} {steps}", f"journey {j.name}: {j.summary} | {steps}"
    for r in graph.requests:
        steps = chain(r.steps)
        yield r.name, f"{r.route} {r.summary} {steps}", f"request {r.method} {r.route} ({r.name}): {r.summary} | {steps}"
    for d in graph.data_flows:
        steps = chain([x for x in (d.origin, *d.through, d.destination) if x])
        yield d.name, f"{d.summary} {steps}", f"data {d.name}: {d.summary} | {steps}"
    for a in graph.agents:
        tools = ", ".join(t.name for t in a.tools)
        text = f"{a.role} {a.summary} {tools}"
        yield a.name, text, f"agent {a.name}: {a.summary or a.role}" + (f" | tools: {tools}" if tools else "")


def _describe(
    n: Node, links: dict[str, list[tuple[str, str, bool]]], names: dict[str, str], limit: int = 8, *, whole: bool = False
) -> str:
    source = f" @{n.source}" if n.source else ""
    lines = [f"{n.label} ({n.kind}){source}" + (f": {n.summary}" if n.summary else "")]
    if held := _held(n):
        cut = len(held) if whole else limit
        lines.append(f"  holds: {', '.join(held[:cut])}" + (f" +{len(held) - cut}" if len(held) > cut else ""))
    for title, outgoing in (("to", True), ("from", False)):
        found = [f"{names[other]} ({kind})" for other, kind, forward in links[n.id] if forward == outgoing]
        if found:
            more = f" +{len(found) - limit}" if len(found) > limit else ""
            lines.append(f"  {title}: {', '.join(found[:limit])}{more}")
    return "\n".join(lines)


def _held(n: Node) -> list[str]:
    """The routes or screens that a grouped node stands for."""
    return [str(p) for p in n.meta.get("paths") or ()]


def _resolve(graph: StoryGraph, needle: str) -> Node | None:
    low = needle.lower()
    nodes = [n for n in graph.nodes if n.kind != "layer"]
    tests = (
        lambda n: needle == n.id,
        lambda n: low == n.label.lower(),
        lambda n: any(low == held.lower().split()[-1] for held in _held(n)),
        lambda n: low in n.label.lower(),
        lambda n: low in n.id.lower(),
    )
    return next((n for test in tests for n in nodes if test(n)), None)


def _words(text: str) -> set[str]:
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    found = {w for w in re.findall(r"[^\W_]+", spaced.lower()) if w not in _STOP and len(w) > 1}
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in found}


def _score(words: set[str], title: str, text: str) -> int:
    return 3 * len(words & _words(title)) + len(words & _words(text))


def _trim(lines: list[str], budget: int) -> str:
    """Keep whole entries while they fit; about four characters make a token."""
    kept: list[str] = []
    room = budget * 4
    for line in lines:
        if kept and len(line) > room:
            kept.append(f"… {len(lines) - len(kept)} more, raise --budget to see them")
            break
        kept.append(line)
        room -= len(line)
    return "\n".join(kept)
