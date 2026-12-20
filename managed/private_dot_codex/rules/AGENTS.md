# Codex rules instructions

## Safety

- Do not add rules that broadly allow shell wrappers such as `bash -lc` or `zsh -lc`.
- Prefer first-class command rules over allowing generic API or scripting entry points.

## Rule authoring

- Leave routine commands unmatched when the sandbox already provides the intended access.
- Choose each rule's decision by risk:
  - `allow`: prefer exact prefixes, and allow a command only when every matched invocation may run
    outside the sandbox without review; add narrower overlapping `prompt` or `forbidden` rules for
    exceptional forms.
  - `prompt`: dependency or toolchain changes, publication, commands that fetch and run new code,
    and command-family prefixes where material risk remains inside the sandbox or network profile or
    unsafe flags can appear at arbitrary positions (auto-review evaluates eligible prompts only when
    configured and the approval policy stays interactive).
  - `forbidden`: prefer exact prefixes for commands that must never run.
- Group alternatives in a `pattern` union only when the grouped commands share the same intent and
  risk profile.
- When decisions overlap, rely on Codex's `forbidden` > `prompt` > `allow` precedence and prove the
  intended result with examples.
- `pattern` matches argv positions exactly; add explicit rules for leading flags such as `-C` rather
  than assuming they match.
- In `package-managers.rules`, use `review_package_command` for every prompt rule except mise's own
  commands so direct calls and `mise exec --` forms stay synchronized. Leave routine runners
  (`npm run`, `pnpm exec`, `uv run` without added dependencies, `mise run`) unmatched.
- Define common absolute installation paths in `host-executables.rules.tmpl`, keep its mise
  installation paths synchronized with `package.json#devEngines.runtime` and `mise.toml`, and when
  adding or changing a `prompt` or `forbidden` rule, check both basename and absolute-path forms
  together with `--resolve-host-executables` against rendered rules.
- Add `match` and `not_match` examples to every rule as inline unit tests: cover the base case,
  realistic variants with extra arguments, nearby commands or reordered argv that must not match,
  and overlapping precedence cases.

## Validation

- After editing a `.rules` file, run `codex execpolicy check` against representative unmatched,
  `allow`, `prompt`, `forbidden`, and overlapping commands (at least one per modified file), and run
  `mise run test` (`tests/test_harnesses.py::test_codex_command_decisions` loads every rendered
  `*.rules` file with `--resolve-host-executables` end-to-end).

```sh
codex execpolicy check --pretty --rules managed/private_dot_codex/rules/git.rules -- git add README.md
```

- To verify host-executable resolution for a specific command directly, pass both the rendered
  `host-executables.rules` and the target `.rules` file with `--resolve-host-executables` (for
  example, against `/usr/bin/git add README.md`).
- These checks do not modify live rules under `~/.codex/rules`; run `chezmoi apply` to materialize
  changes and restart Codex so new sessions load the updated policy.
