import re
import tomllib
from textwrap import dedent

import pytest
import tomlkit
from chezmoi_modify.diagnostics import Diagnostic
from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.toml import coalesce_toml_tables, compose_toml_overlays, merge_toml_overlay
from tomlkit.items import Table


def test_toml_overlay_overwrites_scalars_and_recursively_merges_tables() -> None:
    live = dedent(
        """\
        exclude-newer = false

        [tool]
        local-only = true
        owned = "old"
        """,
    )
    managed = dedent(
        """\
        exclude-newer = "3 days"

        [tool]
        owned = "new"
        """,
    )

    result = merge_toml_overlay(live, managed)
    merged = tomlkit.parse(result.text)

    assert merged["exclude-newer"] == "3 days"
    assert merged["tool"]["local-only"] is True
    assert merged["tool"]["owned"] == "new"
    assert result.diagnostics == ()


def test_toml_overlay_matches_array_tables_by_configured_identity() -> None:
    live = dedent(
        """\
        [[index]]
        name = "local-pypi"
        url = "https://pypi.org/simple"
        authenticate = "never"

        [[index]]
        name = "duplicate-pypi"
        url = "https://pypi.org/simple"
        extra = true

        [[index]]
        name = "internal"
        url = "https://internal.example/simple"
        """,
    )
    managed = dedent(
        """\
        [[index]]
        name = "pypi"
        url = "https://pypi.org/simple"

        [[index]]
        name = "other"
        url = "https://other.example/simple"
        """,
    )

    result = merge_toml_overlay(
        live,
        managed,
        array_table_identity={"index": ("url",)},
    )
    merged = tomlkit.parse(result.text)

    assert [index["url"] for index in merged["index"]] == [
        "https://pypi.org/simple",
        "https://internal.example/simple",
        "https://other.example/simple",
    ]
    assert merged["index"][0]["name"] == "pypi"
    assert merged["index"][0]["authenticate"] == "never"
    assert "extra" not in merged["index"][0]
    assert result.diagnostics == (
        Diagnostic(
            severity="warning",
            message=(
                "removed 1 duplicate live TOML array table entry "
                "at index for identity ('https://pypi.org/simple',)"
            ),
        ),
    )


def test_toml_overlay_rejects_managed_array_table_missing_identity() -> None:
    managed = dedent(
        """\
        [[index]]
        name = "pypi"
        """,
    )

    with pytest.raises(ChezmoiModifyError, match="missing identity key: url"):
        merge_toml_overlay("", managed, array_table_identity={"index": ("url",)})


def test_toml_overlay_rejects_duplicate_managed_array_table_identity() -> None:
    managed = dedent(
        """\
        [[index]]
        name = "pypi"
        url = "https://pypi.org/simple"

        [[index]]
        name = "duplicate"
        url = "https://pypi.org/simple"
        """,
    )

    with pytest.raises(ChezmoiModifyError, match="duplicate managed identity"):
        merge_toml_overlay("", managed, array_table_identity={"index": ("url",)})


@pytest.mark.parametrize(
    "value", ['["https://a.example"]', '{ host = "a.example" }'], ids=["array", "inline-table"]
)
def test_toml_overlay_rejects_identity_value_that_is_an_array_or_table(value: str) -> None:
    with pytest.raises(
        ChezmoiModifyError, match="identity key url at index must be a single value"
    ):
        merge_toml_overlay(
            "", f"[[index]]\nurl = {value}\n", array_table_identity={"index": ("url",)}
        )


def test_toml_overlay_rejects_nan_identity_value() -> None:
    with pytest.raises(ChezmoiModifyError, match="identity key id at server must not be NaN"):
        merge_toml_overlay("", "[[server]]\nid = nan\n", array_table_identity={"server": ("id",)})


@pytest.mark.parametrize(
    ("managed", "message"),
    [
        ('[[tool.index]]\nname = "no-url"\n', "at tool.index missing identity key: url"),
        ("[tool]\nindex = false\n", "managed TOML path tool.index must be an array of tables"),
        (
            "tool.other = 2\ntool.index = 1\n",
            "managed TOML path tool.index must be an array of tables",
        ),
    ],
    ids=["missing-identity", "not-an-array-of-tables", "dotted-keys"],
)
def test_toml_overlay_validates_identity_paths_inside_a_table_the_live_file_lacks(
    managed: str, message: str
) -> None:
    with pytest.raises(ChezmoiModifyError, match=re.escape(message)):
        merge_toml_overlay("", managed, array_table_identity={"tool.index": ("url",)})


