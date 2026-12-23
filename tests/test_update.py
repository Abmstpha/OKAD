"""`okad update` must install a released version, not whatever is on the main branch."""

from __future__ import annotations

import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from okad import cli


@pytest.mark.parametrize(
    ("prefix", "tools"), [("/x/pipx/venvs/okad", {"pipx"}), ("/x/tools/okad", {"uv"}), ("/x/venv", set())]
)
def test_update_installs_the_release_from_pypi(monkeypatch: pytest.MonkeyPatch, prefix: str, tools: set[str]) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(sys, "prefix", prefix)
    monkeypatch.setattr(shutil, "which", lambda name: name if name in tools else None)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_: ran.append(cmd) or SimpleNamespace(returncode=0))
    assert cli._self_upgrade()
    assert ran[0][-1] == "okad"
    assert not any("git+" in part for part in ran[0])


@pytest.mark.parametrize(("flags", "source"), [([], "okad"), (["--github"], cli.GITHUB)])
@pytest.mark.parametrize(("tool", "force"), [("uv", "--reinstall-package"), ("", "--force-reinstall")])
def test_update_can_switch_source_at_the_same_version(
    monkeypatch: pytest.MonkeyPatch, flags: list[str], source: str, tool: str, force: str
) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(sys, "prefix", "/x/venv")
    monkeypatch.setattr(shutil, "which", lambda name: name if name in (tool, "okad") else None)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_: ran.append(cmd) or SimpleNamespace(returncode=0))
    monkeypatch.setattr(cli, "_dev_checkout", lambda: None)
    assert CliRunner().invoke(cli.app, ["update", *flags]).exit_code == 0
    assert ran[0][-1] == source and force in ran[0]
    assert ran[1] == ["okad", "install", "--platform", "auto"]
