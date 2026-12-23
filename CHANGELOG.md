# Changelog

All notable changes to OKAD are documented here.

Format inspired by [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
OKAD follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Planned

- Richer multi-language extractors (Go, Rails, Nest deeper)
- SVG / GraphML export

## [0.16.0] — 2026-12-23

### Added

- Calls through a client that adds the base path, such as `shopApi("POST", "/carts")` or an axios `baseURL`, are linked to their routes (#15)

### Fixed

- Unclosed type arguments and long runs of blank lines in TypeScript no longer stall a scan (#15)

## [0.15.0] — 2026-12-23

### Added

- `okad explain` lists every route or screen inside a grouped node, and finds the group from one of them (#12)

### Fixed

- Tables that a later migration drops or renames are no longer counted (#11)
- Database helpers that only scripts and tools use are no longer drawn as stores of the app (#13)

## [0.14.0] — 2026-12-23

### Added

- `okad diff` shows what changed between two story maps (@eminyous, #3)
- `okad update --github` and `install.sh --github` install the unreleased version (@eminyous, #2)
- Libraries and command-line tools: the map starts at their commands and public modules (@eminyous, #8)
- Actix `web::resource` routes (@eminyous, #6)

### Fixed

- Malformed Rust files no longer crash or stall a scan (@eminyous, #4)
- Each Rust route is linked only to what its handler uses, not to everything in its file (@eminyous, #6)
- `super` inside an inline Rust module, such as `mod tests { }`, no longer links a file to its parent

## [0.13.0] — 2026-12-23

### Added

- C and C++: `#include` links, a header and its source file as one part, programs, Crow and cpp-httplib routes
- Rust: Axum, Actix and Rocket routes, programs, and common database and service crates

### Fixed

- Rust links were mostly missing: `use` trees, `super`, `self`, nested modules, re-exports and Cargo workspaces now resolve
- `okad update` and `install.sh` install the latest release instead of unreleased code from GitHub

### Changed

- Contributors commit under their own name; the rule and the hooks that said otherwise are gone
- The README is shorter, with examples that work on the sample shop

## [0.12.2] — 2026-12-23

### Fixed

- The logo and links in the README were broken on the PyPI page

### Changed

- OKAD is on PyPI, so the docs install it by name: `uv tool install okad`

## [0.12.1] — 2026-12-23

### Fixed

- `okad deps` said "0 files match" for a file with no links

### Changed

- The skill points to the install page without naming PyPI

## [0.12.0] — 2026-12-23

### Added

- Real dependency links in the skeleton: imports (JS/TS with aliases and workspaces, Python, Go,
  Java, Kotlin, Rust, PHP, Ruby), HTTP calls to routes, page navigation, table reads and writes,
  and about 35 outside services
- Handler-level links when many routes share a file, and lookup through index files that re-export
- `okad deps <file>`: imports, users, and how many files a change can affect
- Routes from Django, Spring, Laravel, Go, SvelteKit, Nuxt, and CLI commands
- Viewer: whole-system column view, search, zoom and pan, pinned selection with clickable links,
  light and dark themes, keyboard access
- `finalize` prints what it corrected or dropped in the draft

### Changed

- `skeleton.md`, the skill and query output use far fewer tokens; `query` defaults to 600
- Skeleton ids are readable (`route:POST:/api/orders`), without hashes. Drafts written against
  0.11 skeleton ids need a new `/okad` run
- Large route and screen sets are grouped by path instead of cut off
- `okad install` writes to the current folder only with `--project`
- The viewer opens on the system, hides empty views, and dashes only mean "inferred"
- `networkx` is no longer a dependency

### Fixed

- Projects inside a folder named `build`, `dist` or similar were read as empty
- Authored nodes could be dropped from the map in favour of skeleton guesses
- `.gitignore` was ignored, so generated code and nested checkouts were mapped

### Security

- The skill no longer falls back to `pip install okad`, a PyPI name this project does not own,
  nor to `pip install -e .`, which ran the setup code of the repo being mapped
- Symlinks are not followed, and git runs with repo-configured programs disabled
- `story.html` has a content security policy that blocks all network access; web fonts removed

## [0.2.0] — 2026-07-20

### Added

- Story map v2 viz: pan/zoom fit-to-laptop, animated node cards, flowing edges
- **Agents & tools** tab (+ `agents` in story draft / `story.json`)
- Mermaid sequence panel for journeys, requests, agents
- `okad render` to rebuild `story.html` from existing `story.json`
- Version chips in the HTML header (`okad X.Y.Z` · `story vN`)

### Changed

- Install path documents `pipx --backend pip` / `curl | bash` for Homebrew Macs

## [0.1.0] — 2026-07-20

### Added

- Initial public release
- CLI: `detect`, `skeleton`, `finalize`, `build`, `query`, `path`, `explain`, `install`, `open`
- Story model: layers, journeys, request paths, data flows
- Elegance caps so maps stay readable (~60 nodes)
- Interactive `story.html` (Architecture / Journeys / Requests / Data flow)
- `/okad` skill for Claude Code, Codex, Cursor, AGENTS.md hosts
- Smoke tests and MIT license

[Unreleased]: https://github.com/Abmstpha/OKAD/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Abmstpha/OKAD/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Abmstpha/OKAD/releases/tag/v0.1.0
