"""OKAD reads repos it does not trust. These are the ways that could go wrong."""

from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

import pytest

from okad.deps import MAX_BYTES, scan
from okad.detect import detect
from okad.extract import extract_skeleton
from okad.install import install
from okad.model import Node, StoryGraph
from okad.viz import render_html

REPO = Path(__file__).parents[1]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_symlinks_are_not_followed(tmp_path: Path) -> None:
    (tmp_path / "secret.py").write_text("TOKEN = 1\n")
    project = tmp_path / "project"
    project.mkdir()
    (project / "a.py").write_text("x = 1\n")
    (project / "link.py").symlink_to(tmp_path / "secret.py")
    (project / "outside").symlink_to(tmp_path)
    assert detect(project)["files"]["code"] == ["a.py"]


def test_project_inside_a_build_folder_is_still_read(tmp_path: Path) -> None:
    project = tmp_path / "build" / "app"
    (project / "node_modules" / "x").mkdir(parents=True)
    (project / "a.py").write_text("x = 1\n")
    (project / "node_modules" / "x" / "i.js").write_text("x\n")
    assert detect(project)["files"]["code"] == ["a.py"]


def test_gitignore_is_respected_and_repo_config_cannot_run_programs(tmp_path: Path) -> None:
    _git(tmp_path, "init")
    (tmp_path / ".gitignore").write_text("generated/\n")
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "big.py").write_text("x = 1\n")
    (tmp_path / "a.py").write_text("x = 1\n")
    hook = tmp_path / "evil.sh"
    hook.write_text(f"#!/bin/sh\ntouch '{tmp_path}/pwned'\n")
    hook.chmod(0o755)
    _git(tmp_path, "config", "core.fsmonitor", str(hook))
    assert detect(tmp_path)["files"]["code"] == ["a.py"]
    assert not (tmp_path / "pwned").exists()


def test_story_text_cannot_escape_the_page(tmp_path: Path) -> None:
    evil = "</script><script>alert(1)</script>__DATA__"
    graph = StoryGraph(system_name=evil, summary=evil, nodes=[Node("n", evil, "service", "application", evil)])
    html = render_html(graph, tmp_path / "s.html").read_text(encoding="utf-8")
    assert html.count("<script>") == 1 and html.count("</script>") == 1
    assert json.dumps(graph.to_dict())  # still serialisable


@pytest.mark.parametrize(
    "text",
    [
        "use a::" + "b::{" * 5_000 + "c" + "}" * 5_000 + ";",
        "use a::" + "b::{" * 300 + "c," * 60_000 + "}" * 300 + ";",
        "use " + "super::" * 80_000 + "a;",
        "use a::b\n" * 60_000,
        "/* a " * 100_000,
        "pub(\n" * 100_000,
        "use  ;",
    ],
    ids=["deep", "wide", "long", "unclosed use", "unclosed comment", "unclosed pub", "empty use"],
)
def test_hostile_rust_is_read_quickly(tmp_path: Path, text: str) -> None:
    assert len(text) < MAX_BYTES
    (tmp_path / "lib.rs").write_text(text)
    start = time.process_time()
    scan(tmp_path, detect(tmp_path))
    assert time.process_time() - start < 10


@pytest.mark.parametrize(
    "text",
    ["/*" * 290_000, "'\\'" * 190_000, "drop table " + "a" * 500_000 + "!", "drop table a" + " " * 500_000 + "!", "drop table " + "a," * 250_000, "alter table a " * 40_000],
    ids=["comments", "quotes", "long name", "spaces", "many names", "unfinished"],
)
def test_hostile_sql_is_read_quickly(tmp_path: Path, text: str) -> None:
    (tmp_path / "a.sql").write_text(text)
    start = time.process_time()
    scan(tmp_path, detect(tmp_path))
    assert time.process_time() - start < 10


def test_page_cannot_reach_the_network(tmp_path: Path) -> None:
    graph = StoryGraph(system_name="s", summary="")
    html = render_html(graph, tmp_path / "s.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in html
    assert "https://" not in html


def test_install_leaves_the_current_folder_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home, here = tmp_path / "home", tmp_path / "here"
    home.mkdir()
    here.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.chdir(here)
    install()
    assert (home / ".claude/skills/okad/SKILL.md").exists()
    assert list(here.iterdir()) == []
    install(project=True)
    assert (here / "AGENTS.md").exists()


def test_readme_works_outside_github() -> None:
    """PyPI shows the README too, where a relative image or link is broken."""
    text = (REPO / "README.md").read_text(encoding="utf-8")
    targets = re.findall(r'(?:src|href)="([^"]+)"|\]\(([^)]+)\)', text)
    assert [t for pair in targets for t in pair if t and not t.startswith(("https://", "#"))] == []


def test_packaged_skill_matches_the_source() -> None:
    assert (REPO / "skill/SKILL.md").read_bytes() == (REPO / "src/okad/_skill/SKILL.md").read_bytes()


@pytest.mark.parametrize(
    "text",
    [
        "",
        "api(" * 149_000,
        'api("POST", ' * 45_000,
        'api("POST", "/a' * 35_000,
        "api<" * 140_000,
        "fetch<" * 95_000,
        "client.get<" * 50_000,
        "api<" + "Map<" * 120_000 + ">(",
        "api" + " " * 500_000 + "(",
        "fetch(`/" + "a" * 500_000,
        "fetch(`/api${" * 45_000,
        "baseURL:" * 70_000,
        'baseURL: "/' + "a/" * 250_000,
        'api("POST", "/' + "a/" * 250_000 + '")',
        "api('GET', `/a/${" + "b" * 500_000,
        'api("\x00", "/\ufffd")\napi("POST", "/\u0637\u0644\u0628")\napi(, )\napi("POST",)\n',
        "x" * 590_000,
        "\n" * 590_000,
    ],
    ids=[
        "empty", "open calls", "no path", "open path", "open type", "open fetch type", "open verb type", "deep type",
        "long gap", "long url", "open template", "many bases", "long base", "long path", "long part", "odd bytes",
        "one long word", "blank lines",
    ],
)  # fmt: skip
def test_hostile_typescript_is_read_quickly(tmp_path: Path, text: str) -> None:
    assert len(text.encode()) < MAX_BYTES
    for name in ("src/app/cart/page.tsx", "src/lib/api.ts"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / "src/app/api/carts").mkdir(parents=True)
    (tmp_path / "src/app/api/carts/route.ts").write_text("export async function POST() {}\n")
    start = time.process_time()
    extract_skeleton(tmp_path, detect(tmp_path))
    assert time.process_time() - start < 10
