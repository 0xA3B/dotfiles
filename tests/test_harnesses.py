"""Exercise the agent targets with real chezmoi in isolated homes."""

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from support import REPO

pytestmark = pytest.mark.usefixtures("require_chezmoi", "codex_stub")
# Resolve before codex_stub puts the catalog stub on PATH. CI doesn't install the Codex CLI.
CODEX_CLI = shutil.which("codex")
BOOTSTRAP = "run_onchange_before_05-skills-checkout.sh"
SKILLS_FETCH = "https://github.com/0xA3B/skills.git"
SKILLS_PUSH = "git@github.com:0xA3B/skills.git"


@pytest.fixture
def codex_stub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep catalog lookups independent of the developer's Codex installation."""
    binary = tmp_path / "bin/codex"
    binary.parent.mkdir()
    binary.write_text(
        '#!/bin/sh\n[ "$*" = "debug models --bundled" ] || exit 2\n'
        'cat "$CODEX_HOME/test-bundle.json"\n'
    )
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", f"{binary.parent}{os.pathsep}{os.environ['PATH']}")
    return binary


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """Copy only agent targets, excluding unrelated actions and external downloads."""
    source = tmp_path / "managed"
    source.mkdir()
    (tmp_path / "tools").symlink_to(REPO / "tools")
    shutil.copy(REPO / "managed/.chezmoiignore.tmpl", source)
    for name in (
        ".chezmoitemplates",
        "private_dot_claude",
        "private_dot_claude-personal",
        "private_dot_codex",
        "private_dot_gemini",
        "private_dot_t3",
    ):
        directory = REPO / "managed" / name
        shutil.copytree(directory, source / name)
    destination = tmp_path / "home"
    destination.mkdir()
    return destination


def apply(home: Path, *, work: bool = False) -> None:
    root = home.parent
    config = root / "chezmoi.toml"
    data = f"[data]\nwork_machine = {json.dumps(work)}\n"
    if (root / "managed-work").exists():
        data += '[data.dotfiles_sources]\nwork = "git@example.invalid:work"\n'
    config.write_text(data, encoding="utf-8")
    subprocess.run(  # noqa: S603
        [  # noqa: S607
            "chezmoi",
            "--source",
            str(root / "managed"),
            "--destination",
            str(home),
            "--config",
            str(config),
            "--persistent-state",
            str(root / "state.boltdb"),
            "apply",
            "--force",
        ],
        check=True,
    )


@pytest.mark.parametrize("work", [False, True], ids=["personal", "work"])
def test_instructions_follow_the_account_and_harness(home: Path, *, work: bool) -> None:
    templates = home.parent / "managed/.chezmoitemplates"
    (templates / "agents/user.md").write_text("shared-marker\n")
    (templates / "codex.md").write_text("codex-marker\n")
    (templates / "antigravity.md").write_text("antigravity-marker\n")
    with (templates / "claude/user.md").open("a") as fragment:
        fragment.write("\nclaude-marker\n")
    apply(home, work=work)
    codex = (home / ".codex/AGENTS.md").read_text()
    claude = (home / ".claude/CLAUDE.md").read_text()
    assert "shared-marker" in claude
    assert "shared-marker" in codex
    assert "claude-marker" in claude
    assert "claude-marker" not in codex
    assert "codex-marker" in codex
    assert "codex-marker" not in claude
    assert "antigravity-marker" not in claude
    assert "antigravity-marker" not in codex
    assert ("0xA3B" in codex) is not work
    assert "0xA3B" not in claude
    assert not (home / ".codex/rules/AGENTS.md").exists()
    assert (home / ".codex/rules/ntn.rules").is_file()
    assert (home / ".codex/rules/security.rules").is_file()
    personal = home / (".claude-personal" if work else ".claude")
    settings = json.loads((personal / "settings.json").read_text())
    assert "~/.local/share/mise" in settings["sandbox"]["filesystem"]["allowWrite"]
    assert "0xA3B" in (personal / "rules/personal-services.md").read_text()
    if work:
        assert not (home / ".claude/rules/personal-services.md").exists()
        assert (personal / "CLAUDE.md").read_text() == claude
    else:
        assert not (home / ".claude-personal").exists()
        rules = (home / ".gemini/AGENTS.md").read_text()
        assert "0xA3B" in rules
        assert "shared-marker" in rules
        assert "antigravity-marker" in rules
        assert "claude-marker" not in rules
        assert "codex-marker" not in rules
        for path, key in (
            (".t3/userdata/settings.json", "defaultRuntimeMode"),
            (".gemini/antigravity-cli/settings.json", "agentMode"),
        ):
            target = home / path
            assert json.loads(target.read_text())[key] == "auto"
            assert target.stat().st_mode & 0o077 == 0


