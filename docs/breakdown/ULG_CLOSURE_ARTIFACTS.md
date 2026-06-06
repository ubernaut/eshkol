# ULG Closure Artifacts

**Status**: Initial integration helper with repo-local schema packaging
**Tool**: `scripts/emit_ulg_closure_artifact.py`
**Compiler path**: `eshkol-run --wasm`
**Schema**: `schemas/ulg/closure_artifact.schema.json`

---

## Purpose

The ULG service worker needs a stable JSON artifact that can point at an
Eshkol-generated WASM module without invoking Eshkol JIT, eval, dynamic import,
or host-network behavior. `emit_ulg_closure_artifact.py` provides that bridge:
it compiles an `.esk` source through the existing AOT WASM path or inspects an
already-built `.wasm`, parses the WASM import/export surface, and writes a ULG
v0.5 closure artifact JSON file.

The artifact keeps the WASM module URL relative to the JSON file so both files
can be copied into a browser cache, static asset directory, or service-worker
precache list as a pair.

Eshkol carries a local snapshot of the ULG v0.5 closure artifact schema in
`schemas/ulg/closure_artifact.schema.json`. CMake installs it under
`share/eshkol/schemas/ulg/`, and the Linux/macOS release tarball scripts copy
the same `schemas/` tree into `share/eshkol/` so manually deployed Eshkol
bundles can validate closure artifacts without a sibling ULG checkout.

## Compile and Emit

```bash
scripts/emit_ulg_closure_artifact.py \
  examples/hello.esk \
  --eshkol-run build/eshkol-run \
  --wasm-output build/ulg/hello.wasm \
  --artifact build/ulg/hello.ulg.json
```

The command writes:

- `build/ulg/hello.wasm`: standard Eshkol WASM output.
- `build/ulg/hello.ulg.json`: ULG closure artifact JSON.

## Inspect Existing WASM

```bash
scripts/emit_ulg_closure_artifact.py \
  build/ulg/hello.wasm \
  --artifact build/ulg/hello.ulg.json
```

For existing `.wasm` inputs the helper does not run the compiler. It only parses
the WASM header, import section, and export section before writing JSON.

## Validate the Contract

```bash
ctest --test-dir build -R '^ulg_closure_artifact_test$' --output-on-failure
```

The regression test uses the repo-local schema by default. Pass `--schema` to
`tests/toolchain/ulg_closure_artifact_test.py` only when intentionally checking
against a newer ULG schema snapshot.

## Artifact Contract

The generated artifact includes the ULG closure schema's required fields:

- `closureId`, `sourceService`, and `closureKind`.
- `inputs` and `outputs`, with the WASM module recorded as the primary output.
- `execution.target = wasm32-unknown-unknown`.
- `execution.imports` and `execution.exports` from the WASM import/export
  sections.
- `execution.serviceWorkerSafe = true`.
- `validity.requiresJit = false`, `requiresEval = false`, and
  `requiresDynamicCode = false`.
- `provenance` hashes for the source or input WASM and emitted module.

The helper intentionally does not infer physics tensor descriptors or closure
interpolation tables yet. Those should be added only after the ULG descriptor
contract is stable.
