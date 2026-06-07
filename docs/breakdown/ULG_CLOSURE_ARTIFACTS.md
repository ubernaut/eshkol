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
the WASM header, type/function/import/export sections, and start section before
writing JSON.

## Export a Manual Deploy Bundle

```bash
scripts/export_ulg_closure_bundle.py \
  examples/hello.esk \
  --eshkol-run build/eshkol-run \
  --output-dir build/ulg/hello-bundle \
  --name hello \
  --created-at 2026-06-06T12:34:56Z
```

The command stages a static bundle:

- `build/ulg/hello-bundle/hello.wasm`: Eshkol WASM module.
- `build/ulg/hello-bundle/hello.ulg.json`: ULG closure artifact with a module
  URL relative to the artifact file.
- `build/ulg/hello-bundle/schemas/ulg/closure_artifact.schema.json`: schema
  snapshot copied from this Eshkol checkout.
- `build/ulg/hello-bundle/eshkol-host-imports.js`: DOM-free host import
  factory for browser/service-worker instantiation.
- `build/ulg/hello-bundle/ulg_bundle_manifest.json`: local manifest with file
  paths, byte lengths, SHA-256 hashes, and manual copy notes.

For the staged hello closure, attach output semantics under validation metadata
so downstream systems can treat the captured stdout as a validated smoke
contract instead of a scientific result:

```bash
cat > build/ulg/hello-validation.json <<'JSON'
{
  "status": "pass",
  "validationMode": "eshkol-static-closure-smoke",
  "outputSemantics": {
    "schema": "eshkol.ulg.closure-output-semantics.v0",
    "semanticRole": "expected-output-smoke",
    "semanticScope": "smoke-fixture",
    "scientificScope": "none",
    "entryExport": "main",
    "entryArgs": [0, 0],
    "expectedEntryResult": 0,
    "stdout": {
      "encoding": "utf-8",
      "expectedText": "1048560\n1048544\n",
      "sha256": "sha256:675d2e8686b6a85ffaa5751fba535c108d23ba941f1890d0a102619ec2cdf20d",
      "byteLength": 16
    },
    "scientificValidation": false,
    "notes": [
      "Validates deterministic Eshkol hello runtime output only.",
      "Does not validate magnetar closure physics."
    ]
  }
}
JSON

scripts/export_ulg_closure_bundle.py \
  examples/hello.esk \
  --eshkol-run build/eshkol-run \
  --output-dir build/ulg/hello-bundle \
  --name hello \
  --validation-json build/ulg/hello-validation.json \
  --created-at 2026-06-06T12:34:56Z
```

Use `--created-at` when you need repeatable manual deployment metadata. The
bundle exporter passes the normalized timestamp through to the nested artifact
helper, so `hello.ulg.json` and `ulg_bundle_manifest.json` record the same
creation time. Without the flag, both files use the current UTC time.

## Export the Magnetar Descriptor Fixture

Eshkol also carries a bounded magnetar-oriented fixture that advances the ULG
closure path beyond hello-only smoke without claiming scientific closure. The
source stays deterministic and simple, while the sibling metadata file declares
typed magnetar input/output tensors, a derivative placeholder, uncertainty, and
deterministic runtime-smoke validation:

```bash
scripts/export_ulg_closure_bundle.py \
  examples/magnetar_closure.esk \
  --eshkol-run build/eshkol-run \
  --output-dir build/ulg/magnetar-closure-bundle \
  --name magnetar-closure \
  --metadata-json examples/magnetar_closure.ulg-metadata.json \
  --require-export main \
  --created-at 2026-06-06T12:34:56Z
```

The metadata uses
`validation.closureDescriptor.schema =
"eshkol.ulg.magnetar-closure-descriptor.v0"` and keeps
`scientificValidation = false`. Treat it as a contract seed for ULG/MoonLab
descriptor import work, not as a validated magnetar physics result.

