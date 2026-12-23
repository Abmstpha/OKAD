# FAQ

## Do I need an API key?

No. The CLI is local. The story is authored by whatever LLM app you’re already using (`/okad`).

## Why so few nodes?

That’s the point. Dense graphs look smart and teach nothing. Caps are intentional — see [PHILOSOPHY.md](PHILOSOPHY.md).

## Can I run without Claude / Codex / Cursor?

Yes — `okad build .` gives a structural skeleton map. Journeys/requests/data flows need a story draft (`/okad` or hand-written JSON).

## Which languages are supported?

Links between files work for JS/TS (with path aliases and workspaces), Vue, Svelte, Python, Go, Java, Kotlin, Rust (modules, `use` trees and Cargo workspaces), C and C++ (through `#include`), PHP and Ruby. Routes are found for Next, Nuxt, SvelteKit, Express-style servers, Nest, FastAPI, Flask, Django, Spring, Laravel, Go, Axum, Actix, Rocket, Crow and cpp-httplib. More extractors welcome, keep the caps.

## Does it work for a library or a command-line tool?

Yes. Without screens or HTTP routes, the Interface layer shows its commands and public modules, and a journey is what a user does with it: build a model, solve it, read the result.

## Is it safe to run on a repo I do not trust?

OKAD reads files as text and never runs, installs or imports them. It does not follow symlinks, and the page it makes cannot reach the network. Your coding agent also reads the repo, so keep its normal permission prompts on.

## Where do outputs go?

Always `okad-out/` under the project you scanned. Gitignore it unless you intentionally commit a snapshot.

## Can I commit `story.html`?

Yes, if you want the team to browse a frozen map. Prefer committing `story.json` + regenerating HTML, or committing both for convenience.

## What changed in the flow between two commits?

If `story.json` is committed, compare it with an older one:

```bash
git show main:okad-out/story.json > /tmp/before.json
okad diff /tmp/before.json
```

Skeleton links come from the code, so they are the reliable part. Labels and journeys are written by a model and can change between two runs on the same code.

## Windows?

Python 3.10+ works. Activate venv with `.venv\Scripts\activate`. Open HTML with `start okad-out\story.html`.

## `externally-managed-environment` / bare `pip` failed?

Expected on Homebrew Python (PEP 668). Do **not** use system `pip`. Use the [install script](../install.sh) or:

```bash
pipx install --backend pip okad
```

## `pipx needs uv>=0.9.17`?

Your `uv` is old. Bypass it:

```bash
pipx install --backend pip okad
```

Or upgrade: `uv self update` / `brew upgrade uv`.

## `zsh: command not found: okad`?

1. You installed **pipx**, not **okad** — run the `pipx install …` line above.
2. PATH: `export PATH="$HOME/.local/bin:$PATH"` (or open a new terminal after `pipx ensurepath`).
3. Check: `ls ~/.local/bin/okad` and `pipx list`.

## How do I uninstall the skill?

Remove the skill directories listed in [agents.md](agents.md), or delete `~/.claude/skills/okad`, `~/.codex/skills/okad`, `~/.cursor/skills/okad`.

## Who maintains this?

[Abmstpha](https://github.com/Abmstpha) — MIT licensed, contributions welcome.
