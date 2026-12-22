# Project instructions

## Purpose

This repository maintains a public-safe, reproducible personal baseline for machine setup with
chezmoi, authored for a single maintainer rather than external users. Machines are currently macOS;
the repository is moving toward portable macOS and Linux support (Windows is out of scope),
consolidated configuration across coding-agent harnesses, and unified editor and keybinding
conventions across tools.

Preserve these invariants:

- Managed dotfiles apply cleanly from `managed/` with `chezmoi apply`, leaving room for local and
  **Secondary source** overlays.
- The repository stays safe to publish openly: private, work-only, secret, and machine-local state
  stays outside tracked files, routed to a private **Secondary source** or local machine state.

## Repository model

- `.chezmoiroot` points chezmoi at `managed/`. When editing configuration, treat the applicable
  source state under `managed/` as authoritative; inspect live files under `$HOME` only when
  diagnosing local drift or machine-specific behavior.
- Keep repository tooling outside `managed/` unless it must be part of the chezmoi source state.
- Keep local working artifacts under `.local/`, not tracked project state.

## Nested instructions

- Before reading or editing files under `managed/`, read [managed/AGENTS.md](managed/AGENTS.md).
- Before editing coding-agent configuration under `managed/.chezmoitemplates/agents/`,
  `managed/.chezmoitemplates/claude/`, `managed/private_dot_claude*/`, `managed/private_dot_codex/`,
  `managed/private_dot_gemini/`, or `managed/private_dot_t3/`, read
  [docs/agent-configuration.md](docs/agent-configuration.md).
- Before reading or editing files under `managed/dot_config/nvim/`, read
  [managed/dot_config/nvim/AGENTS.md](managed/dot_config/nvim/AGENTS.md).
- Before reading or editing files under
  `managed/private_Library/private_Application Support/private_Code/User/`, read
  [managed/private_Library/private_Application Support/private_Code/User/AGENTS.md](<managed/private_Library/private_Application Support/private_Code/User/AGENTS.md>).
- Before reading or editing files under `managed/private_dot_codex/rules/`, read
  [managed/private_dot_codex/rules/AGENTS.md](managed/private_dot_codex/rules/AGENTS.md).
- Before reading or editing files under `tests/`, read [tests/AGENTS.md](tests/AGENTS.md).
- Before reading or editing files under `tools/`, read [tools/AGENTS.md](tools/AGENTS.md).

## Public and private boundaries

- Do not add private work endpoints, internal package indexes, credentials, tokens,
  employer-specific configuration, or machine-local values to tracked files; put content private to
  a **Secondary source** in that source's own repository. Template and ignore logic control whether
  public-safe source content is applied, not whether tracked private content is safe.
- Write each target from exactly one source. Before adding a `managed/` file, check that no
  **Secondary source** writes its target; route secondary content into shared tools through drop-in
  directories, `includeIf`, or environment variables instead. For a target with none of those
  routes, use an **Overlay directory**
  ([ADR 0002](docs/adr/0002-primary-source-composes-overlay-directories.md)).
- Before changing how `dotfiles` applies secondary sources or the `managed-*` layout, read
  [ADR 0001](docs/adr/0001-secondary-sources-as-nested-repositories.md).
- In tracked Markdown and other public-facing repo content, do not use absolute local filesystem
  paths such as `/Users/...`.

## Project conventions

- Squash-merge pull requests with Conventional Commit titles; use Conventional Commits as the
  default for topic-branch commits and direct commits to `main`.
- Default to a topic branch and pull request. On `main`, you may commit and push small,
  self-contained declarative changes directly (such as a Brewfile entry, Neovim lockfile update,
  single setting or **Managed overlay** key, or doc fix) when they touch no executable logic,
  branching templates, repository tooling, or the public/private boundary.
- Use the `mise.toml` task surface (`mise run`) for validation and formatting instead of raw tool
  commands. Run `mise run check` as the default full local gate, or the smallest relevant targeted
  task when narrowing validation.