def test_codex_command_decisions(home: Path) -> None:
    """Check the final decision across rendered rules, including overlaps and wrappers."""
    if CODEX_CLI is None:
        pytest.skip("Codex CLI unavailable")
    apply(home)
    codex_home = home / ".codex"
    check = [CODEX_CLI, "execpolicy", "check", "--resolve-host-executables"]
    for rule in sorted((codex_home / "rules").glob("*.rules")):
        check.extend(["--rules", str(rule)])
    cases = {
        "git status": None,
        "git add README.md": "prompt",
        "/usr/bin/git stage README.md": "prompt",
        "npm i": "prompt",
        "npm init vite": "prompt",
        "mise up": "prompt",
        "mise exec -- npm install": "prompt",
        "mise exec -- pnpm approve-builds": "prompt",
        "mise exec -- uv run -w requests script.py": "prompt",
        "mise exec -- uv publish": "prompt",
        "mise exec -- npm run test": None,
        "security find-generic-password -w": "forbidden",
        "/usr/bin/security find-generic-password -g -s example": "forbidden",
        "security find-generic-password -wa example": "forbidden",
        "security find-generic-password -s example -w": "prompt",
    }
    for command, expected in cases.items():
        output = subprocess.check_output(  # noqa: S603
            [*check, "--", *command.split()],
            env={**os.environ, "CODEX_HOME": str(codex_home)},
        )
        assert json.loads(output).get("decision") == expected, command


def test_claude_retains_local_hooks_but_replaces_permission_and_sandbox_arrays(home: Path) -> None:
    local = {"hooks": [{"type": "command", "command": "example-local", "timeout": 10}]}
    targets = [home / account / "settings.json" for account in (".claude", ".claude-personal")]
    shortcut = '{"bindings":[{"context":"Chat","bindings":{"ctrl+alt+g":"command:local"}}]}'
    for target in targets:
        target.parent.mkdir()
        target.with_name("keybindings.json").write_text(shortcut)
        target.write_text(
            json.dumps(
                {
                    "hooks": {"SessionStart": [local], "Stop": [local]},
                    "permissions": {"allow": ["Bash(stale *)"], "deny": ["Read(~/stale)"]},
                    "sandbox": {
                        "excludedCommands": ["stale *"],
                        "filesystem": {"allowWrite": ["~/stale"]},
                    },
                }
            )
        )
    apply(home, work=True)
    first = [target.read_text() for target in targets]
    for text in first:
        settings = json.loads(text)
        groups = settings["hooks"]["SessionStart"]
        assert local in groups
        assert any("claude-env.bash" in json.dumps(group) for group in groups)
        assert settings["hooks"]["Stop"] == [local]
        assert "Bash(stale *)" not in settings["permissions"]["allow"]
        assert "Read(~/stale)" not in settings["permissions"]["deny"]
        assert "stale *" not in settings["sandbox"]["excludedCommands"]
        assert "~/stale" not in settings["sandbox"]["filesystem"]["allowWrite"]
    apply(home, work=True)
    assert [target.read_text() for target in targets] == first
    for target in targets:
        assert target.with_name("keybindings.json").read_text() == shortcut


