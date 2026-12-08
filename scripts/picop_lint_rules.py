"""Rule table for ``picop_lint.py``: builtin/expression forms with a picop replacement.

A rule fires only when the replacement helper has **measured wins** in the
pooled Tier A perf-parity dumps (``scripts/perf_parity_report.py --json``):
median ratio < 1.0 against the builtin, and the helper is not in
``docs/PERF_PARITY.md``'s always-slower table. Helpers that lose from pure
Python (``dict_get``, ``set_add``, ...) never fire, even when the catalog
lists them as candidates.

Each rule maps an expression shape to the picop helper:

* ``kind``: AST node class to visit (``Call``, ``Compare``, ``Subscript``).
* ``shape``: one of ``call-builtin``, ``method``, ``compare``, ``subscript``.
* ``builtin``: builtin name for ``call-builtin`` rules (``len``).
* ``method``: method name for ``method`` rules (``append``, ``get``).
* ``ops``: comparison operators for ``compare`` rules (``==``, ``!=``, ``in``).

The checker resolves the operand type (annotated variable, ``isinstance``
guard, literal) before firing: a typed helper called with the wrong type
would raise where the builtin would not, so unresolvable operands stay
silent. ``note`` carries the measured median and caveats.

Extend by adding rows here, never by editing the use-picop catalog; the
catalog's "Expression or use" column is prose and not machine-matchable.
Ratios are from the 3.13.1 CI dumps (3.14/3.14t/3.15/3.15t pooled median).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    kind: str
    shape: str
    helper: str
    module: str
    builtin: str | None = None  # call-builtin: builtin name (len, ...)
    method: str | None = None  # method: method name (append, get, ...)
    ops: tuple[str, ...] = ()  # compare: operators (==, !=, in)
    note: str = ""


# --- len(x): typed lengths (all measured winners) ------------------------
LEN_RULES: tuple[Rule, ...] = (
    Rule("Call", "call-builtin", "dict_len", "cydict", builtin="len",
         note="0.74x median vs len; typed dict length"),
    Rule("Call", "call-builtin", "list_len", "cylist", builtin="len",
         note="0.77x median vs len; typed list length"),
    Rule("Call", "call-builtin", "set_len", "cyset", builtin="len",
         note="0.76x median vs len; typed set length"),
    Rule("Call", "call-builtin", "tuple_len", "cytuple", builtin="len",
         note="0.66x median vs len; typed tuple length"),
    Rule("Call", "call-builtin", "bytes_len", "cybytes", builtin="len",
         note="0.67x median vs len; typed bytes length"),
    Rule("Call", "call-builtin", "bytearray_len", "cybytearray", builtin="len",
         note="0.76x median vs len; typed bytearray length"),
)

# --- membership: x in y ---------------------------------------------------
IN_RULES: tuple[Rule, ...] = (
    Rule("Compare", "compare", "dict_contains", "cydict", ops=("in",),
         note="0.77x median; typed dict membership"),
    Rule("Compare", "compare", "set_contains", "cyset", ops=("in",),
         note="0.77x median; typed set membership"),
    Rule("Compare", "compare", "bytes_contains", "cybytes", ops=("in",),
         note="0.19x median; typed bytes membership"),
    Rule("Compare", "compare", "bytearray_contains", "cybytearray", ops=("in",),
         note="0.22x median; typed bytearray membership"),
    Rule("Compare", "compare", "seq_contains", "cysequence", ops=("in",),
         note="0.81x median; typed sequence membership"),
)

# --- equality: a == b / a != b -------------------------------------------
EQ_RULES: tuple[Rule, ...] = (
    Rule("Compare", "compare", "bytes_eq", "cybytes", ops=("==",),
         note="0.69x median; typed bytes equality"),
    Rule("Compare", "compare", "bytearray_eq", "cybytearray", ops=("==",),
         note="0.51x median; typed bytearray equality"),
    Rule("Compare", "compare", "str_eq", "cystr", ops=("==",),
         note="0.75x median; typed str equality"),
    Rule("Compare", "compare", "bytes_ne", "cybytes", ops=("!=",),
         note="0.67x median; typed bytes inequality"),
    Rule("Compare", "compare", "str_ne", "cystr", ops=("!=",),
         note="0.77x median; typed str inequality"),
    Rule("Compare", "compare", "memoryview_ne", "cymemoryview", ops=("!=",),
         note="0.37x median; typed memoryview inequality"),
    Rule("Compare", "compare", "array_ne", "cyarray", ops=("!=",),
         note="0.64x median; typed array inequality"),
    Rule("Compare", "compare", "tuple_eq", "cytuple", ops=("==",),
         note="0.70x median; typed tuple equality"),
    Rule("Compare", "compare", "dict_eq", "cydict", ops=("==",),
         note="0.82x median; typed dict equality"),
    Rule("Compare", "compare", "list_eq", "cylist", ops=("==",),
         note="0.85x median; typed list equality"),
)

# --- method calls ---------------------------------------------------------
METHOD_RULES: tuple[Rule, ...] = (
    Rule("Call", "method", "dict_get_ref", "cydict", method="get",
         note="0.69x median vs dict.get; preserve miss/stored-None ambiguity"),
    Rule("Call", "method", "dict_setdefault_ref", "cydict", method="setdefault",
         note="0.92x median; typed dict setdefault"),
    Rule("Call", "method", "list_append", "cylist", method="append",
         note="0.98x median vs list.append; near-tie, typed hot path only"),
    Rule("Call", "method", "bytes_startswith", "cybytes", method="startswith",
         note="0.81x median; typed bytes prefix check"),
    Rule("Call", "method", "bytes_endswith", "cybytes", method="endswith",
         note="0.83x median; typed bytes suffix check"),
    # str_startswith/str_endswith are case-dependent (hit 1.05x, miss 1.13x);
    # the linter does not fire on them.
)

# --- subscripts: x[i] ----------------------------------------------------
SUBSCRIPT_RULES: tuple[Rule, ...] = (
    Rule("Subscript", "subscript", "tuple_get", "cytuple",
         note="0.74x median; typed tuple item access"),
    Rule("Subscript", "subscript", "list_get", "cylist",
         note="0.86x median; typed list item access (bounds must be proven)"),
    Rule("Subscript", "subscript", "seq_get", "cysequence",
         note="0.80x median; typed sequence item access"),
)

RULES: tuple[Rule, ...] = LEN_RULES + IN_RULES + EQ_RULES + METHOD_RULES + SUBSCRIPT_RULES

# Helpers that lose to the builtin from pure Python (PERF_PARITY.md
# always-slower table) or have no recorded win. Never suggested; the linter
# checks this before firing, so a stale rule can never recommend a loser.
BLOCKED_HELPERS: frozenset[str] = frozenset({
    "dict_get", "set_add", "set_pop", "set_clear", "set_update", "set_discard",
    "list_set_item", "dict_merge", "dict_update", "dict_clear", "dict_copy",
    "list_clear", "list_copy", "list_extend", "list_insert", "list_reverse",
    "list_sort", "seq_count", "seq_index", "seq_slice", "dict_new",
    "num_as_ssize", "num_float", "num_lshift", "num_pow", "num_matmul",
    "long_from_size", "long_from_double", "long_from_long", "long_as_ssize",
    "long_as_ulong", "long_as_long", "long_as_longlong", "long_as_ulonglong",
    "obj_type", "obj_getitem", "obj_istrue", "obj_as_fd", "seqiter_new",
    "float_from_double", "float_as_double", "codec_strict_errors",
    "codec_decode", "codec_encode", "codec_incremental_decoder",
    "codec_incremental_encoder", "mod_import_object", "interpreter_guard",
    "UnicodeWriter", "call_twoargs", "func_set_closure", "str_is_blank",
    "str_len", "str_contains", "list_get_checked", "dict_get_with_error",
    "dict_pop", "dict_set", "tuple_pack2", "memoryview_eq", "buf_eq",
    "hash_buffer", "frozendict_new", "complex_real_as_double",
    "pickle_buffer_from_object", "BytesWriter",
})


def active_rules(blocked: frozenset[str] = BLOCKED_HELPERS) -> tuple[Rule, ...]:
    """Rules whose helper is not a known pure-Python loser."""
    return tuple(rule for rule in RULES if rule.helper not in blocked)