- When you add or rename a source file whose final suffix does not identify its language (including
  extensionless files and `.tmpl` sources) and no existing pattern covers the file, add it to
  `files.associations` in `.vscode/settings.json` and to `file_types` in `.zed/settings.json`,
  mapping it to each editor's closest language. Skip an editor that has no such language, such as
  Zed for `dot_vimrc.tmpl`. In the same change, review `.editorconfig` and add the narrowest
  matching section when the applicable rules do not supply the formatter dialect or indentation.
- Treat `AGENTS.md` as canonical agent guidance; sibling `CLAUDE.md` files must import `@AGENTS.md`
  and may add Claude-specific guidance only when it doesn't belong in `AGENTS.md`.
- Use file-relative targets for Markdown links. Use repository-root-relative paths in prose and code
  spans, except for unambiguous same-directory filenames.

## Dependency policy

Apply `engineering:dependency-policy`, with these additions:

- Renovate is the updater. Once CI passes, it automerges every update that changes only a lockfile
  and every GitHub Actions and pre-commit update. It holds for review every update that rewrites a
  version in `package.json`, `pyproject.toml`, PEP 723 metadata, or `mise.toml`.
- Update Node.js majors and Python feature releases, such as 3.14 to 3.15, by hand, and keep their
  Renovate updates disabled in `.github/renovate.jsonc`. Renovate takes their in-range releases only
  through weekly lockfile maintenance.
- In `managed/dot_config/mise/config.toml`, the machine-wide mise config, which has no lockfile and
  which CI never installs, write Python as a feature-release prefix such as `python = "3.15"`,
  Node.js as `lts`, and every other tool, including other runtimes, as `latest`. Projects pin their
  own runtime versions, so the machine-wide versions serve only directories without a pin.
- Pin each external in `managed/.chezmoiexternal.toml.tmpl` to a release tag and its
  `checksum.sha256`; Renovate does not track them.

## Ubiquitous language

Use these terms, with these meanings, in conversation, code, tests, and documents. When a request,
or code the task changes, uses an alias to avoid or uses a term with a different meaning, say so
before you continue. Change this section through `engineering:ubiquitous-language`.

- **Managed overlay**: A repo-owned file, usually named `*.managed.*` or kept in an **Overlay
  directory**, that authoritatively sets selected keys or settings in a live target while preserving
  unrelated live configuration. Aliases to avoid: managed file, sidecar, layer.
- **Overlay directory**: A source-only directory named after its target with a `.d` suffix, such as
  `private_dot_claude/settings.json.d/`, that holds overlays for one **Modify script**, unlike a
  drop-in directory, which the target's own tool reads. Aliases to avoid: settings.d, layer
  directory.
- **Removal overlay**: A repo-owned file such as `*.remove.toml` that deletes a live setting when
  its key and value match a retired setting, or, for an `unset__<key>` entry, whatever its value.
- **Modify script**: A chezmoi `modify_` script or modify template that transforms existing
  target-file content instead of replacing the whole file. Aliases to avoid: merge script,
  transform.
- **Primary source**: The chezmoi source state in this repository's `managed/` directory, applied by
  plain `chezmoi`. Aliases to avoid: personal source.
- **Secondary source**: A separate Git repository checked out at `managed-<name>/` in this
  repository and applied by the `dotfiles` wrapper. Aliases to avoid: work repo (for the general
  concept), overlay repo, sub-source.

Relationships:

- A **Modify script** applies one **Managed overlay**, or the overlays of one **Overlay directory**,
  to its live target file.
- Each **Modify script** applies **Removal overlays** independently to live settings. A **Managed
  overlay** from any active source takes precedence over a removal.
- A **Modify script** in the **Primary source** composes the **Managed overlays** of its **Overlay
  directory** from the **Primary source**, then from the same path in each **Secondary source**
  alphabetically, and within each source in file-name order, so a `10-` or `20-` name prefix sets
  the order; later overlays override values and add array entries
  ([ADR 0002](docs/adr/0002-primary-source-composes-overlay-directories.md)).
- `dotfiles` applies the **Primary source** first, then each **Secondary source** alphabetically,
  each with its own chezmoi state
  ([ADR 0001](docs/adr/0001-secondary-sources-as-nested-repositories.md)).
