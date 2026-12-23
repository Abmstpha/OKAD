"""Say what changed between two story maps, in as few lines as possible."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from okad.merge import source_file
from okad.model import Node, StoryGraph

MAX_LINES = 40

_Story = tuple[str, str, list[str]]  # id, name, steps
_Name = Callable[[str], str]


def story_diff(old: StoryGraph, new: StoryGraph) -> str:
    """Parts, links and stories that were added (+), removed (-) or changed (~)."""
    same = _same_parts(old, new)
    labels = {n.id: n.label for n in (*old.nodes, *new.nodes)}

    def name(node_id: str) -> str:
        return labels.get(node_id, node_id)

    sections = {"parts": _parts(old, new, same), "links": _links(old, new, same, name)}
    before, after = _stories(old), _stories(new)
    for title in after:
        arrow = ", " if title == "agents" else " > "
        sections[title] = _changed_stories(before[title], after[title], same, name, arrow)

    lines: list[str] = []
    for title, found in sections.items():
        if found:
            lines += [f"{title} ({len(found)})", *(f"  {line}" for line in found[:MAX_LINES])]
        if len(found) > MAX_LINES:
            lines.append(f"  … {len(found) - MAX_LINES} more")
    return "\n".join(lines) or "No change."


def _same_parts(old: StoryGraph, new: StoryGraph) -> dict[str, str]:
    """Old node id -> new node id. A part whose id changed is found by its file and layer."""
    ids = {n.id for n in new.nodes}
    same = {n.id: n.id for n in old.nodes if n.id in ids}

    def unmatched(graph: StoryGraph) -> dict[tuple[str, str], list[str]]:
        places: dict[tuple[str, str], list[str]] = defaultdict(list)
        for n in graph.nodes:
            if n.source and n.id not in same:
                places[source_file(n.source), n.layer].append(n.id)
        return places

    after = unmatched(new)
    moved = {place: (found, after.get(place, [])) for place, found in unmatched(old).items()}
    return same | {a[0]: b[0] for a, b in moved.values() if len(a) == len(b) == 1}


def _parts(old: StoryGraph, new: StoryGraph, same: dict[str, str]) -> list[str]:
    def describe(n: Node) -> str:
        return f"{n.label} ({n.kind})" + (f" @{n.source}" if n.source else "")

    kept, after = set(same.values()), new.node_map()
    lines = [f"+ {describe(n)}" for n in new.nodes if n.id not in kept]
    lines += [f"- {describe(n)}" for n in old.nodes if n.id not in same]
    for n in (n for n in old.nodes if n.id in same):
        now = after[same[n.id]]
        was = [a for a, b in ((n.label, now.label), (n.kind, now.kind), (n.layer, now.layer)) if a != b]
        if was:
            lines.append(f"~ {describe(now)}, was {', '.join(was)}")
    return lines


def _links(old: StoryGraph, new: StoryGraph, same: dict[str, str], name: _Name) -> list[str]:
    """The links of a removed part go with it, so they are not listed."""

    def kinds(graph: StoryGraph, ids: dict[str, str]) -> dict[tuple[str, str], str]:
        found: dict[tuple[str, str], set[str]] = defaultdict(set)
        for e in graph.edges:
            if e.source in ids and e.target in ids and e.kind != "contains":
                found[ids[e.source], ids[e.target]].add(e.kind)
        return {pair: "/".join(sorted(k)) for pair, k in found.items()}

    before, after = kinds(old, same), kinds(new, {n.id: n.id for n in new.nodes})
    lines = [f"+ {name(a)} -{kind}-> {name(b)}" for (a, b), kind in after.items() if (a, b) not in before]
    lines += [f"- {name(a)} -{kind}-> {name(b)}" for (a, b), kind in before.items() if (a, b) not in after]
    changed = ((pair, after[pair], was) for pair, was in before.items() if after.get(pair, was) != was)
    return lines + [f"~ {name(a)} -{now}-> {name(b)}, was {was}" for (a, b), now, was in changed]


def _stories(graph: StoryGraph) -> dict[str, list[_Story]]:
    return {
        "journeys": [(j.id, j.name, [s.node_id for s in j.steps]) for j in graph.journeys],
        "requests": [(f"{r.method} {r.route}", f"{r.method} {r.route}", r.steps) for r in graph.requests],
        "data flows": [
            (d.id, d.name, [x for x in (d.origin, *d.through, d.destination) if x]) for d in graph.data_flows
        ],
        "agents": [(a.id, a.name, [t.name for t in a.tools]) for a in graph.agents],
    }


def _changed_stories(
    before: list[_Story], after: list[_Story], same: dict[str, str], name: _Name, arrow: str
) -> list[str]:
    """Stories are paired by id, then by name, since a new `/okad` run may pick other ids."""

    def chain(steps: list[str]) -> str:
        return arrow.join(map(name, steps)) or "none"

    ids = {story_id for story_id, _, _ in after}
    known = {title: story_id for story_id, title, _ in before if story_id not in ids}
    left = {story_id: (title, [same.get(s, s) for s in steps]) for story_id, title, steps in before}
    lines = []
    for story_id, title, steps in after:
        _, was = left.pop(story_id, None) or left.pop(known.get(title, ""), None) or (title, None)
        if was is None:
            lines.append(f"+ {title}: {chain(steps)}")
        elif was != steps:
            lines.append(f"~ {title}: {chain(steps)}, was {chain(was)}")
    return lines + [f"- {title}: {chain(steps)}" for title, steps in left.values()]