def test_codex_enforces_managed_settings_and_keeps_unmanaged_ones(
    home: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text(
        'approval_policy = "never"\nmodel = "custom" # local\n'
        '[desktop]\ncodeFontSize = 16\n[auto_review]\npolicy = "custom policy"\n'
        '[permissions.current-workspace.filesystem]\n"~/.local/share" = "write"\n'
        '"~/.local/state" = "write"\n'
    )
    apply(home)
    text = target.read_text()
    config = tomllib.loads(text)
    assert config["model"] == "custom"
    assert config["plugins"]["engineering@0xa3b-marketplace"]["enabled"] is True
    assert "personal-workspace" in config["permissions"]
    assert "code-workspace" in config["permissions"]
    assert "# local" in text
    assert config["desktop"]["codeFontSize"] == 12
    assert config["desktop"]["composerEnterBehavior"] == "cmdAlways"
    # Without a cached or bundled policy, the policy stays as it was.
    assert config["auto_review"]["policy"] == "custom policy"
    warning = capfd.readouterr().err
    assert "models_cache.json" in warning
    assert "codex debug models --bundled" in warning
    assert "custom policy" not in warning
    assert config["approval_policy"] == "on-request"
    assert config["approvals_reviewer"] == "auto_review"
    assert config["default_permissions"] == "current-workspace"
    profile = config["permissions"]["current-workspace"]
    assert profile["extends"] == ":workspace"
    paths = profile["filesystem"]
    assert paths.get("~/.local/share") != "write"
    assert paths.get("~/.local/state") != "write"
    assert "deny" not in paths.values()
    claude = json.loads((home / ".claude/settings.json").read_text())
    assert "~/.local/share/mise" in claude["sandbox"]["filesystem"]["allowWrite"]
    for path in claude["sandbox"]["filesystem"]["allowWrite"]:
        assert paths[path] == "write"
    assert paths["~/.local/state/mise/trusted-configs"] == "read"
    for directory in ("mise/shims", "pnpm/bin", "go/bin"):
        assert paths[f"~/.local/share/{directory}"] == "read"
    assert config["features"]["network_proxy"] is True
    assert config["features"]["request_permissions_tool"] is True
    assert (home / ".codex").stat().st_mode & 0o077 == 0
    assert target.stat().st_mode & 0o077 == 0
    assert not (home / ".codex/config.toml.d").exists()
    assert not (home / ".codex/config.default.toml").exists()
    apply(home)
    assert target.read_text() == text


@pytest.mark.parametrize("work", [False, True], ids=["personal", "work"])
def test_sandbox_domains_follow_the_harness(home: Path, *, work: bool) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text(
        "[permissions.current-workspace.network.domains]\n"
        '"github.com" = "allow"\n"api.github.com" = "allow"\n'
        '"chatgpt.com" = "allow"\n"api.openai.com" = "allow"\n'
    )
    apply(home, work=work)
    config = tomllib.loads(target.read_text())
    domains = config["permissions"]["current-workspace"]["network"]["domains"]
    policy = json.loads(
        (home.parent / "managed/.chezmoitemplates/agents/allowed-domains.json").read_text()
    )
    shared = set(policy["shared"])
    assert {"registry.npmjs.org", "pypi.org", "files.pythonhosted.org"} <= shared
    assert domains == dict.fromkeys(shared | set(policy["codex"]), "allow")
    assert {"developers.openai.com", "learn.chatgpt.com", "platform.openai.com"} <= domains.keys()
    github = {"github.com", "api.github.com"}
    assert domains.keys().isdisjoint(github | {"chatgpt.com", "api.openai.com", "api.notion.com"})
    accounts = [".claude", ".claude-personal"] if work else [".claude"]
    for account in accounts:
        settings = json.loads((home / account / "settings.json").read_text())
        allowed = set(settings["sandbox"]["network"]["allowedDomains"])
        assert allowed == shared | set(policy["claude"])
        assert github <= allowed
        assert allowed.isdisjoint(policy["codex"])
    if not work:
        agy = json.loads((home / ".gemini/antigravity-cli/settings.json").read_text())
        agy_domains = {
            rule.removeprefix("read_url(").removesuffix(")")
            for rule in agy["permissions"]["allow"]
            if rule.startswith("read_url(") and rule.endswith(")")
        }
        assert agy_domains == shared | set(policy["antigravity"])
        assert "antigravity.google" in agy_domains
        assert agy_domains.isdisjoint(github | {"api.notion.com"} | set(policy["codex"]))


@pytest.mark.parametrize("work", [False, True], ids=["personal", "work"])
def test_codex_migrates_model_and_agent_defaults(home: Path, *, work: bool) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text(
        'model_reasoning_summary = "auto"\n'
        "[features]\ncode_mode = true\n"
        "[features.context_management]\nexperimental_mode = true\n"
        "[features.multi_agent_v2]\nenabled = true\nmax_concurrent_threads_per_session = 10\n"
        "[agents]\nmax_concurrent_threads_per_session = 8\n"
        '[tui]\nstatus_line = ["model"]\n'
    )
    apply(home, work=work)
    text = target.read_text()
    config = tomllib.loads(text)
    assert "model_reasoning_summary" not in config
    features = config["features"]
    assert "multi_agent_v2" not in features
    assert "code_mode" not in features
    assert "context_management" not in features
    assert features["request_permissions_tool"] is True
    assert config["agents"]["max_concurrent_threads_per_session"] == 9
    assert config["tools"]["update_plan"]["enabled"] is True
    assert config["tui"]["status_line"] == [
        "model-with-reasoning",
        "git-branch",
        "permissions",
        "context-remaining",
        "five-hour-limit",
        "weekly-limit",
    ]
    apply(home, work=work)
    assert target.read_text() == text


def test_codex_preserves_unmanaged_model_and_agent_preferences(home: Path) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text(
        'model_reasoning_summary = "concise"\n'
        "[features]\ncode_mode = false\ncontext_management = true\n"
        "[features.multi_agent_v2]\nenabled = true\nmax_concurrent_threads_per_session = 10\n"
        "wait_agent_enabled = false\n"
    )
    apply(home)
    config = tomllib.loads(target.read_text())
    assert config["model_reasoning_summary"] == "concise"
    assert config["features"]["code_mode"] is False
    assert config["features"]["context_management"] is True
    assert config["features"]["multi_agent_v2"] == {"wait_agent_enabled": False}


@pytest.mark.parametrize("work", [False, True], ids=["personal", "work"])
def test_codex_shell_environment(home: Path, *, work: bool) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    bundle = Path("/opt/homebrew/etc/ca-certificates/cert.pem")
    ca_keys = ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "CURL_CA_BUNDLE")
    homebrew_ca = dict.fromkeys(ca_keys, str(bundle))
    custom_ca = {"SSL_CERT_FILE": "/custom/cert.pem"} if work else {}
    previous = custom_ca or homebrew_ca
    target.write_text(
        "allow_login_shell = true\n[features]\nshell_snapshot = true\n"
        '[shell_environment_policy]\ninherit = "all"\nexperimental_use_profile = true\n'
        '[shell_environment_policy.set]\nPATH = "/old"\nLOCAL_SETTING = "keep"\n'
        + "".join(f'{key} = "{value}"\n' for key, value in previous.items())
    )
    apply(home, work=work)
    text = target.read_text()
    config = tomllib.loads(text)
    assert config["allow_login_shell"] is False
    assert config["features"]["shell_snapshot"] is False
    policy = config["shell_environment_policy"]
    assert policy["inherit"] == "core"
    assert policy["ignore_default_excludes"] is False
    assert "experimental_use_profile" not in policy
    env = policy["set"]
    assert env["LOCAL_SETTING"] == "keep"
    assert env["HOMEBREW_NO_UPGRADE_AUTO_UPDATES_CASKS"] == "1"
    expected_ca = homebrew_ca if bundle.exists() else custom_ca
    assert {key: env[key] for key in ca_keys if key in env} == expected_ca
    claude = json.loads((home / ".claude/settings.json").read_text())["env"]
    for key in (
        "HOMEBREW_NO_ANALYTICS",
        "HOMEBREW_NO_AUTO_UPDATE",
        "HOMEBREW_NO_ENV_HINTS",
        "HOMEBREW_PREFIX",
        "MISE_CACHE_DIR",
        "NODE_USE_SYSTEM_CA",
        "PNPM_HOME",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_RUNTIME_DIR",
        "XDG_STATE_HOME",
    ):
        assert env[key] == claude[key]
    local = Path(env["XDG_DATA_HOME"]).parent
    assert env["XDG_STATE_HOME"] == str(local / "state")
    assert env["MISE_CACHE_DIR"] == str(local.parent / ".cache/mise")
    assert env["NODE_USE_SYSTEM_CA"] == "1"
    paths = env["PATH"].split(":")
    filesystem = config["permissions"]["current-workspace"]["filesystem"]
    writable = [Path(key) for key, access in filesystem.items() if access == "write"]
    for entry in paths:
        path = Path(entry)
        if path.is_relative_to(local.parent):
            path = Path("~") / path.relative_to(local.parent)
        if any(path.is_relative_to(root) for root in writable):
            assert filesystem[str(path)] == "read"
    if work:
        assert paths.pop(0) == str(local / "bin/work")
    assert paths[:3] == [
        str(local / "bin"),
        str(local / "share/mise/shims"),
        str(local / "share/pnpm/bin"),
    ]
    assert "/opt/homebrew/bin" in paths
    assert "/usr/bin" in paths
    assert "/old" not in paths
    apply(home, work=work)
    assert target.read_text() == text


