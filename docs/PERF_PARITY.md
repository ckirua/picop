# Perf Parity — helpers that are *not* faster from pure Python

**Tier A** measures a `picop` helper called from plain Python against the equivalent
builtin expression (`session.compare` in `bench/`). A ratio below `1.00x` means `picop`
is faster; above it, the builtin is.

Current run (6 CI dumps (3.14, 3.14t, 3.15, 3.15t), pooled by the median of the runs): **768** Tier A cases across **53** public modules, **mean 0.79x**. 72 cases (9%) land above `1.02x`, and the only Core / `picop.hot` helper among them is `set_add` — every other loss is a Protocols or Runtime thin wrapper.

## The rule

A public helper that loses in **every** measured Tier A case must:

1. carry a `Slower than the plain-Python equivalent …` note in its `.pyi` docstring;
2. appear in the table below.

`python3.14 scripts/ops_inventory_coverage.py --strict` checks both directions: a table
row without the docstring note fails, and a docstring note without a table row fails.
Helpers that lose only on some inputs are in the second table instead.

`.github/workflows/perf-parity.yml` re-measures the whole matrix (3.14, 3.15, 3.14t,
3.15t) every week and runs `scripts/perf_parity_drift.py` over the four dumps. Tier A
ratios jitter by a few percent between runs, so the job only fails on contradictions
that survive every dump: a documented helper averaging `<= 0.90x` everywhere, or a
helper averaging `>= 1.25x` everywhere that the table is missing. Borderline
movements and the GIL-off cost of each helper are printed for review.

**Never remove them for being slower.** The loss is the cpdef wrapper cost at the Python
boundary, and it disappears inside Cython, where the call is inlined and the arguments
are already typed. Several also return things builtins do not: `set_discard` reports
whether the value was removed, `long_as_longlong` yields a C `long long`, `seq_*` work
on any sequence. Removal is an API break — Core names need a major release, and
Protocols/Runtime names are a documented SDK surface.

## Always slower from pure Python

