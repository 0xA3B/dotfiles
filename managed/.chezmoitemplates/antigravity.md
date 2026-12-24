## Command execution

- In non-interactive shells, use `mise exec --` for commands that depend on the project's mise
  environment.
- Keep commands in the terminal sandbox by default. Request `BypassSandbox: true` for commit
  signing, SSH, Git over HTTPS, service commands that need protected credentials or blocked hosts,
  and nested agents. Keep local help and version checks sandboxed.
- Run nested agents non-interactively with `claude -p`, `codex exec` or `agy -p`.

## Workspace conventions

- Antigravity CLI loads rules from the launch directory up to the repository root. Before reading or
  editing files below the launch directory, check for applicable `AGENTS.md` or `GEMINI.md` files
  along the path to the target.
- Ask clarifying questions in plain text instead of calling `ask_question`.