def test_toml_overlay_supports_dotted_array_table_identity_paths() -> None:
    live = dedent(
        """\
        [[tool.uv.index]]
        name = "local"
        url = "https://pypi.org/simple"
        """,
    )
    managed = dedent(
        """\
        [[tool.uv.index]]
        name = "pypi"
        url = "https://pypi.org/simple"
        """,
    )

    result = merge_toml_overlay(
        live,
        managed,
        array_table_identity={"tool.uv.index": ("url",)},
    )
    merged = tomlkit.parse(result.text)

    assert len(merged["tool"]["uv"]["index"]) == 1
    assert merged["tool"]["uv"]["index"][0]["name"] == "pypi"


def test_toml_overlay_replaces_arrays_without_identity_rules() -> None:
    live = 'values = ["local", "old"]\n'
    managed = 'values = ["managed"]\n'

    result = merge_toml_overlay(live, managed)
    merged = tomlkit.parse(result.text)

    assert merged["values"] == ["managed"]


def test_toml_overlay_warns_and_preserves_live_content_for_empty_managed_overlay() -> None:
    result = merge_toml_overlay('live = "ok"\n', "# temporarily empty\n")

    assert result.text == 'live = "ok"\n'
    assert result.diagnostics == (
        Diagnostic(
            severity="warning",
            message="managed TOML overlay is empty",
        ),
    )


def test_toml_overlay_matches_non_string_array_table_identity_values() -> None:
    live = dedent(
        """\
        [[server]]
        id = 1
        enabled = false
        local = true
        """,
    )
    managed = dedent(
        """\
        [[server]]
        id = 1
        enabled = true
        """,
    )

    result = merge_toml_overlay(live, managed, array_table_identity={"server": ("id",)})
    merged = tomlkit.parse(result.text)

    assert merged["server"][0]["enabled"] is True
    assert merged["server"][0]["local"] is True


def test_toml_overlay_array_table_merge_is_idempotent() -> None:
    live = dedent(
        """\
        [[index]]
        name = "local-pypi"
        url = "https://pypi.org/simple"

        [[index]]
        name = "duplicate-pypi"
        url = "https://pypi.org/simple"
        """,
    )
    managed = dedent(
        """\
        [[index]]
        name = "pypi"
        url = "https://pypi.org/simple"
        """,
    )

    first_result = merge_toml_overlay(
        live,
        managed,
        array_table_identity={"index": ("url",)},
    )
    second_result = merge_toml_overlay(
        first_result.text,
        managed,
        array_table_identity={"index": ("url",)},
    )

    assert second_result.text == first_result.text


def test_toml_overlay_rejects_invalid_live_toml() -> None:
    with pytest.raises(ChezmoiModifyError, match="live TOML could not be parsed"):
        merge_toml_overlay("invalid = [", 'managed = "ok"\n')


def test_toml_overlay_rejects_invalid_managed_toml() -> None:
    with pytest.raises(ChezmoiModifyError, match="managed TOML could not be parsed"):
        merge_toml_overlay('live = "ok"\n', "invalid = [")