The `.esk` source itself carries a non-executing
`;; @define-ulg-closure ...` marker with schema
`eshkol.ulg.define-ulg-closure-source.v0`. The artifact helper parses that
source marker and records it under `provenance.sourceContracts[]`, which lets
ULG/PeerCompute verify the source-level closure intent. The helper also
understands a top-level
`(define-ulg-closure ...)` metadata form with the same fields. When that form is
present in a source passed to the AOT WASM path, the helper strips it into a
temporary compile source, records `provenance.sourceContractCompileFilter`, and
keeps `provenance.sourceSha256` tied to the original unfiltered source. The
compiler frontend also treats a top-level `(define-ulg-closure ...)` as
metadata and drops it before runtime codegen, so direct `eshkol-run --wasm`
compilation does not resolve it as a user function. Both syntaxes are
provenance only; they still require `scientificValidation = false` plus
`fullPhysicsValidation = false`. The helper also rejects source contracts that
disagree with the emitted artifact's `closureKind`,
`execution.entryExport`, or tensor-runtime contract ids, and it records explicit
`provenance.sourceSha256` and `provenance.wasmSha256` hashes.

The metadata also carries non-scientific runtime-smoke output semantics for the
current staged WASM: `entryExport = "main"`, `entryArgs = [131072, 131136]`,
`expectedEntryResult = 0`, empty stdout, stdout hash
`sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`,
and `stdout.byteLength = 0`. PeerCompute can use that to validate the browser
host-import tensor ABI path, but it is not a magnetar closure physics
validation.

The descriptor also carries
`validation.closureDescriptor.descriptorBinding.schema =
"eshkol.ulg.magnetar-closure-descriptor-binding.v0"`. That binding names the
PeerCompute `peercompute.ulg.handoff-service-envelope.v0` relay wrapper, the
`peercompute.ulg.handoff-transfer-manifest.v0` transfer manifest, a reduced
`eshkol.ulg.magnetar-closure-tensor-runtime-contract.v0`, a reduced
`eshkol.ulg.magnetar-closure-interpolation-table.v0` fixture table, MoonLab's
normalized four-family magnetar reference suite
(`sha256:7d4e6372e49689d2202914e210af84d19d776dc6fbc5b7e08b19cbedfb71b455`),
MoonLab closure-surface sample ids, and the reduced PeerCompute product-topology
binding. The production handler now records
`production-handler-runtime-smoke-executed` for the deterministic
production-candidate tensor ABI handler, while derivative production remains
`declared-not-computed`. The boundary includes an
`eshkol.ulg.production-handler-contract.v0` declaration plus
`productionHandlerImplementation` and `productionHandlerRuntimeExecution`
evidence for the concrete `main(i32, i32) -> i32` linear-memory-offset
invocation, tensor ids, runtime ABI, observed output tensors, changed bytes,
and host-import call counts. The production handler's `hostImports` section also separates
the active deterministic runtime-smoke stubs from a `productionCandidate`
requirements descriptor. That descriptor
requires non-stub runtime imports, validated f64 tensor memory imports, and a
full-physics validation pass before the boundary can become production-ready.
The same boundary carries a
`productionCandidateRuntimeProbe` showing that the current WASM module can run
against `production-candidate-host-imports` for the deterministic tensor smoke
fixture without falling back to runtime-smoke stubs. The probe records the entry
args, expected output tensors, changed bytes, host import call counts, and marks
handler/runtime readiness true only for this production-candidate runtime-smoke
scope while keeping scientific/full-physics readiness false. The
`dispatchPreflight` requirements object for ULG/PeerCompute dispatch adapters
requires module hash verification, the `main(i32, i32) -> i32` entry
signature, a declared production-handler contract, non-stub host imports,
validated f64 tensor memory binding, rejection of runtime-smoke stubs for
production, the production-candidate runtime probe, handler/runtime readiness
flags, and full-physics validation evidence. Its
`status` remains `blocked` and `ready`
remains `false`. During bundle export, Eshkol computes
`dispatchPreflight.checkResults` and `dispatchPreflight.checkSummary` from the
emitted artifact. The current fixture passes module hashing, entry signature,
production-handler contract declaration, non-stub host imports, f64 tensor
memory binding, production-candidate runtime probe, and smoke-stub rejection
checks plus handler implementation and runtime-execution evidence; it remains
blocked only on full-physics validation evidence.

For an already-built module, pass the `.wasm` file instead:

```bash
scripts/export_ulg_closure_bundle.py \
  build/ulg/hello.wasm \
  --output-dir build/ulg/hello-bundle \
  --name hello
```

Manual deployment checklist:

