"""OKAD reads repos it does not trust. These are the ways that could go wrong."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from okad.detect import detect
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


def test_nothing_tells_people_to_install_an_unowned_package() -> None:
    """The PyPI name `okad` is not ours, so whoever registers it could ship malware."""
    shipped = [REPO / "README.md", REPO / "AGENTS.md", REPO / "install.sh", *REPO.glob("docs/*.md")]
    shipped += [REPO / "skill/SKILL.md", *REPO.glob("src/okad/*.py")]
    for path in shipped:
        text = path.read_text(encoding="utf-8")
        for bad in ("pip install okad", "pipx install okad", "tool install okad", "pip install -U okad"):
            assert bad not in text, f"{path.name}: {bad}"


def test_packaged_skill_matches_the_source() -> None:
    assert (REPO / "skill/SKILL.md").read_bytes() == (REPO / "src/okad/_skill/SKILL.md").read_bytes()