def test_composed_overlays_override_scalars_merge_tables_and_add_array_entries() -> None:
    composed = compose_toml_overlays(
        [
            (
                "core",
                dedent(
                    """\
                    exclude-newer = "3 days"
                    no-build = ["a", "b"]

                    [pip]
                    strict = true
                    compile-bytecode = false

                    [[index]]
                    name = "pypi"
                    url = "https://pypi.example/simple"
                    explicit = false

                    [[index]]
                    name = "mirror"
                    url = "https://mirror.example/simple"
                    """
                ),
            ),
            (
                "work",
                dedent(
                    """\
                    exclude-newer = "7 days"
                    no-build = ["b", "c"]

                    [pip]
                    compile-bytecode = true

                    [[index]]
                    name = "pypi"
                    url = "https://pypi.example/simple"
                    authenticate = "never"

                    [[index]]
                    name = "internal"
                    url = "https://packages.example/simple"
                    explicit = true
                    """
                ),
            ),
        ],
        array_table_identity={"index": ("url",)},
    )

    assert tomlkit.parse(composed).unwrap() == {
        "exclude-newer": "7 days",
        "no-build": ["a", "b", "c"],
        "pip": {"strict": True, "compile-bytecode": True},
        "index": [
            {
                "name": "pypi",
                "url": "https://pypi.example/simple",
                "explicit": False,
                "authenticate": "never",
            },
            {"name": "mirror", "url": "https://mirror.example/simple"},
            {"name": "internal", "url": "https://packages.example/simple", "explicit": True},
        ],
    }


def test_composed_overlays_name_the_overlay_that_fails_to_parse() -> None:
    with pytest.raises(ChezmoiModifyError, match=re.escape("work:uv.toml.d/50-work.toml TOML")):
        compose_toml_overlays([("work:uv.toml.d/50-work.toml", "[index")])


@pytest.mark.parametrize(
    ("overlay", "message"),
    [
        (
            '[[index]]\nurl = "https://a.example"\n\n[[index]]\nurl = "https://a.example"\n',
            "duplicate managed identity",
        ),
        ('[[index]]\nname = "no-url"\n', "missing identity key: url"),
        ('[index]\nurl = "https://a.example"\n', "must be an array of tables"),
        ('[[index]]\nurl = ["https://a.example"]\n', "must be a single value"),
    ],
)
def test_composed_overlays_reject_invalid_array_table_identities(
    overlay: str, message: str
) -> None:
    with pytest.raises(ChezmoiModifyError, match=message):
        compose_toml_overlays(
            [("core", '[[index]]\nurl = "https://b.example"\n'), ("work", overlay)],
            array_table_identity={"index": ("url",)},
        )


@pytest.mark.parametrize(
    ("overlays", "message"),
    [
        (
            [("core", '[[tool.index]]\nname = "no-url"\n')],
            "at tool.index missing identity key: url",
        ),
        (
            [("core", "[tool]\nindex = false\n"), ("work", '[[tool.index]]\nurl = "x"\n')],
            "managed TOML path tool.index must be an array of tables",
        ),
    ],
    ids=["missing-identity", "not-an-array-of-tables"],
)
def test_composed_overlays_validate_identity_paths_inside_a_table_they_add(
    overlays: list[tuple[str, str]], message: str
) -> None:
    with pytest.raises(ChezmoiModifyError, match=re.escape(message)):
        compose_toml_overlays(overlays, array_table_identity={"tool.index": ("url",)})


def test_toml_overlay_validates_identity_paths_inside_an_array_table_entry() -> None:
    managed = '[[server]]\nid = 1\n\n[[server.route]]\npath = "/"\n'

    with pytest.raises(
        ChezmoiModifyError, match=re.escape("at server.route missing identity key: name")
    ):
        merge_toml_overlay(
            "", managed, array_table_identity={"server": ("id",), "server.route": ("name",)}
        )


def test_composed_overlays_merge_array_table_entries_at_a_dotted_identity_path() -> None:
    composed = compose_toml_overlays(
        [
            (
                "core",
                (
                    '[[tool.index]]\nurl = "https://a.example"\nexplicit = false\n\n'
                    '[[tool.index]]\nurl = "https://c.example"\n'
                ),
            ),
            (
                "work",
                (
                    '[[tool.index]]\nurl = "https://a.example"\nexplicit = true\n\n'
                    '[[tool.index]]\nurl = "https://b.example"\n'
                ),
            ),
        ],
        array_table_identity={"tool.index": ("url",)},
    )

    assert tomlkit.parse(composed).unwrap() == {
        "tool": {
            "index": [
                {"url": "https://a.example", "explicit": True},
                {"url": "https://c.example"},
                {"url": "https://b.example"},
            ]
        }
    }


# tomlkit parses a table whose declarations interleave with other tables as an
# OutOfOrderTableProxy, which it cannot reliably update.
INTERLEAVED_TOOL = "[tool.a]\nx = 1\n\n[other]\ny = 2\n\n[tool]\nz = 3\n"


