import re
import tomllib
from textwrap import dedent

import pytest
import tomlkit
from chezmoi_modify.diagnostics import Diagnostic
from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.toml import compose_toml_overlays, merge_toml_overlay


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
            '[tool.options]\na = 1\n\n[other]\nb = 2\n\n[[tool.index]]\nname = "no-url"\n',
            "at tool.index missing identity key: url",
        ),
    ],
    ids=["missing-identity", "not-an-array-of-tables", "interleaved-tables"],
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
        (
            [
                ("core", "[tool.options]\na = 1\n\n[other]\nb = 2\n\n[tool]\nindex = false\n"),
                ("work", '[[tool.index]]\nurl = "x"\n'),
            ],
            "managed TOML path tool.index must be an array of tables",
        ),
    ],
    ids=["missing-identity", "not-an-array-of-tables", "interleaved-tables"],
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
# OutOfOrderTableProxy rather than a Table.
INTERLEAVED_TOOL = "[tool.a]\nx = 1\n\n[other]\ny = 2\n\n[tool]\nz = 3\n"


@pytest.mark.parametrize(
    ("live", "managed", "expected"),
    [
        (
            "[tool]\nkeep = true\n",
            INTERLEAVED_TOOL,
            {"tool": {"keep": True, "a": {"x": 1}, "z": 3}, "other": {"y": 2}},
        ),
        (
            INTERLEAVED_TOOL,
            "[tool]\nz = 4\n",
            {"tool": {"a": {"x": 1}, "z": 4}, "other": {"y": 2}},
        ),
    ],
    ids=["interleaved-managed", "interleaved-live"],
)
def test_toml_overlay_merges_interleaved_tables_into_live_tables(
    live: str, managed: str, expected: dict[str, object]
) -> None:
    result = merge_toml_overlay(live, managed)

    assert tomlkit.parse(result.text).unwrap() == expected
    assert result.diagnostics == ()
    assert merge_toml_overlay(result.text, managed).text == result.text


def test_toml_overlay_keeps_the_layout_of_an_interleaved_table_it_does_not_change() -> None:
    live = "[tool.a]\nx = 1  # kept\n\n[other]\ny = 2\n\n[tool]\nz = 3\n"

    result = merge_toml_overlay(live, "[other]\ny = 4\n")

    assert result.text == "[tool.a]\nx = 1  # kept\n\n[other]\ny = 4\n\n[tool]\nz = 3\n"


def test_toml_overlay_replaces_a_split_child_of_an_interleaved_table() -> None:
    live = "[tool.branch.a]\nx = 1\n\n[other]\ny = 2\n\n[tool.branch.b]\nx = 3\n\n[tool]\nz = 5\n"

    result = merge_toml_overlay(live, "[tool]\nbranch = false\nz = 6\n")

    assert tomlkit.parse(result.text).unwrap() == {
        "tool": {"branch": False, "z": 6},
        "other": {"y": 2},
    }


SPLIT_SERVERS = '[[tool.server]]\nid = "a"\n\n[other]\ny = 2\n\n[[tool.server]]\nid = "{second}"\n'


def test_toml_overlay_appends_to_an_array_table_split_across_an_interleaved_table() -> None:
    result = merge_toml_overlay(
        SPLIT_SERVERS.format(second="b"),
        '[[tool.server]]\nid = "c"\n',
        array_table_identity={"tool.server": ("id",)},
    )

    assert tomlkit.parse(result.text).unwrap() == {
        "tool": {"server": [{"id": "a"}, {"id": "b"}, {"id": "c"}]},
        "other": {"y": 2},
    }


def test_toml_overlay_removes_a_duplicate_from_an_array_table_split_by_an_interleaved_table() -> (
    None
):
    result = merge_toml_overlay(
        SPLIT_SERVERS.format(second="a"),
        '[[tool.server]]\nid = "a"\n',
        array_table_identity={"tool.server": ("id",)},
    )

    assert tomlkit.parse(result.text).unwrap() == {
        "tool": {"server": [{"id": "a"}]},
        "other": {"y": 2},
    }
    assert len(result.diagnostics) == 1


