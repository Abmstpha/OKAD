"""`okad update` must install a released version, not whatever is on the main branch."""

from __future__ import annotations

import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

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