@pytest.mark.parametrize(
    ("live", "managed", "table"),
    [
        (INTERLEAVED_TOOL, "[tool]\nz = 4\n", "tool"),
        (INTERLEAVED_TOOL, "tool = 1\n", "tool"),
        (INTERLEAVED_TOOL, "[tool.a]\nx = 2\n", "tool"),
        (
            (
                "[root]\nk = 1\n\n[root.group.a]\nx = 1\n\n"
                "[root.other]\ny = 2\n\n[root.group]\nz = 3\n"
            ),
            "[root.group]\nz = 4\n",
            "root.group",
        ),
    ],
    ids=["table", "scalar", "child", "nested"],
)
def test_toml_overlay_rejects_reaching_an_interleaved_live_table(
    live: str, managed: str, table: str
) -> None:
    message = f"live TOML table {table} is declared in interleaved parts"

    with pytest.raises(ChezmoiModifyError, match=re.escape(message)):
        merge_toml_overlay(live, managed)


def test_toml_overlay_keeps_an_interleaved_live_table_it_does_not_reach() -> None:
    result = merge_toml_overlay(INTERLEAVED_TOOL, "[other]\ny = 4\n")

    assert result.text == "[tool.a]\nx = 1\n\n[other]\ny = 4\n\n[tool]\nz = 3\n"


@pytest.mark.parametrize(
    ("managed", "table"),
    [
        (INTERLEAVED_TOOL, "tool"),
        (
            "[tool.group.a]\nx = 1\n\n[tool.sep]\ny = 2\n\n[tool.group.b]\nx = 2\n",
            "tool.group",
        ),
        (
            (
                '[[server]]\nid = "a"\n\n[server.group.a]\nx = 1\n\n[server.sep]\ny = 2\n\n'
                "[server.group.b]\nx = 2\n"
            ),
            "server.group",
        ),
        (
            (
                '[[item]]\nid = "a"\n\n[item.group.a]\nx = 1\n\n[item.sep]\ny = 2\n\n'
                "[item.group.b]\nx = 2\n"
            ),
            "item.group",
        ),
    ],
    ids=["top-level", "nested", "identity-entry", "array-table-entry"],
)
def test_toml_overlay_rejects_a_managed_overlay_with_an_interleaved_table(
    managed: str, table: str
) -> None:
    message = f"managed TOML table {table} is declared in interleaved parts"
    identity = {"server": ("id",)}

    with pytest.raises(ChezmoiModifyError, match=re.escape(message)):
        merge_toml_overlay("", managed, array_table_identity=identity)
    with pytest.raises(ChezmoiModifyError, match=re.escape(message)):
        compose_toml_overlays([("core", managed)], array_table_identity=identity)


def test_toml_overlay_appends_an_array_table_entry_after_a_live_file_without_a_final_newline() -> (
    None
):
    result = merge_toml_overlay(
        '[[server]]\nid = "b"', '[[server]]\nid = "c"\n', array_table_identity={"server": ("id",)}
    )

    assert tomllib.loads(result.text) == {"server": [{"id": "b"}, {"id": "c"}]}


def test_composed_overlays_append_an_array_table_entry_to_an_overlay_without_a_final_newline() -> (
    None
):
    composed = compose_toml_overlays(
        [("core", '[[server]]\nid = "b"'), ("work", '[[server]]\nid = "c"')],
        array_table_identity={"server": ("id",)},
    )

    assert tomllib.loads(composed) == {"server": [{"id": "b"}, {"id": "c"}]}


def test_composed_overlays_with_dotted_keys_merge_into_a_live_file() -> None:
    composed = compose_toml_overlays(
        [("core", "[tool]\nconfig.foo = 1\n"), ("work", "[tool]\nconfig.bar = 2\n")]
    )

    result = merge_toml_overlay("", composed)

    assert tomllib.loads(result.text) == {"tool": {"config": {"foo": 1, "bar": 2}}}


