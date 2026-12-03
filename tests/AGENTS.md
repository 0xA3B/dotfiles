# Test Conventions

## Scope

These instructions apply when writing or reviewing tests under `tests`.

## Test seams

Test each kind of code through its seam, and fake only process, network, clock, and filesystem
edges:

- **Helper library (`tools/chezmoi_modify`):** call the public helper with text and assert the
  returned text and diagnostics. Use temporary files and environment variables only for file-backed
  behavior such as `CHEZMOI_SOURCE_DIR` resolution.
- **Python scripts in `managed/dot_local/bin`:** import the script with `support.load_script` and
  call `main()`, or a module-level function for a case that `main()` cannot reach directly. Pass
  fakes through the script's injected dependencies; when it has none, replace `subprocess.run`.
- **Shell scripts in `managed/dot_local/bin`:** copy the script into a temporary directory under its
  installed name, without the `executable_` prefix, and run it as a subprocess with stub executables
  on `PATH`. When a missing stub could fall through to a real tool, limit `PATH` to the stubs and
  system directories.
- **Behavior that depends on a real chezmoi or tmux:** drive the real tool. Request the
  `require_chezmoi` fixture or call `support.skip_unless_ci`, so a missing tool skips the test
  locally and fails it in CI.

## Assertions and fakes

- Assert on output, exit status, written files, and the arguments a script passes to another
  command. Assert on text a script passes through, such as an agent prompt, only where code reads it
  back, such as the `Progress: ` prefix the commit wrappers filter on.
- Start each stub executable with its shebang on the first line. A stub without one runs under the
  calling script's shell instead of its own.
- When a fake stands in for a real tool, keep a test that runs the same command against the real
  tool, as `test_dotfiles_chezmoi.py` does for the fake in `test_dotfiles.py`.
- When cases differ only in data, parametrize one test with readable ids; keep separate named tests
  for cases that differ in behavior.

## Helper coverage

- Cover idempotency, invalid managed overlays, source-root containment, and diagnostics for new
  helper behavior. Containment cases include absolute paths, parent traversal, and symlinks that
  escape the source root.
