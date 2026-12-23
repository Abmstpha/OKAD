"""OKAD CLI — story-driven architecture maps."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from okad import __version__
from okad.detect import detect, summarize_detect, write_detect
from okad.diff import story_diff
from okad.extract import extract_skeleton, write_skeleton
from okad.merge import load_story, merge_story, save_story
from okad.model import StoryGraph
from okad.query import explain as explain_node
from okad.query import file_deps, path_between, query
from okad.report import write_report
from okad.viz import render_html

app = typer.Typer(
    name="okad",
    help="OKAD — story-driven architecture maps (journeys, requests, data flows).",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()

DEFAULT_GRAPH = Path("okad-out/story.json")


Root = Annotated[Path, typer.Argument(help="Codebase root")]
Graph = Annotated[Path, typer.Option("--graph", help="Path to story.json")]
Platform = Annotated[str, typer.Option("--platform", help="claude|codex|cursor|agents|auto")]


def _load(path: Path) -> StoryGraph:
    if not path.exists():
        console.print(f"[red]No map at {path}.[/red] Run /okad or `okad build` first.")
        raise typer.Exit(1)
    return load_story(path)


def _scan(root: Path) -> StoryGraph:
    """Detect files, write the skeleton files, and return the skeleton."""
    out = _out_dir(root)
    result = detect(root)
    if result["total_files"] == 0:
        console.print("[red]No supported files found.[/red]")
        raise typer.Exit(1)
    write_detect(result, out / "detect.json")
    graph = extract_skeleton(root, result)
    write_skeleton(graph, out)
    # Output that agents read goes through plain print: no wrapping, no padding.
    print(summarize_detect(result))
    return graph


def _out_dir(root: Path) -> Path:
    return root / "okad-out"


@app.callback()
def main() -> None:
    """OKAD command group."""


@app.command("version")
def version_cmd() -> None:
    """Print OKAD version."""
    console.print(__version__)


@app.command("detect")
def detect_cmd(
    path: Root = Path(),
) -> None:
    """Scan a codebase and print a corpus summary."""
    root = path.resolve()
    result = detect(root)
    out = _out_dir(root)
    write_detect(result, out / "detect.json")
    console.print(summarize_detect(result))
    console.print(f"[dim]Wrote {out / 'detect.json'}[/dim]")


@app.command("skeleton")
def skeleton_cmd(
    path: Root = Path(),
) -> None:
    """Build a structural skeleton (no LLM). Seeds for the story pass."""
    root = path.resolve()
    graph = _scan(root)
    print(f"Skeleton: {len(graph.nodes)} nodes, {len(graph.edges)} links. Read {_out_dir(root) / 'skeleton.md'}")


@app.command("finalize")
def finalize_cmd(
    path: Root = Path(),
    story: Annotated[Path | None, typer.Option("--story", help="Story draft, default okad-out/story.draft.json")] = None,
) -> None:
    """Merge story draft onto skeleton and emit story.html + report."""
    root = path.resolve()
    out = _out_dir(root)
    skel_path = out / "skeleton.json"
    if not skel_path.exists():
        console.print("[red]Missing skeleton. Run `okad skeleton` first.[/red]")
        raise typer.Exit(1)
    draft_path = story or (out / "story.draft.json")
    if not draft_path.exists():
        console.print(f"[red]Missing story draft: {draft_path}[/red]")
        console.print("The /okad skill should write this after reading skeleton.md.")
        raise typer.Exit(1)

    skeleton = load_story(skel_path)
    try:
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        console.print(f"[red]{draft_path.name} is not valid JSON:[/red] {err}")
        raise typer.Exit(1) from err
    graph = merge_story(skeleton, draft)
    save_story(graph, out / "story.json")
    html = render_html(graph, out / "story.html")
    report = write_report(graph, out / "STORY_REPORT.md")
    print(
        f"Story map ready: {len(graph.nodes)} nodes, {len(graph.journeys)} journeys, "
        f"{len(graph.requests)} requests, {len(graph.data_flows)} data flows"
    )
    for made in (html, report, out / "story.json"):
        print(f"  {made}")
    warnings = graph.meta.get("warnings", [])
    for warning in warnings[:20]:
        print(f"  warning: {warning}")
    if len(warnings) > 20:
        print(f"  … {len(warnings) - 20} more warnings in story.json")


@app.command("build")
def build_cmd(
    path: Root = Path(),
) -> None:
    """Skeleton-only build + placeholder viz (no LLM story yet)."""
    root = path.resolve()
    out = _out_dir(root)
    graph = _scan(root)
    save_story(graph, out / "story.json")
    write_report(graph, out / "STORY_REPORT.md")
    print(f"Skeleton map: {render_html(graph, out / 'story.html')}")
    print("Run /okad in your coding agent to add journeys, requests and data flows.")


@app.command("query")
def query_cmd(
    question: Annotated[str, typer.Argument(help="Natural-language question")],
    graph: Graph = DEFAULT_GRAPH,
    budget: Annotated[int, typer.Option("--budget", help="Most tokens to print")] = 600,
) -> None:
    """Answer a question from the story graph."""
    print(query(question, _load(graph), budget=budget))


@app.command("path")
def path_cmd(
    a: Annotated[str, typer.Argument(help="Start node label or id")],
    b: Annotated[str, typer.Argument(help="End node label or id")],
    graph: Graph = DEFAULT_GRAPH,
) -> None:
    """Shortest story path between two nodes."""
    print(path_between(a, b, _load(graph)))


@app.command("explain")
def explain_cmd(
    name: Annotated[str, typer.Argument(help="Node or journey name")],
    graph: Graph = DEFAULT_GRAPH,
) -> None:
    """Explain a node or journey in plain language."""
    print(explain_node(name, _load(graph)))


@app.command("diff")
def diff_cmd(
    old: Annotated[Path, typer.Argument(help="story.json from before")],
    new: Annotated[Path, typer.Argument(help="story.json from after")] = DEFAULT_GRAPH,
) -> None:
    """Show which parts, links and stories changed between two maps."""
    print(story_diff(_load(old), _load(new)))


@app.command("deps")
def deps_cmd(
    file: Annotated[str, typer.Argument(help="File path, or part of one")],
    path: Annotated[Path, typer.Option("--root", help="Codebase root")] = Path(),
) -> None:
    """Show what a file imports, what uses it, and how far a change reaches."""
    deps_path = _out_dir(path.resolve()) / "deps.json"
    if not deps_path.exists():
        console.print("[red]No deps.json yet.[/red] Run `okad skeleton` first.")
        raise typer.Exit(1)
    print(file_deps(file, deps_path))


@app.command("install")
def install_cmd(
    platform: Platform = "auto",
    project: Annotated[
        bool, typer.Option("--project", help="Also write the skill and an AGENTS.md note into this folder")
    ] = False,
) -> None:
    """Install the /okad skill into your coding agent."""
    from okad.install import install

    targets = install(platform, project=project)
    if not targets:
        console.print("[red]No install targets found.[/red]")
        raise typer.Exit(1)
    for t in targets:
        console.print(f"[green]Installed[/green] → {t}")


GITHUB = "git+https://github.com/Abmstpha/OKAD"


def _dev_checkout() -> Path | None:
    """Return the repo root when okad runs from an editable/source checkout."""
    import okad as _pkg

    src = Path(_pkg.__file__).resolve()
    for parent in src.parents:
        if (parent / "pyproject.toml").exists() and (parent / ".git").exists():
            return parent
    return None


def _self_upgrade(source: str = "okad") -> bool:
    """Install `source` over this package, even when both have the same version number."""
    import shutil
    import subprocess
    import sys

    if sys.prefix and "pipx" in sys.prefix:
        pipx = shutil.which("pipx") or "pipx"
        cmd = [pipx, "install", "--force", source]
    elif shutil.which("uv"):
        cmd = ["uv", "pip", "install", "-p", sys.executable, "-U", "--reinstall-package", "okad", source]
    else:
        cmd = [sys.executable, "-m", "pip", "install", "-U", "--force-reinstall", source]
    console.print(f"[dim]$ {' '.join(cmd)}[/dim]")
    return subprocess.run(cmd, check=False).returncode == 0


@app.command("update")
def update_cmd(
    platform: Platform = "auto",
    skill_only: Annotated[bool, typer.Option("--skill-only", help="Refresh skill copies, skip the upgrade")] = False,
    github: Annotated[bool, typer.Option("--github", help="Install the unreleased version from GitHub")] = False,
) -> None:
    """Update OKAD to the latest release and refresh /okad skill copies."""
    from okad.install import install

    dev = _dev_checkout()
    source = GITHUB if github else "okad"
    upgraded = False
    if dev:
        console.print(f"[yellow]Editable dev install[/yellow] ({dev}) — already tracks source, skipping package upgrade.")
    elif skill_only:
        console.print("[dim]Skipping package upgrade (--skill-only).[/dim]")
    elif not _self_upgrade(source):
        console.print(f"[red]Package upgrade failed.[/red] Try manually: pip install -U {source}")
        raise typer.Exit(1)
    else:
        upgraded = True

    if upgraded:
        # The running process is still the old version — let the freshly
        # installed binary write its own (new) skill copies.
        import shutil
        import subprocess
        import sys

        okad_bin = shutil.which("okad") or sys.argv[0]
        subprocess.run([okad_bin, "install", "--platform", platform], check=False)
        console.print("[green]Updated.[/green] Run `okad version` in a new shell to confirm.")
    else:
        targets = install(platform)
        for t in targets:
            console.print(f"[green]Refreshed[/green] → {t}")
        console.print(f"okad {__version__} — skill copies now match the installed package.")
    console.print("[dim]Tip: `okad render <project>` re-renders story.html with the latest viewer.[/dim]")


@app.command("render")
def render_cmd(
    path: Root = Path(),
) -> None:
    """Re-render story.html from an existing story.json (no LLM)."""
    root = path.resolve()
    out = _out_dir(root)
    story_path = out / "story.json"
    if not story_path.exists():
        console.print("[red]Missing okad-out/story.json. Run /okad or `okad finalize` first.[/red]")
        raise typer.Exit(1)
    graph = load_story(story_path)
    # Bump map schema version when re-rendering with a newer OKAD
    graph.version = max(int(graph.version or 1), 2)
    save_story(graph, story_path)
    html = render_html(graph, out / "story.html")
    console.print(f"[green]Re-rendered[/green] {html}  (okad {__version__}, story v{graph.version})")


@app.command("open")
def open_cmd(
    path: Root = Path(),
) -> None:
    """Print the path to story.html (open it in a browser)."""
    html = _out_dir(path.resolve()) / "story.html"
    if not html.exists():
        console.print("[red]No story.html yet. Run /okad or `okad build`.[/red]")
        raise typer.Exit(1)
    console.print(str(html))


if __name__ == "__main__":
    app()