def test_codex_retires_homebrew_ca_paths_when_no_overlay_sets_them(home: Path) -> None:
    # Simulate a host without the bundle even when the test machine has Homebrew.
    overlays = home.parent / "managed/private_dot_codex/config.toml.d"
    (overlays / "10-core.toml.tmpl").write_text('[shell_environment_policy]\ninherit = "core"\n')
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    keys = ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "CURL_CA_BUNDLE")
    target.write_text(
        '[shell_environment_policy.set]\nLOCAL_SETTING = "keep"\n'
        + "".join(f'{key} = "/opt/homebrew/etc/ca-certificates/cert.pem"\n' for key in keys)
    )
    apply(home)
    env = tomllib.loads(target.read_text())["shell_environment_policy"]["set"]
    assert env == {"LOCAL_SETTING": "keep"}


def test_work_source_supplies_codex_settings_without_personal_defaults(home: Path) -> None:
    source = home.parent / "managed-work"
    (source / ".git").mkdir(parents=True)
    for directory in ("private_dot_claude", "private_dot_claude-personal"):
        (source / directory / "settings.json.d").mkdir(parents=True)
    overlays = source / "private_dot_codex/config.toml.d"
    overlays.mkdir(parents=True)
    (overlays / "50-work.toml").write_text(
        '[permissions.current-workspace.network.domains]\n"example.invalid" = "allow"\n'
    )
    apply(home, work=True)
    config = tomllib.loads((home / ".codex/config.toml").read_text())
    assert "auto_review" not in config
    assert "plugins" not in config
    assert "marketplaces" not in config
    filesystem = config["permissions"]["current-workspace"]["filesystem"]
    assert "deny" not in filesystem.values()
    assert "personal-workspace" not in config["permissions"]
    assert (
        config["permissions"]["current-workspace"]["network"]["domains"]["example.invalid"]
        == "allow"
    )


