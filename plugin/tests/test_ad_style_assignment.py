"""Lightweight checks for backend ad style assignment.

Run from the plugin directory:
    python3 tests/test_ad_style_assignment.py
"""

from __future__ import annotations

import ast
from pathlib import Path


SERVER_PATH = Path(__file__).resolve().parents[2] / "plugin-server" / "server.py"
HELPER_NAMES = {
    "normalize_ad_style",
    "ad_style_for_index",
    "ensure_user_ad_styles",
}
CONSTANT_NAMES = {
    "AD_STYLE_NATIVE_LINK",
    "AD_STYLE_CARD",
    "AD_STYLE_SEQUENCE",
}


def load_assignment_helpers() -> dict:
    module = ast.parse(SERVER_PATH.read_text(encoding="utf-8"))
    selected_nodes = []

    for node in module.body:
        if isinstance(node, ast.Assign):
            names = {
                target.id for target in node.targets if isinstance(target, ast.Name)
            }
            if names & CONSTANT_NAMES:
                selected_nodes.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in HELPER_NAMES:
            selected_nodes.append(node)

    namespace: dict = {}
    exec(
        compile(ast.Module(body=selected_nodes, type_ignores=[]), str(SERVER_PATH), "exec"),
        namespace,
    )
    return namespace


def test_index_sequence(helpers: dict) -> None:
    actual = [helpers["ad_style_for_index"](index) for index in range(6)]
    expected = ["native-link", "card", "native-link", "card", "native-link", "card"]
    assert actual == expected, actual


def test_missing_and_invalid_users_are_assigned_by_order(helpers: dict) -> None:
    users = [
        {"nickname": "u1"},
        {"nickname": "u2"},
        {"nickname": "u3", "ad_style": "invalid"},
        {"nickname": "u4", "ad_style": "card"},
    ]

    changed = helpers["ensure_user_ad_styles"](users)
    actual = [user["ad_style"] for user in users]

    assert changed is True
    assert actual == ["native-link", "card", "native-link", "card"], actual


def test_valid_users_are_stable(helpers: dict) -> None:
    users = [
        {"nickname": "u1", "ad_style": "native-link"},
        {"nickname": "u2", "ad_style": "card"},
    ]

    changed = helpers["ensure_user_ad_styles"](users)

    assert changed is False
    assert [user["ad_style"] for user in users] == ["native-link", "card"]


def main() -> None:
    helpers = load_assignment_helpers()
    test_index_sequence(helpers)
    test_missing_and_invalid_users_are_assigned_by_order(helpers)
    test_valid_users_are_stable(helpers)
    print("ad style assignment tests passed")


if __name__ == "__main__":
    main()