def test_toml_overlay_rejects_live_text_ending_in_a_bare_carriage_return() -> None:
    with pytest.raises(ChezmoiModifyError, match="live TOML could not be parsed"):
        merge_toml_overlay("x = 1\r", "y = 2\n")


def test_toml_overlay_copies_an_array_table_without_identity_whole() -> None:
    # Identity rules apply only below arrays that merge by identity, not arrays copied whole.
    result = merge_toml_overlay(
        "",
        '[[server]]\n[[server.route]]\npath = "/"\n',
        array_table_identity={"server.route": ("name",)},
    )

    assert tomllib.loads(result.text) == {"server": [{"route": [{"path": "/"}]}]}


def test_toml_overlay_merges_nested_dotted_keys() -> None:
    result = merge_toml_overlay("", "tool.a.x = 1\ntool.b = 2\ntool.a.y = 3\n")

    assert tomllib.loads(result.text) == {"tool": {"a": {"x": 1, "y": 3}, "b": 2}}


# tomlkit parses this valid TOML but raises KeyAlreadyPresent when it reads the server array.
ARRAY_ENTRY_EXTENDED_LATER = (
    '[[tool.server]]\nid = "a"\n\n[other]\ny = 1\n\n[tool.server.options]\nkeep = true\n'
)


def test_toml_overlay_rejects_reaching_a_live_layout_that_tomlkit_cannot_read() -> None:
    with pytest.raises(ChezmoiModifyError, match=r"^live TOML could not be merged: .*server"):
        merge_toml_overlay(ARRAY_ENTRY_EXTENDED_LATER, "[tool]\nx = 1\n")


def test_toml_overlay_keeps_a_live_layout_that_tomlkit_cannot_read_when_not_reached() -> None:
    result = merge_toml_overlay(ARRAY_ENTRY_EXTENDED_LATER, "[other]\ny = 2\n")

    assert result.text == ARRAY_ENTRY_EXTENDED_LATER.replace("y = 1", "y = 2")


def test_toml_overlay_rejects_a_managed_layout_that_tomlkit_cannot_read() -> None:
    with pytest.raises(ChezmoiModifyError, match=r"^managed TOML could not be read: .*server"):
        merge_toml_overlay("", ARRAY_ENTRY_EXTENDED_LATER)


def test_composed_overlays_reject_an_overlay_layout_that_tomlkit_cannot_read() -> None:
    with pytest.raises(ChezmoiModifyError, match=r"^work TOML could not be read: .*server"):
        compose_toml_overlays([("core", "x = 1\n"), ("work", ARRAY_ENTRY_EXTENDED_LATER)])


DUPLICATE_INLINE_KEY = "x = {a = 1, a = 2}\n"


def test_toml_overlay_rejects_a_duplicate_key_that_tomlkit_raises_while_parsing() -> None:
    with pytest.raises(ChezmoiModifyError, match=r"^live TOML could not be parsed: "):
        merge_toml_overlay(DUPLICATE_INLINE_KEY, "y = 1\n")
    with pytest.raises(ChezmoiModifyError, match=r"^managed TOML could not be parsed: "):
        merge_toml_overlay("", DUPLICATE_INLINE_KEY)
    with pytest.raises(ChezmoiModifyError, match=r"^work TOML could not be parsed: "):
        compose_toml_overlays([("core", "y = 1\n"), ("work", DUPLICATE_INLINE_KEY)])


@pytest.mark.parametrize(
    ("live", "managed", "expected"),
    [
        (
            "pip.a = 1\npip.b = 2\n",
            "[pip]\nc = 3\n",
            {"pip": {"a": 1, "b": 2, "c": 3}},
        ),
        (
            "[pip]\nindex = 1\n",
            "pip.no-deps = true\npip.require-hashes = true\n",
            {"pip": {"index": 1, "no-deps": True, "require-hashes": True}},
        ),
        (
            "[tool.config]\nfoo.x = 1\n",
            "[tool.config.foo.bar]\ny = 2\n",
            {"tool": {"config": {"foo": {"x": 1, "bar": {"y": 2}}}}},
        ),
    ],
    ids=["dotted-live", "dotted-managed", "table-below-a-dotted-key"],
)
def test_toml_overlay_merges_tables_set_through_dotted_keys(
    live: str, managed: str, expected: dict[str, object]
) -> None:
    result = merge_toml_overlay(live, managed)

    assert tomllib.loads(result.text) == expected
    assert merge_toml_overlay(result.text, managed).text == result.text