def test_personal_harnesses_keep_local_state_and_apply_restrictions(home: Path) -> None:
    t3 = home / ".t3/userdata/settings.json"
    t3.parent.mkdir(parents=True)
    t3.write_text('{"defaultRuntimeMode":"full-access","providers":{"local":true}}')
    agy = home / ".gemini/antigravity-cli/settings.json"
    agy.parent.mkdir(parents=True)
    trusted_workspace = str(home / "trusted")
    agy.write_text(
        json.dumps(
            {
                "verbosity": "low",
                "model": "Gemini 4 Neon (High)",
                "trustedWorkspaces": [trusted_workspace],
                "permissions": {
                    "allow": ["command(stale)", "read_url(stale.example)"],
                    "ask": ["command(stale-ask)"],
                    "deny": ["command(stale-deny)"],
                },
            }
        )
    )
    apply(home)
    assert json.loads(t3.read_text()) == {
        "defaultRuntimeMode": "auto",
        "providers": {"local": True},
    }
    settings = json.loads(agy.read_text())
    assert settings["$schema"] == "https://antigravity.google/schemas/v1/settings.json"
    assert settings["verbosity"] == "low"
    assert settings["model"] == "Gemini 4 Neon (High)"
    assert settings["trustedWorkspaces"] == [trusted_workspace]
    assert settings["agentMode"] == "auto"
    assert settings["enableTerminalSandbox"] is True
    assert settings["toolPermission"] == "proceed-in-sandbox"

    # Authoritative overlay replacement drops stale permission grants and restrictions.
    perms = settings["permissions"]
    assert "command(stale)" not in perms["allow"]
    assert "read_url(stale.example)" not in perms["allow"]
    assert "command(stale-ask)" not in perms["ask"]
    assert "command(stale-deny)" not in perms["deny"]

    # Every rule matches Antigravity's official settings schema permissionRule pattern.
    rule_pattern = re.compile(
        r"^(command|read_file|write_file|read_url|execute_url|mcp|unsandboxed)\(.*\)$"
    )
    for bucket in ("allow", "ask", "deny"):
        for rule in perms[bucket]:
            assert rule_pattern.match(rule), rule

    def command_targets(rules: list[str]) -> set[str]:
        return {
            rule.removeprefix("command(").removesuffix(")")
            for rule in rules
            if rule.startswith("command(") and rule.endswith(")")
        }

    allow_commands = command_targets(perms["allow"])
    ask_commands = command_targets(perms["ask"])
    deny_commands = command_targets(perms["deny"])
    assert {"gh pr view", "opsvc whoami"} <= allow_commands
    # No ask or deny prefix rule may shadow an allowed command (Deny > Ask > Allow).
    for allowed in allow_commands:
        allowed_tokens = allowed.split()
        for restricted in ask_commands | deny_commands:
            restricted_tokens = restricted.split()
            assert allowed_tokens[: len(restricted_tokens)] != restricted_tokens, (
                allowed,
                restricted,
            )
    assert not any(command.startswith("gh auth status") for command in allow_commands)

    assert ask_commands == {
        "sudo",
        "agy",
        "claude",
        "codex",
        "gh auth login",
        "gh auth logout",
        "gh auth refresh",
        "gh auth switch",
        "npm publish",
        "pnpm publish",
        "uv publish",
        "mise trust",
        "direnv allow",
        "pnpm approve-builds",
        "op",
        "security",
    }
    home_dir = str(Path.home())
    for relative in (
        ".config",
        ".local/share/mise/shims",
        ".local/share/pnpm/bin",
        ".local/share/go/bin",
    ):
        assert f"write_file({home_dir}/{relative})" in perms["ask"]

    assert deny_commands == {
        "agy --dangerously-skip-permissions",
        "claude --dangerously-skip-permissions",
        "claude --allow-dangerously-skip-permissions",
        "claude --permission-mode bypassPermissions",
        "claude --permission-mode=bypassPermissions",
        "codex --yolo",
        "codex --dangerously-bypass-approvals-and-sandbox",
        "codex --sandbox danger-full-access",
        "codex -s danger-full-access",
        "codex exec --yolo",
        "codex exec --dangerously-bypass-approvals-and-sandbox",
        "codex exec --sandbox danger-full-access",
        "codex exec -s danger-full-access",
        "gh auth token",
        "gh auth status --show-token",
        "gh auth status -t",
        "gh auth status --active --show-token",
        "gh auth status --active -t",
        "gh auth status --hostname github.com --show-token",
        "gh auth status --hostname github.com -t",
        "gh auth status --active --hostname github.com --show-token",
        "gh auth status --active --hostname github.com -t",
        "ntn auth token",
        "security find-generic-password -g",
        "security find-generic-password -w",
    }
    assert f"write_file({home_dir}/.local/state/mise/trusted-configs)" in perms["deny"]

    uid = os.getuid()
    writable_template = (
        home.parent / "managed/.chezmoitemplates/agents/writable-paths.json"
    ).read_text()
    expected_writes = {
        f"write_file({home_dir}/{entry.removeprefix('~/')})"
        for entry in json.loads(writable_template.replace("{{ .chezmoi.uid }}", str(uid)))
    }
    actual_writes = {
        rule for rule in perms["allow"] if rule.startswith("write_file(") and rule.endswith(")")
    }
    assert f"write_file({home_dir}/.local/share/mise)" in actual_writes
    assert actual_writes == expected_writes
    assert not any(rule.startswith("write_file(~/") for rule in perms["allow"])

    claude = json.loads((home / ".claude/settings.json").read_text())
    for path in (
        ".aws/credentials",
        ".aws/sso",
        ".aws/cli/cache",
        ".claude/.credentials.json",
        ".codex/auth.json",
        ".gnupg",
        ".netrc",
    ):
        claude_patterns = {f"Read(~/{path})", f"Read(~/{path}/**)"}
        assert claude_patterns.intersection(claude["permissions"]["deny"])
        assert f"read_file({home_dir}/{path})" in perms["deny"]
    assert f"read_file({home_dir}/.ssh)" in perms["deny"]
    assert not (t3.parent / "settings.managed.json").exists()
    assert not (agy.parent / "settings.managed.json").exists()
    assert not (agy.parent / "settings.json.d").exists()
    manifest = home / ".gemini/config/skills.json"
    assert json.loads(manifest.read_text()) == {"entries": [{"path": "~/.agents/skills"}]}
    local = '{"entries":[{"path":"~/chosen-skills"}]}'
    manifest.write_text(local)
    previous = agy.read_text()
    apply(home)
    assert agy.read_text() == previous
    assert manifest.read_text() == local

    # Reordering managed string arrays in the live file is treated as a semantic no-op.
    reordered = json.loads(previous)
    reordered["permissions"]["deny"] = list(reversed(reordered["permissions"]["deny"]))
    reordered_text = f"{json.dumps(reordered, indent=2)}\n"
    agy.write_text(reordered_text)
    apply(home)
    assert agy.read_text() == reordered_text


