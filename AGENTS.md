## OKAD

When the user runs `/okad` or asks for a system / architecture / data-flow / request-flow map,
follow the OKAD skill (`okad` skill / `skill/SKILL.md`). Prefer `okad query`, `okad path`,
and `okad explain` over grepping the whole repo once `okad-out/story.json` exists.

Install: `curl -fsSL https://raw.githubusercontent.com/Abmstpha/OKAD/main/install.sh | bash`  
(or `uv tool install okad && okad install`)

## Local agent memory

If `memory/` exists (gitignored), read `memory/INDEX.md` first, then `PRODUCT.md`,
`ARCHITECTURE.md`, `CONVENTIONS.md`, and `SESSION.md` before changing the project.
Update `SESSION.md` when you finish meaningful work.

Do not narrate work as checklist theater (`Scaffold…`, `✔ Build…`). Prefer normal
engineering updates and conventional commit messages (see CONTRIBUTING.md).

## Commits

Commit with the name and email of the person whose work it is. Never rewrite someone else's authorship.
