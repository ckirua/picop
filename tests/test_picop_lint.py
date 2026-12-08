"""Isolated contract tests for the picop-lint checker.

Fixtures are written to a tmp tree and linted through ``lint_file``; no
repository sources are copied. Mirrors ``tests/test_consumer_map.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import picop_lint  # noqa: E402


def _lint(tmp_path: Path, source: str, *, hot_gate: bool = True):
    path = tmp_path / "sample.py"
    path.write_text(source, encoding="utf-8")
    return picop_lint.lint_file(path, hot_gate=hot_gate)


def _helpers(findings) -> set[str]:
    return {f.helper for f in findings}


def test_len_uses_typed_helper(tmp_path):
    findings = _lint(
        tmp_path,
        "def f(d: dict, l: list, b: bytes, t: tuple):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        total += len(d) + len(l) + len(b) + len(t)\n"
        "    return total\n",
    )
    assert _helpers(findings) == {"dict_len", "list_len", "bytes_len", "tuple_len"}


def test_cold_code_is_silent(tmp_path):
    findings = _lint(tmp_path, "def f(d: dict):\n    return len(d)\n")
    assert findings == []


def test_unknown_type_is_silent(tmp_path):
    findings = _lint(
        tmp_path,
        "def f(x):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        total += len(x)\n"
        "    return total\n",
    )
    assert findings == []


def test_isinstance_guard_resolves_type(tmp_path):
    findings = _lint(
        tmp_path,
        "def f(d):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        if isinstance(d, dict):\n"
        "            total += len(d)\n"
        "    return total\n",
    )
    assert _helpers(findings) == {"dict_len"}


def test_str_len_never_fires(tmp_path):
    # str_len is blocked (case-dependent); str membership is blocked too.
    findings = _lint(
        tmp_path,
        "def f(s: str):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        total += len(s)\n"
        "        if 'x' in s:\n"
        "            total += 1\n"
        "    return total\n",
    )
    assert findings == []


def test_equality_requires_matching_types(tmp_path):
    findings = _lint(
        tmp_path,
        "def f(a: bytes, b: bytes, s: str, t: str):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        if a == b:\n"
        "            total += 1\n"
        "        if s == t:\n"
        "            total += 1\n"
        "        if a == s:\n"
        "            total += 1\n"
        "    return total\n",
    )
    assert _helpers(findings) == {"bytes_eq", "str_eq"}


def test_method_calls(tmp_path):
    findings = _lint(
        tmp_path,
        "def f(d: dict, l: list, b: bytes):\n"
        "    for i in range(3):\n"
        "        d.get('k')\n"
        "        d.setdefault('k', 0)\n"
        "        l.append(i)\n"
        "        b.startswith(b'x')\n"
        "        d.get('k', None)\n"
        "    return 0\n",
    )
    # dict.get with a default (2 args) is the two-argument form: dict_get_ref
    # covers the 1-arg shape only, so the 2-arg call stays silent.
    assert _helpers(findings) == {"dict_get_ref", "dict_setdefault_ref", "list_append", "bytes_startswith"}


def test_subscript_types(tmp_path):
    findings = _lint(
        tmp_path,
        "def f(l: list, t: tuple, s: str):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        total += l[0] + t[0]\n"
        "        total += len(s[0:1])\n"
        "    return total\n",
    )
    assert _helpers(findings) == {"list_get", "tuple_get"}


def test_picop_import_skips_file(tmp_path):
    findings = _lint(
        tmp_path,
        "from picop.cydict import dict_len\n"
        "def f(d: dict):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        total += len(d)\n"
        "    return total\n",
    )
    assert findings == []


def test_suppression_comment(tmp_path):
    findings = _lint(
        tmp_path,
        "def f(d: dict):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        total += len(d)  # picop-lint: ignore\n"
        "    return total\n",
    )
    assert findings == []


def test_all_mode_drops_hot_gate(tmp_path):
    source = "def f(d: dict):\n    return len(d)\n"
    assert _lint(tmp_path, source, hot_gate=False) != []
    assert _lint(tmp_path, source, hot_gate=True) == []


def test_helpers_are_never_losers():
    # Regression guard: no rule may suggest a helper that loses from pure
    # Python (the always-slower table in docs/PERF_PARITY.md).
    import re

    doc = (ROOT / "docs" / "PERF_PARITY.md").read_text(encoding="utf-8")
    section = doc.split("## Always slower from pure Python", 1)[1].split("\n## ", 1)[0]
    losers = {m.group(1) for m in re.finditer(r"^\|\s*`([^`]+)`", section, re.M)}
    helpers = {rule.helper for rule in picop_lint.active_rules()}
    assert not (helpers & losers), f"rules suggest losers: {helpers & losers}"


def test_rule_helpers_exist_in_barrel():
    import picop

    missing = [
        rule.helper
        for rule in picop_lint.active_rules()
        if not hasattr(picop, rule.helper)
    ]
    assert not missing, f"rules suggest missing helpers: {missing}"
