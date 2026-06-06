# Eshkol ULG Magnetar Tensor ABI Smoke Log

## 2026-06-06 15:19:59 AKDT

Prompt: make the next bounded Eshkol-side advance toward real tensor-offset
consumption for the magnetar closure fixture; update plan/log/tests, run focused
tests and `git diff --check`, then make one local commit. Coordinator note:
ULG staging failed because `emit_ulg_closure_artifact.py --require-export main`
selected `scheme_main` for `artifact.execution.entryExport`.

Actions:

- Read `/home/cos/projects/AGENTS.md`; this branch had no `plan/` directory
  before this task, so plan/log/tests were added.
- Rebuilt `build/eshkol-run` after compiler edits.
- Confirmed the compiled magnetar wasm exports both `main` and `scheme_main`.
- Patched the compiler wrapper so user-defined `main` receives exported ABI args
  as tagged integers.
- Added deterministic `ulg_read_f64` and `ulg_write_f64` host imports.
- Reworked `examples/magnetar_closure.esk` so `main(131072, 131136)` reads the
  declared input tensor offsets and writes update/residual f64 tensor bytes.
- Patched artifact entry-export selection to prefer required function exports,
  fixing the `scheme_main` mismatch.
- Updated magnetar metadata/schema/emitter/tests from `abi-blocked` to
  `runtime-smoke-passed` while preserving scientific/full-physics validation
  false.

Observed direct smoke evidence:

- `main(131072, 131136)` returned `0`.
- stdout was empty.
- `changedBytesInDeclaredTensorRange` was `64`.
- `magnetar-closure-update` was `[0.010900000000000002, -0.0092, 0.00062,
  -0.00046000000000000007, 0.0044, -0.00020000000000000017, 0.0001, 0]`.
- `closure-residual` was `[0.10800000000000001]`.

Files touched:

- `docs/breakdown/ULG_CLOSURE_ARTIFACTS.md`
- `examples/magnetar_closure.esk`
- `examples/magnetar_closure.ulg-metadata.json`
- `lib/backend/llvm_codegen.cpp`
- `schemas/ulg/magnetar_closure_contract.schema.json`
- `scripts/emit_ulg_closure_artifact.py`
- `site/static/eshkol-host-imports.js`
- `tests/toolchain/eshkol_host_imports_smoke_test.js`
- `tests/toolchain/ulg_magnetar_closure_fixture_test.py`
- `plan/plan.md`
- `plan/log.md`
- `plan/tests.md`

Validation:

- `cmake --build build --target eshkol-run -j2`: passed.
- `ctest --test-dir build -R '^(eshkol_host_imports_smoke_test|ulg_magnetar_closure_fixture_test)$' --output-on-failure`:
  passed, 2/2 tests.
- `git diff --check`: passed.