def test_toml_overlay_keeps_values_and_comments_of_a_dotted_live_table() -> None:
    result = merge_toml_overlay(
        "pip.a = 0x1  # hex\npip.b = false  # intentional\n", "[pip]\nc = 3\n"
    )

    assert result.text == "[pip]\na = 0x1  # hex\nb = false  # intentional\nc = 3\n"


@pytest.mark.parametrize(
    ("managed", "expected"),
    [
        ("a.b.c = 1\n", {"a": {"b": {"c": 1}}}),
        ("[a]\nb.c = 1\n", {"a": {"b": {"c": 1}}}),
        ("a.b.c = 1\na.b.d = 2\na.e.x = 3\n", {"a": {"b": {"c": 1, "d": 2}, "e": {"x": 3}}}),
    ],
    ids=["dotted-root", "dotted-in-table", "nested-dotted-branches"],
)
def test_toml_overlay_adds_dotted_key_tables_the_live_file_lacks(
    managed: str, expected: dict[str, object]
) -> None:
    result = merge_toml_overlay("", managed)

    assert tomllib.loads(result.text) == expected
    assert merge_toml_overlay(result.text, managed).text == result.text
    assert tomllib.loads(compose_toml_overlays([("core", managed)])) == expected


@pytest.mark.parametrize(
    ("overlays", "expected"),
    [
        (
            [("core", "pip.a = 1\npip.b = 2\n"), ("work", "[pip]\nc = 3\n")],
            {"pip": {"a": 1, "b": 2, "c": 3}},
        ),
        (
            [("core", "[tool]\nconfig.foo.x = 1\n"), ("work", "[tool.config.foo.bar]\ny = 2\n")],
            {"tool": {"config": {"foo": {"x": 1, "bar": {"y": 2}}}}},
        ),
    ],
    ids=["dotted-earlier-overlay", "table-below-a-dotted-key"],
)
def test_composed_overlays_merge_tables_set_through_dotted_keys(
    overlays: list[tuple[str, str]], expected: dict[str, object]
) -> None:
    assert tomllib.loads(compose_toml_overlays(overlays)) == expected


@pytest.mark.parametrize(
    "live", ["", "[[items]]\nid = 1\nkeep = true\n"], ids=["new-entry", "matched-entry"]
)
def test_toml_overlay_merges_dotted_key_tables_inside_an_identity_array_table_entry(
    live: str,
) -> None:
    managed = "[[items]]\nid = 1\na.b.c = 1\na.b.d = 2\na.e.x = 3\n"

    result = merge_toml_overlay(live, managed, array_table_identity={"items": ("id",)})

    entry = tomllib.loads(result.text)["items"][0]
    assert entry["a"] == {"b": {"c": 1, "d": 2}, "e": {"x": 3}}
    assert entry.get("keep", True) is True
    assert merge_toml_overlay(
        result.text, managed, array_table_identity={"items": ("id",)}
    ).text == (result.text)


@pytest.mark.parametrize("value", ["3", "nan"], ids=["number", "nan"])
def test_toml_overlay_output_is_stable_after_an_array_table_followed_by_a_table(value: str) -> None:
    managed = f"z = 2\n[[a]]\nx = {value}\n[b]\nx = 1\n"

    first = merge_toml_overlay("", managed).text

    assert merge_toml_overlay(first, managed).text == first