1. Build or receive the target `.esk` or `.wasm` input locally.
2. Run `scripts/export_ulg_closure_bundle.py` into a fresh output directory.
3. Copy the files listed in `ulg_bundle_manifest.json` under
   `manualDeploy.copyFiles`.
4. Keep the artifact JSON and WASM module in the same served directory unless
   the artifact JSON is regenerated with a different relative module URL.
5. Keep the schema snapshot beside the bundle or record its hash from
   `schemaSnapshot.sha256` when importing into ULG/PeerCompute.

## Validate the Contract

```bash
ctest --test-dir build -R '^ulg_closure_artifact_test$' --output-on-failure
```

The regression test uses the repo-local schema by default. Pass `--schema` to
`tests/toolchain/ulg_closure_artifact_test.py` only when intentionally checking
against a newer ULG schema snapshot.

The manual bundle export path is covered by:

```bash
ctest --test-dir build -R '^ulg_closure_bundle_export_test$' --output-on-failure
```

The magnetar descriptor fixture path is covered by:

```bash
ctest --test-dir build -R '^ulg_magnetar_closure_fixture_test$' --output-on-failure
```

That test validates the generated artifact against both
`schemas/ulg/closure_artifact.schema.json` and
`schemas/ulg/magnetar_closure_contract.schema.json`. The magnetar-specific
schema checks the typed closure tensors, the tensor/runtime contract, the table
input/output tensor shapes, runtime guard flags, and the absence of any
full-fidelity or scientific validation claim. The same test also verifies that
the source-level `@define-ulg-closure` marker is preserved in artifact
provenance, points at the sibling metadata JSON, and agrees with the emitted
descriptor metadata without becoming a runtime/scientific validation claim. It
also exercises the preparatory `(define-ulg-closure ...)` parser path and
rejects a scientific-validation overclaim from that form syntax.

The browser host-import surface is covered by:

```bash
ctest --test-dir build -R '^eshkol_host_imports_smoke_test$' --output-on-failure
```

That smoke compiles `examples/hello.esk`, instantiates the emitted WASM through
`site/static/eshkol-host-imports.js`, calls `main(0, 0)`, and checks captured
host-call/output telemetry. The host-import factory is DOM-free so ULG,
PeerCompute, or a service worker can reuse it without constructing the website
runtime. It is still a minimal browser WASM host surface, not a scientific
closure validator.

## Artifact Contract

The generated artifact includes the ULG closure schema's required fields:

- `closureId`, `sourceService`, and `closureKind`.
- `inputs` and `outputs`, with the WASM module recorded as the primary output.
- `execution.target = wasm32-unknown-unknown`.
- `execution.imports` and `execution.exports` from the WASM import/export
  sections, including function signatures when the type section provides them.
- `execution.hasStartSection`, `execution.startFunctionIndex`, and
  `execution.wasmMetadata` so a browser or service worker can reject unsafe dry
  instantiation before providing inert host stubs.
- `execution.entrySignature` for the selected `entryExport` when it is a
  function export.
- `execution.serviceWorkerSafe = true`.
- `validity.requiresJit = false`, `requiresEval = false`, and
  `requiresDynamicCode = false`.
- Optional `validation.outputSemantics` metadata. For the staged hello closure,
  use `schema = "eshkol.ulg.closure-output-semantics.v0"`,
  `semanticRole = "expected-output-smoke"`, `semanticScope = "smoke-fixture"`,
  `scientificScope = "none"`, `entryExport = "main"`, `entryArgs = [0, 0]`,
  `expectedEntryResult = 0`,
  `stdout.expectedText = "1048560\n1048544\n"`, and
  `scientificValidation = false`. PeerCompute can use this to validate the
  runtime smoke output without treating the closure as magnetar physics.
- The staged magnetar descriptor fixture uses the same output-semantics schema
  for host-runtime tensor ABI smoke evidence with declared entry args
  `[131072, 131136]`, empty stdout, stdout hash
  `sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`,
  byte length `0`, and `scientificValidation = false`.
- Optional `validation.closureDescriptor` metadata. The magnetar fixture uses
  `schema = "eshkol.ulg.magnetar-closure-descriptor.v0"`,
  `descriptorRole = "magnetar-closure-contract-seed"`, typed tensor input and
  output IDs, a declared first-derivative placeholder, and
  `scientificValidation = false`.
