import json
import re
from textwrap import dedent

import pytest
from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.jsonc import compose_jsonc_overlays, merge_jsonc_overlay
from chezmoi_modify.policy import MergePolicy


def test_jsonc_overlay_overwrites_scalars_and_recursively_merges_objects() -> None:
    live = dedent(
        """\
        {
          // local setting remains
          "editor.fontSize": 14,
          "files.associations": {
            "*.tmpl": "gotmpl",
            "*.old": "plaintext"
          }
        }
        """,
    )
    managed = dedent(
        """\
        {
          "editor.fontSize": 16,
          "files.associations": {
            "*.tmpl": "toml"
          }
        }
        """,
    )

    result = merge_jsonc_overlay(live, managed)
    merged = json.loads(result.text)

    assert merged["editor.fontSize"] == 16
    assert merged["files.associations"]["*.tmpl"] == "toml"
    assert merged["files.associations"]["*.old"] == "plaintext"
    assert result.diagnostics == ()


def test_jsonc_overlay_replaces_arrays() -> None:
    result = merge_jsonc_overlay(
        '{"editor.rulers": [80, 120]}',
        '{"editor.rulers": [100]}',
    )

    assert json.loads(result.text)["editor.rulers"] == [100]


def test_only_selected_array_paths_retain_local_entries() -> None:
    live = '{"a":{"b":[{"id":2},{"id":1}]},"a.b":[1],"other":{"b":[1],"a":{"b":[1]}}}'
    managed = '{"a":{"b":[{"id":1},{"id":3},{"id":3}]},"a.b":[2],"other":{"b":[2],"a":{"b":[2]}}}'
    policy = MergePolicy(paths={("a", "b"): "merge"})
    result = merge_jsonc_overlay(live, managed, policy=policy)
    assert json.loads(result.text) == {
        "a": {"b": [{"id": 2}, {"id": 1}, {"id": 3}]},
        "a.b": [2],
        "other": {"b": [2], "a": {"b": [2]}},
    }
    assert result.diagnostics == ()
    assert merge_jsonc_overlay(result.text, managed, policy=policy) == result


@pytest.mark.parametrize(
    "live",
    ['{"a":{"c":1}}', '{"a":{"b":null,"c":1}}', '{"a":{"b":{},"c":1}}'],
    ids=["missing", "null", "object"],
)
def test_selected_array_installs_when_live_value_is_not_a_list(live: str) -> None:
    result = merge_jsonc_overlay(
        live, '{"a":{"b":[2]}}', policy=MergePolicy(paths={("a", "b"): "merge"})
    )
    assert json.loads(result.text) == {"a": {"b": [2], "c": 1}}
    assert result.diagnostics == ()


def test_jsonc_overlay_accepts_comments_trailing_commas_and_comment_markers_in_strings() -> None:
    live = dedent(
        """\
        {
          "url": "https://example.test/*not-comment*/",
          "pattern": "a//b",
        }
        """,
    )
    managed = dedent(
        """\
        {
          /* block comment */
          "managed": true,
        }
        """,
    )

    merged = json.loads(merge_jsonc_overlay(live, managed).text)

    assert merged["url"] == "https://example.test/*not-comment*/"
    assert merged["pattern"] == "a//b"
    assert merged["managed"] is True


def test_semantically_satisfied_overlay_preserves_live_formatting() -> None:
    live = dedent(
        """\
        {
          // Unmanaged settings keep their existing representation.
          "claudeCode.environmentVariables": [{"name":"MODEL","value":"opus"}],
          "editor.fontSize": 14,
        }
        """,
    )

    result = merge_jsonc_overlay(live, '{"editor.fontSize": 14}')

    assert result.text == live
    assert result.diagnostics == ()


def test_empty_managed_jsonc_overlay_is_quiet_noop() -> None:
    live = '{// local\n"local": true,}\n'
    result = merge_jsonc_overlay(live, "// no managed settings yet\n")

    assert result.text == live
    assert result.diagnostics == ()


def test_empty_live_jsonc_defaults_to_empty_object() -> None:
    result = merge_jsonc_overlay("", '{"managed": true}')

    assert result.text == '{\n  "managed": true\n}\n'


def test_jsonc_overlay_rejects_invalid_live_jsonc() -> None:
    with pytest.raises(ChezmoiModifyError, match="live JSONC could not be parsed"):
        merge_jsonc_overlay("{", '{"managed": true}')


def test_jsonc_overlay_rejects_non_object_roots() -> None:
    with pytest.raises(ChezmoiModifyError, match="managed JSONC must contain an object"):
        merge_jsonc_overlay("{}", "[]")


