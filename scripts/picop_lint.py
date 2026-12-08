#!/usr/bin/env python3
"""Flag builtins/expression forms where a picop helper is the measured-faster choice.

The rule table (``scripts/picop_lint_rules.py``) maps expression shapes —
``len(x)``, ``x in y``, ``a == b``, ``d.get(k)``, ``x[i]`` — to picop
helpers that have **measured wins** in the pooled Tier A perf-parity dumps.
Helpers that lose from pure Python (``dict_get``, ``set_add``, ...) never
fire.

Firing policy (conservative by design — false suggestions are worse than
misses):

* **Hot context required.** A finding fires only inside a loop body,
  comprehension, or generator expression. Cold one-shot code gets no advice.
* **Operand type must be resolvable.** The checker resolves the operand's
  type from an annotated assignment (``d: dict = ...``), an ``isinstance``
  guard, or a literal (``len(b"abc")``). Unresolvable operands stay silent,
  because a typed helper called with the wrong type raises where the builtin
  would not.
* **Already-picop code stays silent.** Lines that already call a picop
  helper, and files that cimport picop, are skipped.
* **Suppression.** ``# picop-lint: ignore`` on the line (or its enclosing
  line) silences the finding.

Usage::

    python scripts/picop_lint.py path/to/code.py ...
    python scripts/picop_lint.py --all src/picop tests examples   # drop the hot gate
    python scripts/picop_lint.py --json ...                       # machine-readable

Exit code: 0 clean, 1 findings, 2 usage/parse error.
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from picop_lint_rules import active_rules  # noqa: E402

IGNORE_MARK = "picop-lint: ignore"

_TYPE_NAMES = {
    "dict": "dict",
    "list": "list",
    "set": "set",
    "frozenset": "frozenset",
    "tuple": "tuple",
    "bytes": "bytes",
    "bytearray": "bytearray",
    "str": "str",
    "memoryview": "memoryview",
    "array.array": "array",
}


@dataclass
class Finding:
    path: str
    line: int
    col: int
    helper: str
    module: str
    message: str
    note: str


class _Scope:
    """Per-file analysis state: type info, hot-context stack, cimport set."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.text = path.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()
        self.types: dict[str, str] = {}
        self.cimports: set[str] = set()
        self.hot: list[bool] = []
        self.suppressed: set[int] = set()
        self.picop_lines: set[int] = set()

    def is_hot(self) -> bool:
        return any(self.hot)

    def line_text(self, lineno: int) -> str:
        return self.lines[lineno - 1] if 0 < lineno <= len(self.lines) else ""