- Optional `validation.closureDescriptor.descriptorBinding` metadata. The
  magnetar fixture uses this to bind the descriptor to PeerCompute's durable
  handoff envelope schema, the transfer manifest schema, MoonLab normalized
  reference-suite identity/hash, closure-surface sample ids, a reduced
  product-topology binding, explicit production-not-ready status, and a
  `ulg.magnetar.fidelity-runtime-scope.v0` object that marks the descriptor as
  an Eshkol host-runtime smoke fixture with `fullFidelityMagnetarSimulation =
  false` and `fullPhysicsValidation = false`. It also carries a deterministic
  four-sample
  `eshkol.ulg.magnetar-closure-interpolation-table.v0` smoke fixture. The table
  uses `status = "computed-fixture"`,
  `fixtureScope = "reduced-smoke-fixture-not-magnetar-physics"`,
  `scientificValidation = false`, `sampleCount = 4`, and content hash
  `sha256:82ca16463d7ffe1d170adb266be61c3959b22a6c352751e99f0f510738a14165`.
  The same binding's `productionHandlerBoundary.hostImports` records
  `runtimeScope = "production-candidate-host-imports"` and
  `implementationStatus =
  "production-candidate-runtime-imports-present"`. Its `productionCandidate`
  object names the non-stub host-runtime imports, tensor-memory imports,
  full-physics validation evidence that remains required, and its
  `productionHandlerContract` object declares the production handler invocation
  and evidence requirements. Its `productionHandlerImplementation` and
  `productionHandlerRuntimeExecution` objects record the concrete deterministic
  tensor ABI handler, `main(131072, 131136)` production-candidate host-import
  run, output tensors, changed bytes, and host-import call counts without
  claiming physics readiness. Its `productionCandidateRuntimeProbe` records
  that `main(131072, 131136)` runs through production-candidate host imports
  and writes the deterministic smoke tensors. Its `dispatchPreflight` object names the
  concrete checks a production dispatch adapter must satisfy before invoking the
  WASM handler, while rejecting deterministic runtime-smoke stubs. The exporter
  attaches computed preflight evidence so downstream ULG/PeerCompute adapters
  can distinguish the nine checks now satisfied by the production-candidate
  artifact from the full-physics blocker that is still a deliberate non-goal.
- Optional `validation.closureDescriptor.descriptorBinding.tensorRuntimeContract`
  metadata. The magnetar fixture uses
  `schema = "eshkol.ulg.magnetar-closure-tensor-runtime-contract.v0"` to repeat
  the typed input/output tensor descriptors in runtime-adapter form, bind them
  to the reduced interpolation table, and declare service-worker/runtime guards:
  `serviceWorkerSafe = true`, `hasStartSection = false`,
  `requiresHostImports = true`, and `requiresDynamicCode = false`. The contract
  stays `status = "descriptor-only"`, `runtimeStatus = "declared-not-executed"`,
  `derivativeStatus = "declared-not-computed"`, and
  `scientificValidation = false`.
- Optional `validation.closureDescriptor.descriptorBinding.closureTensorRuntimeContract`
  metadata. This is a compact, hash-addressed form of the same tensor/runtime
  contract for downstream adapter probes. It records tensor byte lengths,
  sample-shape validation status, `runtimeAbi =
  "wasm32-unknown-unknown:eshkol-host-imports-production-candidate-v0"`, and
  `executionClaim = "deterministic-tensor-runtime-smoke-only"`. The
  entry-export offset probe now records `status = "runtime-smoke-passed"`,
  `entryExportConsumesOffsets = true`,
  `changedBytesInDeclaredTensorRange = 64`, and deterministic
  `magnetar-closure-update` / `closure-residual` tensor bytes produced by
  `main(131072, 131136)`.
- `provenance` hashes for the source or input WASM and emitted module.
  Source-backed artifacts record `sourceSha256`, `wasmSha256`, and
  `sourceContracts[]` in addition to the existing `inputHash`/`methodHash`
  fields.

The helper intentionally does not infer scientific physics tensor descriptors or
validated closure interpolation tables yet. The magnetar table above is a
deterministic browser handoff fixture only; validated tables should be added only
after the ULG descriptor contract and physics reference data are stable.