def test_composed_overlays_override_scalars_merge_objects_and_append_array_entries() -> None:
    composed = compose_jsonc_overlays(
        [
            (
                "core",
                """{
                  // Comments are allowed in each overlay.
                  "effortLevel": "high",
                  "env": {"SHELL": "bash", "TRACE": "0"},
                  "permissions": {"deny": ["Read(~/.ssh/**)", "Bash(sudo *)"]},
                }""",
            ),
            (
                "work",
                """{
                  "effortLevel": "medium",
                  "env": {"TRACE": "1"},
                  "permissions": {"deny": ["Bash(sudo *)", "Bash(tool *)"]},
                }""",
            ),
        ],
    )

    assert json.loads(composed) == {
        "effortLevel": "medium",
        "env": {"SHELL": "bash", "TRACE": "1"},
        "permissions": {"deny": ["Read(~/.ssh/**)", "Bash(sudo *)", "Bash(tool *)"]},
    }


def test_composed_overlays_name_the_overlay_that_fails_to_parse() -> None:
    with pytest.raises(
        ChezmoiModifyError, match=re.escape("work:settings.json.d/50-work.jsonc JSONC")
    ):
        compose_jsonc_overlays([("work:settings.json.d/50-work.jsonc", "{")])


def test_unordered_string_arrays_keep_live_text_when_only_entry_order_differs() -> None:
    live = '{\n  "deny": ["b", "a"],\n  "ask": ["c"]\n}\n'

    result = merge_jsonc_overlay(
        live,
        '{"deny": ["a", "b"], "ask": ["c"]}',
        unordered_string_arrays=True,
    )

    assert result.text == live


def test_unordered_string_arrays_keep_live_entry_order_when_another_key_changes() -> None:
    result = merge_jsonc_overlay(
        '{"deny": ["b", "a"], "theme": "light"}',
        '{"deny": ["a", "b"], "theme": "dark"}',
        unordered_string_arrays=True,
    )

    assert json.loads(result.text) == {"deny": ["b", "a"], "theme": "dark"}


def test_unordered_string_arrays_take_managed_entries_when_they_differ() -> None:
    result = merge_jsonc_overlay(
        '{"deny": ["b", "a"]}',
        '{"deny": ["a", "c"]}',
        unordered_string_arrays=True,
    )

    assert json.loads(result.text) == {"deny": ["a", "c"]}


def test_unordered_string_arrays_still_order_arrays_of_objects() -> None:
    result = merge_jsonc_overlay(
        '{"hooks": [{"name": "b"}, {"name": "a"}]}',
        '{"hooks": [{"name": "a"}, {"name": "b"}]}',
        unordered_string_arrays=True,
    )

    assert json.loads(result.text) == {"hooks": [{"name": "a"}, {"name": "b"}]}


def test_rewrites_can_keep_non_ascii_characters_literal() -> None:
    result = merge_jsonc_overlay(
        '{"rule": "old"}',
        '{"rule": "work \u2192 personal"}',
        ensure_ascii=False,
    )

    assert result.text == '{\n  "rule": "work \u2192 personal"\n}\n'


def test_unordered_string_arrays_keep_live_text_for_nested_arrays() -> None:
    live = '{"permissions": {"deny": ["b", "a"]}}\n'

    result = merge_jsonc_overlay(
        live,
        '{"permissions": {"deny": ["a", "b"]}}',
        unordered_string_arrays=True,
    )

    assert result.text == live


def test_empty_overlay_keeps_non_ascii_characters_literal() -> None:
    result = merge_jsonc_overlay('{"rule": "a → b"}', "{}", ensure_ascii=False)

    assert result.text == '{"rule": "a → b"}'


def test_jsonc_booleans_and_numbers_are_distinct() -> None:
    result = merge_jsonc_overlay('{"x":1}', '{"x":true}')
    assert json.loads(result.text)["x"] is True
    combined = compose_jsonc_overlays([("core", '{"a":[1]}'), ("extra", '{"a":[true]}')])
    assert json.loads(combined)["a"][1] is True


