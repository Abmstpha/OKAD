<p align="center">
  <img src="https://raw.githubusercontent.com/Abmstpha/OKAD/main/assets/okad-logo-transparent.png" alt="OKAD — عُقَد" width="280" />
</p>

# OKAD

[![CI](https://github.com/Abmstpha/OKAD/actions/workflows/ci.yml/badge.svg)](https://github.com/Abmstpha/OKAD/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://github.com/Abmstpha/OKAD/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Agent skill](https://img.shields.io/badge/%2Fokad-Claude%20%7C%20Codex%20%7C%20Cursor-111.svg)](https://github.com/Abmstpha/OKAD/blob/main/docs/agents.md)

**Story-driven architecture maps for any codebase.**

OKAD turns a repo into a readable map of **user journeys**, **request paths**, **data flows** and **dependencies** that a stranger can understand.

It works with **Claude Code**, **OpenAI Codex**, **Cursor**, and any agent that can run a skill / slash command. The CLI finds the structure without a model; your LLM session writes the story.

- **Real links.** Screens to the API routes they call, routes to modules, modules to the tables they read or write and the outside services they use.
- **Few tokens.** A 1,000-file app becomes a brief of about 1,100 tokens. Answers from the map are capped at 600.
- **Safe on code you do not trust.** Scanned code is only read, never run. The map page cannot load or send anything.

> Open `okad-out/story.html` after a run. If someone cannot understand the system from that page, the map failed — not the reader.

| Jump to | |
|---------|---|
| [Download & install](#download--install) | Get the CLI |
| [Run with an LLM app](#run-it-with-an-llm-cli-or-app) | `/okad` in Claude / Codex / Cursor |
| [Examples](https://github.com/Abmstpha/OKAD/tree/main/examples) | Mini shop + sample story |
| [Docs](https://github.com/Abmstpha/OKAD/tree/main/docs) | Philosophy, design, FAQ, schema |
| [Contributing](https://github.com/Abmstpha/OKAD/blob/main/CONTRIBUTING.md) | How to help |

---

## Download & install

**One command** (macOS / Linux):

```bash
curl -fsSL https://raw.githubusercontent.com/Abmstpha/OKAD/main/install.sh | bash
```

That installs the `okad` CLI onto your PATH and runs `okad install` (wires `/okad` into Claude / Codex / Cursor).

### Manual (if you prefer)

```bash
# Recommended on Homebrew Macs — --backend pip avoids broken uv/pipx version fights
brew install pipx && pipx ensurepath
pipx install --backend pip okad
export PATH="$HOME/.local/bin:$PATH"
okad install
```

```bash
# Or with a recent uv (0.9.17+)
uv tool install okad
okad install
```

> **Do not** use bare `pip install …` into Homebrew Python — macOS rejects it (`externally-managed-environment`).

### Dev install (from a clone)

```bash
git clone https://github.com/Abmstpha/OKAD.git
cd OKAD
uv venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
uv pip install -e .
okad version
okad install
```

Re-wire the skill only:

```bash
okad install
okad install --platform cursor    # or: claude | codex | agents
okad install --project            # also add the skill and an AGENTS.md note to this folder
```

More detail: [docs/getting-started.md](https://github.com/Abmstpha/OKAD/blob/main/docs/getting-started.md) · [docs/agents.md](https://github.com/Abmstpha/OKAD/blob/main/docs/agents.md)

---

## Run it (with an LLM CLI or app)

OKAD’s full map needs a model. You do **not** set an API key for OKAD — the agent you are already chatting with *is* the model.

### Claude Code

```bash
cd /path/to/your-project
claude                          # start Claude Code in that repo
```

Then type:

```
/okad
```

Or with a path:

```
/okad ./src
```

Claude will: check OKAD → build a skeleton → author journeys/requests/data flows → write `okad-out/story.html`.

### OpenAI Codex

```bash
cd /path/to/your-project
codex
```

Then:

```
/okad
```

(If slash commands are unavailable, say: *“Follow the OKAD skill and map this repo.”*)

### Cursor

1. Open the project in Cursor.
2. Open Agent / Chat.
3. Run:

```
/okad
```

or: *“Run the OKAD skill on this codebase.”*

### After it finishes

```bash
okad open .                     # prints path to story.html
open okad-out/story.html        # macOS
xdg-open okad-out/story.html    # Linux
start okad-out/story.html       # Windows
```

The page opens on the whole system, one column per layer. Click a part to see what it uses and what uses it, press `/` to search, and switch to **Journeys**, **Requests**, **Data flow** or **Agents** for one story at a time. It follows your light or dark setting, works offline, and every view has its own link (`story.html#journeys/j-checkout`).

### Ask the map questions (no rebuild)

In the agent:

```
/okad query "How does checkout work?"
/okad path "Checkout" "Order store"
/okad explain "Auth gate"
```

Or in a normal terminal:

```bash
okad query "How does checkout work?"
okad path "Checkout" "Order store"
okad explain "Auth gate"
okad deps src/lib/auth.ts       # what uses this file, and how far a change reaches
```

---

## Try the example (no LLM required)

```bash
make example
# or:
okad skeleton examples/mini-shop
cp examples/mini-shop/story.draft.json examples/mini-shop/okad-out/story.draft.json
okad finalize examples/mini-shop
open examples/mini-shop/okad-out/story.html
```

See [examples/](https://github.com/Abmstpha/OKAD/tree/main/examples) for the mini shop and a standalone [sample-story.json](https://github.com/Abmstpha/OKAD/blob/main/examples/sample-story.json).

---

## Run without an LLM (skeleton only)

Shows every part and link found in the code, without journeys:

```bash
cd /path/to/your-project
okad build .
open okad-out/story.html
```

For the full story map, use `/okad` inside Claude Code / Codex / Cursor.

---

## What you get (`okad-out/`)

| File | What it is |
|------|------------|
| `story.html` | Interactive map — open this |
| `STORY_REPORT.md` | Plain-language writeup |
| `story.json` | Queryable story graph |
| `skeleton.md` | The compact brief the model reads |
| `deps.json` | File-level imports, used by `okad deps` |

---

## Documentation

| Doc | |
|-----|---|
| [Getting started](https://github.com/Abmstpha/OKAD/blob/main/docs/getting-started.md) | Clone → install → `/okad` |
| [Philosophy](https://github.com/Abmstpha/OKAD/blob/main/docs/PHILOSOPHY.md) | Why story maps beat milky-ways |
| [Design](https://github.com/Abmstpha/OKAD/blob/main/docs/DESIGN.md) | Pipeline, caps, honesty |
| [Architecture](https://github.com/Abmstpha/OKAD/blob/main/docs/architecture.md) | Code tour |
| [Schema](https://github.com/Abmstpha/OKAD/blob/main/docs/schema.md) | `story.json` reference |
| [Agent integration](https://github.com/Abmstpha/OKAD/blob/main/docs/agents.md) | Claude / Codex / Cursor |
| [FAQ](https://github.com/Abmstpha/OKAD/blob/main/docs/FAQ.md) | Common questions |
| [Vision](https://github.com/Abmstpha/OKAD/blob/main/docs/VISION.md) | Where this is going |
| [Roadmap](https://github.com/Abmstpha/OKAD/blob/main/ROADMAP.md) | Near-term plan |
| [Changelog](https://github.com/Abmstpha/OKAD/blob/main/CHANGELOG.md) | What shipped |

---

## Full CLI reference

```
okad detect [path]                 # corpus summary
okad skeleton [path]               # structural seeds (routes, screens, stores)
okad finalize [path]               # merge story draft → html + report + json
okad build [path]                  # skeleton map without LLM story
okad query "How does checkout work?"
okad path "Checkout" "Order store"
okad explain "Auth gate"
okad deps path/to/file              # imports, users, and reach of a change
okad install [--platform claude|codex|cursor|agents|auto] [--project]
okad update [--skill-only]         # self-update to latest published + refresh skills
okad render [path]                 # re-render story.html from story.json (no LLM)
okad open [path]                   # print story.html path
okad version
```

Inside the LLM app there is also `/okad-delete` — deletes the current project's
`okad-out/` story after confirming with you (agent-side only, not a CLI command).

### How the pipeline works

1. **Detect** source files, respecting `.gitignore` and skipping secrets and symlinks.
2. **Skeleton** follows imports, HTTP calls, SQL and SDK usage, then keeps the most connected parts of each layer.
3. **Story pass** (your LLM via `/okad`) authors journeys, request sequences, and data pipelines with human labels.
4. **Finalize** merges, enforces an elegance cap (~60 nodes), and renders the viz.

---

## Project layout

```text
OKAD/
├── src/okad/          # Python package (CLI + library)
├── skill/             # /okad agent skill
├── examples/          # mini-shop + sample story
├── docs/              # deep documentation
├── tests/             # pytest
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── ROADMAP.md
└── CHANGELOG.md
```

---

## Contributing

PRs welcome — especially extractors, viz clarity, docs, and examples.
Please read [CONTRIBUTING.md](https://github.com/Abmstpha/OKAD/blob/main/CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](https://github.com/Abmstpha/OKAD/blob/main/CODE_OF_CONDUCT.md).

```bash
uv pip install -e ".[dev]"
make test
make lint
```

Security reports: [SECURITY.md](https://github.com/Abmstpha/OKAD/blob/main/SECURITY.md) (not public issues).

---

## License

MIT © [Abmstpha](https://github.com/Abmstpha) — see [LICENSE](https://github.com/Abmstpha/OKAD/blob/main/LICENSE) and [NOTICE](https://github.com/Abmstpha/OKAD/blob/main/NOTICE).

**Repo:** https://github.com/Abmstpha/OKAD