| Helper | Module | Ratio | Use instead | Why |
|---|---|---|---|---|
| `codec_strict_errors` | `cycodecs` | 19.52x | `codecs.lookup(enc).decode(b, 'strict')` | codec/error-handler bridge for extension authors |
| `UnicodeWriter` | `cyunicode` | 6.04x | `iadd_build` | interning on the typed Cython path |
| `interpreter_guard` | `cythread` | 3.94x | `lambda: None` | thin C-API wrapper |
| `mod_import_object` | `cymodule` | 1.95x | `__import__(name)` | module plumbing for embedding code |
| `long_as_ulonglong` | `cylong` | 1.80x | `int(x)` | hands Cython a C integer type |
| `long_as_longlong` | `cylong` | 1.79x | `int(x)` | hands Cython a C integer type |
| `codec_decode` | `cycodecs` | 1.56x | `lambda b, e, err: b.decode(e.decode(), (err or b'strict').decode())` | codec/error-handler bridge for extension authors |
| `long_from_ulonglong` | `cylong` | 1.52x | `int(x)` | hands Cython a C integer type |
| `long_from_longlong` | `cylong` | 1.50x | `int(x)` | hands Cython a C integer type |
| `obj_as_fd` | `cyobject` | 1.47x | `x.fileno()` | last-resort bridge for unknown objects |
| `float_from_double` | `cyfloat` | 1.40x | `float(x)` | hands Cython a C ``double`` |
| `codec_encode` | `cycodecs` | 1.39x | `lambda s, e, err: s.encode(e.decode(), (err or b'strict').decode())` | codec/error-handler bridge for extension authors |
| `float_as_double` | `cyfloat` | 1.38x | `float(x)` | hands Cython a C ``double`` |
| `seqiter_new` | `cyiterobject` | 1.24x | `iter(x)` | thin C-API wrapper |
| `seq_count` | `cysequence` | 1.23x | `lambda o, v: o.count(v)` | works on any sequence, not just ``list`` |
| `long_as_ulong` | `cylong` | 1.14x | `int(x)` | hands Cython a C integer type |
| `long_as_long` | `cylong` | 1.13x | `int(x)` | hands Cython a C integer type |
| `long_as_ssize` | `cylong` | 1.12x | `int(x)` | hands Cython a C integer type |
| `seq_index` | `cysequence` | 1.11x | `lambda o, v: o.index(v)` | works on any sequence, not just ``list`` |
| `set_pop` | `cyset` | 1.11x | `s.pop()` | unchecked set mutation |
| `num_as_ssize` | `cynumber` | 1.11x | `operator.index(x)` | protocol bridge for unknown number types |
| `long_from_size` | `cylong` | 1.10x | `int(x)` | hands Cython a C integer type |
| `codec_incremental_decoder` | `cycodecs` | 1.09x | `codecs.incremental_decoder(enc)` | codec/error-handler bridge for extension authors |
| `obj_type` | `cyobject` | 1.09x | `type(x)` | last-resort bridge for unknown objects |
| `long_from_long` | `cylong` | 1.09x | `int(x)` | hands Cython a C integer type |
| `long_from_ssize` | `cylong` | 1.09x | `int(x)` | hands Cython a C integer type |
| `codec_incremental_encoder` | `cycodecs` | 1.08x | `_inc_enc` | codec/error-handler bridge for extension authors |
| `num_long` | `cynumber` | 1.07x | `int(x)` | protocol bridge for unknown number types |
| `long_from_ulong` | `cylong` | 1.07x | `int(x)` | hands Cython a C integer type |
| `set_update` | `cyset` | 1.06x | `s.update(it)` | unchecked set mutation |
| `call_twoargs` | `cycall` | 1.06x | `py_twoargs` | thin C-API wrapper |
| `obj_istrue` | `cyobject` | 1.05x | `bool(x)` | last-resort bridge for unknown objects |
| `set_add` | `cyset` | 1.05x | `s.add(v)` | unchecked set mutation |
| `func_set_closure` | `cyfunction` | 1.05x | `lambda fn, c: 0` | function defaults without the Python attribute machinery |
| `seq_slice` | `cysequence` | 1.05x | `x[a:b]` | works on any sequence, not just ``list`` |
| `set_clear` | `cyset` | 1.05x | `s.clear()` | unchecked set mutation |
| `seq_tuple` | `cysequence` | 1.05x | `tuple(x)` | works on any sequence, not just ``list`` |
| `num_lshift` | `cynumber` | 1.05x | `a << b` | protocol bridge for unknown number types |
| `long_from_double` | `cylong` | 1.04x | `int(x)` | hands Cython a C integer type |
| `num_float` | `cynumber` | 1.04x | `float(x)` | protocol bridge for unknown number types |
| `num_matmul` | `cynumber` | 1.03x | `a @ b` | protocol bridge for unknown number types |
| `set_discard` | `cyset` | 1.03x | `s.discard(v)` | unchecked set mutation |
| `obj_getitem` | `cyobject` | 1.03x | `x[key]` | last-resort bridge for unknown objects |
| `list_set_item` | `cylist` | 1.03x | `lst[i] = value` | unchecked ``PyList`` mutation on a known list |
| `num_pow` | `cynumber` | 1.03x | `pow(a, b)` | protocol bridge for unknown number types |
| `num_add` | `cynumber` | 1.03x | `a + b` | protocol bridge for unknown number types |
| `long_as_double` | `cylong` | 1.03x | `float(x)` | hands Cython a C integer type |
| `num_or` | `cynumber` | 1.03x | `a | b` | protocol bridge for unknown number types |
| `float_from_cstr` | `cyfloat` | 1.03x | `float(x)` | hands Cython a C ``double`` |
| `obj_hasattr` | `cyobject` | 1.03x | `hasattr(x, name)` | last-resort bridge for unknown objects |
| `obj_str` | `cyobject` | 1.02x | `str(x)` | last-resort bridge for unknown objects |
| `num_rshift` | `cynumber` | 1.02x | `a >> b` | protocol bridge for unknown number types |
| `num_mul` | `cynumber` | 1.02x | `a * b` | protocol bridge for unknown number types |
| `ctxvar_reset` | `cycontextvars` | 1.02x | `var.reset(token)` | context-variable token plumbing |
| `num_inplace_or` | `cynumber` | 1.02x | `a |= b` | protocol bridge for unknown number types |

