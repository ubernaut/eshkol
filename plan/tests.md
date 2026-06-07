# Eshkol ULG Magnetar Tensor ABI Smoke Tests

## Focused Commands

- `cmake --build build --target eshkol-run -j2`
- `ctest --test-dir build -R '^(eshkol_host_imports_smoke_test|ulg_magnetar_closure_fixture_test)$' --output-on-failure`
- `git diff --check`

## Expected Coverage

- `eshkol_host_imports_smoke_test` compiles the magnetar fixture to wasm,
  instantiates deterministic host imports, calls `main(131072, 131136)`, and
  checks f64 tensor output bytes, host import calls, the exported production
  host-import candidate requirements descriptor, the separate
  production-candidate host-import mode, and the production-candidate runtime
  probe metadata against a real production-candidate host-import execution.
- `ulg_magnetar_closure_fixture_test` exports the artifact bundle, validates
  schema/metadata, verifies `execution.entryExport == "main"` under
  `--require-export main`, rejects scientific/full-physics overclaims, and
  rejects production host-import candidate and dispatch preflight drift that
  would permit smoke stubs. It also verifies the computed production dispatch
  preflight `checkResults`/`checkSummary` split: module hash, entry signature,
  declared production handler contract, non-stub host imports, f64 tensor memory
  binding, production-candidate runtime probe, smoke-stub rejection,
  production-candidate handler implementation, and runtime execution pass;
  full-physics validation remains blocked. It also validates
  `eshkol.ulg.full-physics-validation-requirements.v0`, including required
  magnetosphere MHD, PIC kinetic plasma, radiation transport, relativistic
  correction, and cross-family conservation/coupling runtime evidence families,
  required validation schema/scope, required hash fields, and a negative drift
  case for malformed requirements. The same fixture now exports a source file
  with a top-level
  `(define-ulg-closure ...)` metadata form, verifies that the helper filters
  that provenance-only form for AOT bundle compilation, verifies direct
  `eshkol-run --wasm` compilation also treats the form as compiler metadata, and
  keeps original source hash and source-contract provenance intact.
- `git diff --check` catches whitespace and patch-format issues before commit.

## Current Known Gaps

- No scientifically validated production handler execution test.
- No full production dispatch readiness test.
- No derivative computation test.
- No scientific or full-physics magnetar validation test.
