# Architecture (code tour)

```text
OKAD/
├── src/okad/           # installable package
│   ├── cli.py          # typer entrypoints
│   ├── detect.py       # corpus scan
│   ├── deps.py         # per-file facts: imports, routes, calls, tables, services
│   ├── extract.py      # picks nodes, joins facts into links, writes the brief
│   ├── merge.py        # draft → StoryGraph + caps
│   ├── model.py        # dataclasses
│   ├── query.py        # query / path / explain
│   ├── diff.py         # what changed between two story.json files
│   ├── report.py       # STORY_REPORT.md
│   ├── viz.py          # story.html
│   ├── install.py      # skill installers
│   └── _skill/         # packaged SKILL.md
├── skill/SKILL.md      # canonical /okad skill (edit here)
├── tests/              # pytest
├── examples/           # toy apps + sample stories
├── docs/               # human docs
└── .github/            # CI + templates
```

## Data flow inside OKAD itself

```text
okad skeleton
    detect.json
    skeleton.json / skeleton.md / deps.json ──► deps
         │
         │  (agent writes)
         ▼
    story.draft.json
         │
okad finalize
         ▼
    story.json ──► query/path/explain
    story.html
    STORY_REPORT.md
```

## Dependencies (kept small)

| Package | Why |
|---------|-----|
| `typer` | CLI |
| `rich` | terminal output |

No React build step. Viz is one HTML file with inline SVG/JS so `story.html` is emailable and openable offline.

## Testing

```bash
pytest -q
```

`test_mapping.py` checks links on small apps in several languages, `test_safety.py` covers untrusted repos,
and `test_viewer.py` drives the page in headless Chrome when it is installed.
