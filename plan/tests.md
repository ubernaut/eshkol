# Eshkol ULG Magnetar Tensor ABI Smoke Tests

## Focused Commands

- `cmake --build build --target eshkol-run -j2`
- `ctest --test-dir build -R '^(eshkol_host_imports_smoke_test|ulg_magnetar_closure_fixture_test)$' --output-on-failure`
- `git diff --check`

## Expected Coverage

- `eshkol_host_imports_smoke_test` compiles the magnetar fixture to wasm,
  instantiates deterministic host imports, calls `main(131072, 131136)`, and
  checks f64 tensor output bytes and host import calls.
- `ulg_magnetar_closure_fixture_test` exports the artifact bundle, validates
  schema/metadata, verifies `execution.entryExport == "main"` under
  `--require-export main`, and rejects scientific/full-physics overclaims.
- `git diff --check` catches whitespace and patch-format issues before commit.

## Current Known Gaps

- No production handler execution test.
- No derivative computation test.
- No scientific or full-physics magnetar validation test.
