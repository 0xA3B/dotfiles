# Helper library instructions

- Keep `tools/chezmoi_modify` import-only; do not add a CLI entrypoint unless explicitly requested.
- Handle stdin, stdout, and `MergeResult` diagnostics for **Modify scripts** in
  [runtime.py](chezmoi_modify/runtime.py).
- Expose public merge helpers as text-in/text-out APIs returning `MergeResult`, with non-fatal
  diagnostics in `MergeResult.diagnostics`; leave file metadata to chezmoi.
- Raise `ChezmoiModifyError` for invalid **Managed overlays** or **Removal overlays**, invalid
  structured live input, missing source files, or unsafe source paths.
- Prefer parser-backed implementations for structured formats such as TOML, JSON, and YAML.
- Keep format-specific behavior in format-specific modules rather than adding tool-specific logic to
  generic helpers.