# The new tool.group table is declared in interleaved parts, and so is its tool.group.branch.
NEW_INTERLEAVED_GROUP = (
    "[tool.group.branch.a]\nx = 1\n\n[tool.sep]\ny = 2\n\n"
    "[tool.group.branch.b]\nx = 2\n\n[tool.group]\nkeep = 5\n"
)
GROUP = {"branch": {"a": {"x": 1}, "b": {"x": 2}}, "keep": 5}


def test_toml_overlay_adds_a_table_declared_in_interleaved_parts() -> None:
    result = merge_toml_overlay(INTERLEAVED_TOOL, NEW_INTERLEAVED_GROUP)

    assert tomlkit.parse(result.text).unwrap() == {
        "tool": {"a": {"x": 1}, "z": 3, "group": GROUP, "sep": {"y": 2}},
        "other": {"y": 2},
    }


def test_composed_overlays_add_a_table_declared_in_interleaved_parts() -> None:
    composed = compose_toml_overlays([("core", "[tool]\nz = 3\n"), ("work", NEW_INTERLEAVED_GROUP)])

    assert tomlkit.parse(composed).unwrap() == {"tool": {"z": 3, "group": GROUP, "sep": {"y": 2}}}


def test_toml_overlay_matches_array_tables_by_identity_under_an_interleaved_table() -> None:
    live = (
        '[tool.a]\nx = 1\n\n[other]\ny = 2\n\n[[tool.index]]\nurl = "https://a.example"\n'
        'name = "a"\nexplicit = false\n\n[[tool.index]]\nurl = "https://b.example"\n'
    )
    managed = '[[tool.index]]\nurl = "https://a.example"\nexplicit = true\n'

    result = merge_toml_overlay(live, managed, array_table_identity={"tool.index": ("url",)})

    assert tomlkit.parse(result.text).unwrap() == {
        "tool": {
            "a": {"x": 1},
            "index": [
                {"url": "https://a.example", "name": "a", "explicit": True},
                {"url": "https://b.example"},
            ],
        },
        "other": {"y": 2},
    }


def test_composed_overlays_merge_a_later_interleaved_table_into_an_earlier_table() -> None:
    composed = compose_toml_overlays([("core", "[tool]\nw = 5\n"), ("work", INTERLEAVED_TOOL)])

    assert tomlkit.parse(composed).unwrap() == {
        "tool": {"w": 5, "a": {"x": 1}, "z": 3},
        "other": {"y": 2},
    }


def test_composed_overlays_replace_part_of_an_interleaved_table_from_an_earlier_overlay() -> None:
    composed = compose_toml_overlays(
        [("core", NEW_INTERLEAVED_GROUP), ("work", "[tool.group]\nbranch = false\nkeep = 6\n")]
    )

    assert tomlkit.parse(composed).unwrap() == {
        "tool": {"group": {"branch": False, "keep": 6}, "sep": {"y": 2}}
    }


def test_toml_overlay_adds_a_table_below_a_dotted_key_in_an_interleaved_table() -> None:
    live = "[tool.config]\nfoo.x = 1\n\n[other]\ny = 2\n\n[tool]\nkeep = 1\n"

    result = merge_toml_overlay(live, "[tool.config.foo.bar]\ny = 2\n")

    assert tomllib.loads(result.text) == {
        "tool": {"keep": 1, "config": {"foo": {"x": 1, "bar": {"y": 2}}}},
        "other": {"y": 2},
    }


def test_toml_overlay_drops_a_fragment_comment_instead_of_moving_it_to_the_merged_table() -> None:
    live = "[tool.a]  # about a\nx = 1\n\n[other]\ny = 2\n\n[tool]\nz = 3\n"

    result = merge_toml_overlay(live, "[tool]\nz = 4\n")

    assert result.text == "[tool]\nz = 4\n\n[tool.a]\nx = 1\n\n[other]\ny = 2\n"


def test_toml_overlay_appends_an_array_table_entry_after_a_live_file_without_a_final_newline() -> (
    None
):
    result = merge_toml_overlay(
        '[[server]]\nid = "b"', '[[server]]\nid = "c"\n', array_table_identity={"server": ("id",)}
    )

    assert tomllib.loads(result.text) == {"server": [{"id": "b"}, {"id": "c"}]}
