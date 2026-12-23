# Contributing to OKAD

Thanks for helping. OKAD stays useful only if maps stay **readable** — elegance over exhaustiveness.

## Quick start for contributors

```bash
git clone https://github.com/Abmstpha/OKAD.git
cd OKAD
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
okad version
pytest -q
ruff check src tests
```

## Ways to contribute

| Kind | Examples |
|------|----------|
| **Bugs** | Broken route detection, bad HTML, install path issues |
| **Extractors** | A new language, or better FastAPI / Next.js / Go / Rust / C++ signals (still capped!) |
| **Viz** | Clearer layouts, accessibility, export SVG |
| **Skills** | Better `/okad` prompts for Claude / Codex / Cursor |
| **Docs** | Tutorials, language guides, screenshots |
| **Examples** | Tiny sample apps + expected `story.draft.json` |

## Design guardrails (please read)

1. **Keep maps readable.** No milky-way of every import edge.
2. **Label by role**, not filename (`Checkout`, not `checkout_controller.ts`).
3. **Cap the graph** — top-level story stays around ≤60 nodes.
4. **Honesty** — mark edges `extracted` | `inferred` | `ambiguous`.

More in [docs/DESIGN.md](docs/DESIGN.md) and [docs/PHILOSOPHY.md](docs/PHILOSOPHY.md).

## Pull request checklist

- [ ] `pytest -q` passes
- [ ] `ruff check src tests` clean (or justified)
- [ ] Docs / skill updated if behavior changed
- [ ] Keep diffs focused — one idea per PR
- [ ] No secrets, no huge generated `okad-out/` dumps unless under `examples/`

## Commits and credit

You are the author of your work. Commit with your own name and email, and add `Co-authored-by` lines for people who helped. Your commits keep your name when they are merged.

Write a short subject that says what changes, and a body for why when it is not obvious:

```
fix skeleton: detect NestJS @Get routes

Nest handlers were missed because the decorator regex
required a quoted path; optional path is now accepted.
```

## How a pull request gets merged

Anyone can open an issue or a pull request; you do not need to ask first. For a big change, open an issue so nobody does the same work twice. CI runs the tests, the maintainer reviews, and the change ships in the next release.

## Code of conduct

Be kind. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Security

Do not file public issues for vulnerabilities. See [SECURITY.md](SECURITY.md).

## License

By contributing you agree your work is released under the MIT License (same as the project).
