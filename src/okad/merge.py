"""Merge host-LLM story JSON into a validated StoryGraph."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import replace
from difflib import get_close_matches
from pathlib import Path
from typing import Any, get_args

from okad.model import (
    Agent,
    AgentRelation,
    AgentTool,
    Confidence,
    DataFlow,
    Edge,
    EdgeKind,
    Journey,
    JourneyStep,
    LayerId,
    Node,
    NodeKind,
    RequestPath,
    StoryGraph,
)


def load_story(path: Path) -> StoryGraph:
    data = json.loads(path.read_text(encoding="utf-8"))
    return StoryGraph.from_dict(data)


def save_story(graph: StoryGraph, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph.to_dict(), separators=(",", ":"), ensure_ascii=False), encoding="utf-8")


_NODE_KINDS = set(get_args(NodeKind))
_EDGE_KINDS = set(get_args(EdgeKind))
_LAYER_IDS = set(get_args(LayerId))
_CONFIDENCES = set(get_args(Confidence))


def _coerce(value: Any, allowed: set[str], default: str, warnings: list[str], what: str) -> str:
    """Validate an LLM-supplied enum value; close-match typos, else fall back."""
    v = str(value or "").strip().lower()
    if v in allowed:
        return v
    if v:
        close = get_close_matches(v, allowed, n=1, cutoff=0.75)
        if close:
            warnings.append(f"{what}: corrected {value!r} → {close[0]!r}")
            return close[0]
        warnings.append(f"{what}: unknown {value!r}, using {default!r}")
    return default


def merge_story(skeleton: StoryGraph, story: dict[str, Any]) -> StoryGraph:
    """Validate and merge LLM story output onto the structural skeleton."""
    nodes: dict[str, Node] = {}
    warnings: list[str] = []

    for raw in story.get("nodes") or []:
        nid = str(raw.get("id") or "").strip()
        if not nid:
            continue
        node = Node(
            id=nid,
            label=str(raw.get("label") or nid),
            kind=_coerce(raw.get("kind"), _NODE_KINDS, "service", warnings, f"node {nid} kind"),  # type: ignore[arg-type]
            layer=_coerce(raw.get("layer"), _LAYER_IDS, "application", warnings, f"node {nid} layer"),  # type: ignore[arg-type]
            summary=str(raw.get("summary") or ""),
            source=raw.get("source"),
            meta=dict(raw.get("meta") or {}),
        )
        nodes[nid] = node

    authored = set(nodes)
    edges = _add_skeleton(skeleton, nodes)

    for raw in story.get("edges") or []:
        src, tgt = raw.get("source"), raw.get("target")
        if not src or not tgt:
            continue
        eid = str(raw.get("id") or f"e:{src}->{tgt}:{raw.get('kind', 'calls')}")
        edges[eid] = Edge(
            id=eid,
            source=str(src),
            target=str(tgt),
            kind=_coerce(raw.get("kind"), _EDGE_KINDS, "calls", warnings, f"edge {eid} kind"),  # type: ignore[arg-type]
            label=str(raw.get("label") or ""),
            confidence=_coerce(raw.get("confidence"), _CONFIDENCES, "inferred", warnings, f"edge {eid} confidence"),  # type: ignore[arg-type]
            meta=dict(raw.get("meta") or {}),
        )

    journeys: list[Journey] = []
    for raw in story.get("journeys") or []:
        steps = [
            JourneyStep(node_id=str(s.get("node_id") or s), note=str(s.get("note") or ""))
            if isinstance(s, dict)
            else JourneyStep(node_id=str(s))
            for s in (raw.get("steps") or [])
        ]
        journeys.append(
            Journey(
                id=str(raw.get("id") or _slug(raw.get("name", "journey"))),
                name=str(raw.get("name") or "Journey"),
                summary=str(raw.get("summary") or ""),
                actor=str(raw.get("actor") or "user"),
                steps=steps,
            )
        )

    requests: list[RequestPath] = []
    for raw in story.get("requests") or []:
        requests.append(
            RequestPath(
                id=str(raw.get("id") or _slug(raw.get("name", "request"))),
                name=str(raw.get("name") or "Request"),
                method=str(raw.get("method") or "GET").upper(),
                route=str(raw.get("route") or "/"),
                summary=str(raw.get("summary") or ""),
                steps=[str(s) for s in (raw.get("steps") or [])],
                status=[str(s) for s in (raw.get("status") or [])],
            )
        )

    data_flows: list[DataFlow] = []
    for raw in story.get("data_flows") or []:
        data_flows.append(
            DataFlow(
                id=str(raw.get("id") or _slug(raw.get("name", "flow"))),
                name=str(raw.get("name") or "Data flow"),
                summary=str(raw.get("summary") or ""),
                origin=str(raw.get("origin") or ""),
                destination=str(raw.get("destination") or ""),
                through=[str(s) for s in (raw.get("through") or [])],
                shape=str(raw.get("shape") or ""),
            )
        )

    agents: list[Agent] = []
    for raw in story.get("agents", []) or []:
        tools: list[AgentTool] = []
        for t in raw.get("tools", []) or []:
            if isinstance(t, dict):
                tools.append(
                    AgentTool(
                        id=str(t.get("id") or t.get("name") or "tool"),
                        name=str(t.get("name") or t.get("id") or "Tool"),
                        summary=str(t.get("summary") or ""),
                        source=t.get("source"),
                    )
                )
            else:
                tools.append(AgentTool(id=str(t), name=_human(str(t))))
        relations = [
            AgentRelation(
                target=str(r.get("target") or ""),
                kind=str(r.get("kind") or "calls"),
                label=str(r.get("label") or ""),
            )
            for r in (raw.get("relations") or [])
            if isinstance(r, dict) and r.get("target")
        ]
        agents.append(
            Agent(
                id=str(raw.get("id") or _slug(raw.get("name", "agent"))),
                name=str(raw.get("name") or "Agent"),
                summary=str(raw.get("summary") or ""),
                role=str(raw.get("role") or ""),
                level=str(raw.get("level") or "orchestrator"),
                parent_id=raw.get("parent_id"),
                node_id=raw.get("node_id"),
                flow=[str(x) for x in (raw.get("flow") or [])],
                relations=relations,
                tools=tools,
            )
        )

    used = {s.node_id for j in journeys for s in j.steps}
    used |= {s for r in requests for s in r.steps}
    used |= {s for d in data_flows for s in (d.origin, *d.through, d.destination) if s}
    for missing in sorted(used - nodes.keys()):
        warnings.append(f"story step {missing!r} is not a node; added a placeholder")
        nodes[missing] = Node(id=missing, label=_human(missing), kind="action", layer="experience")
    for e in edges.values():
        for end in (e.source, e.target):
            if end not in nodes:
                warnings.append(f"edge {e.id}: {end!r} is not a node; edge dropped")

    graph = StoryGraph(
        system_name=str(story.get("system_name") or skeleton.system_name),
        summary=str(story.get("summary") or skeleton.summary),
        nodes=list(nodes.values()),
        edges=list(edges.values()),
        journeys=journeys,
        requests=requests,
        data_flows=data_flows,
        agents=agents,
        version=2,
        meta={
            **skeleton.meta,
            "phase": "story",
            "journey_count": len(journeys),
            "request_count": len(requests),
            "data_flow_count": len(data_flows),
            "agent_count": len(agents),
            "node_count": len(nodes),
            "edge_count": len(edges),
            **({"warnings": warnings} if warnings else {}),
        },
    )
    graph.prune_orphan_edges()
    return _elegance_cap(graph, authored | used)


def _add_skeleton(skeleton: StoryGraph, nodes: dict[str, Node]) -> dict[str, Edge]:
    """Fill in skeleton nodes the story did not cover, and return the skeleton edges to keep.

    When exactly one authored node describes the same file and layer, it takes over the
    skeleton node's edges. When several do, the story is the more precise account.
    """
    covers: dict[tuple[str, str], list[str]] = {}
    for n in nodes.values():
        if n.source:
            covers.setdefault((source_file(n.source), n.layer), []).append(n.id)
    alias: dict[str, str] = {}
    for n in skeleton.nodes:
        same = covers.get((source_file(n.source), n.layer), []) if n.source else []
        if n.id in nodes:
            alias[n.id] = n.id
            nodes[n.id].meta = {**n.meta, **nodes[n.id].meta}  # a renamed group still knows what it holds
        elif not same:
            alias[n.id] = n.id
            nodes[n.id] = n
        elif len(same) == 1:
            alias[n.id] = same[0]
    edges = {}
    for e in skeleton.edges:
        source, target = alias.get(e.source), alias.get(e.target)
        if source and target and source != target:
            edges[f"{source}>{target}"] = replace(e, id=f"{source}>{target}", source=source, target=target)
    return edges


def source_file(source: str) -> str:
    return re.sub(r":[\d:-]+$", "", source).removeprefix("./")


def _elegance_cap(graph: StoryGraph, protected: set[str], max_nodes: int = 60) -> StoryGraph:
    """Keep the map readable. What the story says always outranks what the skeleton guessed."""
    if len(graph.nodes) <= max_nodes:
        return graph
    links = Counter(end for e in graph.edges for end in (e.source, e.target))
    ranked = sorted(graph.nodes, key=lambda n: (n.id not in protected, -links[n.id], n.id))
    keep = {n.id for n in ranked[: max(max_nodes, len(protected))]}
    graph.meta["hidden_nodes"] = len(graph.nodes) - len(keep)
    graph.nodes = [n for n in graph.nodes if n.id in keep]
    graph.prune_orphan_edges()
    graph.meta["node_count"] = len(graph.nodes)
    graph.meta["edge_count"] = len(graph.edges)
    return graph


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", str(name).lower()).strip("-")
    return s or "item"


def _human(nid: str) -> str:
    tail = nid.split(":")[-1] if ":" in nid else nid
    return tail.replace("-", " ").replace("_", " ").title()