@pytest.mark.parametrize(
    ("live", "managed", "expected"),
    [
        ("[a]\nn = 0x1  # live\n", "[a]\nn = 1\n", "[a]\nn = 0x1  # live\n"),
        (
            "[a]\nenabled = false  # disabled pending review\n",
            "[a]\nenabled = true  # review complete\n",
            "[a]\nenabled = true  # review complete\n",
        ),
        ("[a]\nflag = false  # old\n", "[a]\nflag = true\n", "[a]\nflag = true  # old\n"),
        ("[a]\nn = 1  # old\n", "[a]\nn = 2\n", "[a]\nn = 2  # old\n"),
        ("[a]\nv = 1\n", "[a]\nv = true\n", "[a]\nv = true\n"),
        ("x = -0.0\n", "x = 0.0\n", "x = 0.0\n"),
        (
            "t = 2000-01-01T00:00:00Z\n",
            "t = 1999-12-31T19:00:00-05:00\n",
            "t = 1999-12-31T19:00:00-05:00\n",
        ),
        ("t = 12:34:56.123456111\n", "t = 12:34:56.123456999\n", "t = 12:34:56.123456999\n"),
        ("x = -nan\n", "x = nan\n", "x = nan\n"),
    ],
    ids=[
        "unchanged-keeps-live-text",
        "changed-bool-takes-managed-comment",
        "changed-bool-keeps-live-comment",
        "changed-int-keeps-live-comment",
        "changed-type",
        "changed-float-sign",
        "changed-datetime-offset",
        "changed-sub-microsecond-time",
        "changed-nan-sign",
    ],
)
def test_toml_overlay_keeps_unchanged_values_and_writes_changed_ones_with_managed_comments(
    live: str, managed: str, expected: str
) -> None:
    assert merge_toml_overlay(live, managed).text == expected


def test_composed_overlays_take_a_later_overlay_value_with_its_comment() -> None:
    composed = compose_toml_overlays(
        [("core", "enabled = false  # core\n"), ("work", "enabled = true  # work\n")]
    )

    assert composed == "enabled = true  # work\n"


def test_toml_overlay_writes_a_managed_table_over_an_equal_live_inline_table() -> None:
    # Use the standard form of the Managed overlay even when the values already match.
    managed = "[pip]\nno-build = false\n"
    first = tomlkit.parse(merge_toml_overlay("pip = {no-build = false}\n", managed).text)
    assert isinstance(first["pip"], Table)
    first["pip"]["no-deps"] = True

    result = merge_toml_overlay(tomlkit.dumps(first), managed)

    assert tomllib.loads(result.text) == {"pip": {"no-build": False, "no-deps": True}}


def test_composed_overlays_apply_each_overlay_in_order_even_when_a_value_is_unchanged() -> None:
    composed = compose_toml_overlays(
        [("core", "x = {a = 1}\n"), ("mid", "[x]\na = 1\n"), ("work", "[x]\nb = 2\n")]
    )

    assert tomllib.loads(composed) == {"x": {"a": 1, "b": 2}}


def test_defaults_fill_missing_keys_before_managed_settings_win() -> None:
    live = '[ui]\ntheme = "light" # local\nflags = []\n[policy]\nreview = false\n'
    defaults = '[ui]\ntheme = "dark"\nflags = ["x"]\nzoom = 2\n[policy]\nreview = false\n'
    managed = "[policy]\nreview = true\n"
    result = merge_toml_overlay(live, managed, defaults=defaults)
    assert tomllib.loads(result.text) == {
        "ui": {"theme": "light", "flags": [], "zoom": 2},
        "policy": {"review": True},
    }
    assert "# local" in result.text
    assert merge_toml_overlay(result.text, managed, defaults=defaults).text == result.text


def test_invalid_defaults_are_identified() -> None:
    with pytest.raises(ChezmoiModifyError, match="default TOML"):
        merge_toml_overlay("", "enabled = true", defaults="bad = [")


def test_table_overlay_keeps_local_keys_in_live_inline_table() -> None:
    live = 'permissions = { files = { private = "deny" } }\n'
    managed = '[permissions.files]\ncache = "write"\n'
    result = merge_toml_overlay(live, managed)
    assert tomllib.loads(result.text)["permissions"]["files"] == {
        "private": "deny",
        "cache": "write",
    }
    assert merge_toml_overlay(result.text, managed).text == result.text


def test_defaults_fill_inline_tables_and_report_empty_managed_overlay() -> None:
    live = 'ui = { color = "blue" }\n'
    result = merge_toml_overlay(live, "", defaults="quiet = true\n[ui]\nsize = 10\n")
    assert tomllib.loads(result.text) == {"quiet": True, "ui": {"color": "blue", "size": 10}}
    assert result.diagnostics == (
        Diagnostic(severity="warning", message="managed TOML overlay is empty"),
    )


