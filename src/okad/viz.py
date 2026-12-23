"""Render an elegant multi-view story map (not a milky-way force graph)."""

from __future__ import annotations

import json
import re
from importlib import resources
from pathlib import Path

from okad import __version__
from okad.model import StoryGraph


def render_html(graph: StoryGraph, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(graph.to_dict(), ensure_ascii=False, separators=(",", ":"))
    values = {
        "SYSTEM_NAME": _esc(graph.system_name),
        "SUMMARY": _esc(graph.summary),
        "OKAD_VERSION": _esc(__version__),
        # Escaped so text from the scanned repo cannot close the script tag.
        "DATA": data.replace("<", "\\u003c").replace(">", "\\u003e"),
    }
    template = resources.files("okad").joinpath("templates/story.html").read_text(encoding="utf-8")
    # One pass, so a value that contains another marker is left alone.
    html = re.sub(r"__([A-Z_]+?)__", lambda m: values.get(m[1], m[0]), template)
    out.write_text(html, encoding="utf-8")
    return out


def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