@pytest.mark.parametrize(
    ("live", "rule", "expected"),
    [
        ('{"x":{"old":2,"keep":1}}', '{"x":{"old":2}}', '{"x":{"keep":1}}'),
        ('{"x":{"old":2}}', '{"x":{"old":2}}', "{}"),
        ('{"x":[1,2]}', '{"x":[1,2]}', "{}"),
        ('{"x":[1]}', '{"x":[1,2]}', '{"x":[1]}'),
        ('{"x":["a","b"]}', '{"x":["b","a"]}', '{"x":["a","b"]}'),
        ('{"x":1}', '{"x":true}', '{"x":1}'),
        ('{"x":null}', '{"x":null}', "{}"),
    ],
    ids=["sibling", "prune", "array", "partial", "order", "boolean", "null"],
)
def test_jsonc_removals_match_whole_values(live: str, rule: str, expected: str) -> None:
    rules = [("old", rule)]
    result = merge_jsonc_overlay(live, "{}", removals=rules, unordered_string_arrays=True)
    assert json.loads(result.text) == json.loads(expected)
    assert (
        merge_jsonc_overlay(result.text, "{}", removals=rules, unordered_string_arrays=True)
        == result
    )


@pytest.mark.parametrize("old", [1, 2])
def test_independent_removals_keep_managed_json_keys(old: int) -> None:
    rules = [("one", '{"x":1,"keep":null}'), ("two", '{"x":2,"keep":null}')]
    live = json.dumps({"x": old, "keep": None})
    result = merge_jsonc_overlay(live, '{"keep":null}', removals=rules)
    assert json.loads(result.text) == {"keep": None}


@pytest.mark.parametrize(
    ("live", "rule", "expected"),
    [
        ('{"x":"any","keep":1}', '{"unset__x":true}', '{"keep":1}'),
        ('{"x":{"a":1}}', '{"unset__x":true}', "{}"),
        ('{"x":[1]}', '{"unset__x":true}', "{}"),
        ('{"m":{"x":2,"keep":1}}', '{"m":{"unset__x":true}}', '{"m":{"keep":1}}'),
        ('{"m":{"x":2}}', '{"m":{"unset__x":true}}', "{}"),
        ('{"keep":1}', '{"unset__x":true}', '{"keep":1}'),
    ],
    ids=["scalar", "object", "array", "nested", "nested-prune", "missing"],
)
def test_jsonc_unset_removals_delete_any_value(live: str, rule: str, expected: str) -> None:
    rules = [("old", rule)]
    result = merge_jsonc_overlay(live, "{}", removals=rules)
    assert json.loads(result.text) == json.loads(expected)
    assert merge_jsonc_overlay(result.text, "{}", removals=rules) == result


@pytest.mark.parametrize(
    ("live", "managed", "rule", "expected"),
    [
        ('{"x":{"b":2}}', '{"x":{"a":1}}', '{"unset__x":true}', {"x": {"a": 1, "b": 2}}),
        (
            '{"m":{"x":{"b":2}}}',
            '{"m":{"x":{"a":1}}}',
            '{"m":{"unset__x":true}}',
            {"m": {"x": {"a": 1, "b": 2}}},
        ),
    ],
    ids=["object", "nested"],
)
def test_jsonc_unset_removal_keeps_managed_key(
    live: str, managed: str, rule: str, expected: dict[str, object]
) -> None:
    result = merge_jsonc_overlay(live, managed, removals=[("old", rule)])
    assert json.loads(result.text) == expected


@pytest.mark.parametrize(
    "rule",
    [
        '{"unset__x":false}',
        '{"unset__x":1}',
        '{"unset__x":"x"}',
        '{"unset__x":null}',
        '{"m":{"unset__x":{}}}',
        '{"x":1,"unset__x":true}',
        '{"m":{"x":1,"unset__x":true}}',
        '{"unset__":true}',
    ],
    ids=["false", "number", "string", "null", "nested-object", "both", "nested-both", "empty"],
)
def test_jsonc_invalid_unset_removal_names_the_overlay(rule: str) -> None:
    label = "work:settings.json.d/old.remove.jsonc"
    with pytest.raises(ChezmoiModifyError, match=rf"^{re.escape(label)}: unset__"):
        merge_jsonc_overlay('{"x":1,"m":{"x":1}}', "{}", removals=[(label, rule)])


def test_jsonc_exact_object_and_array_override_merge_defaults() -> None:
    live = '{"a":{"b":{"local":true}},"a.b":{"local":true},"other":[0],"ordered":["b","a"]}'
    managed = '{"a":{"b":{}},"a.b":{},"other":[1],"ordered":["a","b"]}'
    policy = MergePolicy(arrays="merge", paths={("a", "b"): "exact", ("ordered",): "exact"})
    result = merge_jsonc_overlay(live, managed, policy=policy)
    assert json.loads(result.text) == {
        "a": {"b": {}},
        "a.b": {"local": True},
        "other": [0, 1],
        "ordered": ["a", "b"],
    }
    assert merge_jsonc_overlay(result.text, managed, policy=policy) == result