*(55 helpers. Ratios are the mean across each helper's Tier A cases; regenerate with `python scripts/perf_parity_report.py --update-doc`.)*

## Slower only on some inputs

These win on most cases and lose on a narrow band. Keep them; know the crossover.

| Helper | Best case | Worst case |
|---|---|---|
| `hash_buffer` | 0.38x (`array.array('B') n=6`) | 2.10x (`memoryview n=256 (cached)`) |
| `frozendict_new` | 0.66x (`from frozendict`) | 1.05x (`from dict (4 items)`) |
| `buf_eq` | 0.73x (`mv↔mv`) | 1.07x (`ne`) |
| `complex_real_as_double` | 0.63x (`Z.real`) | 1.68x (`int 7`) |
| `pickle_buffer_from_object` | 0.10x (`pickle.dumps buffer-backed record n=248`) | 1.94x (`bytearray n=248`) |
| `BytesWriter` | 0.02x (`no hint vs += `) | 5.88x (`no hint vs join`) |

## Tier B (picop helper vs typed Cython cdef loop)

Only the cases that do **not** beat a typed Cython `cdef` loop are tabulated; they still pay the wrapper cost inside Cython.

| Helper | Module | Ratio | Case |
|---|---|---|---|
| `tb_lineno` | `cytraceback` | 35.17x | default case |
| `buf_eq` | `cybuffer` | 11.36x | ne |
| `buf_eq` | `cybuffer` | 6.77x | bytes↔ba |
| `num_eq` | `cynumber` | 5.63x | int↔float |
| `UnicodeWriter` | `cyunicode` | 5.19x | N=500,000 parts |
| `obj_eq` | `cyobject` | 4.22x | nan is nan |
| `seq_get` | `cysequence` | 2.75x | list[0] |
| `map_check` | `cymapping` | 2.63x | hit |
| `bytes_bytearray_eq` | `cybytes` | 2.60x | bytes→ba ne |
| `num_check` | `cynumber` | 2.53x | hit |
| `seq_len` | `cysequence` | 2.50x | n=4 |
| `tuple_size` | `cytuple` | 2.15x | vs len |
| `obj_eq` | `cyobject` | 2.11x | int eq |
| `bytes_eq` | `cybytes` | 2.00x | ne short |
| `bytearray_eq` | `cybytearray` | 1.93x | ne short |
| `long_eq` | `cylong` | 1.91x | ne |
| `num_eq` | `cynumber` | 1.90x | ne |
| `buf_check` | `cybuffer` | 1.87x | hit |
| `tuple_get_checked` | `cytuple` | 1.74x | index=0 |
| `list_get_checked` | `cylist` | 1.72x | index=0 |
| `dict_get` | `cydict` | 1.70x | hit symbol |
| `bytes_bytearray_eq` | `cybytes` | 1.57x | bytes→ba eq |
| `obj_type` | `cyobject` | 1.55x | str |
| `bytes_bytearray_eq` | `cybytes` | 1.54x | ba→bytes eq |
| `conv_cstr_to_double` | `cyconversion` | 1.48x | pi |
| `list_get` | `cylist` | 1.44x | index=0 |
| `long_eq` | `cylong` | 1.43x | eq big |
| `seq_eq` | `cysequence` | 1.42x | tuple↔list eq |
| `pickle_buffer_from_object` | `cypicklebuf` | 1.31x | default case |
| `seq_eq` | `cysequence` | 1.24x | list eq |
| `bytearray_eq` | `cybytearray` | 1.23x | eq short |
| `float_check` | `cyfloat` | 1.20x | hit |
| `seq_eq` | `cysequence` | 1.19x | list ne |
| `complex_check` | `cycomplex` | 1.18x | hit |
| `buf_eq` | `cybuffer` | 1.16x | mv↔mv |
| `ansi_bold` | `cyansi` | 1.16x | on |
| `call_twoargs` | `cycall` | 1.15x | two args |
| `codec_known` | `cycodecs` | 1.13x | utf-8 |
| `long_check` | `cylong` | 1.08x | hit |
| `call_noargs` | `cycall` | 1.07x | no args |
| `bytearray_ne` | `cybytearray` | 1.07x | ne short |
| `map_eq` | `cymapping` | 1.06x | dict eq |
| `tuple_get` | `cytuple` | 1.06x | index=2 |
| `call_onearg` | `cycall` | 1.05x | one arg |
| `frozendict_check` | `cyfrozendict` | 1.05x | hit |
| `map_eq` | `cymapping` | 1.04x | dict ne |
| `warn_ex` | `cywarnings` | 1.04x | default case |
| `dict_eq` | `cydict` | 1.04x | eq small |
| `uutf8_bytes` | `cyunicode` | 1.04x | short |
| `list_eq` | `cylist` | 1.04x | eq small |
| `bytearray_eq` | `cybytearray` | 1.03x | eq 1KiB |
| `list_eq` | `cylist` | 1.03x | ne small |
| `range_eq` | `cyrange` | 1.02x | eq |
| `set_eq` | `cyset` | 1.02x | ne small |
| `dict_check` | `cydict` | 1.02x | dict |
| `method_eq` | `cymethod` | 1.02x | same bound |
| `frozenset_eq` | `cyset` | 1.02x | eq |
| `tb_lasti` | `cytraceback` | 1.02x | default case |
| `dict_eq` | `cydict` | 1.01x | ne small |
| `str_check_exact` | `cystr` | 1.01x | str |
| `str_is` | `cystr` | 1.01x | exact |
| `str_len` | `cystr` | 1.01x | short |
| `bytes_len` | `cybytes` | 1.01x | small |
| `bytes_check_exact` | `cybytes` | 1.01x | bytes |
| `memoryview_check` | `cymemoryview` | 1.01x | hit |
| `frozendict_check` | `cyfrozendict` | 1.01x | dict miss |
| `tb_depth` | `cytraceback` | 1.01x | default case |
| `dict_contains` | `cydict` | 1.00x | hit |
| `array_len` | `cyarray` | 1.00x | small i |
| `list_len` | `cylist` | 1.00x | n=4 |
| `list_eq` | `cylist` | 1.00x | eq n=64 |
| `frozenset_eq` | `cyset` | 1.00x | ne |
| `tuple_eq` | `cytuple` | 1.00x | eq n=64 |
| `type_check` | `cytype` | 1.00x | hit |
| `str_check` | `cystr` | 1.00x | str |
| `bytes_check` | `cybytes` | 1.00x | bytes |
| `method_eq` | `cymethod` | 1.00x | diff self |
| `set_eq` | `cyset` | 1.00x | eq small |
| `obj_len` | `cyobject` | 1.00x | tuple |
| `tuple_check` | `cytuple` | 1.00x | tuple |
| `str_lt` | `cystr` | 1.00x | lt |
| `deque_eq` | `cydeque` | 1.00x | eq n=64 |
| `slice_eq` | `cyslice` | 1.00x | eq |
| `bytearray_len` | `cybytearray` | 1.00x | small |
| `set_len` | `cyset` | 1.00x | n=4 |
| `array_check` | `cyarray` | 1.00x | array |
| `list_check` | `cylist` | 0.99x | list |
| `tuple_check_exact` | `cytuple` | 0.99x | tuple |
| `tuple_get` | `cytuple` | 0.99x | index=0 |
| `range_eq` | `cyrange` | 0.99x | equiv span |
| `tuple_eq` | `cytuple` | 0.99x | ne small |
| `bytearray_check_exact` | `cybytearray` | 0.99x | bytearray |
| `slice_eq` | `cyslice` | 0.99x | ne |
| `context_eq` | `cycontextvars` | 0.99x | ne values |
| `deque_eq` | `cydeque` | 0.98x | ne small |
| `range_eq` | `cyrange` | 0.98x | ne |
| `anydict_check` | `cyfrozendict` | 0.98x | dict |
| `str_gt` | `cystr` | 0.98x | gt |
| `uintern` | `cyunicode` | 0.98x | already |
| `marshal_dumps` | `cymarshal` | 0.98x | dict |
| `bytes_ne` | `cybytes` | 0.98x | ne 1KiB |
| `context_eq` | `cycontextvars` | 0.98x | eq values |
| `frozendict_check_exact` | `cyfrozendict` | 0.97x | hit |
| `deque_eq` | `cydeque` | 0.97x | eq small |
| `BytesWriter` | `cybytes` | 0.97x | no hint vs hint (grow path) |
| `slice_check` | `cyslice` | 0.97x | hit |
| `gc_is_enabled` | `cygc` | 0.97x | flag read |
| `cell_eq` | `cycellobject` | 0.96x | same value |

*131 of 239 Tier B cases win, median 0.24x (best: `dict_eq` 0.02x, `capsule_check_exact` 0.02x, `cell_check` 0.02x, `seqiter_check` 0.02x, `tuple_eq` 0.03x).*

## Why not a runtime warning

A per-call check (`warnings.warn`, a flag, a wrapper) costs more than the helper does —
it is exactly the overhead these helpers exist to avoid. The warning belongs in the
docstring and in this table, which the gate keeps in sync.
