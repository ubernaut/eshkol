# Branch Scope Review: `ulg`

**Review date**: 2026-06-18  
**Compared against**: `origin/master` at `870a81ff4d19d0ee2f360aacf88b4eee7447a183`  
**Branch head**: `cc2788b3d975662b9f83165f1d80e42178296dc2`  
**Commit count in review range**: 31 commits

## Summary Verdict

The `ulg` branch is directionally aligned with Eshkol when understood as a
bounded AOT WASM artifact, validation-contract, and service-worker handoff
track. It supports Eshkol's stated identity as an LLVM-compiled Scheme for
scientific computing, deterministic runtime behavior, tensor/AD workflows, and
browser/WASM deployment.

The branch should not be described as a completed magnetar physics feature. Its
strongest alignment comes from explicitly saying what is *not* ready:
`scientificValidation=false`, `fullPhysicsValidation=false`, and production
dispatch remains blocked on full-physics validation evidence. That honesty keeps
the work inside the project scope as integration infrastructure rather than a
domain-science claim.

Before merging broadly, the branch should be cleaned up around scratch/demo
files and reviewed for whether ULG-specific contracts belong in core Eshkol
long term or should live behind a narrower integration boundary.

## What Changed

### ULG Closure Artifact Pipeline

The branch adds a repo-local ULG closure artifact path centered on:

- `scripts/emit_ulg_closure_artifact.py`
- `scripts/export_ulg_closure_bundle.py`
- `schemas/ulg/closure_artifact.schema.json`
- `schemas/ulg/magnetar_closure_contract.schema.json`
- `docs/breakdown/ULG_CLOSURE_ARTIFACTS.md`

The new tooling compiles or inspects Eshkol WASM, records imports/exports,
emits a ULG closure JSON artifact, preserves source/WASM hashes, supports fixed
timestamps for reproducible bundles, copies schema snapshots, and stages a
manual deployment bundle with a manifest.

This is aligned with Eshkol's web/WASM direction because it extends AOT WASM
output into a static, service-worker-safe artifact format without requiring JIT,
eval, dynamic import, or network behavior.

### Magnetar Closure Fixture and Contract Metadata

The branch adds:

- `examples/magnetar_closure.esk`
- `examples/magnetar_closure.ulg-metadata.json`
- a large magnetar-specific contract schema under `schemas/ulg/`
- focused validation in `tests/toolchain/ulg_magnetar_closure_fixture_test.py`

The fixture is intentionally a deterministic tensor ABI smoke. It reads f64
tensors through host imports, writes deterministic output tensors, and records
contract metadata for a future PeerCompute/ULG/MoonLab handoff. It also declares
full-physics validation requirements instead of pretending that validation has
already happened.

This is aligned as a contract seed and runtime smoke fixture. It would be
misaligned if presented as a scientific magnetar closure implementation.

### Browser Host Imports and Runtime-Smoke Boundary

The branch adds `site/static/eshkol-host-imports.js` and
`tests/toolchain/eshkol_host_imports_smoke_test.js`.

That host-import surface provides:

- deterministic smoke imports for Eshkol WASM instantiation
- f64 tensor linear-memory binding helpers
- production-candidate host-import descriptors
- runtime evidence comparing metadata to actual WASM execution

This matches the project's web platform and deterministic runtime goals. The
important guardrail is that production-candidate runtime smoke is still not
scientific or full-physics validation.

### Compiler and Runtime ABI Support

The direct compiler changes are comparatively small:

- `lib/backend/llvm_codegen.cpp` forwards exported `main(argc, argv)` values as
  tagged integers to user-defined Eshkol `main` functions when parameters are
  declared.
- `lib/frontend/macro_expander.cpp` treats top-level
  `(define-ulg-closure ...)` as metadata, not runtime code.

These changes are in sensitive core files, but the intent is coherent: allow
WASM entrypoint offset arguments to reach an Eshkol-defined `main`, and allow
source-level ULG metadata to coexist with normal compilation.

The risk is scope creep in core language syntax. If `define-ulg-closure`
remains ULG-specific, it may eventually need to move behind a more general
metadata/declaration mechanism rather than becoming a one-off core form.

### Build, Packaging, and Test Registration

`CMakeLists.txt` now installs ULG schemas and registers four focused toolchain
tests:

- `ulg_closure_artifact_test`
- `ulg_closure_bundle_export_test`
- `ulg_magnetar_closure_fixture_test`
- `eshkol_host_imports_smoke_test`

The macOS and Docker packaging scripts now include `schemas/` in release
bundles, and their surface tests check that packaging behavior.

This is aligned: artifact schemas must travel with installed Eshkol bundles if
the closure export path is supported.

### Planning and Evidence Trail