@pytest.fixture
def checkout(home: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect the public clone to a disposable local repository and forbid network Git."""
    shutil.copy(REPO / "managed" / BOOTSTRAP, home.parent / "managed")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    origin = home.parent / "origin"
    origin.mkdir()
    (origin / "plugins").mkdir()
    (origin / "plugins/example").write_text("upstream")
    git(origin, "init", "--quiet")
    git(origin, "add", "plugins")
    git(origin, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", "init")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{origin.as_uri()}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", SKILLS_FETCH)
    return home / "Code/personal/open-source/skills"


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=checkout,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_skills_checkout_uses_https_fetch_and_ssh_push(home: Path, checkout: Path) -> None:
    apply(home)
    plugin = checkout / "plugins/example"
    assert plugin.read_text() == "upstream"
    assert git(checkout, "config", "--get-all", "remote.origin.url") == SKILLS_FETCH
    assert git(checkout, "config", "--get-all", "remote.origin.pushurl") == SKILLS_PUSH
    manifest = home / ".gemini/config/plugins.json"
    assert json.loads(manifest.read_text()) == {"entries": [{"path": str(plugin.parent)}]}
    assert manifest.stat().st_mode & 0o077 == 0

    local = '{"entries":[{"path":"~/other","exclude":["demo"]}]}'
    manifest.write_text(local)
    apply(home)
    assert manifest.read_text() == local


@pytest.mark.parametrize(
    "url",
    [SKILLS_FETCH, SKILLS_PUSH, "ssh://git@github.com/0xA3B/skills"],
    ids=["https", "scp", "ssh"],
)
def test_existing_skills_checkout_keeps_local_work(home: Path, checkout: Path, url: str) -> None:
    git(home, "clone", SKILLS_FETCH, str(checkout))
    git(checkout, "remote", "set-url", "origin", url)
    git(checkout, "switch", "-c", "local-edits")
    plugin = checkout / "plugins/example"
    plugin.write_text("in progress")
    head = git(checkout, "rev-parse", "HEAD")
    origin = home.parent / "origin"
    git(
        origin,
        "-c",
        "user.name=T",
        "-c",
        "user.email=t@example.invalid",
        "commit",
        "--allow-empty",
        "-qm",
        "advance upstream",
    )
    assert git(origin, "rev-parse", "HEAD") != head
    apply(home)
    assert git(checkout, "rev-parse", "HEAD") == head
    assert git(checkout, "config", "--get-all", "remote.origin.url") == SKILLS_FETCH
    assert git(checkout, "config", "--get-all", "remote.origin.pushurl") == SKILLS_PUSH
    assert git(checkout, "branch", "--show-current") == "local-edits"
    assert plugin.read_text() == "in progress"


def test_skills_checkout_rejects_unrelated_directory(home: Path, checkout: Path) -> None:
    checkout.mkdir(parents=True)
    with pytest.raises(subprocess.CalledProcessError):
        apply(home)
    assert not (home / ".gemini/config/plugins.json").exists()
    assert not list(checkout.iterdir())


@pytest.mark.parametrize(
    ("fetch", "push"),
    [
        ([SKILLS_FETCH, "https://example.invalid/other.git"], []),
        ([SKILLS_FETCH], ["https://example.invalid/other.git"]),
        (["https://example.invalid/other.git"], [SKILLS_PUSH]),
        ([SKILLS_FETCH], [SKILLS_PUSH, "https://example.invalid/other.git"]),
    ],
    ids=["multiple-fetch", "wrong-push", "wrong-fetch", "multiple-push"],
)
def test_skills_checkout_preserves_unexpected_remotes(
    home: Path, checkout: Path, fetch: list[str], push: list[str]
) -> None:
    git(home, "clone", SKILLS_FETCH, str(checkout))
    git(checkout, "config", "--unset-all", "remote.origin.url")
    for key, urls in (("url", fetch), ("pushurl", push)):
        for url in urls:
            git(checkout, "config", "--add", f"remote.origin.{key}", url)
    previous = (checkout / ".git/config").read_bytes()
    with pytest.raises(subprocess.CalledProcessError):
        apply(home)
    assert (checkout / ".git/config").read_bytes() == previous
    assert not (home / ".gemini/config/plugins.json").exists()


@pytest.mark.usefixtures("checkout")
def test_work_skips_personal_harnesses(home: Path) -> None:
    apply(home, work=True)
    assert {path.name for path in home.iterdir()} == {".claude", ".claude-personal", ".codex"}


@pytest.mark.parametrize(
    ("legacy", "reason"),
    [
        ('sandbox_mode = "read-only"', "sandbox_mode"),
        ("[sandbox_workspace_write]\nnetwork_access = false", "sandbox_workspace_write"),
        ('auto_review = "oops"', "auto_review"),
        ('permissions = "oops"', "permissions"),
        (
            "[permissions.current-workspace]\nnetwork = false",
            "permissions.current-workspace.network",
        ),
        ("[permissions]\ncurrent-workspace = false", "permissions.current-workspace"),
        (
            "[permissions.current-workspace]\nfilesystem = []",
            "permissions.current-workspace.filesystem",
        ),
    ],
)
def test_incompatible_config_stops_migration_without_changes(
    home: Path, legacy: str, reason: str, capfd: pytest.CaptureFixture[str]
) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text(legacy)
    with pytest.raises(subprocess.CalledProcessError):
        apply(home)
    error = capfd.readouterr().err
    assert "modify_private_config.toml:" in error
    assert reason in error
    assert "Traceback" not in error
    assert target.read_text() == legacy


def model_catalog(policy: str) -> str:
    models = [
        {"slug": "gpt-example", "model_messages": {"auto_review": {"policy": None}}},
        {"slug": "codex-auto-review", "model_messages": {"auto_review": {"policy": policy}}},
    ]
    return json.dumps({"models": models})


def write_model_catalog(home: Path, policy: str) -> None:
    cache = home / ".codex/models_cache.json"
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(model_catalog(policy))


@pytest.mark.parametrize("work", [False, True], ids=["personal", "work"])
def test_codex_appends_the_account_review_rules_to_the_catalog_policy(
    home: Path, *, work: bool
) -> None:
    write_model_catalog(home, "## Built-in policy\n\n- Deny secrets.\n")
    apply(home, work=work)
    target = home / ".codex/config.toml"
    text = target.read_text()
    policy = tomllib.loads(text)["auto_review"]["policy"]
    assert policy.startswith(
        "## Built-in policy\n\n- Deny secrets.\n\n## Account policy additions\n"
    )
    assert "### Hard denials\n\n- Credential Extraction: Printing" in policy
    assert "the user must name the agent and the sandbox or approval override" in policy
    assert "the user must name the package and destination" in policy
    assert ("the user must name plain op and the target vault or item" in policy) is not work
    auto_mode = json.loads((home / ".claude/settings.json").read_text())["autoMode"]
    personal = home / (".claude-personal" if work else ".claude")
    personal_rules = json.loads((personal / "settings.json").read_text())["autoMode"]
    host = "github-personal" if work else "github.com"
    for key in ("environment", "allow"):
        assert f"git@{host}:0xA3B/" in json.dumps(personal_rules[key])
    assert ("github-personal" in json.dumps(personal_rules)) is work
    assert ("git@github.com:0xA3B/" in json.dumps(personal_rules)) is not work
    assert "github-personal" not in policy
    assert ("git@github.com:0xA3B/" in policy) is not work
    sections = re.split(
        r"^### (.+)\n\n", policy.split("## Account policy additions\n")[1], flags=re.M
    )
    titles = sections[1::2]
    assert titles == [
        "Environment and trusted boundaries",
        "Contextual allowances",
        "Require explicit user authorization",
        "Hard denials",
    ]
    for key, body in zip(
        ("environment", "allow", "soft_deny", "hard_deny"), sections[2::2], strict=True
    ):
        rules = [rule for rule in auto_mode[key] if rule != "$defaults"]
        bullets = body.strip().split("\n")
        assert len(bullets) == len(rules)
        for bullet, rule in zip(bullets, rules, strict=True):
            # Compare rule names only; Claude-only annotations follow the name.
            name = re.split(r" \[| \(|:", rule, maxsplit=1)[0]
            assert bullet.startswith(f"- {name}")
    assert ("Notion Token Extraction" in policy) is not work
    for claude_only in ("$defaults", "[named+specifics", "(overrides default)"):
        assert claude_only not in policy
    apply(home, work=work)
    assert target.read_text() == text

    write_model_catalog(home, "## Updated policy\n")
    apply(home, work=work)
    assert tomllib.loads(target.read_text())["auto_review"]["policy"].startswith(
        "## Updated policy\n\n## Account policy additions\n"
    )


@pytest.mark.parametrize(
    "cache", [None, '{"models":[]}', model_catalog(" ")], ids=["absent", "no-reviewer", "blank"]
)
def test_codex_uses_bundled_policy_until_cache_is_ready(home: Path, cache: str | None) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text('[auto_review]\npolicy = "stale"\n')
    (target.parent / "test-bundle.json").write_text(model_catalog("Bundled policy"))
    if cache is not None:
        (target.parent / "models_cache.json").write_text(cache)
    work = home.parent / "managed-work"
    (work / ".git").mkdir(parents=True)
    rules = work / "private_dot_claude/settings.json.d"
    rules.mkdir(parents=True)
    rule = "Deployment [named+specifics — **must name:** the deployment target]: Deploying code."
    (rules / "50-work.jsonc").write_text(json.dumps({"autoMode": {"soft_deny": [rule]}}))
    apply(home, work=True)
    first = target.read_text()
    policy = tomllib.loads(first)["auto_review"]["policy"]
    assert policy.startswith("Bundled policy\n\n## Account policy additions")
    assert "the user must name the deployment target" in policy
    assert "Notion Token Extraction" not in policy
    apply(home, work=True)
    assert target.read_text() == first
    write_model_catalog(home, "Cached policy")
    apply(home, work=True)
    assert tomllib.loads(target.read_text())["auto_review"]["policy"].startswith("Cached policy")


def test_codex_can_load_the_installed_bundle_without_a_cache(home: Path, codex_stub: Path) -> None:
    codex_stub.unlink()
    if shutil.which("codex") is None:
        pytest.skip("Codex CLI unavailable")
    apply(home)
    policy = tomllib.loads((home / ".codex/config.toml").read_text())["auto_review"]["policy"]
    base, _, rules = policy.partition("## Account policy additions")
    assert base.strip()
    assert "Credential Extraction" in rules


@pytest.mark.parametrize(
    ("cache", "fails"),
    [
        ("{not json", True),
        (json.dumps({"models": [{"slug": "gpt-example"}]}), False),
        (
            json.dumps(
                {
                    "models": [
                        {
                            "slug": "codex-auto-review",
                            "model_messages": {"auto_review": {"policy": " "}},
                        }
                    ]
                }
            ),
            False,
        ),
    ],
    ids=["invalid-json", "missing-slug", "blank-policy"],
)
def test_codex_handles_an_unusable_model_catalog(
    home: Path, capfd: pytest.CaptureFixture[str], cache: str, *, fails: bool
) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text('[auto_review]\npolicy = "custom policy"\n')
    (home / ".codex/models_cache.json").write_text(cache)
    if fails:
        with pytest.raises(subprocess.CalledProcessError):
            apply(home)
        error = capfd.readouterr().err
        assert "models_cache.json could not be read" in error
        assert "Traceback" not in error
        return
    apply(home)
    assert tomllib.loads(target.read_text())["auto_review"]["policy"] == "custom policy"
    assert "models_cache.json" in capfd.readouterr().err


def test_codex_rejects_a_reviewer_policy_in_the_overlay_directory(
    home: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    overlay = home.parent / "managed/private_dot_codex/config.toml.d/90-policy.toml"
    overlay.write_text('[auto_review]\npolicy = "replacement"\n')
    with pytest.raises(subprocess.CalledProcessError):
        apply(home)
    assert "set reviewer rules in Claude autoMode" in capfd.readouterr().err


def test_codex_keeps_interleaved_plugin_and_permission_settings(home: Path) -> None:
    target = home / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text(
        '[plugins."writing@0xa3b-marketplace"]\nenabled = false # local\n'
        '[permissions.current-workspace.filesystem]\n"~/.local/share" = "write"\n'
        '"~/.local/state" = "read"\n"~/.netrc" = "deny"\n'
        '[projects."/example"]\ntrust_level = "trusted"\n'
        '[plugins."custom@example"]\nenabled = true\n'
        '[permissions.current-workspace.network.domains]\n"example.org" = "deny"\n'
    )
    apply(home)
    text = target.read_text()
    result = tomllib.loads(text)
    assert result["plugins"]["writing@0xa3b-marketplace"]["enabled"] is True
    assert result["plugins"]["custom@example"]["enabled"] is True
    assert result["projects"]["/example"]["trust_level"] == "trusted"
    profile = result["permissions"]["current-workspace"]
    # The overlays own the domain list, so a live-only entry is removed.
    assert "example.org" not in profile["network"]["domains"]
    assert profile["network"]["domains"]["pypi.org"] == "allow"
    assert "~/.local/share" not in profile["filesystem"]
    assert profile["filesystem"]["~/.local/state"] == "read"
    assert profile["filesystem"]["~/.netrc"] == "deny"
    apply(home)
    assert target.read_text() == text


def test_codex_rejects_a_malformed_managed_network(
    home: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    overlay = home.parent / "managed/private_dot_codex/config.toml.d/90-network.toml"
    overlay.write_text("[permissions.current-workspace]\nnetwork = false\n")
    with pytest.raises(subprocess.CalledProcessError):
        apply(home)
    assert "permissions.current-workspace.network" in capfd.readouterr().err
    assert not (home / ".codex/config.toml").exists()


def test_t3_merges_arrays_and_retires_matching_settings(home: Path) -> None:
    source = home.parent / "managed/private_dot_t3/private_userdata"
    (source / "settings.managed.json.tmpl").write_text('{"deny":["new"]}')
    (source / "settings.remove.json.tmpl").write_text('{"old":{{ .work_machine | toJson }}}')
    target = home / ".t3/userdata/settings.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"old":false,"deny":["→"]}')
    for _ in range(2):
        apply(home)
        text = target.read_text()
        assert json.loads(text) == {"deny": ["→", "new"]}
        assert "→" in text
        assert not target.with_name("settings.remove.json").exists()