def _collect_cimports(scope: _Scope) -> None:
    """Mark files that import picop so they are skipped wholesale."""
    tree = ast.parse(scope.text, filename=str(scope.path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module == "picop" or module.startswith("picop."):
                scope.picop_lines.add(-1)  # file-wide opt-out sentinel
                return
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "picop" or alias.name.startswith("picop."):
                    scope.picop_lines.add(-1)
                    return


def _collect_types(scope: _Scope) -> None:
    """Resolve variable -> container type from annotations, isinstance, and
    simple literal assignments."""
    tree = ast.parse(scope.text, filename=str(scope.path))

    def target_name(node: ast.expr) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return None
        return None

    def set_type(name: str, typ: str, lineno: int) -> None:
        scope.types.setdefault(name, typ)

    # Annotated assignments: d: dict = {}, x: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            ann = node.annotation
            if isinstance(ann, ast.Name) and ann.id in _TYPE_NAMES:
                set_type(node.target.id, _TYPE_NAMES[ann.id], node.lineno)
            elif isinstance(ann, ast.Subscript) and isinstance(ann.value, ast.Name):
                base = ann.value.id
                if base in _TYPE_NAMES:
                    set_type(node.target.id, _TYPE_NAMES[base], node.lineno)
        # isinstance guards: if isinstance(d, dict): ...
        if isinstance(node, ast.If):
            for sub in ast.walk(node.test):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id == "isinstance"
                    and len(sub.args) == 2
                    and isinstance(sub.args[0], ast.Name)
                    and isinstance(sub.args[1], ast.Name)
                    and sub.args[1].id in _TYPE_NAMES
                ):
                    set_type(sub.args[0].id, _TYPE_NAMES[sub.args[1].id], node.lineno)
        # Literal assignments: d = {}, l = [], s = "", b = b"", t = ()
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            tgt = node.targets[0]
            name = target_name(tgt)
            val = node.value
            if name is None:
                continue
            if isinstance(val, ast.Dict):
                set_type(name, "dict", node.lineno)
            elif isinstance(val, ast.List):
                set_type(name, "list", node.lineno)
            elif isinstance(val, ast.Set):
                set_type(name, "set", node.lineno)
            elif isinstance(val, ast.Tuple):
                set_type(name, "tuple", node.lineno)
            elif isinstance(val, ast.Constant):
                if isinstance(val.value, bytes):
                    set_type(name, "bytes", node.lineno)
                elif isinstance(val.value, str):
                    set_type(name, "str", node.lineno)
                elif isinstance(val.value, bytearray):
                    set_type(name, "bytearray", node.lineno)

    # Function parameters with container annotations: def f(d: dict, ...).
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        args = node.args
        for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
            ann = arg.annotation
            if ann is None:
                continue
            if isinstance(ann, ast.Name) and ann.id in _TYPE_NAMES:
                set_type(arg.arg, _TYPE_NAMES[ann.id], node.lineno)
            elif (
                isinstance(ann, ast.Subscript)
                and isinstance(ann.value, ast.Name)
                and ann.value.id in _TYPE_NAMES
            ):
                set_type(arg.arg, _TYPE_NAMES[ann.value.id], node.lineno)


def _operand_type(scope: _Scope, node: ast.expr) -> str | None:
    """Best-effort type of an expression's operand."""
    if isinstance(node, ast.Name):
        return scope.types.get(node.id)
    if isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, bytes):
            return "bytes"
        if isinstance(v, bytearray):
            return "bytearray"
        if isinstance(v, str):
            return "str"
        if isinstance(v, tuple):
            return "tuple"
        if isinstance(v, list):
            return "list"
        if isinstance(v, dict):
            return "dict"
        if isinstance(v, set):
            return "set"
        if isinstance(v, frozenset):
            return "frozenset"
    if isinstance(node, ast.List):
        return "list"
    if isinstance(node, ast.Tuple):
        return "tuple"
    if isinstance(node, ast.Dict):
        return "dict"
    if isinstance(node, ast.Set):
        return "set"
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name) and func.id in ("bytes", "bytearray", "str", "tuple", "list", "set", "dict", "frozenset", "memoryview"):
            return func.id
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            if func.attr == "encode":
                return "bytes"
    return None


# Type -> helper lookup for shapes where several rules share one builtin form.
_LEN_HELPERS = {
    "dict": "dict_len",
    "list": "list_len",
    "set": "set_len",
    "frozenset": "set_len",
    "tuple": "tuple_len",
    "bytes": "bytes_len",
    "bytearray": "bytearray_len",
    "str": None,  # str_len blocked: case-dependent (1.08x catalog, 0.90x dumps)
}
_IN_HELPERS = {
    "dict": "dict_contains",
    "set": "set_contains",
    "frozenset": "set_contains",
    "bytes": "bytes_contains",
    "bytearray": "bytearray_contains",
    "list": None,  # list_contains is not in the barrel
    "str": None,  # str_contains blocked (1.16x 4k loss)
}
_EQ_HELPERS = {
    "==": {
        "bytes": "bytes_eq",
        "bytearray": "bytearray_eq",
        "str": "str_eq",
        "tuple": "tuple_eq",
        "dict": "dict_eq",
        "list": "list_eq",
    },
    "!=": {
        "bytes": "bytes_ne",
        "bytearray": "bytearray_ne",
        "str": "str_ne",
        "memoryview": "memoryview_ne",
        "array": "array_ne",
    },
}




# Helper -> (module, note) for every rule helper, for diagnostics.
_HELPER_INFO: dict[str, tuple[str, str]] = {
    rule.helper: (rule.module, rule.note) for rule in active_rules()
}


