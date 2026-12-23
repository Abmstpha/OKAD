<p align="center">
  <img src="https://raw.githubusercontent.com/Abmstpha/OKAD/main/assets/okad-logo-transparent.png" alt="OKAD — عُقَد" width="280" />
</p>

# OKAD

[![CI](https://github.com/Abmstpha/OKAD/actions/workflows/ci.yml/badge.svg)](https://github.com/Abmstpha/OKAD/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://github.com/Abmstpha/OKAD/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Agent skill](https://img.shields.io/badge/%2Fokad-Claude%20%7C%20Codex%20%7C%20Cursor-111.svg)](https://github.com/Abmstpha/OKAD/blob/main/docs/agents.md)

**Story-driven architecture maps for any codebase.**

OKAD turns a repo into one page that shows its user journeys, request paths, data flows and dependencies. It runs inside Claude Code, OpenAI Codex or Cursor: the CLI finds the structure without a model, and the agent you already use writes the story. No extra API key.

- **Real links.** Screens to the API routes they call, routes to modules, modules to the tables and outside services they use.
- **Many languages.** JavaScript, TypeScript, Python, Go, Rust, C, C++, Java, Kotlin, PHP and Ruby.
- **Few tokens.** In our test, an app of about 1,000 files became a brief of about 1,100 tokens. Answers to questions stop at 600 by default.
- **Safe on code you do not trust.** Scanned code is only read, never run. The map page cannot load or send anything.

## Download & install

macOS and Linux:

```bash
curl -fsSL https://raw.githubusercontent.com/Abmstpha/OKAD/main/install.sh | bash
```

Or install it yourself with [uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io/), with Python 3.10 or newer:

```bash
uv tool install okad      # or: pipx install okad
okad install              # adds the skill to Claude Code, Codex and Cursor
```

`okad install --platform claude` (or `codex`, `cursor`) sets up one agent only. If something fails, see [Getting started](https://github.com/Abmstpha/OKAD/blob/main/docs/getting-started.md).

## Map your project

Open your project in your agent and run the skill:

| Agent | Type |
|-------|------|
| Claude Code | `/okad` |
| Codex | `$okad` |
| Cursor | `/okad` |

In any of them you can also say: *"Run the OKAD skill on this codebase."*

Then open `okad-out/story.html` in a browser. It starts with the whole system, one column per layer. Click a part to see what it uses and what uses it, press `/` to search, or switch to **Journeys**, **Requests** or **Data flow**. It works offline.

To see the structure without a model, run `okad build .`. You get the parts and links, but no journeys.

## Ask questions

Once a map exists, ask your agent or use the terminal. These examples use the sample shop below:

```bash
okad query "How does checkout work?"
okad path "Checkout" "Order"         # how two parts connect
okad explain "Order service"         # what one part does
okad deps app.py                     # what uses a file, and how far a change reaches
```

## Try the sample shop

No model needed:

```bash
git clone https://github.com/Abmstpha/OKAD.git
cd OKAD
make example
cd examples/mini-shop                # then open okad-out/story.html
```

## What you get

| File in `okad-out/` | What it is |
|------|------------|
| `story.html` | The interactive map |
| `STORY_REPORT.md` | The same story in plain text |
| `story.json` | The graph behind `query`, `path` and `explain` |
| `skeleton.md` | The short brief the model reads |
| `deps.json` | File imports, used by `okad deps` |

## Other commands

```text
okad update            get the latest release and refresh the skill
okad update --github   the same, with the unreleased version from GitHub
okad render [path]     rebuild story.html from story.json
okad open [path]       print where story.html is
okad diff old.json     what changed between an older story.json and this one
okad install --project also add the skill and an AGENTS.md note to this folder
```

`okad --help` lists everything. In Claude Code, `/okad-delete` removes a project's map after asking you.

## Learn more

[Getting started](https://github.com/Abmstpha/OKAD/blob/main/docs/getting-started.md) · [How it works](https://github.com/Abmstpha/OKAD/blob/main/docs/DESIGN.md) · [Agents](https://github.com/Abmstpha/OKAD/blob/main/docs/agents.md) · [Schema](https://github.com/Abmstpha/OKAD/blob/main/docs/schema.md) · [FAQ](https://github.com/Abmstpha/OKAD/blob/main/docs/FAQ.md) · [All docs](https://github.com/Abmstpha/OKAD/tree/main/docs) · [Roadmap](https://github.com/Abmstpha/OKAD/blob/main/ROADMAP.md) · [Changelog](https://github.com/Abmstpha/OKAD/blob/main/CHANGELOG.md)

## Contributing

OKAD is open source and open to everyone. [Open an issue](https://github.com/Abmstpha/OKAD/issues) for a bug or an idea, or send a pull request: your commits keep your name. Start with [CONTRIBUTING.md](https://github.com/Abmstpha/OKAD/blob/main/CONTRIBUTING.md). Please report security problems privately, as described in [SECURITY.md](https://github.com/Abmstpha/OKAD/blob/main/SECURITY.md).

## License

[MIT](https://github.com/Abmstpha/OKAD/blob/main/LICENSE) © [Abmstpha](https://github.com/Abmstpha)
