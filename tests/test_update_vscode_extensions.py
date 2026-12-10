import copy
import email.message
import gzip
import http.client
import io
import json
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Self

import pytest
from support import load_script

veu = load_script("update-vscode-extensions")

NOW = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
# Marketplace extensionquery flags: IncludeVersions and IncludeVersionProperties.
INCLUDE_VERSIONS = 0x1
INCLUDE_VERSION_PROPERTIES = 0x10

# A Marketplace version entry, as release() builds it, and a queued urlopen failure: an exception to
# raise, or bytes to send as a gzip-labeled body.
type Entry = dict[str, object]
type Failure = Exception | bytes


def release(
    version: str,
    *,
    age_hours: float,
    platform: str | None = None,
    engine: str = "^1.90.0",
    prerelease: bool = False,
) -> Entry:
    """Build one Marketplace version entry as the extensionquery API returns it."""
    properties = [{"key": "Microsoft.VisualStudio.Code.Engine", "value": engine}]
    if prerelease:
        properties.append({"key": "Microsoft.VisualStudio.Code.PreRelease", "value": "true"})
    entry: Entry = {
        "version": version,
        "lastUpdated": (NOW - timedelta(hours=age_hours)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "properties": properties,
    }
    if platform is not None:
        entry["targetPlatform"] = platform
    return entry


class _FakeResponse:
    def __init__(self, body: bytes, headers: dict[str, str] | None = None) -> None:
        self._body = body
        self.headers = headers or {}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


class _FakeMarketplace:
    """Stand-in for urllib's urlopen that answers extensionquery requests.

    Like the real API, it returns versions and their properties only when the
    request's flags ask for them. A failure that is bytes is sent as a
    gzip-labeled body.
    """

    def __init__(
        self,
        extensions: dict[str, list[Entry]],
        failures: dict[str, list[Failure]] | None = None,
        *,
        gzip_body: bool = False,
    ) -> None:
        self.extensions = extensions
        self.failures = {ext_id: list(errors) for ext_id, errors in (failures or {}).items()}
        self.gzip_body = gzip_body

    def __call__(self, request: urllib.request.Request, **_kwargs: object) -> _FakeResponse:
        assert isinstance(request.data, bytes | bytearray), request.data
        query = json.loads(request.data)
        ext_id = query["filters"][0]["criteria"][0]["value"]
        pending = self.failures.get(ext_id, [])
        if pending:
            failure = pending.pop(0)
            if isinstance(failure, bytes):
                return _FakeResponse(failure, {"Content-Encoding": "gzip"})
            raise failure
        found = []
        if ext_id in self.extensions:
            publisher, name = ext_id.split(".", 1)
            extension: dict[str, object] = {
                "publisher": {"publisherName": publisher},
                "extensionName": name,
            }
            if query["flags"] & INCLUDE_VERSIONS:
                versions = copy.deepcopy(self.extensions[ext_id])
                if not query["flags"] & INCLUDE_VERSION_PROPERTIES:
                    for entry in versions:
                        entry.pop("properties", None)
                extension["versions"] = versions
            found = [extension]
        body = json.dumps({"results": [{"extensions": found}]}).encode()
        if self.gzip_body:
            return _FakeResponse(gzip.compress(body), {"Content-Encoding": "gzip"})
        return _FakeResponse(body)


class _FakeCode:
    """Stand-in for the VS Code CLI that tracks installed extension versions."""

    def __init__(
        self,
        installed: dict[str, str],
        version: str = "1.144.0",
        broken: Iterable[str] = (),
        architecture: str = "arm64",
    ) -> None:
        self._installed = dict(installed)
        self._version = version
        self._broken = set(broken)
        self._architecture = architecture

    def version(self) -> str:
        return self._version

    def architecture(self) -> str:
        return self._architecture

    def installed(self) -> dict[str, str]:
        return dict(self._installed)

    def install(self, ext_id: str, version: str) -> bool:
        if ext_id in self._broken:
            return False
        self._installed[ext_id] = version
        return True


def http_error(status: int) -> urllib.error.HTTPError:
    # An empty body keeps HTTPError from opening a temporary file that is never closed.
    return urllib.error.HTTPError(
        veu.QUERY_URL, status, "error", email.message.Message(), io.BytesIO()
    )


def run(
    argv: list[str],
    *,
    installed: dict[str, str],
    marketplace: dict[str, list[Entry]],
    failures: dict[str, list[Failure]] | None = None,
    gzip_body: bool = False,
    broken: Iterable[str] = (),
) -> tuple[int, dict[str, str]]:
    code = _FakeCode(installed, broken=broken)
    status = veu.main(
        argv,
        code=code,
        opener=_FakeMarketplace(marketplace, failures, gzip_body=gzip_body),
        now=NOW,
        target_platform="darwin-arm64",
        sleep=lambda _seconds: None,
    )
    assert isinstance(status, int), status
    return status, code.installed()


@pytest.fixture
def new_york_clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Render local times in a zone that differs from UTC."""
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_installs_newer_version_past_the_cooldown(capsys: pytest.CaptureFixture[str]) -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80), release("1.0.0", age_hours=900)]},
    )

    out = capsys.readouterr().out
    assert status == 0
    assert installed == {"pub.ext": "1.1.0"}
    assert "Updated pub.ext 1.0.0 -> 1.1.0" in out
    assert "Held" not in out


@pytest.mark.parametrize(("age_hours", "expected"), [(72, "1.1.0"), (71, "1.0.0")])
def test_cooldown_ends_exactly_72_hours_after_publication(age_hours: float, expected: str) -> None:
    _, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=age_hours)]},
    )

    assert installed == {"pub.ext": expected}


@pytest.mark.usefixtures("new_york_clock")
def test_holds_newer_version_inside_the_cooldown_until_it_ages(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=20), release("1.0.0", age_hours=900)]},
    )

    assert status == 0
    assert installed == {"pub.ext": "1.0.0"}
    # Published 2026-10-31 16:00 UTC; 72 hours later is 2026-11-03 16:00 UTC, which is
    # 11:00 EST after daylight saving time ends on 2026-11-01.
    assert "Held pub.ext 1.1.0 until 2026-11-03 11:00 EST" in capsys.readouterr().out


def test_installs_aged_version_and_reports_newer_held_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={
            "pub.ext": [
                release("1.2.0", age_hours=20),
                release("1.1.0", age_hours=80),
                release("1.0.0", age_hours=900),
            ]
        },
    )

    out = capsys.readouterr().out
    assert status == 0
    assert installed == {"pub.ext": "1.1.0"}
    assert "Updated pub.ext 1.0.0 -> 1.1.0" in out
    assert "Held pub.ext 1.2.0 until" in out
    assert "Held pub.ext 1.1.0" not in out


@pytest.mark.parametrize("platform", [None, "universal", "darwin-arm64"])
def test_accepts_versions_built_for_this_platform_or_any(platform: str | None) -> None:
    _, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80, platform=platform)]},
    )

    assert installed == {"pub.ext": "1.1.0"}


def test_ignores_versions_built_only_for_other_platforms() -> None:
    _, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={
            "pub.ext": [
                release("1.1.0", age_hours=80, platform="linux-x64"),
                release("1.1.0", age_hours=80, platform="darwin-x64"),
            ]
        },
    )

    assert installed == {"pub.ext": "1.0.0"}


@pytest.mark.parametrize("other_platform", ["linux-x64", None])
@pytest.mark.parametrize("platform_build_first", [True, False])
def test_ages_a_version_by_this_platforms_build(
    other_platform: str | None, platform_build_first: bool
) -> None:
    # The darwin-arm64 build of 1.1.0 landed two days after the other build.
    builds = [
        release("1.1.0", age_hours=20, platform="darwin-arm64"),
        release("1.1.0", age_hours=80, platform=other_platform),
    ]
    _, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": builds if platform_build_first else builds[::-1]},
    )

    assert installed == {"pub.ext": "1.0.0"}


def test_skips_pre_release_versions() -> None:
    _, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={
            "pub.ext": [
                release("1.3.0", age_hours=80, prerelease=True),
                release("1.1.0", age_hours=100),
            ]
        },
    )

    assert installed == {"pub.ext": "1.1.0"}


@pytest.mark.parametrize("engine", ["^1.146.0", "^1.146.x", ">=1.145.0"])
def test_skips_versions_that_need_a_newer_vscode(engine: str) -> None:
    # _FakeCode reports VS Code 1.144.0.
    _, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={
            "pub.ext": [
                release("1.2.0", age_hours=80, engine=engine),
                release("1.1.0", age_hours=100, engine=">=1.144.0"),
            ]
        },
    )

    assert installed == {"pub.ext": "1.1.0"}


@pytest.mark.parametrize("engine", ["*", "^1.x.x", "1.90.x", "^0.10.x", "^1.90.0-insider"])
def test_accepts_every_engine_form_vscode_accepts(engine: str) -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80, engine=engine)]},
    )

    assert status == 0
    assert installed == {"pub.ext": "1.1.0"}


@pytest.mark.usefixtures("new_york_clock")
def test_keeps_an_installed_version_newer_than_the_cooldown_allows(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.2.0"},
        marketplace={"pub.ext": [release("1.2.0", age_hours=20), release("1.1.0", age_hours=80)]},
    )

    assert status == 0
    assert installed == {"pub.ext": "1.2.0"}
    expected = "Kept pub.ext 1.2.0, which is inside the cooldown until 2026-11-03 11:00 EST"
    assert expected in capsys.readouterr().out


def test_reports_nothing_for_an_installed_version_past_the_cooldown(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.1.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
    )

    assert status == 0
    assert installed == {"pub.ext": "1.1.0"}
    assert capsys.readouterr().out == ""


def test_skip_cooldown_installs_the_newest_compatible_version_now() -> None:
    _, installed = run(
        ["--skip-cooldown", "Pub.Ext"],
        installed={"pub.ext": "1.0.0", "other.ext": "1.0.0"},
        marketplace={
            "pub.ext": [
                release("1.4.0", age_hours=1, engine="^1.146.0"),
                release("1.3.0", age_hours=1, prerelease=True),
                release("1.2.0", age_hours=1),
                release("1.1.0", age_hours=80),
            ],
            "other.ext": [release("2.0.0", age_hours=1)],
        },
    )

    assert installed == {"pub.ext": "1.2.0", "other.ext": "1.0.0"}


def test_skip_cooldown_rejects_an_extension_that_is_not_installed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        run(["--skip-cooldown", "missing.ext"], installed={"pub.ext": "1.0.0"}, marketplace={})

    assert exit_info.value.code == 2
    assert "--skip-cooldown: missing.ext is not installed" in capsys.readouterr().err


def test_dry_run_reports_updates_without_installing(capsys: pytest.CaptureFixture[str]) -> None:
    status, installed = run(
        ["--dry-run"],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
    )

    out = capsys.readouterr().out
    assert status == 0
    assert installed == {"pub.ext": "1.0.0"}
    assert "Would update pub.ext 1.0.0 -> 1.1.0" in out
    assert "Reload" not in out


def test_reminds_to_reload_after_installing(capsys: pytest.CaptureFixture[str]) -> None:
    run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
    )

    assert "Reload" in capsys.readouterr().out


@pytest.mark.parametrize(
    "failure",
    [
        http_error(503),
        http_error(429),
        urllib.error.URLError("connection reset"),
        TimeoutError("timed out"),
        http.client.IncompleteRead(b"partial", 100),
        gzip.compress(b'{"results": [{"extensions": []}]}' * 20)[:20],
    ],
    ids=["503", "429", "url-error", "timeout", "incomplete-read", "truncated-gzip"],
)
def test_retries_transient_failures(failure: Failure) -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
        failures={"pub.ext": [failure, failure]},
    )

    assert status == 0
    assert installed == {"pub.ext": "1.1.0"}


def test_backs_off_between_retries() -> None:
    sleeps = []
    error = http.client.IncompleteRead(b"partial", 100)

    veu.main(
        [],
        code=_FakeCode({"pub.ext": "1.0.0"}),
        opener=_FakeMarketplace(
            {"pub.ext": [release("1.1.0", age_hours=80)]}, {"pub.ext": [error, error]}
        ),
        now=NOW,
        target_platform="darwin-arm64",
        sleep=sleeps.append,
    )

    assert sleeps == [1.0, 2.0]


def test_skips_an_extension_whose_query_keeps_failing_and_updates_the_rest(
    capsys: pytest.CaptureFixture[str],
) -> None:
    error = http.client.IncompleteRead(b"partial", 100)
    status, installed = run(
        [],
        installed={"bad.ext": "1.0.0", "pub.ext": "1.0.0"},
        marketplace={
            "bad.ext": [release("1.1.0", age_hours=80)],
            "pub.ext": [release("1.1.0", age_hours=80)],
        },
        failures={"bad.ext": [error, error, error]},
    )

    assert status == 1
    assert installed == {"bad.ext": "1.0.0", "pub.ext": "1.1.0"}
    assert "bad.ext" in capsys.readouterr().err


def test_does_not_retry_a_client_error() -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
        failures={"pub.ext": [http_error(400)]},
    )

    assert status == 1
    assert installed == {"pub.ext": "1.0.0"}


def _without_last_updated(entry: Entry) -> None:
    del entry["lastUpdated"]


def _with_naive_last_updated(entry: Entry) -> None:
    entry["lastUpdated"] = "2026-10-28T12:00:00"


def _with_null_properties(entry: Entry) -> None:
    entry["properties"] = None


def _without_engine(entry: Entry) -> None:
    entry["properties"] = []


@pytest.mark.parametrize(
    "corrupt",
    [_without_last_updated, _with_naive_last_updated, _with_null_properties, _without_engine],
)
def test_skips_an_extension_with_malformed_version_data(
    capsys: pytest.CaptureFixture[str], corrupt: Callable[[Entry], None]
) -> None:
    entry = release("1.1.0", age_hours=80)
    corrupt(entry)
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0", "other.ext": "1.0.0"},
        marketplace={
            "pub.ext": [entry, release("1.0.5", age_hours=100)],
            "other.ext": [release("1.1.0", age_hours=80)],
        },
    )

    assert status == 1
    assert installed == {"pub.ext": "1.0.0", "other.ext": "1.1.0"}
    assert "pub.ext" in capsys.readouterr().err


def test_ignores_version_strings_the_marketplace_no_longer_accepts() -> None:
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={
            "pub.ext": [
                release("1.2.0-beta", age_hours=80),
                release("1.1.0", age_hours=80),
                release("0.1.0-beta", age_hours=900),
            ]
        },
    )

    assert status == 0
    assert installed == {"pub.ext": "1.1.0"}


def test_ignores_malformed_entries_older_than_the_installed_version() -> None:
    old_entry = release("0.9.0", age_hours=900)
    del old_entry["lastUpdated"]
    status, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [old_entry, release("1.1.0", age_hours=80)]},
    )

    assert status == 0
    assert installed == {"pub.ext": "1.1.0"}


def test_notes_an_extension_missing_from_the_marketplace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(
        [],
        installed={"local.vsix": "0.1.0", "pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
    )

    assert status == 0
    assert installed == {"local.vsix": "0.1.0", "pub.ext": "1.1.0"}
    assert "local.vsix" in capsys.readouterr().out


def test_reads_gzip_encoded_responses() -> None:
    _, installed = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
        gzip_body=True,
    )

    assert installed == {"pub.ext": "1.1.0"}


def test_reports_a_failed_install(capsys: pytest.CaptureFixture[str]) -> None:
    status, _ = run(
        [],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
        broken={"pub.ext"},
    )

    captured = capsys.readouterr()
    assert status == 1
    assert "pub.ext" in captured.err
    assert "Reload" not in captured.out


def test_fails_when_the_code_cli_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing_code(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError(2, "No such file or directory", "code")

    monkeypatch.setattr(veu.subprocess, "run", missing_code)

    status = veu.main([], opener=_FakeMarketplace({}), now=NOW, target_platform="darwin-arm64")

    assert status == 1
    assert "cannot read the VS Code installation" in capsys.readouterr().err


def test_code_cli_reads_version_architecture_and_installed_extensions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outputs = {
        "--version": "1.144.0\n2c33b50b16c472efe58357d1d2a8a5414bc23fbf\narm64\n",
        "--list-extensions": "Anthropic.claude-code@2.1.314\nmkhl.shfmt@1.5.2\n",
    }

    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 0, stdout=outputs[argv[1]], stderr="")

    monkeypatch.setattr(veu.subprocess, "run", fake_run)
    cli = veu.CodeCLI()

    assert cli.version() == "1.144.0"
    assert cli.architecture() == "arm64"
    assert cli.installed() == {"anthropic.claude-code": "2.1.314", "mkhl.shfmt": "1.5.2"}


@pytest.mark.parametrize(("returncode", "succeeded"), [(0, True), (1, False)])
def test_code_cli_installs_the_pinned_version(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    returncode: int,
    succeeded: bool,
) -> None:
    commands: list[list[str]] = []

    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(argv)
        return subprocess.CompletedProcess(argv, returncode, stdout="", stderr="install output\n")

    monkeypatch.setattr(veu.subprocess, "run", fake_run)

    assert veu.CodeCLI().install("pub.ext", "1.1.0") is succeeded
    # Without @version, `code --install-extension` installs the newest release,
    # which would bypass the cooldown.
    assert commands == [["code", "--install-extension", "pub.ext@1.1.0"]]
    assert ("install output" in capsys.readouterr().err) is not succeeded


@pytest.mark.parametrize(
    ("system", "architecture", "expected"),
    [
        ("Darwin", "arm64", "darwin-arm64"),
        ("Darwin", "x64", "darwin-x64"),
        ("Linux", "x64", "linux-x64"),
        ("Linux", "arm64", "linux-arm64"),
    ],
)
def test_detects_the_target_platform_from_vscodes_architecture(
    monkeypatch: pytest.MonkeyPatch, system: str, architecture: str, expected: str
) -> None:
    monkeypatch.setattr(veu.platform, "system", lambda: system)

    assert veu.detect_target_platform(architecture) == expected


@pytest.mark.parametrize(("system", "architecture"), [("Windows", "x64"), ("Darwin", "ia32")])
def test_rejects_an_unsupported_target_platform(
    monkeypatch: pytest.MonkeyPatch, system: str, architecture: str
) -> None:
    monkeypatch.setattr(veu.platform, "system", lambda: system)

    with pytest.raises(veu.MarketplaceError, match="unsupported VS Code platform"):
        veu.detect_target_platform(architecture)


def test_chooses_builds_for_the_architecture_vscode_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An x64 VS Code on Apple silicon runs x64 builds, whatever python3's architecture is.
    monkeypatch.setattr(veu.platform, "system", lambda: "Darwin")
    code = _FakeCode({"pub.ext": "1.0.0"}, architecture="x64")

    veu.main(
        [],
        code=code,
        opener=_FakeMarketplace(
            {
                "pub.ext": [
                    release("1.2.0", age_hours=80, platform="darwin-arm64"),
                    release("1.1.0", age_hours=80, platform="darwin-x64"),
                ]
            }
        ),
        now=NOW,
        sleep=lambda _seconds: None,
    )

    assert code.installed() == {"pub.ext": "1.1.0"}


@pytest.mark.parametrize(
    "version_output", ["", "1.144.0\n2c33b50b16c472efe58357d1d2a8a5414bc23fbf\n"]
)
def test_fails_when_code_version_output_is_incomplete(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], version_output: str
) -> None:
    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 0, stdout=version_output, stderr="")

    monkeypatch.setattr(veu.subprocess, "run", fake_run)

    status = veu.main([], opener=_FakeMarketplace({}), now=NOW)

    assert status == 1
    assert "cannot read the VS Code installation" in capsys.readouterr().err


def test_install_installs_a_missing_extension_at_the_newest_version_past_the_cooldown(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(
        ["--install", "Pub.New"],
        installed={"pub.ext": "1.0.0"},
        marketplace={
            "pub.new": [
                release("2.1.0", age_hours=10),
                release("2.0.0", age_hours=80),
                release("1.9.0", age_hours=900),
            ],
            "pub.ext": [release("1.1.0", age_hours=80)],
        },
    )

    out = capsys.readouterr().out
    assert status == 0
    assert installed == {"pub.ext": "1.0.0", "pub.new": "2.0.0"}
    assert "Installed pub.new 2.0.0" in out
    assert "Held pub.new 2.1.0 until" in out
    assert "Reload" in out


def test_install_leaves_installed_extensions_alone(capsys: pytest.CaptureFixture[str]) -> None:
    status, installed = run(
        ["--install", "pub.ext"],
        installed={"pub.ext": "1.0.0"},
        marketplace={"pub.ext": [release("1.1.0", age_hours=80)]},
    )

    assert status == 0
    assert installed == {"pub.ext": "1.0.0"}
    assert capsys.readouterr().out == ""


def test_install_skips_pre_release_and_incompatible_versions() -> None:
    status, installed = run(
        ["--install", "pub.new"],
        installed={},
        marketplace={
            "pub.new": [
                release("1.3.0", age_hours=80, prerelease=True),
                release("1.2.0", age_hours=80, engine="^1.200.0"),
                release("1.1.0", age_hours=80, platform="linux-x64"),
                release("1.0.0", age_hours=80),
            ]
        },
    )

    assert status == 0
    assert installed == {"pub.new": "1.0.0"}


def test_install_skips_an_extension_with_no_version_past_the_cooldown(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(
        ["--install", "pub.new"],
        installed={},
        marketplace={"pub.new": [release("1.0.0", age_hours=10)]},
    )

    out = capsys.readouterr().out
    assert status == 0
    assert installed == {}
    assert "Skipped pub.new: every compatible version is inside the cooldown" in out
    assert "--skip-cooldown pub.new" in out
    assert "Held pub.new 1.0.0 until" in out


def test_install_with_skip_cooldown_installs_the_newest_compatible_version_now() -> None:
    status, installed = run(
        ["--install", "pub.new", "--skip-cooldown", "pub.new"],
        installed={},
        marketplace={
            "pub.new": [
                release("1.2.0", age_hours=1, prerelease=True),
                release("1.1.0", age_hours=1),
                release("1.0.0", age_hours=900),
            ]
        },
    )

    assert status == 0
    assert installed == {"pub.new": "1.1.0"}


def test_install_rejects_skip_cooldown_for_an_extension_it_does_not_name(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        run(
            ["--install", "pub.new", "--skip-cooldown", "pub.ext"],
            installed={"pub.ext": "1.0.0"},
            marketplace={},
        )

    assert exit_info.value.code == 2
    assert "--skip-cooldown: pub.ext is not named by --install" in capsys.readouterr().err


def test_install_dry_run_reports_without_installing(capsys: pytest.CaptureFixture[str]) -> None:
    status, installed = run(
        ["--install", "pub.new", "--dry-run"],
        installed={},
        marketplace={"pub.new": [release("1.0.0", age_hours=80)]},
    )

    out = capsys.readouterr().out
    assert status == 0
    assert installed == {}
    assert "Would install pub.new 1.0.0" in out
    assert "Reload" not in out


def test_install_fails_for_an_extension_with_no_compatible_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(
        ["--install", "pub.new"],
        installed={},
        marketplace={"pub.new": [release("1.0.0", age_hours=80, engine="^1.200.0")]},
    )

    assert status == 1
    assert installed == {}
    assert (
        "pub.new: no stable version for darwin-arm64 supports VS Code 1.144.0; skipped"
        in capsys.readouterr().err
    )


def test_install_fails_for_an_extension_missing_from_the_marketplace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, installed = run(["--install", "pub.gone"], installed={}, marketplace={})

    assert status == 1
    assert installed == {}
    assert "pub.gone: not found on the Marketplace; skipped" in capsys.readouterr().err


def test_install_reports_failures_and_installs_the_rest(capsys: pytest.CaptureFixture[str]) -> None:
    status, installed = run(
        ["--install", "pub.down", "--install", "pub.broken", "--install", "pub.new"],
        installed={},
        marketplace={
            "pub.down": [release("1.0.0", age_hours=80)],
            "pub.broken": [release("1.0.0", age_hours=80)],
            "pub.new": [release("1.0.0", age_hours=80)],
        },
        failures={"pub.down": [http_error(503)] * 3},
        broken={"pub.broken"},
    )

    err = capsys.readouterr().err
    assert status == 1
    assert installed == {"pub.new": "1.0.0"}
    assert "pub.down: Marketplace query failed after 3 attempts" in err
    assert "pub.broken: installing 1.0.0 failed" in err