def _check(scope: _Scope, hot_gate: bool) -> list[Finding]:
    findings: list[Finding] = []
    tree = ast.parse(scope.text, filename=str(scope.path))

    # Collect suppressed lines from comments.
    for lineno in range(1, len(scope.lines) + 1):
        if IGNORE_MARK in scope.line_text(lineno):
            scope.suppressed.add(lineno)

    def emit(node: ast.AST, helper: str) -> None:
        if node.lineno in scope.suppressed or -1 in scope.picop_lines:
            return
        module, note = _HELPER_INFO[helper]
        findings.append(
            Finding(
                path=str(scope.path),
                line=node.lineno,
                col=node.col_offset,
                helper=helper,
                module=module,
                message=f"use picop.{module}.{helper} instead of the builtin form",
                note=note,
            )
        )

    def hot() -> bool:
        return not hot_gate or any(scope.hot)

    class Visitor(ast.NodeVisitor):
        def visit_For(self, node: ast.For) -> None:
            scope.hot.append(True)
            self.generic_visit(node)
            scope.hot.pop()

        def visit_While(self, node: ast.While) -> None:
            scope.hot.append(True)
            self.generic_visit(node)
            scope.hot.pop()

        def visit_ListComp(self, node: ast.ListComp) -> None:
            scope.hot.append(True)
            self.generic_visit(node)
            scope.hot.pop()

        def visit_SetComp(self, node: ast.SetComp) -> None:
            scope.hot.append(True)
            self.generic_visit(node)
            scope.hot.pop()

        def visit_DictComp(self, node: ast.DictComp) -> None:
            scope.hot.append(True)
            self.generic_visit(node)
            scope.hot.pop()

        def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
            scope.hot.append(True)
            self.generic_visit(node)
            scope.hot.pop()

        def visit_Call(self, node: ast.Call) -> None:
            func = node.func
            if isinstance(func, ast.Name):
                if func.id == "len" and len(node.args) == 1 and hot():
                    helper = _LEN_HELPERS.get(_operand_type(scope, node.args[0]) or "")
                    if helper:
                        emit(node, helper)
            elif isinstance(func, ast.Attribute) and hot():
                attr = func.attr
                receiver = func.value
                typ = _operand_type(scope, receiver)
                if attr == "get" and len(node.args) == 1 and typ == "dict":
                    emit(node, "dict_get_ref")
                elif attr == "setdefault" and 1 <= len(node.args) <= 2 and typ == "dict":
                    emit(node, "dict_setdefault_ref")
                elif attr == "append" and len(node.args) == 1 and typ == "list":
                    emit(node, "list_append")
                elif attr in ("startswith", "endswith") and len(node.args) == 1 and typ in ("bytes", "bytearray"):
                    emit(node, f"bytes_{attr}")
            self.generic_visit(node)

        def visit_Compare(self, node: ast.Compare) -> None:
            if len(node.ops) == 1 and len(node.comparators) == 1 and hot():
                op = node.ops[0]
                if isinstance(op, ast.In):
                    helper = _IN_HELPERS.get(_operand_type(scope, node.comparators[0]) or "")
                    if helper:
                        emit(node, helper)
                elif isinstance(op, ast.Eq):
                    left = _operand_type(scope, node.left)
                    right = _operand_type(scope, node.comparators[0])
                    if left and left == right:
                        helper = _EQ_HELPERS["=="].get(left)
                        if helper:
                            emit(node, helper)
                elif isinstance(op, ast.NotEq):
                    left = _operand_type(scope, node.left)
                    right = _operand_type(scope, node.comparators[0])
                    if left and left == right:
                        helper = _EQ_HELPERS["!="].get(left)
                        if helper:
                            emit(node, helper)
            self.generic_visit(node)

        def visit_Subscript(self, node: ast.Subscript) -> None:
            if hot():
                typ = _operand_type(scope, node.value)
                if typ == "tuple":
                    emit(node, "tuple_get")
                elif typ == "list":
                    emit(node, "list_get")
            self.generic_visit(node)

    Visitor().visit(tree)
    return findings


def lint_file(path: Path, hot_gate: bool = True) -> list[Finding]:
    scope = _Scope(path)
    try:
        _collect_cimports(scope)
        _collect_types(scope)
    except SyntaxError as exc:
        raise SystemExit(f"{path}: {exc}") from exc
    if scope.picop_lines:
        # The file already uses picop; do not advise it to migrate.
        return []
    return _check(scope, hot_gate)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("paths", nargs="+", type=Path, help="files or directories to scan")
    ap.add_argument("--all", action="store_true", help="drop the hot-context gate")
    ap.add_argument("--json", action="store_true", help="emit JSON findings")
    args = ap.parse_args()

    files: list[Path] = []
    for path in args.paths:
        if path.is_dir():
            files.extend(sorted(path.rglob("*.py")))
        elif path.suffix == ".py":
            files.append(path)
        else:
            print(f"skip (not a .py file): {path}", file=sys.stderr)

    findings: list[Finding] = []
    for path in files:
        try:
            findings.extend(lint_file(path, hot_gate=not args.all))
        except SystemExit as exc:
            print(str(exc), file=sys.stderr)
            return 2

    if args.json:
        payload = [f.__dict__ for f in findings]
        print(json.dumps(payload, indent=2))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}:{f.col}: {f.message} [{f.helper}] ({f.note})")
    print(f"{len(findings)} finding(s) in {len(files)} file(s)", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