The branch adds `plan/plan.md`, `plan/log.md`, and `plan/tests.md`. These files
record the bounded work items, validation commands, and known gaps.

This is useful for the branch because the metadata surface is large and easy to
misinterpret. The planning files repeatedly state the key non-goals:

- no scientifically validated production handler
- no full production dispatch readiness
- no derivative computation
- no full-physics magnetar validation

## Alignment With Project Direction

### Strong Alignment

The branch supports existing Eshkol direction in these ways:

- **AOT and deterministic deployment**: the artifact path builds on
  `eshkol-run --wasm` and produces static assets with content hashes.
- **Scientific computing handoff**: typed tensor descriptors, f64 memory
  bindings, and explicit validation scopes fit Eshkol's scientific-computing
  identity.
- **Web platform**: service-worker-safe WASM artifacts and browser host imports
  extend an already stated project target.
- **Testable contracts**: the branch adds negative tests that reject validation
  overclaims, stale metadata, and runtime-smoke misuse.
- **Roadmap discipline**: production readiness remains blocked until full
  validation evidence exists.

### Conditional Alignment

These areas align only if kept carefully bounded:

- **ULG-specific schema ownership**: local schema snapshots are practical for
  bundle validation, but Eshkol should avoid becoming the permanent owner of all
  downstream ULG/PeerCompute domain schema.
- **`define-ulg-closure` compiler handling**: accepting metadata-only top-level
  forms is reasonable, but the project should consider a generic metadata form
  if more integrations follow.
- **Magnetar fixture prominence**: the example is useful as a contract fixture,
  but it should remain labeled as deterministic runtime smoke, not a physics
  example.

### Weak or Misaligned Items

These files look like cleanup candidates before a merge:

- `.codex` is an empty file and does not appear to serve the product.
- `hello_world.esk` and `sierpinski.esk` were added at the repository root even
  though examples normally live under `examples/`.
- `lib/compat/glibc_compat.c` adds useful-looking Linux compatibility shims,
  but it is not wired into the build in this branch review range, so it reads as
  leftover portability work rather than part of the ULG feature.

## Risks

1. **Core-file merge pressure**  
   The branch touches `lib/backend/llvm_codegen.cpp`,
   `lib/frontend/macro_expander.cpp`, and `CMakeLists.txt`. Those are
   high-conflict files. The actual changes are narrow, but they should be
   reviewed carefully.

2. **Domain-specific metadata volume**  
   The magnetar metadata and schema are large. They are valuable as contract
   evidence, but they can obscure the small compiler changes. Reviewers should
   separate "artifact contract data" from "language/runtime behavior."

3. **Readiness terminology**  
   The metadata sets handler/runtime execution readiness true for a
   production-candidate runtime-smoke scope, while dispatch readiness remains
   blocked on full physics. That distinction must stay visible in docs and UI
   surfaces.

4. **Schema drift with downstream systems**  
   Eshkol now carries local ULG schema snapshots. If ULG/PeerCompute evolve
   independently, the branch needs a clear sync policy for schema updates.

5. **One-off language form risk**  
   `define-ulg-closure` currently solves a real compile-safety problem. If more
   artifact integrations appear, a generic source-contract metadata mechanism
   may be cleaner.

## Recommended Next Steps

1. Remove or relocate root-level scratch/demo files before a mainline merge:
   `.codex`, `hello_world.esk`, and `sierpinski.esk`.
2. Either wire `lib/compat/glibc_compat.c` into CMake with focused tests or move
   it to a separate portability branch.
3. Keep `docs/breakdown/ULG_CLOSURE_ARTIFACTS.md` explicit that the magnetar
   fixture is runtime smoke and not scientific validation.
4. Consider renaming or documenting `handlerReady` and `runtimeExecution` fields
   so production-candidate runtime smoke cannot be confused with full production
   readiness.
5. Decide whether `define-ulg-closure` is the final syntax or an interim ULG
   specialization of a more general metadata declaration form.
6. Run the focused branch validation before merge:

   ```bash
   cmake --build build --target eshkol-run -j2
   ctest --test-dir build -R '^(ulg_closure_artifact_test|ulg_closure_bundle_export_test|ulg_magnetar_closure_fixture_test|eshkol_host_imports_smoke_test)$' --output-on-failure
   git diff --check
   ```

## Bottom Line

The branch aligns with Eshkol's scope as an integration and validation-contract
slice for AOT WASM scientific-computing artifacts. It is especially strong where
it prevents false production/scientific claims.

The branch is not ready to be treated as core physics functionality. Its merge
readiness depends on preserving that framing, cleaning up unrelated files, and
deciding whether the ULG-specific compiler metadata path should remain a local
special case or become a generalized source-contract facility.