def test_array_identity_never_merges_defaults_into_an_existing_array() -> None:
    result = merge_toml_overlay(
        "[[server]]\nid = 1\n",
        "[[server]]\nid = 1\nenabled = true\n",
        defaults="[[server]]\nid = 1\nport = 8000\n",
        array_table_identity={"server": ("id",)},
    )
    assert tomllib.loads(result.text)["server"] == [{"id": 1, "enabled": True}]


def test_interleaved_defaults_identify_the_offending_source() -> None:
    with pytest.raises(ChezmoiModifyError, match="default TOML table tool"):
        merge_toml_overlay("", "example = true", defaults=INTERLEAVED_TOOL)


def test_coalesce_only_groups_selected_live_tables_and_preserves_values() -> None:
    original = (
        '[root]\nlocal = true\n[root.group.a]\nname = "kept" # local\n'
        "[root.other]\ny = 2\n[root.group]\nz = 3\n"
    ) + INTERLEAVED_TOOL
    result = coalesce_toml_tables(original, {"root", "absent"})
    assert tomllib.loads(result.text) == tomllib.loads(original)
    assert "# local" in result.text
    assert INTERLEAVED_TOOL in result.text
    assert coalesce_toml_tables(result.text, {"root"}).text == result.text
    changed = merge_toml_overlay(result.text, "[root.group]\nz = 4\n")
    assert tomllib.loads(changed.text)["root"]["group"]["z"] == 4


def test_coalesce_rejects_a_split_array_entry_it_cannot_group() -> None:
    live = "[[tool.items]]\nid = 1\n[other]\n[tool.items.metadata]\nactive = true\n"
    assert tomllib.loads(live)["tool"]["items"] == [{"id": 1, "metadata": {"active": True}}]
    with pytest.raises(ChezmoiModifyError, match="live TOML could not be grouped"):
        coalesce_toml_tables(live, {"tool"})


def test_defaults_and_managed_settings_merge_into_inline_table_in_one_pass() -> None:
    live = "features = { memories = true }\n"
    defaults = "[features]\nprevent_idle_sleep = true\nmemories = false\n"
    managed = "[features]\nnetwork_proxy = true\n"
    result = merge_toml_overlay(live, managed, defaults=defaults)
    assert merge_toml_overlay(result.text, managed, defaults=defaults).text == result.text
    assert tomllib.loads(result.text)["features"] == {
        "memories": True,
        "network_proxy": True,
        "prevent_idle_sleep": True,
    }


@pytest.mark.parametrize(
    "live",
    ["[tool]\nfeatures = 3", "[tool]\nfeatures = [1]", "[[tool.features]]\nid = 1"],
    ids=["scalar", "array", "array-of-tables"],
)
def test_managed_table_replacement_includes_defaults_on_first_apply(live: str) -> None:
    defaults = "[tool.features]\nidle = true\nproxy = false\n"
    managed = "[tool.features]\nproxy = true\n"
    result = merge_toml_overlay(live, managed, defaults=defaults)
    assert tomllib.loads(result.text)["tool"]["features"] == {"idle": True, "proxy": True}
    assert merge_toml_overlay(result.text, managed, defaults=defaults).text == result.text


@pytest.mark.parametrize(
    ("live", "defaults", "expected"),
    [
        ("a = false", "[a]\nvalue = 2", False),
        ("a.local = 1", "[a]\nvalue = 2", {"local": 1, "value": 2}),
        ("", "[[a]]\nvalue = 2", [{"value": 2}]),
        ("[[a]]\nlocal = 1", "[[a]]\nvalue = 2", [{"local": 1}]),
    ],
    ids=["scalar", "dotted-key", "missing-array-of-tables", "existing-array-of-tables"],
)
def test_defaults_preserve_existing_values_and_fill_missing_keys(
    live: str, defaults: str, expected: object
) -> None:
    result = merge_toml_overlay(live, "enabled = true", defaults=defaults)
    assert tomllib.loads(result.text) == {"a": expected, "enabled": True}
    assert merge_toml_overlay(result.text, "enabled = true", defaults=defaults).text == result.text
